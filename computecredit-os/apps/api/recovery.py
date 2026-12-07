from datetime import timedelta, timezone
import os
from typing import Literal
import boto3
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from .schema import RequestModel
from pydantic import AwareDatetime, Field, SecretStr, StrictBool
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.exc import IntegrityError
from .db import (
    Approval,
    Asset,
    Case,
    Deal,
    Event,
    FacilityOpening,
    RecoveryDisposition,
    Vault,
    db,
)
from .servicing import ledger
from .draws import canonical
from hashlib import sha256
from uuid import uuid5, NAMESPACE_URL
from .deals import find
from .security.kms_escrow import custodian, seal, unseal
from .security.bis_screening import Screening, decision
from .security.screening_list import check_name
from .security.audit import link_request_resource
from .notices import disposition_notice
from .db import utc
from starlette.concurrency import run_in_threadpool

router = APIRouter(prefix="/recovery")
BRANCHES = {
    "hardware_damage": [
        "Reconcile damaged serials",
        "Open OEM RMA",
        "Prepare EDP claim",
        "Record disposition",
    ],
    "borrower_default": [
        "Reconcile collateral and cure colo",
        "Authorize backup operator",
        "Request petition-date appraisal",
        "Prepare liquidation packet",
    ],
    "offtaker_default": [
        "Reconcile unpaid invoices",
        "Issue offtaker cure notice",
        "Prepare default protection claim",
        "Record spot re-marketing",
    ],
}


class Trigger(RequestModel):
    trigger: Literal["hardware_damage", "borrower_default", "offtaker_default"]


class Disposition(RequestModel):
    expected_step: int = Field(ge=0)
    reference: str = Field(min_length=1, max_length=160)
    serials: list[str] = Field(min_length=1, max_length=10000)
    proceeds_cents: int = Field(strict=True, gt=0, le=9_000_000_000_000_000)
    evidence: str = Field(min_length=1, max_length=4000)
    rationale: str = Field(min_length=1, max_length=4000)
    synthetic: StrictBool = True


class ProceedsReceiptReview(RequestModel):
    receipt_reference: str = Field(min_length=1, max_length=160)
    source_identity: str = Field(min_length=1, max_length=200)
    source_authority: str = Field(min_length=1, max_length=200)
    evidence_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    settled_at: AwareDatetime
    amount_cents: int = Field(strict=True, gt=0, le=9_000_000_000_000_000)


class RecoveryReplayReview(RequestModel):
    disposition_id: str = Field(min_length=1, max_length=160)
    disposition_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    replay_record_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    replay_report_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    review_attestation_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    reviewer_trust_bundle_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    operator_reference: str = Field(min_length=1, max_length=160)
    reviewer_reference: str = Field(min_length=1, max_length=160)
    decision: Literal["confirmed", "disputed"]
    rationale: str = Field(min_length=1, max_length=4000)


class TabletopReplayReview(RequestModel):
    replay_record_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    replay_report_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    review_attestation_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    reviewer_trust_bundle_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    operator_reference: str = Field(min_length=1, max_length=160)
    reviewer_reference: str = Field(min_length=1, max_length=160)
    decision: Literal["confirmed", "disputed"]
    rationale: str = Field(min_length=1, max_length=4000)


class LifecycleCustodyBundleReview(RequestModel):
    bundle_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    replay_report_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    custody_report_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    review_attestation_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    reviewer_trust_bundle_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    operator_reference: str = Field(min_length=1, max_length=160)
    reviewer_reference: str = Field(min_length=1, max_length=160)
    decision: Literal["confirmed", "disputed"]
    rationale: str = Field(min_length=1, max_length=4000)


async def sign_proceeds_receipt_review(review_data, reviewer, request):
    from .security.attestation import sign_reviewer_claim

    return await sign_reviewer_claim(
        review_data,
        reviewer,
        request,
        route="/api/v1/recovery/{key}/verify-proceeds-receipt",
    )


