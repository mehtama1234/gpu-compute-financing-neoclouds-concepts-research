"""Facility opening balances and transactionally serialized whole-rack reservations."""

from datetime import date, datetime, timezone
from hashlib import sha256
import os
from typing import Annotated, Literal
from uuid import NAMESPACE_URL, uuid5
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import AwareDatetime, ConfigDict, Field, model_validator
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from .db import (
    db,
    Deal,
    FacilityOpening,
    DrawAuthorization,
    DrawReview,
    ServicingReceiptReview,
    ServicingReceiptReviewEvent,
    DrawDisbursementStatement,
    DrawDisbursementReplayReview,
    DrawFundingInstruction,
    utc,
)
from .draws import canonical
from packages.draw_policy.encumbrance import encumbrance_sources, facility_attribution
from packages.draw_policy.review import POLICY
from .schema import RequestModel
from .db import ServicingEvent, OpeningRelease
from .servicing import Posting, ledger, redraw_policy, movement
from .draw_disbursement import (
    reconcile_draw_disbursements,
    disbursement_replay_commitment,
    booking_events_snapshot,
)
from packages.servicing.funding_instruction import instruction_statement
from .security.audit import link_request_resource
from .security.kms_escrow import custodian

router = APIRouter(prefix="/deals/{deal_id}")
Money = Annotated[int, Field(strict=True, ge=0, le=9_000_000_000_000_000)]
Rack = Annotated[str, Field(min_length=1, max_length=100)]


class Opening(RequestModel):
    redraw_policy: Literal["revolving", "non_revolving"] = "non_revolving"
    as_of: date
    commitment_cents: Money
    outstanding_cents: Money
    external_reserved_cents: Money
    encumbered_racks: list[Rack] = Field(max_length=10000)
    source: str = Field(min_length=1, max_length=1000)

    @model_validator(mode="after")
    def validate_position(self):
        if (
            self.outstanding_cents + self.external_reserved_cents
            > self.commitment_cents
        ):
            raise ValueError("Opening obligations exceed this facility commitment")
        if self.as_of > utc().date():
            raise ValueError("Opening date must be today or earlier")
        return self


class Instruction(RequestModel):
    preview_hash: str = Field(pattern="^[0-9a-f]{64}$")
    hold_all: bool = False
    rationale: str = Field(min_length=1, max_length=2000)


class ServicingReceiptReviewRequest(RequestModel):
    receipt_reference: str = Field(min_length=1, max_length=160)
    source_identity: str = Field(min_length=1, max_length=200)
    source_authority: str = Field(min_length=1, max_length=200)
    evidence_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    settled_at: AwareDatetime
    amount_cents: Annotated[
        int, Field(strict=True, gt=0, le=9_000_000_000_000_000)
    ]
    source_attestation: dict | None = None


class ServicingReceiptReviewEventRequest(RequestModel):
    action: Literal["dispute", "amend"]
    reason: str = Field(min_length=1, max_length=2000)
    disputed_fields: list[str] = Field(default_factory=list, max_length=32)
    receipt: ServicingReceiptReviewRequest | None = None

    @model_validator(mode="after")
    def validate_action_payload(self):
        if self.action == "amend" and self.receipt is None:
            raise ValueError("An amendment requires replacement receipt evidence")
        if self.action == "dispute" and self.receipt is not None:
            raise ValueError("A dispute cannot replace receipt evidence")
        return self


class DrawDisbursementStatementRequest(RequestModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, str_strip_whitespace=False)

    statement_reference: str = Field(min_length=1, max_length=160)
    source_identity: str = Field(min_length=1, max_length=200)
    source_authority: str = Field(min_length=1, max_length=200)
    csv_text: str = Field(min_length=1, max_length=10_000_000)
    authorization_manifest: dict | None = None


class DrawDisbursementReplayReviewRequest(RequestModel):
    replay_basis_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    reconciliation_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    offline_report_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    trust_bundle_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    source_authorization_status: Literal[
        "SOURCE_AUTHORIZATION_NOT_SUPPLIED",
        "SOURCE_AUTHORIZATION_SIGNATURE_NOT_CHECKED",
        "AUTHORIZATION_SIGNATURE_VERIFIED; SOURCE_AUTHORITY_AND_SETTLEMENT_UNVERIFIED",
    ]
    decision: Literal["confirmed", "disputed"]
    rationale: str = Field(min_length=1, max_length=2000)


