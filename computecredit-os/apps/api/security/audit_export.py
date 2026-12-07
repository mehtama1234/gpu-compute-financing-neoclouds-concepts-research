"""Read-only, workspace-scoped access audit and write-reconciliation views."""

import hashlib
import json
import re
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import Field
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from packages.reviewer.worm_audit_archive import build_worm_audit_segment

from ..db import (
    AccessAuditAttempt,
    AccessAuditEvent,
    AccessAuditResourceLink,
    AccessIdempotencyReservation,
    db,
)
from ..schema import RequestModel

router = APIRouter(prefix="/security")


class WormAuditSegmentRequest(RequestModel):
    sequence: int = Field(strict=True, ge=1, default=1)
    previous_segment_sha256: str | None = Field(default=None)
    limit: int = Field(strict=True, ge=1, le=200, default=100)
    before: datetime | None = None
    before_request_id: str | None = Field(default=None, min_length=36, max_length=36)


def _utc_timestamp(value: datetime) -> datetime:
    """Preserve UTC semantics when SQLite returns a naive stored timestamp."""
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


async def _load_access_audit_page(
    session: AsyncSession,
    workspace_id: str,
    limit: int,
    before: datetime | None,
    before_request_id: str | None,
    *,
    current_request_id: str | None = None,
    exclude_self_request: bool = False,
) -> dict:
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
    if exclude_self_request and current_request_id:
        stmt = stmt.where(AccessAuditAttempt.request_id != current_request_id)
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
            and attempt.request_id == current_request_id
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
            "outcome_trace": outcome_trace,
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
    return await _load_access_audit_page(
        session,
        workspace_id,
        limit,
        before,
        before_request_id,
        current_request_id=getattr(request.state, "request_id", None),
        exclude_self_request=False,
    )


@router.post("/access-audit/worm-segment")
async def export_worm_audit_segment(
    body: WormAuditSegmentRequest,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(db),
):
    """Build and Ed25519-sign a hash-chained WORM audit segment (read-only export)."""
    workspace_id = getattr(request.state, "workspace_id", None)
    if not workspace_id:
        raise HTTPException(404, "Access audit export is unavailable")
    response.headers["Cache-Control"] = "no-store"
    page = await _load_access_audit_page(
        session,
        workspace_id,
        body.limit,
        body.before,
        body.before_request_id,
        current_request_id=getattr(request.state, "request_id", None),
        exclude_self_request=True,
    )
    serialized_page = json.loads(
        json.dumps(page, default=lambda value: value.isoformat())
    )
    try:
        return build_worm_audit_segment(
            serialized_page,
            sequence=body.sequence,
            previous_segment_sha256=body.previous_segment_sha256,
            role="trustee",
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/idempotency-status")
async def idempotency_status(
    request: Request,
    response: Response,
    session: AsyncSession = Depends(db),
):
    """Return only this caller's recorded status and links for a write key."""
    response.headers["Cache-Control"] = "no-store"
    workspace_id = getattr(request.state, "workspace_id", None)
    principal = getattr(request.state, "actor", None)
    raw_key = request.headers.get("idempotency-key", "")
    # Keep malformed, unknown, and cross-principal keys indistinguishable.
    if (
        not workspace_id
        or not principal
        or not re.fullmatch(r"[A-Za-z0-9._:-]{16,128}", raw_key)
    ):
        raise HTTPException(
            404, "Write status not found", headers={"Cache-Control": "no-store"}
        )
    key_digest = hashlib.sha256(
        f"{workspace_id}\0{principal}\0{raw_key}".encode("utf-8")
    ).hexdigest()
    reservation = await session.get(AccessIdempotencyReservation, key_digest)
    if (
        reservation is None
        or reservation.workspace_id != workspace_id
        or reservation.principal != principal
    ):
        raise HTTPException(
            404, "Write status not found", headers={"Cache-Control": "no-store"}
        )

    attempt = await session.get(AccessAuditAttempt, reservation.request_id)
    if (
        attempt is None
        or attempt.workspace_id != workspace_id
        or attempt.principal != principal
    ):
        raise HTTPException(
            404, "Write status not found", headers={"Cache-Control": "no-store"}
        )
    event = await session.scalar(
        select(AccessAuditEvent).where(
            AccessAuditEvent.request_id == reservation.request_id,
            AccessAuditEvent.workspace_id == workspace_id,
            AccessAuditEvent.principal == principal,
        )
    )
    links = list(
        await session.scalars(
            select(AccessAuditResourceLink)
            .where(
                AccessAuditResourceLink.request_id == reservation.request_id,
                AccessAuditResourceLink.workspace_id == workspace_id,
                AccessAuditResourceLink.principal == principal,
            )
            .order_by(
                AccessAuditResourceLink.resource_type,
                AccessAuditResourceLink.resource_id,
                AccessAuditResourceLink.action,
            )
        )
    )
    return {
        "request_id": reservation.request_id,
        "method": reservation.method,
        "resource": reservation.resource,
        "attempted_at": _utc_timestamp(attempt.occurred_at),
        "outcome_state": (
            "RECORDED"
            if event is not None and event.response_status is not None
            else "BUSINESS_LINK_COMMITTED"
            if links
            else "INDETERMINATE"
        ),
        "response_status": event.response_status if event else None,
        "outcome_decision": event.decision if event else None,
        "completed_at": _utc_timestamp(event.occurred_at) if event else None,
        "resource_links": [
            {
                "action": link.action,
                "resource_type": link.resource_type,
                "resource_id": link.resource_id,
                "occurred_at": _utc_timestamp(link.occurred_at),
            }
            for link in links
        ],
        "business_result": (
            "A business-resource link committed in the same transaction as its record. Inspect the linked resource to confirm the intended result; this does not prove cash settlement."
            if links and (event is None or event.response_status is None)
            else "Inspect the linked resource; access outcome does not prove business success or settlement."
        ),
    }