@router.post("/{key}/trigger", status_code=201)
async def trigger(
    key: str,
    b: Trigger,
    request: Request,
    s: AsyncSession = Depends(db),
):
    deal = await find(s, Deal, key)
    case = Case(deal_id=key, trigger=b.trigger, data={})
    s.add(case)
    await s.flush()
    deal.data = {**deal.data, "case_id": case.id}
    s.add(Event(case_id=case.id, data={"action": "opened", "trigger": b.trigger}))
    link_request_resource(
        s,
        request,
        action="open_recovery",
        resource_type="deal",
        resource_id=key,
    )
    link_request_resource(
        s,
        request,
        action="trigger",
        resource_type="recovery_case",
        resource_id=case.id,
    )
    return {"case_id": case.id}


def deadline(case):
    return case.opened.replace(tzinfo=timezone.utc) + timedelta(hours=72)


async def _details(key: str, s: AsyncSession, request: Request | None = None):
    c = await find(s, Case, key)
    if request is not None:
        link_request_resource(
            s, request, action="read", resource_type="recovery_case", resource_id=key
        )
    approvals = list(
        await s.scalars(select(Approval.actor).where(Approval.case_id == key))
    )
    assets = list(await s.scalars(select(Asset).where(Asset.deal_id == c.deal_id)))
    disposition = await s.scalar(
        select(RecoveryDisposition).where(RecoveryDisposition.case_id == key)
    )
    events = list(
        await s.scalars(select(Event).where(Event.case_id == key).order_by(Event.ts, Event.id))
    )
    receipt_reviews = [
        event.data["receipt_review"]
        for event in events
        if event.data.get("action") == "recovery proceeds receipt reviewed"
    ]
    replay_reviews = [
        event.data["replay_review"]
        for event in events
        if event.data.get("action") == "offline recovery replay review registered"
    ]
    result = dict(
        case_id=key,
        deal_id=c.deal_id,
        trigger=c.trigger,
        deadline=deadline(c),
        step=c.step,
        steps=BRANCHES[c.trigger],
        approvals=approvals,
        serials=[{"serial": a.serial, **a.data} for a in assets],
        disposition=disposition.data if disposition else None,
        proceeds_receipt_reviews=receipt_reviews,
        **c.data,
    )
    if replay_reviews:
        result["replay_reviews"] = replay_reviews
    return result


@router.get("/{key}")
async def details(key: str, request: Request, s: AsyncSession = Depends(db)):
    return await _details(key, s, request)