class DrawFundingInstructionRequest(RequestModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    instruction: dict


def identity(request):
    # The browser smoke suite needs to exercise two distinct principals
    # without configuring a real identity gateway. Never honor this test-only
    # override in production deployments.
    if (
        os.getenv("COMPUTECREDIT_TESTING") == "1"
        and os.getenv("COMPUTECREDIT_MODE") != "production"
    ):
        test_actor = request.headers.get("X-Test-Actor")
        if test_actor:
            return test_actor
    return getattr(request.state, "actor", "local officer")


async def lock_deal(s, deal_id):
    # First statement takes the SQLite writer lock / PostgreSQL deal-row lock.
    result = await s.execute(
        update(Deal).where(Deal.id == deal_id).values(name=Deal.name)
    )
    if not result.rowcount:
        raise HTTPException(404, "Facility not found")


async def seed_opening(s, deal_id):
    if not await s.get(FacilityOpening, deal_id):
        s.add(
            FacilityOpening(
                id=deal_id,
                data=dict(
                    as_of="2026-11-20",
                    redraw_policy="revolving",
                    commitment_cents=500000000,
                    outstanding_cents=300000000,
                    external_reserved_cents=50000000,
                    encumbered_racks=["A-00"],
                    source="Simulated Aster draw sublimit and servicing statement, November 20",
                    recorded_by="demo fixture",
                ),
            )
        )


@router.post("/facility-opening", status_code=201)
async def open_facility(
    deal_id: str, body: Opening, request: Request, s: AsyncSession = Depends(db)
):
    await lock_deal(s, deal_id)
    data = body.model_dump(mode="json")
    existing = await s.get(FacilityOpening, deal_id)
    if existing:
        previous = {"redraw_policy": "non_revolving", **existing.data}
        if all(previous[k] == v for k, v in data.items()):
            link_request_resource(s, request, action="record_facility_opening", resource_type="facility_opening", resource_id=deal_id)
            link_request_resource(s, request, action="record_facility_opening", resource_type="deal", resource_id=deal_id)
            return existing.data
        raise HTTPException(409, "The facility already has an opening position")
    data["recorded_by"] = identity(request)
    s.add(FacilityOpening(id=deal_id, data=data))
    link_request_resource(s, request, action="record_facility_opening", resource_type="facility_opening", resource_id=deal_id)
    link_request_resource(s, request, action="record_facility_opening", resource_type="deal", resource_id=deal_id)
    return data


async def review_context(s, deal_id, review_id):
    review = await s.get(DrawReview, review_id)
    if not review or review.deal_id != deal_id:
        raise HTTPException(404, "Draw review not found for this deal")
    return review


async def current_oracle_permission_decision(session, deal_id):
    """Recheck current permission before a new draw decision for marked collateral."""
    from .db import CollateralRemark, OraclePermissionRevocation
    from packages.oracle.decision_permission import (
        reevaluate_credit_decision_permission_report,
        verify_credit_decision_permission_report,
    )

    remarks = list(await session.scalars(select(CollateralRemark).where(
        CollateralRemark.deal_id == deal_id
    )))
    if not remarks:
        return None
    decision_date = datetime.now(timezone.utc).date()
    latest_by_sku = {}
    for remark in remarks:
        sku = remark.data.get("sku")
        if sku is None:
            continue
        previous = latest_by_sku.get(sku)
        if previous is None or (
            remark.data.get("recorded_at", ""), remark.id
        ) > (
            previous.data.get("recorded_at", ""), previous.id
        ):
            latest_by_sku[sku] = remark

    decisions = []
    blockers = []
    for remark in sorted(latest_by_sku.values(), key=lambda item: item.data.get("sku", "")):
        payload = remark.data
        archived = payload.get("decision_permission_evidence")
        entry = {
            "remark_reference": payload.get("reference"),
            "remark_sha256": payload.get("remark_sha256"),
            "decision_permission_report_sha256": (
                archived.get("sha256") if isinstance(archived, dict) else None
            ),
        }
        if not isinstance(archived, dict):
            entry.update(status="HOLD_PERMISSION_NOT_ESTABLISHED", blockers=["PERMISSION_REPORT_MISSING"])
        else:
            try:
                checked = verify_credit_decision_permission_report(archived)
                digests = {
                    source.get("permission_sha256")
                    for source in checked.get("sources", [])
                    if isinstance(source.get("permission_sha256"), str)
                }
                rows = list(await session.scalars(select(OraclePermissionRevocation).where(
                    OraclePermissionRevocation.permission_sha256.in_(digests)
                ))) if digests else []
                withdrawals = [
                    {
                        "claim": row.data,
                        "attestation_verification": (row.data or {}).get("attestation_verification"),
                    }
                    for row in rows
                ]
                current = reevaluate_credit_decision_permission_report(
                    checked, decision_date, withdrawals
                )
                entry.update(
                    status=current["status"],
                    decision_date=current["decision_date"],
                    report=current,
                    blockers=current["blockers"],
                )
            except (KeyError, TypeError, ValueError):
                entry.update(status="HOLD_PERMISSION_NOT_ESTABLISHED", blockers=["PERMISSION_REPORT_INVALID"])
        if entry["status"] not in {
            "PERMITTED_FOR_CREDIT_DECISION",
            "SYNTHETIC_NOT_APPLICABLE",
        }:
            blockers.extend(
                f"{entry['remark_reference']}:{reason}"
                for reason in entry.get("blockers", [])
            )
        decisions.append(entry)

    decision_statuses = {item["status"] for item in decisions}
    if (
        "SYNTHETIC_NOT_APPLICABLE" in decision_statuses
        and "PERMITTED_FOR_CREDIT_DECISION" in decision_statuses
    ):
        blockers.append("MIXED_SYNTHETIC_AND_REPORTED_COLLATERAL_MARKS")
    status = (
        "HOLD_MIXED_EVIDENCE_CLASS"
        if "MIXED_SYNTHETIC_AND_REPORTED_COLLATERAL_MARKS" in blockers
        else "HOLD_PERMISSION_NOT_ESTABLISHED"
        if blockers
        else "SYNTHETIC_NOT_APPLICABLE"
        if decisions and all(item["status"] == "SYNTHETIC_NOT_APPLICABLE" for item in decisions)
        else "PERMITTED_FOR_CREDIT_DECISION"
    )
    report = {
        "format": "computecredit-draw-permission-decision/1",
        "decision_date": decision_date.isoformat(),
        "status": status,
        "remarks": decisions,
        "blockers": sorted(blockers),
        "scope": "LATEST_COLLATERAL_REMARKS_REEVALUATED_FOR_DRAW_DECISION; DECLARED_USE_ONLY; AUTHORITY_AND_LEGAL_EFFECT_NOT_ESTABLISHED",
    }
    report["sha256"] = sha256(canonical(report)).hexdigest()
    return report


async def preview(s, deal_id, review):
    opening = await s.get(FacilityOpening, deal_id)
    if opening is None:
        return {"status": "unconfigured"}
    base = opening.data
    positions, _, balance, _ = await ledger(s, deal_id, base)
    release_rows = list(
        await s.scalars(
            select(OpeningRelease)
            .where(OpeningRelease.deal_id == deal_id)
            .order_by(OpeningRelease.rack_key)
        )
    )
    released = {r.rack_key for r in release_rows}
    effective = dict(
        base,
        encumbered_racks=[
            r for r in base["encumbered_racks"] if r.casefold() not in released
        ],
    )
    used = encumbrance_sources(
        deal_id,
        effective,
        {
            key: (p["reserved_cents"], p["outstanding_cents"])
            for key, p in positions.items()
        },
    )
    before = balance["available_cents"]
    remaining = before
    from .db import DrawGateSnapshot

    gate_rows = list(
        await s.scalars(
            select(DrawGateSnapshot).where(DrawGateSnapshot.deal_id == deal_id)
        )
    )
    latest_gate = (
        max(gate_rows, key=lambda g: (g.data["recorded_at"], g.id)).data
        if gate_rows
        else None
    )
    gate_hold_reason = (
        "Telemetry draw gate hold: " + " ".join(latest_gate["reasons"])
        if latest_gate and latest_gate.get("gate_call") == "HOLD"
        else ""
    )
    permission_decision = await current_oracle_permission_decision(s, deal_id)
    permission_hold_reason = (
        "Oracle credit-decision permission hold: " + "; ".join(permission_decision["blockers"])
        if permission_decision
        and permission_decision["status"] in {
            "HOLD_PERMISSION_NOT_ESTABLISHED",
            "HOLD_MIXED_EVIDENCE_CLASS",
        }
        else ""
    )
    lines = []
    for line in review.data["racks"]:
        amount = line["requested_cents"]
        if line["call"] != "FUND":
            reason = "Eligibility hold: " + next(
                c["reason"] for c in line["checks"] if not c["passed"]
            )
        elif gate_hold_reason:
            reason = gate_hold_reason
        elif permission_hold_reason:
            reason = permission_hold_reason
        elif line["rack"].casefold() in used:
            reason = "Rack already encumbered by the opening ledger or a recorded reservation."
        elif amount > remaining:
            reason = "Insufficient availability for this whole rack."
        else:
            reason = ""
        attribution = (
            facility_attribution(line, used.get(line["rack"].casefold(), []), remaining)
            if review.data["policy"] == POLICY
            else {}
        )
        approved = 0 if reason else amount
        remaining -= approved
        lines.append(
            dict(
                rack=line["rack"],
                **attribution,
                order=line["order"],
                requested_cents=amount,
                approved_cents=approved,
                held_cents=amount - approved,
                reason=reason or "Eligible and within facility availability.",
            )
        )
    p = dict(
        status="preview",
        deal_id=deal_id,
        review_id=review.id,
        packet_sha256=review.data["packet_sha256"],
        eligibility_as_of=review.data["as_of"],
        opening=base,
        prior_reserved_cents=balance["ledger_reserved_cents"],
        booked_ledger_cents=balance["ledger_outstanding_cents"],
        retired_cents=balance["retired_cents"],
        available_before_cents=before,
        available_after_cents=remaining,
        approved_cents=before - remaining,
        held_cents=review.data["requested_cents"] - (before - remaining),
        racks=lines,
        oracle_permission_decision=permission_decision,
    )
    if review.data.get("follow_up"):
        p["follow_up"] = review.data["follow_up"]
    if release_rows:
        p["opening_releases"] = [r.data for r in release_rows]
    p["preview_hash"] = sha256(canonical(p)).hexdigest()
    return p


@router.get("/draws/{review_id}/authorization")
async def get_decision(deal_id: str, review_id: str, s: AsyncSession = Depends(db)):
    review = await review_context(s, deal_id, review_id)
    saved = await s.get(DrawAuthorization, review_id)
    return saved.data if saved else await preview(s, deal_id, review)


@router.post("/draws/{review_id}/authorization")
async def authorize(
    deal_id: str,
    review_id: str,
    body: Instruction,
    request: Request,
    s: AsyncSession = Depends(db),
):
    await lock_deal(s, deal_id)
    review = await review_context(s, deal_id, review_id)
    saved = await s.get(DrawAuthorization, review_id)
    command = body.model_dump()
    actor = identity(request)
    if saved:
        if saved.data["instruction"] == command and saved.data["officer"] == actor:
            link_request_resource(s, request, action="authorize_draw", resource_type="draw_authorization", resource_id=review_id)
            link_request_resource(s, request, action="authorize_draw", resource_type="deal", resource_id=deal_id)
            return saved.data
        raise HTTPException(
            409, "This review already has a recorded decision. Reload to inspect it."
        )
    follow = review.data.get("follow_up")
    if follow:
        prior = await s.scalars(
            select(DrawAuthorization).where(DrawAuthorization.deal_id == deal_id)
        )
        for auth in prior:
            if (
                auth.data.get("follow_up", {}).get("parent_review_id")
                == follow["parent_review_id"]
            ):
                raise HTTPException(
                    409, "This hold plan already has a recorded redecision"
                )
    p = await preview(s, deal_id, review)
    if p.get("preview_hash") != body.preview_hash:
        raise HTTPException(
            409, "Facility availability changed. Reload the preview before deciding."
        )
    if body.hold_all:
        for line in p["racks"]:
            if line["approved_cents"]:
                line.update(
                    approved_cents=0,
                    held_cents=line["requested_cents"],
                    reason="Officer hold: " + body.rationale,
                )
        p.update(
            approved_cents=0,
            held_cents=review.data["requested_cents"],
            available_after_cents=p["available_before_cents"],
        )
    recorded_at = utc()
    if follow and recorded_at > datetime.fromisoformat(follow["deadline"]):
        raise HTTPException(
            409, "Funding deadline passed. Open a new funding decision."
        )
    p.update(
        status="recorded",
        instruction=command,
        officer=actor,
        recorded_at=recorded_at.isoformat(),
    )
    s.add(DrawAuthorization(id=review_id, deal_id=deal_id, data=p))
    link_request_resource(s, request, action="authorize_draw", resource_type="draw_authorization", resource_id=review_id)
    link_request_resource(s, request, action="authorize_draw", resource_type="deal", resource_id=deal_id)
    return p


@router.post("/draws/{review_id}/funding-instructions", status_code=201)
async def import_draw_funding_instruction(
    deal_id: str,
    review_id: str,
    body: DrawFundingInstructionRequest,
    request: Request,
    actor: str = Depends(custodian),
    s: AsyncSession = Depends(db),
):
    await lock_deal(s, deal_id)
    authorization_row = await s.get(DrawAuthorization, review_id)
    if authorization_row is None or authorization_row.deal_id != deal_id:
        raise HTTPException(404, "Recorded draw authorization not found")
    authorization = authorization_row.data
    if authorization.get("status") != "recorded" or authorization.get("approved_cents", 0) <= 0:
        raise HTTPException(409, "Funding instruction requires a positive recorded draw approval")
    try:
        statement = instruction_statement(body.instruction)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if (
        statement["evidence_classification"] == "SYNTHETIC_SCENARIO"
        and os.getenv("COMPUTECREDIT_MODE") == "production"
    ):
        raise HTTPException(422, "Synthetic funding instructions cannot be imported in production mode")
    approved_racks = {
        row["rack"]: row["approved_cents"]
        for row in authorization.get("racks", [])
        if row.get("approved_cents", 0) > 0
    }
    instruction_racks = {row["rack"]: row["amount_cents"] for row in statement["allocations"]}
    if (
        statement["facility_reference"] != deal_id
        or statement["review_reference"] != review_id
        or instruction_racks != approved_racks
        or statement["amount_cents"] != authorization["approved_cents"]
    ):
        raise HTTPException(422, "Funding instruction differs from the authorized facility, draw, or rack amounts")
    reference = statement["instruction_reference"]
    if len(reference) > 160:
        raise HTTPException(422, "Instruction reference exceeds 160 characters")
    candidate = {
        "instruction": body.instruction,
        "instruction_reference": reference,
        "instruction_sha256": sha256(canonical(statement)).hexdigest(),
        "authorization_sha256": sha256(canonical(authorization)).hexdigest(),
        "imported_by": actor,
        "imported_at": utc().isoformat(),
        "status": "SOURCE_SIGNATURE_NOT_CHECKED_OFFLINE_TRUST_REQUIRED",
        "scope": "DECLARED_LENDER_FUNDING_INSTRUCTION; SOURCE_IDENTITY_AND_PAYMENT_NOT_ESTABLISHED",
    }
    existing = await s.scalar(
        select(DrawFundingInstruction).where(
            DrawFundingInstruction.deal_id == deal_id,
            DrawFundingInstruction.review_id == review_id,
            DrawFundingInstruction.instruction_reference == reference,
        )
    )
    if existing is not None:
        idempotent_fields = (
            "instruction",
            "instruction_reference",
            "instruction_sha256",
            "authorization_sha256",
        )
        if all(existing.data.get(key) == candidate.get(key) for key in idempotent_fields):
            return {"id": existing.id, **existing.data}
        raise HTTPException(409, "A different immutable funding instruction already uses this reference")
    permission_decision = await current_oracle_permission_decision(s, deal_id)
    if (
        permission_decision
        and permission_decision.get("status") in {
            "HOLD_PERMISSION_NOT_ESTABLISHED",
            "HOLD_MIXED_EVIDENCE_CLASS",
        }
    ):
        raise HTTPException(
            409,
            "Oracle permission history holds this funding instruction: "
            + "; ".join(permission_decision["blockers"]),
        )
    candidate["oracle_permission_decision"] = permission_decision
    candidate["oracle_permission_decision_sha256"] = (
        permission_decision.get("sha256") if permission_decision else None
    )
    row = DrawFundingInstruction(
        deal_id=deal_id,
        review_id=review_id,
        instruction_reference=reference,
        data=candidate,
    )
    s.add(row)
    await s.flush()
    link_request_resource(s, request, action="import_draw_funding_instruction", resource_type="draw_funding_instruction", resource_id=row.id)
    link_request_resource(s, request, action="import_draw_funding_instruction", resource_type="draw_authorization", resource_id=review_id)
    link_request_resource(s, request, action="import_draw_funding_instruction", resource_type="deal", resource_id=deal_id)
    return {"id": row.id, **candidate}


async def servicing_state(s, deal_id, review_id):
    saved = await s.get(DrawAuthorization, review_id)
    if not saved or saved.deal_id != deal_id:
        raise HTTPException(404, "Recorded authorization not found for this facility")
    opening = await s.get(FacilityOpening, deal_id)
    positions, events, balance, version = await ledger(s, deal_id, opening.data)
    receipt_rows = list(
        await s.scalars(
            select(ServicingReceiptReview).where(
                ServicingReceiptReview.deal_id == deal_id
            )
        )
    )
    reviews_by_posting = {
        row.posting_reference: row.data for row in receipt_rows
    }
    review_event_rows = list(await s.scalars(
        select(ServicingReceiptReviewEvent)
        .where(ServicingReceiptReviewEvent.deal_id == deal_id)
        .order_by(ServicingReceiptReviewEvent.posting_reference, ServicingReceiptReviewEvent.sequence)
    ))
    review_events_by_posting: dict[str, list[dict]] = {}
    for row in review_event_rows:
        review_events_by_posting.setdefault(row.posting_reference, []).append(row.data)
    history = [
        {
            **event,
            **(
                {"receipt_review": reviews_by_posting[event["reference"]]}
                if event.get("reference") in reviews_by_posting
                else {}
            ),
            **(
                {"receipt_review_history": review_events_by_posting[event["reference"]]}
                if event.get("reference") in review_events_by_posting
                else {}
            ),
        }
        for event in events
        if event["review_id"] == review_id
    ]
    return dict(
        review_id=review_id,
        redraw_policy=redraw_policy(opening.data),
        version=version,
        facility=balance,
        racks=[
            positions[(review_id, line["rack"])]
            for line in saved.data["racks"]
            if line["approved_cents"]
        ],
        history=history,
        last_sequence=len(events),
    )


@router.get("/draws/{review_id}/servicing")
async def servicing(deal_id: str, review_id: str, s: AsyncSession = Depends(db)):
    return await servicing_state(s, deal_id, review_id)


@router.get("/draws/{review_id}/disbursement-statements")
async def list_draw_disbursement_statements(
    deal_id: str, review_id: str, s: AsyncSession = Depends(db)
):
    state = await servicing_state(s, deal_id, review_id)
    rows = list(
        await s.scalars(
            select(DrawDisbursementStatement)
            .where(
                DrawDisbursementStatement.deal_id == deal_id,
                DrawDisbursementStatement.review_id == review_id,
            )
            .order_by(DrawDisbursementStatement.statement_reference)
        )
    )
    replay_reviews = list(
        await s.scalars(
            select(DrawDisbursementReplayReview).where(
                DrawDisbursementReplayReview.deal_id == deal_id,
                DrawDisbursementReplayReview.review_id == review_id,
            )
        )
    )
    replay_reviews_by_statement = {row.statement_id: row for row in replay_reviews}
    statement_rows = []
    for row in rows:
        booked_events = row.data.get("booked_events_snapshot", [])
        commitment = disbursement_replay_commitment(
            facility_id=deal_id,
            review_id=review_id,
            statement_id=row.id,
            statement=row.data,
            booked_events=booked_events,
        )
        review_row = replay_reviews_by_statement.get(row.id)
        statement_rows.append({
            "id": row.id,
            **row.data,
            "replay_commitment": {
                "replay_basis_sha256": commitment["replay_basis_sha256"],
                "reconciliation_sha256": commitment["reconciliation_sha256"],
            },
            "replay_review": (
                {"id": review_row.id, "reviewer": review_row.reviewer, **review_row.data}
                if review_row is not None
                else None
            ),
        })
    return {"review_id": state["review_id"], "statements": statement_rows}


@router.post("/draws/{review_id}/disbursement-statements", status_code=201)
async def import_draw_disbursement_statement(
    deal_id: str,
    review_id: str,
    body: DrawDisbursementStatementRequest,
    request: Request,
    actor: str = Depends(custodian),
    s: AsyncSession = Depends(db),
):
    await lock_deal(s, deal_id)
    state = await servicing_state(s, deal_id, review_id)
    booked_events = [
        event for event in state["history"] if event.get("action") == "book"
    ]
    if not booked_events:
        raise HTTPException(409, "This draw has no booked advance to reconcile")
    source_identity = body.source_identity.strip()
    source_authority = body.source_authority.strip()
    statement_reference = body.statement_reference.strip()
    if not source_identity or not source_authority or not statement_reference:
        raise HTTPException(422, "Statement and source declarations cannot be blank")
    booked_events_snapshot = booking_events_snapshot(booked_events)
    try:
        instruction_rows = list(await s.scalars(select(DrawFundingInstruction).where(
            DrawFundingInstruction.deal_id == deal_id,
            DrawFundingInstruction.review_id == review_id,
        ).order_by(DrawFundingInstruction.id)))
        funding_instructions_snapshot = [
            {"id": row.id, "instruction_reference": row.instruction_reference,
             "instruction": row.data["instruction"]}
            for row in instruction_rows
        ]
        reconciliation = reconcile_draw_disbursements(
            body.csv_text, booked_events_snapshot,
            [item["instruction"] for item in funding_instructions_snapshot],
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    csv_digest = sha256(body.csv_text.encode("utf-8")).hexdigest()
    authorization_manifest = body.authorization_manifest
    if authorization_manifest is not None:
        from packages.servicing.disbursement_authorization import authorization_statement

        try:
            authorized_statement = authorization_statement(authorization_manifest)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        expected_bindings = {
            "facility_reference": deal_id,
            "source_system": source_identity,
            "statement_reference": statement_reference,
            "statement_csv_sha256": csv_digest,
            "source_snapshot_sha256": csv_digest,
        }
        if any(authorized_statement.get(key) != value for key, value in expected_bindings.items()):
            raise HTTPException(422, "Authorization manifest does not bind this facility, source, statement, and CSV")
    imported_at = utc()
    candidate = {
        "format": "computecredit-draw-disbursement-statement/1",
        "statement_reference": statement_reference,
        "source_identity": source_identity,
        "source_authority": source_authority,
        "source_sha256": csv_digest,
        "authorization_manifest": authorization_manifest,
        "authorization_manifest_status": (
            "SOURCE_AUTHORIZATION_SIGNATURE_NOT_CHECKED"
            if authorization_manifest is not None
            else "SOURCE_AUTHORIZATION_NOT_SUPPLIED"
        ),
        "csv_text": body.csv_text,
        "booked_events_snapshot": booked_events_snapshot,
        "funding_instructions_snapshot": funding_instructions_snapshot,
        "reconciliation": reconciliation,
        "imported_by": actor,
        "imported_at": imported_at.isoformat(),
        "scope": "DECLARED_SOURCE_AND_ALLOCATION_CLAIMS; SOURCE_AUTHORITY_AND_SETTLEMENT_NOT_ESTABLISHED",
    }
    existing = await s.scalar(
        select(DrawDisbursementStatement).where(
            DrawDisbursementStatement.deal_id == deal_id,
            DrawDisbursementStatement.review_id == review_id,
            DrawDisbursementStatement.statement_reference == statement_reference,
        )
    )
    if existing is not None:
        comparable = {key: value for key, value in existing.data.items() if key not in {"imported_at", "imported_by"}}
        requested = {key: value for key, value in candidate.items() if key not in {"imported_at", "imported_by"}}
        if comparable == requested:
            return {"id": existing.id, **existing.data}
        raise HTTPException(409, "A different immutable statement already uses this reference")
    row = DrawDisbursementStatement(
        deal_id=deal_id,
        review_id=review_id,
        statement_reference=statement_reference,
        data=candidate,
    )
    s.add(row)
    await s.flush()
    link_request_resource(
        s,
        request,
        action="import_draw_disbursement_statement",
        resource_type="draw_disbursement_statement",
        resource_id=row.id,
    )
    link_request_resource(
        s,
        request,
        action="import_draw_disbursement_statement",
        resource_type="draw_authorization",
        resource_id=review_id,
    )
    link_request_resource(
        s,
        request,
        action="import_draw_disbursement_statement",
        resource_type="deal",
        resource_id=deal_id,
    )
    return {"id": row.id, **candidate}


@router.post(
    "/draws/{review_id}/disbursement-statements/{statement_id}/replay-review",
    status_code=201,
)
async def review_draw_disbursement_replay(
    deal_id: str,
    review_id: str,
    statement_id: str,
    body: DrawDisbursementReplayReviewRequest,
    request: Request,
    actor: str = Depends(custodian),
    s: AsyncSession = Depends(db),
):
    await lock_deal(s, deal_id)
    statement_row = await s.scalar(
        select(DrawDisbursementStatement)
        .where(
            DrawDisbursementStatement.id == statement_id,
            DrawDisbursementStatement.deal_id == deal_id,
            DrawDisbursementStatement.review_id == review_id,
        )
        .with_for_update()
    )
    if statement_row is None:
        raise HTTPException(404, "Draw disbursement statement not found")
    statement = statement_row.data
    if actor == statement.get("imported_by"):
        raise HTTPException(403, "The statement importer cannot attest its independent replay")
    state = await servicing_state(s, deal_id, review_id)
    booked_events = statement.get("booked_events_snapshot", [])
    if actor in {event.get("officer") for event in booked_events}:
        raise HTTPException(403, "A booking officer cannot attest the independent disbursement replay")
    commitment = disbursement_replay_commitment(
        facility_id=deal_id,
        review_id=review_id,
        statement_id=statement_id,
        statement=statement,
        booked_events=booked_events,
    )
    if (
        body.replay_basis_sha256 != commitment["replay_basis_sha256"]
        or body.reconciliation_sha256 != commitment["reconciliation_sha256"]
    ):
        raise HTTPException(409, "Offline replay commitment does not match the current draw records")
    has_manifest = statement.get("authorization_manifest") is not None
    if body.source_authorization_status == "SOURCE_AUTHORIZATION_NOT_SUPPLIED":
        if has_manifest or body.trust_bundle_sha256 is not None:
            raise HTTPException(422, "Source authorization status conflicts with the supplied evidence")
    elif body.source_authorization_status == "SOURCE_AUTHORIZATION_SIGNATURE_NOT_CHECKED":
        if not has_manifest or body.trust_bundle_sha256 is not None:
            raise HTTPException(422, "Unchecked source authorization status conflicts with the supplied evidence")
    elif not has_manifest or body.trust_bundle_sha256 is None:
        raise HTTPException(422, "Verified source authorization requires its manifest and trust-bundle pin")
    rationale = body.rationale.strip()
    if not rationale:
        raise HTTPException(422, "A review rationale cannot be blank")
    existing = await s.scalar(
        select(DrawDisbursementReplayReview).where(
            DrawDisbursementReplayReview.statement_id == statement_id
        )
    )
    claim = {
        "format": "computecredit-draw-disbursement-replay-review/1",
        "decision": body.decision,
        "rationale": rationale,
        "verified_by": actor,
        "reviewed_at": utc().isoformat(),
        "statement_id": statement_id,
        "statement_reference": statement["statement_reference"],
        "review_id": review_id,
        "facility_id": deal_id,
        "source_sha256": statement["source_sha256"],
        "replay_basis_sha256": commitment["replay_basis_sha256"],
        "reconciliation_sha256": commitment["reconciliation_sha256"],
        "offline_report_sha256": body.offline_report_sha256,
        "trust_bundle_sha256": body.trust_bundle_sha256,
        "source_authorization_status_claim": body.source_authorization_status,
        "scope": (
            "SECOND_OFFICER_ATTESTATION_OF_REPORTED_OFFLINE_REPLAY; "
            "REPORT_BYTES_AND_EXTERNAL_TRUST_AUTHORITY_NOT_ESTABLISHED_BY_API"
        ),
    }
    if existing is not None:
        stable_keys = set(claim) - {"reviewed_at"}
        if existing.reviewer == actor and all(
            existing.data.get(key) == claim[key] for key in stable_keys
        ):
            return {"id": existing.id, "reviewer": existing.reviewer, **existing.data}
        raise HTTPException(409, "A replay review is already fixed for this statement")
    from .security.attestation import sign_reviewer_claim

    signed_claim = await sign_reviewer_claim(
        claim,
        actor,
        request,
        route=(
            "/api/v1/deals/{deal_id}/draws/{review_id}/disbursement-statements/"
            "{statement_id}/replay-review"
        ),
    )
    row = DrawDisbursementReplayReview(
        deal_id=deal_id,
        review_id=review_id,
        statement_id=statement_id,
        reviewer=actor,
        data=signed_claim,
    )
    s.add(row)
    await s.flush()
    link_request_resource(
        s, request, action="review_draw_disbursement_replay",
        resource_type="draw_disbursement_replay_review", resource_id=row.id,
    )
    link_request_resource(
        s, request, action="review_draw_disbursement_replay",
        resource_type="draw_disbursement_statement", resource_id=statement_id,
    )
    link_request_resource(
        s, request, action="review_draw_disbursement_replay",
        resource_type="draw_authorization", resource_id=review_id,
    )
    link_request_resource(
        s, request, action="review_draw_disbursement_replay",
        resource_type="deal", resource_id=deal_id,
    )
    return {"id": row.id, "reviewer": actor, **signed_claim}


@router.post("/draws/{review_id}/servicing")
async def post_servicing(
    deal_id: str,
    review_id: str,
    body: Posting,
    request: Request,
    s: AsyncSession = Depends(db),
):
    await lock_deal(s, deal_id)
    state = await servicing_state(s, deal_id, review_id)
    receipt = await append_posting(
        s, deal_id, review_id, body, identity(request), state
    )
    link_request_resource(
        s,
        request,
        action=f"servicing_{body.action}",
        resource_type="servicing_posting",
        resource_id=f"{deal_id}:{body.reference}",
    )
    link_request_resource(
        s,
        request,
        action=f"servicing_{body.action}",
        resource_type="deal",
        resource_id=deal_id,
    )
    return receipt


@router.post("/servicing/{posting_reference}/verify-receipt", status_code=201)
async def verify_servicing_receipt(
    deal_id: str,
    posting_reference: str,
    body: ServicingReceiptReviewRequest,
    request: Request,
    actor: str = Depends(custodian),
    s: AsyncSession = Depends(db),
):
    """Append a separate, second-person review of a servicing repayment receipt."""
    await lock_deal(s, deal_id)
    event = await s.scalar(
        select(ServicingEvent)
        .where(
            ServicingEvent.deal_id == deal_id,
            ServicingEvent.reference == posting_reference,
        )
        .with_for_update()
    )
    if event is None:
        raise HTTPException(404, "Servicing posting not found")
    if event.data.get("action") != "repay":
        raise HTTPException(422, "Only repayment postings have cash receipts")
    if body.amount_cents != event.data.get("amount_cents"):
        raise HTTPException(422, "Receipt amount must equal the repayment posting")
    reviewer = actor
    if reviewer == event.data.get("officer"):
        raise HTTPException(403, "The repayment officer cannot verify its receipt")
    reviewed_at = utc()
    if body.settled_at > reviewed_at:
        raise HTTPException(422, "Receipt settlement time cannot be in the future")
    receipt_reference = body.receipt_reference.strip()
    source_identity = body.source_identity.strip()
    source_authority = body.source_authority.strip()
    if not receipt_reference or not source_identity or not source_authority:
        raise HTTPException(422, "Receipt and source identifiers cannot be blank")

    existing = await s.scalar(
        select(ServicingReceiptReview).where(
            ServicingReceiptReview.deal_id == deal_id,
            ServicingReceiptReview.posting_reference == posting_reference,
        )
    )
    other_receipt = await s.scalar(
        select(ServicingReceiptReview).where(
            ServicingReceiptReview.deal_id == deal_id,
            ServicingReceiptReview.receipt_reference == receipt_reference,
        )
    )
    if other_receipt is not None and other_receipt.posting_reference != posting_reference:
        raise HTTPException(409, "Receipt reference is already bound to another posting")
    review_data = {
        "status": "REVIEWER_ATTESTATION_RECORDED",
        "receipt_reference": receipt_reference,
        "amount_cents": body.amount_cents,
        "source_identity": source_identity,
        "source_authority": source_authority,
        "evidence_sha256": body.evidence_sha256,
        "settled_at": body.settled_at.isoformat(),
        "recorded_by": event.data.get("officer"),
        "verified_by": reviewer,
        "verified_at": reviewed_at.isoformat(),
        "posting_reference": posting_reference,
        "posting_sha256": sha256(canonical(event.data)).hexdigest(),
        "source_attestation": body.source_attestation,
        "access_request_id": getattr(request.state, "request_id", None),
    }
    if body.source_attestation is not None:
        from packages.servicing.receipt_attestation import receipt_statement

        try:
            source_statement = receipt_statement(body.source_attestation)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        source_expected = {
            "facility_reference": deal_id,
            "posting_reference": posting_reference,
            "receipt_reference": receipt_reference,
            "source_system": source_identity,
            "source_authority": source_authority,
            "amount_cents": body.amount_cents,
            "settled_at": body.settled_at.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
            "evidence_sha256": body.evidence_sha256,
            "currency": "USD",
        }
        if any(source_statement.get(key) != value for key, value in source_expected.items()):
            raise HTTPException(422, "Source receipt attestation differs from the reviewed receipt facts")
        if (
            source_statement["evidence_classification"] == "SYNTHETIC_SCENARIO"
            and os.getenv("COMPUTECREDIT_MODE") == "production"
        ):
            raise HTTPException(422, "Synthetic servicing receipt attestation cannot be imported in production mode")
        review_data["source_attestation_status"] = "SOURCE_SIGNATURE_NOT_CHECKED_OFFLINE_TRUST_REQUIRED"
    from .security.attestation import sign_reviewer_claim

    review_data = await sign_reviewer_claim(
        review_data,
        reviewer,
        request,
        route="/api/v1/deals/{deal_id}/servicing/{posting_reference}/verify-receipt",
    )
    if existing is not None:
        prior_comparable = {
            key: value
            for key, value in existing.data.items()
            if key
            not in {
                "verified_at",
                "access_request_id",
                "statement_sha256",
                "review_attestation",
            }
        }
        requested_comparable = {
            key: value
            for key, value in review_data.items()
            if key
            not in {
                "verified_at",
                "access_request_id",
                "statement_sha256",
                "review_attestation",
            }
        }
        if prior_comparable == requested_comparable:
            link_request_resource(
                s,
                request,
                action="verify_servicing_receipt",
                resource_type="servicing_posting",
                resource_id=f"{deal_id}:{posting_reference}",
            )
            link_request_resource(
                s,
                request,
                action="verify_servicing_receipt",
                resource_type="deal",
                resource_id=deal_id,
            )
            return existing.data
        raise HTTPException(409, "A receipt review is already fixed for this posting")

    row = ServicingReceiptReview(
        deal_id=deal_id,
        posting_reference=posting_reference,
        receipt_reference=receipt_reference,
        data=review_data,
    )
    s.add(row)
    await s.flush()
    link_request_resource(
        s,
        request,
        action="verify_servicing_receipt",
        resource_type="servicing_posting",
        resource_id=f"{deal_id}:{posting_reference}",
    )
    link_request_resource(
        s,
        request,
        action="verify_servicing_receipt",
        resource_type="deal",
        resource_id=deal_id,
    )
    return review_data


@router.post("/servicing/{posting_reference}/receipt-review-events", status_code=201)
async def append_servicing_receipt_review_event(
    deal_id: str,
    posting_reference: str,
    body: ServicingReceiptReviewEventRequest,
    request: Request,
    actor: str = Depends(custodian),
    s: AsyncSession = Depends(db),
):
    """Append an immutable dispute or source-backed amendment to a repayment receipt review."""
    await lock_deal(s, deal_id)
    posting = await s.scalar(
        select(ServicingEvent).where(
            ServicingEvent.deal_id == deal_id,
            ServicingEvent.reference == posting_reference,
        )
    )
    if posting is None or posting.data.get("action") != "repay":
        raise HTTPException(404, "Servicing repayment posting not found")
    base = await s.scalar(
        select(ServicingReceiptReview).where(
            ServicingReceiptReview.deal_id == deal_id,
            ServicingReceiptReview.posting_reference == posting_reference,
        )
    )
    if base is None:
        raise HTTPException(409, "A receipt must have a second-person review before it can be disputed or amended")
    rows = list(await s.scalars(
        select(ServicingReceiptReviewEvent)
        .where(
            ServicingReceiptReviewEvent.deal_id == deal_id,
            ServicingReceiptReviewEvent.posting_reference == posting_reference,
        )
        .order_by(ServicingReceiptReviewEvent.sequence)
    ))
    reviewer_ids = {base.data.get("verified_by")}
    reviewer_ids.update(row.data.get("verified_by") for row in rows)
    if actor == posting.data.get("officer") or actor in reviewer_ids:
        raise HTTPException(403, "Receipt event reviewer must be distinct from the posting and prior reviewers")

    base_digest = sha256(canonical(base.data)).hexdigest()
    previous_digest = rows[-1].event_sha256 if rows else base_digest
    sequence = len(rows) + 1
    replacement = None
    if body.action == "amend":
        receipt = body.receipt
        assert receipt is not None
        if receipt.amount_cents != posting.data.get("amount_cents"):
            raise HTTPException(422, "Amended receipt amount must equal the repayment posting")
        if receipt.settled_at > utc():
            raise HTTPException(422, "Amended receipt settlement time cannot be in the future")
        if receipt.source_attestation is None:
            raise HTTPException(422, "Amendments require a source-signed receipt attestation")
        try:
            from packages.servicing.receipt_attestation import receipt_statement

            source_statement = receipt_statement(receipt.source_attestation)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        expected = {
            "facility_reference": deal_id,
            "posting_reference": posting_reference,
            "receipt_reference": receipt.receipt_reference.strip(),
            "source_system": receipt.source_identity.strip(),
            "source_authority": receipt.source_authority.strip(),
            "amount_cents": receipt.amount_cents,
            "currency": "USD",
            "settled_at": receipt.settled_at.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
            "evidence_sha256": receipt.evidence_sha256,
        }
        if any(source_statement.get(key) != value for key, value in expected.items()):
            raise HTTPException(422, "Source receipt attestation differs from amended receipt facts")
        if (
            source_statement["evidence_classification"] == "SYNTHETIC_SCENARIO"
            and os.getenv("COMPUTECREDIT_MODE") == "production"
        ):
            raise HTTPException(422, "Synthetic receipt amendments cannot be imported in production mode")
        receipt_ref = receipt.receipt_reference.strip()
        if not receipt_ref:
            raise HTTPException(422, "Amended receipt reference cannot be blank")
        other_rows = list(await s.scalars(
            select(ServicingReceiptReview).where(
                ServicingReceiptReview.deal_id == deal_id,
                ServicingReceiptReview.receipt_reference == receipt_ref,
            )
        ))
        if any(row.posting_reference != posting_reference for row in other_rows):
            raise HTTPException(409, "Amended receipt reference is already bound to another posting")
        other_amendments = list(await s.scalars(
            select(ServicingReceiptReviewEvent).where(
                ServicingReceiptReviewEvent.deal_id == deal_id,
                ServicingReceiptReviewEvent.posting_reference != posting_reference,
            )
        ))
        if any(
            (row.data.get("replacement_review") or {}).get("receipt_reference") == receipt_ref
            for row in other_amendments
        ):
            raise HTTPException(409, "Amended receipt reference is already bound to another posting")
        replacement = {
            "status": "REVIEWER_ATTESTATION_RECORDED",
            "receipt_reference": receipt_ref,
            "amount_cents": receipt.amount_cents,
            "source_identity": receipt.source_identity.strip(),
            "source_authority": receipt.source_authority.strip(),
            "evidence_sha256": receipt.evidence_sha256,
            "settled_at": receipt.settled_at.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
            "recorded_by": posting.data.get("officer"),
            "verified_by": actor,
            "verified_at": utc().isoformat(),
            "posting_reference": posting_reference,
            "posting_sha256": sha256(canonical(posting.data)).hexdigest(),
            "source_attestation": receipt.source_attestation,
            "source_attestation_status": "SOURCE_SIGNATURE_NOT_CHECKED_OFFLINE_TRUST_REQUIRED",
        }

    observed_at = utc()
    event_core = {
        "format": "computecredit-servicing-receipt-review-event/1",
        "action": body.action,
        "deal_id": deal_id,
        "posting_reference": posting_reference,
        "posting_sha256": sha256(canonical(posting.data)).hexdigest(),
        "sequence": sequence,
        "previous_event_sha256": previous_digest,
        "base_receipt_review_sha256": base_digest,
        "reason": body.reason.strip(),
        "disputed_fields": sorted(set(item.strip() for item in body.disputed_fields if item.strip())),
        "replacement_review": replacement,
        "verified_by": actor,
        "verified_at": observed_at.isoformat(),
        "status": "RECEIPT_DISPUTED_NOT_COLLECTIBLE" if body.action == "dispute" else "RECEIPT_AMENDED_REVIEWED_COLLECTION_REELIGIBILITY_REQUIRES_OFFLINE_REPLAY",
    }
    event_sha256 = sha256(canonical(event_core)).hexdigest()
    from .security.attestation import sign_reviewer_claim

    event_data = await sign_reviewer_claim(
        {**event_core, "event_sha256": event_sha256, "access_request_id": getattr(request.state, "request_id", None)},
        actor,
        request,
        route="/api/v1/deals/{deal_id}/servicing/{posting_reference}/receipt-review-events",
    )
    event = ServicingReceiptReviewEvent(
        id=str(uuid5(NAMESPACE_URL, f"servicing-receipt-review-event/{deal_id}/{posting_reference}/{sequence}/{event_sha256}")),
        deal_id=deal_id,
        posting_reference=posting_reference,
        sequence=sequence,
        event_sha256=event_sha256,
        data=event_data,
    )
    s.add(event)
    await s.flush()
    link_request_resource(
        s, request, action="review_servicing_receipt_event",
        resource_type="servicing_posting", resource_id=f"{deal_id}:{posting_reference}",
    )
    link_request_resource(
        s, request, action="review_servicing_receipt_event",
        resource_type="deal", resource_id=deal_id,
    )
    return event_data


async def append_posting(s, deal_id, review_id, body, actor, state, correction=None):
    """Append under the caller's deal lock using the locked servicing snapshot."""
    existing = await s.scalar(
        select(ServicingEvent).where(
            ServicingEvent.deal_id == deal_id,
            ServicingEvent.reference == body.reference,
        )
    )
    command = body.model_dump(exclude={"version"})
    if existing:
        if (
            existing.review_id == review_id
            and existing.data.get("correction") == correction
            and existing.data["command"] == command
            and existing.data["officer"] == actor
        ):
            return existing.data
        raise HTTPException(
            409, "Posting reference already used for another instruction."
        )
    if body.version != state["version"]:
        raise HTTPException(409, "Ledger changed. Refresh the balances before posting.")
    rack = next((r for r in state["racks"] if r["rack"] == body.rack), None)
    if not rack:
        raise HTTPException(422, "Select a rack reserved under this authorization.")
    after, balances = movement(body, rack, state["facility"], state["redraw_policy"])
    saved = await s.get(DrawAuthorization, review_id)
    follow = saved.data.get("follow_up")
    recorded_at = utc()
    if (
        body.action == "book"
        and follow
        and recorded_at > datetime.fromisoformat(follow["deadline"])
    ):
        raise HTTPException(409, "The booking deadline has passed")
    event = dict(
        **command,
        command=command,
        review_id=review_id,
        officer=actor,
        recorded_at=recorded_at.isoformat(),
        sequence=state["last_sequence"] + 1,
        redraw_policy=state["redraw_policy"],
        rack_before=rack,
        rack_after=after,
        facility_before=state["facility"],
        facility_after=balances,
    )
    if body.action == "repay":
        # A ledger instruction does not prove that cash settled. A future
        # evidence intake must bind an independently verified receipt here.
        event["receipt_status"] = "POSTED_UNVERIFIED"
    if correction:
        event["correction"] = correction
    s.add(
        ServicingEvent(
            deal_id=deal_id, review_id=review_id, reference=body.reference, data=event
        )
    )
    return event
