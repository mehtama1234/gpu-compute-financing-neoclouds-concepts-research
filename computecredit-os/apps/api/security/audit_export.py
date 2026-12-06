"""Read-only, workspace-scoped export of access audit records."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import (
    AccessAuditAttempt,
    AccessAuditEvent,
    AccessAuditResourceLink,
    AccessIdempotencyReservation,
    db,
)

router = APIRouter(prefix="/security")


def _utc_timestamp(value: datetime) -> datetime:
    """Preserve UTC semantics when SQLite returns a naive stored timestamp."""
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


@router.get("/access-audit")
async def access_audit(
    request: Request,
    response: Response,
    limit: int = Query(default=100, ge=1, le=200),
    before: datetime | None = None,
    before_request_id: str | None = Query(
        default=None, min_length=36, max_length=36
    ),
    session: AsyncSession = Depends(db),
):
    """Export one page of this deployment's attempts, outcomes, and resource links."""
    workspace_id = getattr(request.state, "workspace_id", None)
    if not workspace_id:
        raise HTTPException(404, "Access audit export is unavailable")
    response.headers["Cache-Control"] = "no-store"
    if (before is None) != (before_request_id is None) or (
        before is not None and before.tzinfo is None
    ):
        raise HTTPException(
            422,
            "A timezone-aware timestamp and request ID cursor are required together",
        )

    stmt = select(AccessAuditAttempt).where(
        AccessAuditAttempt.workspace_id == workspace_id
    )
    if before is not None:
        stmt = stmt.where(
            or_(
                AccessAuditAttempt.occurred_at < before,
                and_(
                    AccessAuditAttempt.occurred_at == before,
                    AccessAuditAttempt.request_id < before_request_id,
                ),
            )
        )
    attempts = list(
        await session.scalars(
            stmt.order_by(
                AccessAuditAttempt.occurred_at.desc(),
                AccessAuditAttempt.request_id.desc(),
            ).limit(limit + 1)
        )
    )
    has_more = len(attempts) > limit
    attempts = attempts[:limit]
    request_ids = [row.request_id for row in attempts]
    events = {}
    links_by_request = {}
    reserved_request_ids = set()
    if request_ids:
        events = {
            row.request_id: row
            for row in await session.scalars(
                select(AccessAuditEvent).where(
                    AccessAuditEvent.workspace_id == workspace_id,
                    AccessAuditEvent.request_id.in_(request_ids),
                )
            )
        }
        for row in await session.scalars(
            select(AccessAuditResourceLink)
            .where(
                AccessAuditResourceLink.workspace_id == workspace_id,
                AccessAuditResourceLink.request_id.in_(request_ids),
            )
            .order_by(
                AccessAuditResourceLink.request_id,
                AccessAuditResourceLink.resource_type,
                AccessAuditResourceLink.resource_id,
                AccessAuditResourceLink.action,
            )
        ):
            links_by_request.setdefault(row.request_id, []).append(
                {
                    "workspace_id": row.workspace_id,
                    "action": row.action,
                    "resource_type": row.resource_type,
                    "resource_id": row.resource_id,
                    "principal": row.principal,
                    "occurred_at": _utc_timestamp(row.occurred_at),
                }
            )
        reserved_request_ids = set(
            await session.scalars(
                select(AccessIdempotencyReservation.request_id).where(
                    AccessIdempotencyReservation.workspace_id == workspace_id,
                    AccessIdempotencyReservation.request_id.in_(request_ids),
                )
            )
        )

    records = []
    provenance_fields = (
        "role",
        "identity_policy_sha256",
        "identity_groups_sha256",
        "resource_grants_sha256",
        "assertion_jti_sha256",
        "oidc_signing_key_id",
        "oidc_id_token_sha256",
    )
    for attempt in attempts:
        event = events.get(attempt.request_id)
        is_pending_self_export = (
            event is None
            and attempt.request_id == getattr(request.state, "request_id", None)
        )
        identity_provenance = {
            field: getattr(attempt, field)
            for field in provenance_fields
            if hasattr(attempt, field)
        }
        outcome_trace = (
            {
                "principal": event.principal,
                "workspace_id": event.workspace_id,
                "method": event.method,
                "resource": event.resource,
                "policy_version": event.policy_version,
                **{
                    field: getattr(event, field)
                    for field in provenance_fields
                    if hasattr(event, field)
                },
            }
            if event
            else None
        )
        record = {
                "request_id": attempt.request_id,
                "principal": attempt.principal,
                "workspace_id": attempt.workspace_id,
                "method": attempt.method,
                "resource": attempt.resource,
                "decision": attempt.decision,
                "policy_version": attempt.policy_version,
                "attempted_at": _utc_timestamp(attempt.occurred_at),
                "response_status": event.response_status if event else None,
                "socket_close_code": event.socket_close_code if event else None,
                "outcome_decision": event.decision if event else None,
                "outcome_trace": (
                    outcome_trace
                ),
                "completed_at": _utc_timestamp(event.occurred_at) if event else None,
                # The audit query runs before its own response outcome can be
                # persisted by middleware. Mark only that exact request so the
                # offline verifier can distinguish this snapshot boundary from
                # a genuinely missing outcome on another request.
                # Export presence only; the key digest is never operator data.
                "idempotency_reserved": attempt.request_id in reserved_request_ids,
                "resource_links": links_by_request.get(attempt.request_id, []),
            }
        record.update(identity_provenance)
        if is_pending_self_export:
            record["outcome_snapshot"] = "PENDING_SELF_EXPORT"
        records.append(record)
    next_cursor = None
    if has_more and attempts:
        last = attempts[-1]
        next_cursor = {
            "before": _utc_timestamp(last.occurred_at),
            "before_request_id": last.request_id,
        }
    return {
        "cursor": (
            {"before": _utc_timestamp(before), "before_request_id": before_request_id}
            if before is not None
            else None
        ),
        "records": records,
        "next_cursor": next_cursor,
    }