@router.post("/{key}/verify-proceeds-receipt", status_code=201)
async def verify_proceeds_receipt(
    key: str,
    body: ProceedsReceiptReview,
    request: Request,
    actor: str = Depends(custodian),
    s: AsyncSession = Depends(db),
):
    case = await s.scalar(select(Case).where(Case.id == key).with_for_update())
    if case is None:
        raise HTTPException(404, "Recovery case not found")
    disposition = await s.scalar(
        select(RecoveryDisposition).where(RecoveryDisposition.case_id == key)
    )
    if disposition is None:
        raise HTTPException(409, "Record the recovery disposition before reviewing its receipt")
    if disposition.data.get("synthetic") is not False:
        raise HTTPException(409, "Synthetic proceeds cannot be reviewed as settled cash")
    if body.amount_cents != disposition.data["command"]["proceeds_cents"]:
        raise HTTPException(422, "Receipt amount must equal the full recovery disposition")
    reviewer = actor
    if reviewer == disposition.data.get("officer"):
        raise HTTPException(403, "The disposition officer cannot review the proceeds receipt")
    reviewed_at = utc()
    if body.settled_at > reviewed_at:
        raise HTTPException(422, "Receipt settlement time cannot be in the future")
    reference = body.receipt_reference.strip()
    source_identity = body.source_identity.strip()
    source_authority = body.source_authority.strip()
    if not reference or not source_identity or not source_authority:
        raise HTTPException(422, "Receipt reference and source identifiers cannot be blank")

    await s.scalar(select(Deal).where(Deal.id == case.deal_id).with_for_update())

    existing_events = list(
        await s.scalars(select(Event).where(Event.case_id == key).order_by(Event.ts, Event.id))
    )
    existing = next(
        (
            event
            for event in existing_events
            if event.data.get("action") == "recovery proceeds receipt reviewed"
        ),
        None,
    )
    review_data = {
        "status": "REVIEWER_ATTESTATION_RECORDED",
        "receipt_reference": reference,
        "amount_cents": body.amount_cents,
        "source_identity": source_identity,
        "source_authority": source_authority,
        "evidence_sha256": body.evidence_sha256,
        "settled_at": body.settled_at.isoformat(),
        "recorded_by": disposition.data.get("officer"),
        "verified_by": reviewer,
        "verified_at": reviewed_at.isoformat(),
        "disposition_reference": disposition.reference,
        "disposition_source_sha256": disposition.data["source_sha256"],
        "access_request_id": getattr(request.state, "request_id", None),
    }
    review_data = await sign_proceeds_receipt_review(review_data, reviewer, request)
    if existing:
        prior = existing.data.get("receipt_review") or {}
        comparable = {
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
        prior_comparable = {
            key: value
            for key, value in prior.items()
            if key
            not in {
                "verified_at",
                "access_request_id",
                "statement_sha256",
                "review_attestation",
            }
        }
        if prior_comparable == comparable:
            link_request_resource(
                s,
                request,
                action="verify_proceeds_receipt",
                resource_type="recovery_case",
                resource_id=key,
            )
            return prior
        raise HTTPException(409, "A receipt review is already fixed for this disposition")

    case_ids = list(
        await s.scalars(select(Case.id).where(Case.deal_id == case.deal_id))
    )
    if case_ids:
        all_events = await s.scalars(select(Event).where(Event.case_id.in_(case_ids)))
        if any(
            event.data.get("action") == "recovery proceeds receipt reviewed"
            and (event.data.get("receipt_review") or {}).get("receipt_reference") == reference
            for event in all_events
        ):
            raise HTTPException(409, "Receipt reference was already used for this facility")

    event = Event(
        id=str(uuid5(NAMESPACE_URL, f"recovery-receipt-review/{key}")),
        case_id=key,
        data={
            "action": "recovery proceeds receipt reviewed",
            "receipt_review": review_data,
        },
    )
    s.add(event)
    link_request_resource(
        s,
        request,
        action="verify_proceeds_receipt",
        resource_type="recovery_case",
        resource_id=key,
    )
    return review_data


@router.post("/{key}/replay-review", status_code=201)
async def register_replay_review(
    key: str,
    body: RecoveryReplayReview,
    request: Request,
    actor: str = Depends(custodian),
    s: AsyncSession = Depends(db),
):
    case = await s.scalar(select(Case).where(Case.id == key).with_for_update())
    if case is None:
        raise HTTPException(404, "Recovery case not found")
    disposition = await s.scalar(
        select(RecoveryDisposition).where(RecoveryDisposition.case_id == key)
    )
    if disposition is None:
        raise HTTPException(409, "Record the recovery disposition before registering a replay review")
    if disposition.id != body.disposition_id:
        raise HTTPException(409, "Replay review disposition ID differs from the recovery case")
    actual_disposition_sha256 = sha256(canonical(disposition.data)).hexdigest()
    if actual_disposition_sha256 != body.disposition_sha256:
        raise HTTPException(409, "Replay review disposition digest differs from the stored disposition")
    reviewer = actor
    if body.reviewer_reference != reviewer:
        raise HTTPException(403, "Reviewer reference must match the authenticated custodian")
    if body.operator_reference == body.reviewer_reference:
        raise HTTPException(403, "Replay operator and reviewer must be distinct")
    if reviewer == disposition.data.get("officer"):
        raise HTTPException(403, "The disposition officer cannot review the replay")

    review_claim = {
        "status": "OFFLINE_REPLAY_REVIEW_REGISTERED",
        "evidence_classification": (
            "REPORTED_UNVERIFIED"
            if disposition.data.get("synthetic") is False
            else "SYNTHETIC_SCENARIO"
        ),
        "case_id": key,
        "deal_id": case.deal_id,
        "disposition_id": disposition.id,
        "disposition_sha256": actual_disposition_sha256,
        "replay_record_sha256": body.replay_record_sha256,
        "replay_report_sha256": body.replay_report_sha256,
        "review_attestation_sha256": body.review_attestation_sha256,
        "reviewer_trust_bundle_sha256": body.reviewer_trust_bundle_sha256,
        "operator_reference": body.operator_reference,
        "reviewer_reference": reviewer,
        "verified_by": reviewer,
        "decision": body.decision,
        "rationale": body.rationale.strip(),
        "offline_signature_status": "CALLER_SUPPLIED_DIGEST; API_DID_NOT_REVERIFY_OFFLINE_ATTESTATION",
        "scope": (
            "AUTHENTICATED_API_REVIEW_CLAIM_LINKED_TO_RECOVERY_DISPOSITION; "
            "SOURCE_TRUTH_SETTLEMENT_AND_INSTITUTIONAL_ACCEPTANCE_NOT_ESTABLISHED"
        ),
    }
    event_id = str(uuid5(
        NAMESPACE_URL,
        f"recovery-replay-review/{key}/{body.replay_record_sha256}/{reviewer}",
    ))
    existing = await s.get(Event, event_id)
    if existing:
        prior = existing.data.get("replay_review") or {}
        if {
            field: prior.get(field) for field in review_claim
        } == review_claim:
            link_request_resource(
                s, request, action="record_replay_review",
                resource_type="recovery_case", resource_id=key,
            )
            return prior
        raise HTTPException(409, "A replay review is already fixed for this record and reviewer")

    from .security.attestation import sign_reviewer_claim

    review_claim = await sign_reviewer_claim(
        review_claim,
        reviewer,
        request,
        route="/api/v1/recovery/{key}/replay-review",
    )
    s.add(Event(
        id=event_id,
        case_id=key,
        data={
            "action": "offline recovery replay review registered",
            "access_request_id": getattr(request.state, "request_id", None),
            "replay_review": review_claim,
        },
    ))
    link_request_resource(
        s, request, action="record_replay_review",
        resource_type="recovery_case", resource_id=key,
    )
    link_request_resource(
        s, request, action="record_replay_review",
        resource_type="deal", resource_id=case.deal_id,
    )
    return review_claim


@router.post("/tabletop-replay-reviews", status_code=201)
async def register_tabletop_replay_review(
    body: TabletopReplayReview,
    request: Request,
    actor: str = Depends(custodian),
    s: AsyncSession = Depends(db),
):
    """Bind a signed tabletop review to a durable request/resource audit link."""
    if body.reviewer_reference != actor:
        raise HTTPException(403, "Reviewer reference must match the authenticated custodian")
    if body.operator_reference == body.reviewer_reference:
        raise HTTPException(403, "Replay operator and reviewer must be distinct")
    resource_id = f"{body.replay_record_sha256}:{body.review_attestation_sha256}"
    claim = {
        "status": "OFFLINE_TABLETOP_REVIEW_REGISTERED",
        "replay_record_sha256": body.replay_record_sha256,
        "replay_report_sha256": body.replay_report_sha256,
        "review_attestation_sha256": body.review_attestation_sha256,
        "reviewer_trust_bundle_sha256": body.reviewer_trust_bundle_sha256,
        "operator_reference": body.operator_reference,
        "reviewer_reference": actor,
        "verified_by": actor,
        "decision": body.decision,
        "rationale": body.rationale.strip(),
        "access_request_id": getattr(request.state, "request_id", None),
        "offline_signature_status": "CALLER_SUPPLIED_DIGEST; OFFLINE REVIEWER SIGNATURE NOT VERIFIED BY API",
        "scope": (
            "AUTHENTICATED REVIEW CLAIM LINKED TO REQUEST ACCESS AUDIT; "
            "TABLETOP BYTES SOURCE AUTHORITY AND INSTITUTIONAL ACCEPTANCE NOT ESTABLISHED"
        ),
    }
    from .security.attestation import sign_reviewer_claim

    claim = await sign_reviewer_claim(
        claim,
        actor,
        request,
        route="/api/v1/recovery/tabletop-replay-reviews",
    )
    link_request_resource(
        s,
        request,
        action="review_recovery_tabletop",
        resource_type="recovery_tabletop_replay_record",
        resource_id=resource_id,
    )
    return claim


@router.post("/lifecycle-custody-bundle-reviews", status_code=201)
async def register_lifecycle_custody_bundle_review(
    body: LifecycleCustodyBundleReview,
    request: Request,
    actor: str = Depends(custodian),
    s: AsyncSession = Depends(db),
):
    """Link an independently signed offline bundle review to this access event."""
    if body.reviewer_reference != actor:
        raise HTTPException(403, "Reviewer reference must match the authenticated custodian")
    if body.operator_reference == body.reviewer_reference:
        raise HTTPException(403, "Bundle operator and reviewer must be distinct")
    resource_id = f"{body.bundle_sha256}:{body.review_attestation_sha256}"
    claim = {
        "status": "OFFLINE_CUSTODY_BUNDLE_REVIEW_REGISTERED",
        **body.model_dump(),
        "verified_by": actor,
        "access_request_id": getattr(request.state, "request_id", None),
        "offline_signature_status": "CALLER_SUPPLIED_DIGEST; OFFLINE REVIEW SIGNATURE NOT VERIFIED BY API",
        "scope": (
            "AUTHENTICATED REVIEW CLAIM LINKED TO REQUEST ACCESS AUDIT; OFFLINE BUNDLE, "
            "REVIEW SIGNATURE, RETENTION COPY, STORAGE TRUTH, AND INSTITUTIONAL ACCEPTANCE "
            "REQUIRE INDEPENDENT VERIFICATION"
        ),
    }
    from .security.attestation import sign_reviewer_claim

    claim = await sign_reviewer_claim(
        claim,
        actor,
        request,
        route="/api/v1/recovery/lifecycle-custody-bundle-reviews",
    )
    link_request_resource(
        s,
        request,
        action="review_lifecycle_custody_bundle",
        resource_type="lifecycle_custody_bundle_review",
        resource_id=resource_id,
    )
    return claim


@router.post("/{key}/disposition", status_code=201)
async def record_disposition(
    key: str,
    body: Disposition,
    request: Request,
    actor: str = Depends(custodian),
    s: AsyncSession = Depends(db),
):
    c = await find(s, Case, key)
    if c.step != body.expected_step or c.step < len(BRANCHES[c.trigger]):
        raise HTTPException(409, "Complete the recovery checklist before disposition")
    approvals = set(
        await s.scalars(select(Approval.actor).where(Approval.case_id == key))
    )
    if len(approvals) < 2:
        raise HTTPException(409, "Two distinct custodian approvals are required")
    assets = list(await s.scalars(select(Asset).where(Asset.deal_id == c.deal_id)))
    actual = {a.serial for a in assets}
    if set(body.serials) != actual or len(body.serials) != len(actual):
        raise HTTPException(
            422, "Disposition must name every reconciled collateral serial exactly once"
        )
    existing = await s.scalar(
        select(RecoveryDisposition).where(RecoveryDisposition.case_id == key)
    )
    command = body.model_dump()
    if existing:
        legacy_command = {
            key: value for key, value in command.items() if key != "synthetic"
        }
        if existing.data.get("command") in (command, legacy_command):
            link_request_resource(
                s,
                request,
                action="record_disposition",
                resource_type="recovery_disposition",
                resource_id=existing.id,
            )
            link_request_resource(
                s,
                request,
                action="record_recovery_disposition",
                resource_type="deal",
                resource_id=c.deal_id,
            )
            return existing.data
        raise HTTPException(409, "This recovery disposition is already fixed")
    opening = await s.get(FacilityOpening, c.deal_id)
    if opening is None:
        raise HTTPException(
            409, "Facility opening is required before recording proceeds"
        )
    _, _, balance, _ = await ledger(s, c.deal_id, opening.data)
    after = dict(balance)
    after["total_outstanding_cents"] = max(
        0, after["total_outstanding_cents"] - body.proceeds_cents
    )
    after["ledger_outstanding_cents"] = max(
        0, after["ledger_outstanding_cents"] - body.proceeds_cents
    )
    if opening.data.get("redraw_policy", "non_revolving") == "revolving":
        after["available_cents"] += body.proceeds_cents
    else:
        after["retired_cents"] += body.proceeds_cents
    data = dict(
        command=command,
        case_id=key,
        deal_id=c.deal_id,
        synthetic=body.synthetic,
        proceeds_status=(
            "SYNTHETIC_SCENARIO" if body.synthetic else "REPORTED_UNVERIFIED"
        ),
        officer=actor,
        approvals=sorted(approvals),
        recorded_at=utc().isoformat(),
        source_sha256=sha256(body.evidence.encode()).hexdigest(),
        facility_before=balance,
        facility_after=after,
    )
    row = RecoveryDisposition(
        id=str(uuid5(NAMESPACE_URL, "recovery-disposition/" + key)),
        deal_id=c.deal_id,
        case_id=key,
        reference=body.reference,
        data=data,
    )
    s.add(row)
    s.add(
        Event(
            case_id=key,
            data={
                "action": "recovery disposition",
                "reference": body.reference,
                "proceeds_cents": body.proceeds_cents,
                "synthetic": body.synthetic,
                "proceeds_status": data["proceeds_status"],
                "serials": body.serials,
                "facility_before": balance,
                "facility_after": after,
                "officer": actor,
            },
        )
    )
    link_request_resource(
        s,
        request,
        action="record_disposition",
        resource_type="recovery_disposition",
        resource_id=row.id,
    )
    link_request_resource(
        s,
        request,
        action="close_recovery",
        resource_type="recovery_case",
        resource_id=key,
    )
    link_request_resource(
        s,
        request,
        action="record_recovery_disposition",
        resource_type="deal",
        resource_id=c.deal_id,
    )
    return data


@router.post("/{key}/approve-escrow")
async def approve(
    key: str,
    request: Request,
    actor: str = Depends(custodian),
    s: AsyncSession = Depends(db, scope="function"),
):
    c = await find(s, Case, key)
    if c.step != 1:
        raise HTTPException(409, "Custodian approval requires the authorization step")
    s.add(Approval(case_id=key, actor=actor, data={}))
    try:
        await s.flush()
    except IntegrityError as exc:
        raise HTTPException(409, "Custodian already approved") from exc
    link_request_resource(
        s,
        request,
        action="approve_escrow",
        resource_type="recovery_case",
        resource_id=key,
    )
    link_request_resource(
        s,
        request,
        action="approve_escrow",
        resource_type="deal",
        resource_id=c.deal_id,
    )
    return {"approved_by": actor}


class Credentials(RequestModel):
    credentials: SecretStr
    operator: str = Field(min_length=1)


def kms():
    if not os.environ.get("KMS_KEY_ID"):
        raise HTTPException(503, "Configure a KMS key for credential operations")
    return boto3.client("kms")


@router.post("/{deal_id}/vault")
async def provision(
    deal_id: str,
    b: Credentials,
    request: Request,
    actor: str = Depends(custodian),
    s: AsyncSession = Depends(db),
):
    await find(s, Deal, deal_id)
    ciphertext, wrapped = seal(
        b.credentials.get_secret_value().encode(),
        deal_id,
        kms(),
        os.environ["KMS_KEY_ID"],
    )
    v = Vault(
        deal_id=deal_id,
        ciphertext=ciphertext,
        wrapped_key=wrapped,
        data={"operator": b.operator, "provisioned_by": actor},
    )
    s.add(v)
    await s.flush()
    link_request_resource(
        s,
        request,
        action="provision_vault",
        resource_type="recovery_vault",
        resource_id=v.id,
    )
    link_request_resource(
        s,
        request,
        action="provision_vault",
        resource_type="deal",
        resource_id=deal_id,
    )
    return {"vault_id": v.id}


@router.post("/{key}/release/{vault_id}")
async def release(
    key: str,
    vault_id: str,
    request: Request,
    actor: str = Depends(custodian),
    s: AsyncSession = Depends(db),
):
    c = await find(s, Case, key)
    v = await find(s, Vault, vault_id)
    approvals = set(
        await s.scalars(select(Approval.actor).where(Approval.case_id == key))
    )
    if (
        c.trigger != "borrower_default"
        or c.step != 1
        or v.deal_id != c.deal_id
        or actor != v.data["operator"]
        or actor in approvals
        or len(approvals) < 2
    ):
        raise HTTPException(403, "Release conditions are unmet")
    if c.released:
        raise HTTPException(409, "Release already recorded")
    updated = await s.execute(
        update(Case)
        .where(Case.id == key, Case.step == 1, Case.released.is_(False))
        .values(released=True)
    )
    if not updated.rowcount:
        raise HTTPException(409, "Concurrent release")
    secret = unseal(v.ciphertext, v.wrapped_key, c.deal_id, kms())
    s.add(
        Event(
            case_id=key,
            data={"action": "credential release", "actor": actor, "vault_id": v.id},
        )
    )
    link_request_resource(
        s,
        request,
        action="release_escrow",
        resource_type="recovery_case",
        resource_id=key,
    )
    link_request_resource(
        s,
        request,
        action="release_escrow",
        resource_type="recovery_vault",
        resource_id=v.id,
    )
    link_request_resource(
        s,
        request,
        action="release_escrow",
        resource_type="deal",
        resource_id=c.deal_id,
    )
    return Response(
        secret,
        media_type="application/octet-stream",
        headers={"Cache-Control": "no-store"},
    )


class Step(RequestModel):
    expected_step: int = Field(ge=0)
    evidence: str = Field(min_length=1)
    screening: Screening | None = None
    floor: float = Field(default=0, ge=0)
    proceeds: float = Field(default=0, ge=0)


@router.post("/{key}/advance-step")
async def advance(
    key: str,
    b: Step,
    request: Request,
    actor: str = Depends(custodian),
    s: AsyncSession = Depends(db, scope="function"),
):
    c = await find(s, Case, key)
    if c.step != b.expected_step or c.step >= len(BRANCHES[c.trigger]):
        raise HTTPException(409, "Stale or completed step")
    if c.trigger == "borrower_default" and c.step == 1 and not c.released:
        raise HTTPException(409, "Backup operator must receive escrow")
    data = dict(c.data)
    if c.step == 2 and c.trigger in {"hardware_damage", "offtaker_default"}:
        assets = list(
            await s.scalars(select(Asset.serial).where(Asset.deal_id == c.deal_id))
        )
        data["packet"] = {
            "status": "draft for review",
            "case_id": key,
            "deal_id": c.deal_id,
            "evidence": b.evidence,
            "serial_schedule": assets,
            "claim_type": "EDP equipment damage"
            if c.trigger == "hardware_damage"
            else "Compute Default Protection",
            "attachments_required": [
                "OEM RMA",
                "damage report",
                "loss payee certificate",
            ]
            if c.trigger == "hardware_damage"
            else [
                "signed offtake",
                "unpaid invoices",
                "cure notice and proof of delivery",
                "spot remarketing record",
            ],
        }
    if c.step == 3 and c.trigger == "borrower_default":
        if not b.screening or decision(b.screening) != "REVIEWED":
            raise HTTPException(409, "Buyer screening requires documented clearance")
        screen = await run_in_threadpool(check_name, b.screening.buyer)
        if screen["status"] != "NO_NAME_MATCH":
            raise HTTPException(409, screen)
        serials = list(
            await s.scalars(select(Asset.serial).where(Asset.deal_id == c.deal_id))
        )
        deal = await find(s, Deal, c.deal_id)
        data["packet"] = {
            "status": "draft for review",
            "case_id": key,
            "buyer_review": b.screening.model_dump(),
            "list_screen": screen,
            "notice": disposition_notice(key, deal.name, serials, utc().date()),
            "sanitization": [
                "Identify media",
                "Select authorized NIST SP 800-88 method",
                "Verify execution, validate results and attach signed certificate",
            ],
            "diagnostics": [
                "Run 2.25-hour DCGM diagnostic",
                "Attach serial-linked results",
            ],
            "rvi": {
                "floor": b.floor,
                "net_proceeds": b.proceeds,
                "shortfall": max(0, b.floor - b.proceeds),
            },
        }
    result = await s.execute(
        update(Case)
        .where(Case.id == key, Case.step == b.expected_step)
        .values(step=b.expected_step + 1, data=data)
    )
    if not result.rowcount:
        raise HTTPException(409, "Concurrent advancement")
    s.add(
        Event(
            case_id=key,
            data={"step": b.expected_step, "actor": actor, "evidence": b.evidence},
        )
    )
    link_request_resource(
        s,
        request,
        action="advance_recovery_step",
        resource_type="recovery_case",
        resource_id=key,
    )
    link_request_resource(
        s,
        request,
        action="advance_recovery_step",
        resource_type="deal",
        resource_id=c.deal_id,
    )
    return dict(step=b.expected_step + 1, **data)
