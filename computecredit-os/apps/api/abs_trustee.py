"""Monthly ABS Trustee Priority-of-Payments Waterfall, Rapid-Amortization Triggers & Hash-Chained Replay."""

from hashlib import sha256
import json
from datetime import datetime
from typing import Annotated, Literal
from uuid import NAMESPACE_URL, uuid5

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import AwareDatetime, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from .db import (
    AbsPool,
    AbsCashSourceAllocation,
    AbsDistributionPlan,
    AbsDistributionReceiptReview,
    AbsDistributionStatement,
    AbsRemittance,
    CollateralRemark,
    DrawGateSnapshot,
    RviReceiptReview,
    ServicingReceiptReview,
    ServicingReceiptReviewEvent,
    db,
    utc,
)
from .draws import canonical
from .facility import identity
from .portfolio import build_exposure_graph, related_exposure_deal_ids
from .schema import RequestModel
from .security.audit import link_request_resource
from packages.reviewer.abs_distribution_statement import (
    parse_distribution_statement,
    reconcile_distribution_statement,
    summarize_distribution_evidence,
)

router = APIRouter(prefix="/portfolio/abs-pools/{pool_id}/remittances")
Cents = Annotated[int, Field(strict=True, ge=0, le=9_000_000_000_000_000)]
PositiveCents = Annotated[int, Field(strict=True, gt=0, le=9_000_000_000_000_000)]
CASH_SOURCE_RECEIPT_STATUSES = {
    "servicing_repay": frozenset(
        {
            "INDEPENDENTLY_VERIFIED",
            "PAID_VERIFIED",
            "REVIEWER_ATTESTATION_RECORDED",
        }
    ),
    "recovery_proceeds": frozenset({"REVIEWER_ATTESTATION_RECORDED"}),
    "rvi_payout": frozenset(
        {"PAID_VERIFIED", "REVIEWER_ATTESTATION_RECORDED"}
    ),
}


def _monthly_charge_cents(principal_cents: int, annual_rate_bps: int) -> int:
    """Round a monthly basis-point charge to cents, with exact half-cent-up rounding."""
    if type(principal_cents) is not int or principal_cents < 0:
        raise ValueError("Principal must be a non-negative integer number of cents")
    if type(annual_rate_bps) is not int or annual_rate_bps < 0:
        raise ValueError("Annual rate must be a non-negative integer number of basis points")
    # annual rate / 10,000 / 12. Adding half the denominator implements
    # round-half-up without floating point or banker-rounding ambiguity.
    numerator = principal_cents * annual_rate_bps
    denominator = 120_000
    return (numerator + denominator // 2) // denominator


def _verified_receipt_fields(
    record: dict,
    status_field: str,
    actor_field: str,
    expected_status: str = "INDEPENDENTLY_VERIFIED",
):
    """Return only independently reviewed receipt metadata with a retained source digest."""
    receipt_reference = record.get("receipt_reference")
    source_identity = record.get("receipt_source_identity")
    source_authority = record.get("receipt_source_authority")
    evidence_sha256 = record.get("receipt_source_sha256")
    settled_at = record.get("receipt_settled_at")
    verified_by = record.get("receipt_verified_by")
    verified_at = record.get("receipt_verified_at")
    recorded_by = record.get(actor_field)
    if (
        record.get(status_field) != expected_status
        or not receipt_reference
        or not source_identity
        or not source_authority
        or not isinstance(evidence_sha256, str)
        or len(evidence_sha256) != 64
        or any(c not in "0123456789abcdef" for c in evidence_sha256)
        or not verified_by
        or not verified_at
        or not settled_at
        or not recorded_by
        or verified_by == recorded_by
    ):
        return None
    return dict(
        reference=receipt_reference,
        receipt_status=record[status_field],
        source_identity=source_identity,
        source_authority=source_authority,
        evidence_sha256=evidence_sha256,
        settled_at=settled_at,
        verified_by=verified_by,
        verified_at=verified_at,
        recorded_by=recorded_by,
    )


def run_monthly_waterfall(
    opening_balances: dict[str, int],
    collected_cash_cents: int,
    servicing_fee_bps: int,
    super_senior_coupon_bps: int,
    mezzanine_coupon_bps: int,
    scheduled_senior_principal_cents: int,
    scheduled_mezz_principal_cents: int,
    trigger_reasons: list[str],
) -> dict:
    """Pure deterministic integer-cent monthly trustee waterfall with Turbo Rapid-Amortization."""
    ss_open = opening_balances["Super-Senior"]
    mz_open = opening_balances["Mezzanine"]
    eq_open = opening_balances["Equity"]
    total_open = ss_open + mz_open + eq_open

    rapid_amortization = len(trigger_reasons) > 0
    cash = collected_cash_cents

    # 1. Senior Trustee / Backup-Operator Servicing Fee (monthly = annual bps / 12)
    fee_due = _monthly_charge_cents(total_open, servicing_fee_bps)
    fee_paid = min(cash, fee_due)
    cash -= fee_paid

    # 2. Super-Senior Interest
    ss_int_due = _monthly_charge_cents(ss_open, super_senior_coupon_bps)
    ss_int_paid = min(cash, ss_int_due)
    cash -= ss_int_paid

    # 3. Mezzanine Interest
    mz_int_due = _monthly_charge_cents(mz_open, mezzanine_coupon_bps)
    mz_int_paid = min(cash, mz_int_due)
    cash -= mz_int_paid

    # 4. Principal & Excess Spread (Turbo Sweep when Rapid-Amortization triggers!)
    if rapid_amortization:
        # Sequential turbo paydown: 100% of remaining cash sweeps to Super-Senior, then Mezzanine; $0 to Equity while debt remains.
        ss_prin_paid = min(cash, ss_open)
        cash -= ss_prin_paid
        mz_prin_paid = min(cash, mz_open)
        cash -= mz_prin_paid
        eq_dist_paid = cash if (ss_open - ss_prin_paid == 0 and mz_open - mz_prin_paid == 0) else 0
        cash -= eq_dist_paid
    else:
        ss_prin_paid = min(cash, min(ss_open, scheduled_senior_principal_cents))
        cash -= ss_prin_paid
        mz_prin_paid = min(cash, min(mz_open, scheduled_mezz_principal_cents))
        cash -= mz_prin_paid
        eq_dist_paid = cash
        cash = 0

    closing_balances = {
        "Super-Senior": ss_open - ss_prin_paid,
        "Mezzanine": mz_open - mz_prin_paid,
        "Equity": eq_open,
    }
    total_distributed = (
        fee_paid + ss_int_paid + mz_int_paid + ss_prin_paid + mz_prin_paid + eq_dist_paid
    )
    if total_distributed + cash != collected_cash_cents:
        raise ValueError("Trustee cash conservation violated")

    return dict(
        rapid_amortization=rapid_amortization,
        trigger_reasons=trigger_reasons,
        opening_balances=opening_balances,
        closing_balances=closing_balances,
        waterfall=dict(
            servicing_fee_due_cents=fee_due,
            servicing_fee_paid_cents=fee_paid,
            super_senior_interest_due_cents=ss_int_due,
            super_senior_interest_paid_cents=ss_int_paid,
            mezzanine_interest_due_cents=mz_int_due,
            mezzanine_interest_paid_cents=mz_int_paid,
            super_senior_principal_paid_cents=ss_prin_paid,
            mezzanine_principal_paid_cents=mz_prin_paid,
            equity_distribution_paid_cents=eq_dist_paid,
            trapped_reserve_cents=cash,
        ),
        total_distributed_cents=total_distributed,
    )


def verify_remittance_chain(pool: dict, remittances: list[dict]) -> dict:
    """Independently replay and verify the entire multi-period ABS trustee hash chain."""
    expected_balances = {t["name"]: t["principal_cents"] for t in pool["tranches"]}
    prev_hash = pool["pool_sha256"]
    source_keys = set()
    bound_source_manifests = 0
    legacy_unbound_source_manifests = 0
    exception_count = 0
    exception_status_counts = {}
    prior_collected_postings = {}

    for idx, r in enumerate(remittances, start=1):
        if r["period_index"] != idx:
            raise ValueError(f"Non-contiguous period_index at {idx}")
        if r["prev_sha256"] != prev_hash:
            raise ValueError(f"Hash chain broken at period {idx}")
        if r["opening_balances"] != expected_balances:
            raise ValueError(f"Opening balances mismatch at period {idx}")

        binding_version = r.get("cash_source_binding_version")
        if binding_version == 1:
            sources = r.get("cash_sources")
            if not isinstance(sources, list):
                raise ValueError(f"Cash source manifest missing at period {idx}")
            source_sum = 0
            for src in sources:
                required = (
                    "deal_id",
                    "source_type",
                    "reference",
                    "amount_cents",
                    "receipt_status",
                    "source_identity",
                    "source_authority",
                    "evidence_sha256",
                    "settled_at",
                    "verified_by",
                    "verified_at",
                    "recorded_by",
                )
                if any(k not in src for k in required):
                    raise ValueError(f"Malformed cash source at period {idx}")
                if (
                    not isinstance(src["deal_id"], str)
                    or not src["deal_id"]
                    or not isinstance(src["source_type"], str)
                    or not isinstance(src["reference"], str)
                    or not src["reference"]
                    or src["receipt_status"]
                    not in CASH_SOURCE_RECEIPT_STATUSES.get(src["source_type"], ())
                ):
                    raise ValueError(f"Invalid cash source identity at period {idx}")
                amount = src["amount_cents"]
                if type(amount) is not int or amount <= 0:
                    raise ValueError(f"Invalid cash source amount at period {idx}")
                digest = src["evidence_sha256"]
                if (
                    not isinstance(digest, str)
                    or len(digest) != 64
                    or any(c not in "0123456789abcdef" for c in digest)
                    or not src["source_identity"]
                    or not src["source_authority"]
                    or not src["settled_at"]
                    or not src["verified_at"]
                    or not src["verified_by"]
                    or src["verified_by"] == src["recorded_by"]
                ):
                    raise ValueError(f"Invalid cash source evidence at period {idx}")
                key = (src["deal_id"], src["source_type"], src["reference"])
                if key in source_keys:
                    raise ValueError(f"Duplicate cash source across periods: {key}")
                source_keys.add(key)
                source_sum += amount
            if source_sum != r["collected_cash_cents"]:
                raise ValueError(
                    f"Cash source manifest total differs at period {idx}"
                )
            exceptions = r.get("cash_source_exceptions", [])
            if not isinstance(exceptions, list) or len(exceptions) > 10000:
                raise ValueError(f"Invalid cash source exception manifest at period {idx}")
            exception_keys = set()
            collected_postings = {
                (source.get("deal_id"), source.get("posting_reference"))
                for source in sources
                if source.get("source_type") == "servicing_repay"
            }
            for exception in exceptions:
                status = exception.get("status") if isinstance(exception, dict) else None
                if (
                    not isinstance(exception, dict)
                    or not isinstance(exception.get("deal_id"), str)
                    or exception.get("source_type") != "servicing_repay"
                    or not isinstance(exception.get("posting_reference"), str)
                    or status not in {
                        "RECEIPT_DISPUTED_NOT_COLLECTED",
                        "RECEIPT_DISPUTED_AFTER_ALLOCATION",
                        "DUPLICATE_RECEIPT_ALREADY_ALLOCATED",
                    }
                    or not isinstance(exception.get("reason"), str)
                    or not exception["reason"].strip()
                    or not isinstance(exception.get("recorded_at"), str)
                    or type(exception.get("amount_cents")) is not int
                    or exception["amount_cents"] <= 0
                ):
                    raise ValueError(f"Malformed cash source exception at period {idx}")
                key = (exception["deal_id"], exception["posting_reference"])
                if key in exception_keys or key in collected_postings:
                    raise ValueError(f"Cash source exception is duplicated or also collected at period {idx}")
                if status == "RECEIPT_DISPUTED_AFTER_ALLOCATION":
                    prior = prior_collected_postings.get(key)
                    if (
                        prior is None
                        or exception.get("prior_remittance_id") != prior["remittance_id"]
                        or exception.get("prior_period_index") != prior["period_index"]
                        or exception.get("prior_receipt_reference") != prior["receipt_reference"]
                        or exception.get("prior_amount_cents") != prior["amount_cents"]
                    ):
                        raise ValueError(
                            f"Retroactive receipt dispute is not linked to its prior ABS allocation at period {idx}"
                        )
                elif any(
                    field in exception
                    for field in (
                        "prior_remittance_id",
                        "prior_period_index",
                        "prior_receipt_reference",
                        "prior_amount_cents",
                    )
                ):
                    raise ValueError(f"Unexpected prior allocation link on cash exception at period {idx}")
                exception_keys.add(key)
                status = exception["status"]
                exception_status_counts[status] = exception_status_counts.get(status, 0) + 1
                exception_count += 1
            for source in sources:
                if source.get("source_type") == "servicing_repay":
                    prior_collected_postings[
                        (source.get("deal_id"), source.get("posting_reference"))
                    ] = {
                        "remittance_id": r.get("id"),
                        "period_index": r.get("period_index"),
                        "receipt_reference": source.get("reference"),
                        "amount_cents": source.get("amount_cents"),
                    }
            bound_source_manifests += 1
        elif binding_version is not None:
            raise ValueError(f"Unknown cash source binding version at period {idx}")
        elif r.get("cash_sources") or r.get("collected_cash_cents", 0) > 0:
            legacy_unbound_source_manifests += 1

        replayed = run_monthly_waterfall(
            opening_balances=r["opening_balances"],
            collected_cash_cents=r["collected_cash_cents"],
            servicing_fee_bps=r["servicing_fee_bps"],
            super_senior_coupon_bps=r["super_senior_coupon_bps"],
            mezzanine_coupon_bps=r["mezzanine_coupon_bps"],
            scheduled_senior_principal_cents=r["scheduled_senior_principal_cents"],
            scheduled_mezz_principal_cents=r["scheduled_mezz_principal_cents"],
            trigger_reasons=r["trigger_reasons"],
        )
        core = dict(
            pool_id=r["pool_id"],
            period_index=r["period_index"],
            period_ref=r["period_ref"],
            prev_sha256=r["prev_sha256"],
            collected_cash_cents=r["collected_cash_cents"],
            servicing_fee_bps=r["servicing_fee_bps"],
            super_senior_coupon_bps=r["super_senior_coupon_bps"],
            mezzanine_coupon_bps=r["mezzanine_coupon_bps"],
            scheduled_senior_principal_cents=r["scheduled_senior_principal_cents"],
            scheduled_mezz_principal_cents=r["scheduled_mezz_principal_cents"],
            **replayed,
        )
        if binding_version == 1:
            core["cash_source_binding_version"] = binding_version
            core["cash_sources"] = r["cash_sources"]
            if "cash_source_exceptions" in r:
                core["cash_source_exceptions"] = r["cash_source_exceptions"]
        digest = sha256(canonical(core)).hexdigest()
        if digest != r["remittance_sha256"]:
            raise ValueError(f"Remittance digest differs at period {idx}")
        if any(r[k] != replayed[k] for k in replayed):
            raise ValueError(f"Remittance waterfall differs at period {idx}")

        expected_balances = replayed["closing_balances"]
        prev_hash = digest

    return dict(
        verified=True,
        periods_verified=len(remittances),
        final_balances=expected_balances,
        chain_head_sha256=prev_hash,
        cash_source_manifests_bound=bound_source_manifests,
        legacy_unbound_source_manifests=legacy_unbound_source_manifests,
        cash_source_exception_count=exception_count,
        cash_source_exception_status_counts=exception_status_counts,
    )


async def _collect_pool_triggers(
    s: AsyncSession,
    member_deal_ids: list[str],
    authorized_scope: set[str] | Request,
) -> list[str]:
    graph_deal_ids = (
        authorized_scope
        if isinstance(authorized_scope, set)
        else await _authorize_pool_collection_scope(
            s, member_deal_ids, authorized_scope
        )
    )
    reasons = []
    deal_set = set(member_deal_ids)
    # 1. Check latest Collateral Re-Mark LTV covenant breaches across pooled facilities
    for deal_id in sorted(deal_set):
        remarks = list(
            await s.scalars(
                select(CollateralRemark).where(CollateralRemark.deal_id == deal_id)
            )
        )
        if remarks:
            latest_rm = max(remarks, key=lambda x: (x.data["recorded_at"], x.id)).data
            if latest_rm.get("covenant_breached"):
                reasons.append(
                    f"Facility {deal_id}: LTV covenant breached ({latest_rm['economic_ltv_pct']}% > {latest_rm['ltv_limit_pct']}%)."
                )
        gates = list(
            await s.scalars(
                select(DrawGateSnapshot).where(DrawGateSnapshot.deal_id == deal_id)
            )
        )
        if gates:
            latest_gate = max(gates, key=lambda x: (x.data["recorded_at"], x.id)).data
            if latest_gate.get("gate_call") == "HOLD":
                reasons.append(
                    f"Facility {deal_id}: Telemetry draw gate HOLD ({latest_gate['reference']})."
                )
    # 2. Check cross-facility contagion alerts touching the pre-authorized pool scope.
    graph = await build_exposure_graph(s, deal_ids=graph_deal_ids)
    for alert in graph["contagion_alerts"]:
        if deal_set & (set(alert["source_deals"]) | set(alert["exposed_deals"])):
            reasons.append(f"Portfolio contagion ({alert['vector']}): {alert['entity']}.")
    return reasons


async def _authorize_pool_collection_scope(
    s: AsyncSession, member_deal_ids: list[str], request: Request
) -> set[str]:
    """Authorize every pool member and exposure peer before reading cash evidence."""
    from .security.access import require_resource_grant

    graph_deal_ids = set(member_deal_ids)
    for deal_id in sorted(set(member_deal_ids)):
        require_resource_grant(
            request, "deal", deal_id, "read_exposure", hide_existence=True
        )
        graph_deal_ids.update(await related_exposure_deal_ids(s, deal_id))
    for deal_id in sorted(graph_deal_ids):
        require_resource_grant(
            request, "deal", deal_id, "read_exposure", hide_existence=True
        )
    return graph_deal_ids


@router.get("")
async def list_remittances(pool_id: str, s: AsyncSession = Depends(db)):
    if not await s.get(AbsPool, pool_id):
        raise HTTPException(404, "ABS pool not found")
    rows = await s.scalars(
        select(AbsRemittance)
        .where(AbsRemittance.pool_id == pool_id)
        .order_by(AbsRemittance.period_index)
    )
    return [{"id": r.id, **r.data} for r in rows]


@router.post("/verify")
async def verify_chain(pool_id: str, s: AsyncSession = Depends(db)):
    pool_row = await s.get(AbsPool, pool_id)
    if not pool_row:
        raise HTTPException(404, "ABS pool not found")
    rows = await s.scalars(
        select(AbsRemittance)
        .where(AbsRemittance.pool_id == pool_id)
        .order_by(AbsRemittance.period_index)
    )
    return verify_remittance_chain(pool_row.data, [r.data for r in rows])


class CollectRemittanceRequest(RequestModel):
    period_ref: str = Field(min_length=1, max_length=64)
    servicing_fee_bps: int = Field(ge=0, le=500, default=50)
    super_senior_coupon_bps: int = Field(ge=0, le=2000, default=650)
    mezzanine_coupon_bps: int = Field(ge=0, le=3000, default=1100)
    scheduled_senior_principal_cents: Cents = 0
    scheduled_mezz_principal_cents: Cents = 0


@router.post("/collect", status_code=201)
async def collect_and_post_remittance(
    pool_id: str,
    body: CollectRemittanceRequest,
    request: Request,
    s: AsyncSession = Depends(db),
):
    """Automatically collect all unallocated servicing repayments, recovery proceeds, and RVI payouts from member facilities."""
    from .db import Event, RecoveryDisposition, ServicingEvent

    pool_row = await s.get(AbsPool, pool_id)
    if not pool_row:
        raise HTTPException(404, "ABS pool not found")

    member_ids = [m["deal_id"] for m in pool_row.data["members"]]
    graph_deal_ids = await _authorize_pool_collection_scope(s, member_ids, request)

    prior_rows = list(
        await s.scalars(
            select(AbsRemittance)
            .where(AbsRemittance.pool_id == pool_id)
            .order_by(AbsRemittance.period_index)
        )
    )
    if any(r.period_ref == body.period_ref for r in prior_rows):
        raise HTTPException(409, "Remittance period already recorded for this pool")

    already_collected = set()
    allocations = await s.scalars(
        select(AbsCashSourceAllocation).where(
            AbsCashSourceAllocation.deal_id.in_(member_ids)
        )
    )
    already_collected.update(
        (allocation.deal_id, allocation.source_type, allocation.reference)
        for allocation in allocations
    )

    cash_sources = []
    cash_source_exceptions = []
    for deal_id in sorted(member_ids):
        # 1. Servicing principal repayments
        events = await s.scalars(
            select(ServicingEvent)
            .where(ServicingEvent.deal_id == deal_id)
            .order_by(ServicingEvent.id)
        )
        for ev in events:
            receipt_review = await s.scalar(
                select(ServicingReceiptReview).where(
                    ServicingReceiptReview.deal_id == deal_id,
                    ServicingReceiptReview.posting_reference == ev.reference,
                )
            )
            receipt_review_events = list(await s.scalars(
                select(ServicingReceiptReviewEvent)
                .where(
                    ServicingReceiptReviewEvent.deal_id == deal_id,
                    ServicingReceiptReviewEvent.posting_reference == ev.reference,
                )
                .order_by(ServicingReceiptReviewEvent.sequence)
            ))
            latest_review_event = receipt_review_events[-1] if receipt_review_events else None
            effective_review = receipt_review.data if receipt_review is not None else None
            receipt_disputed = False
            for review_event in receipt_review_events:
                if review_event.data.get("action") == "amend":
                    effective_review = review_event.data.get("replacement_review")
                    receipt_disputed = False
                elif review_event.data.get("action") == "dispute":
                    receipt_disputed = True
            if receipt_disputed and latest_review_event is not None:
                prior_allocation = next(
                    (
                        (prior_remittance, source)
                        for prior_remittance in prior_rows
                        for source in prior_remittance.data.get("cash_sources", [])
                        if source.get("source_type") == "servicing_repay"
                        and source.get("deal_id") == deal_id
                        and source.get("posting_reference") == ev.reference
                    ),
                    None,
                )
                exception = {
                    "deal_id": deal_id,
                    "source_type": "servicing_repay",
                    "posting_reference": ev.reference,
                    "receipt_reference": (effective_review or {}).get("receipt_reference"),
                    "amount_cents": ev.data.get("amount_cents"),
                    "status": (
                        "RECEIPT_DISPUTED_AFTER_ALLOCATION"
                        if prior_allocation is not None
                        else "RECEIPT_DISPUTED_NOT_COLLECTED"
                    ),
                    "review_event_sha256": latest_review_event.event_sha256,
                    "reason": latest_review_event.data.get("reason"),
                    "recorded_at": latest_review_event.data.get("verified_at"),
                }
                if prior_allocation is not None:
                    prior_remittance, prior_source = prior_allocation
                    exception.update({
                        "prior_remittance_id": prior_remittance.id,
                        "prior_period_index": prior_remittance.period_index,
                        "prior_receipt_reference": prior_source.get("reference"),
                        "prior_amount_cents": prior_source.get("amount_cents"),
                    })
                cash_source_exceptions.append(exception)
                continue
            if effective_review is not None and effective_review.get("amount_cents") != ev.data.get("amount_cents"):
                raise HTTPException(422, "Reviewed receipt amount differs from the servicing posting")
            receipt_record = (
                {
                    **effective_review,
                    "receipt_source_identity": effective_review.get("source_identity"),
                    "receipt_source_authority": effective_review.get("source_authority"),
                    "receipt_source_sha256": effective_review.get("evidence_sha256"),
                    "receipt_settled_at": effective_review.get("settled_at"),
                    "receipt_verified_by": effective_review.get("verified_by"),
                    "receipt_verified_at": effective_review.get("verified_at"),
                }
                if effective_review
                else ev.data
            )
            receipt_status_field = "status" if effective_review else "receipt_status"
            expected_receipt_status = (
                "REVIEWER_ATTESTATION_RECORDED" if effective_review else "INDEPENDENTLY_VERIFIED"
            )
            receipt_actor_field = "recorded_by" if effective_review else "officer"
            receipt = _verified_receipt_fields(
                receipt_record,
                receipt_status_field,
                receipt_actor_field,
                expected_status=expected_receipt_status,
            )
            if receipt and effective_review is not None and receipt_record.get("source_attestation") is not None:
                receipt["source_attestation"] = receipt_record["source_attestation"]
                receipt["source_attestation_status"] = receipt_record.get("source_attestation_status")
            if (
                ev.data.get("action") == "repay"
                and receipt
            ):
                k = (deal_id, "servicing_repay", receipt["reference"])
                if k not in already_collected:
                    if latest_review_event is not None:
                        receipt["receipt_review_event_sha256"] = latest_review_event.event_sha256
                        receipt["receipt_review_revision"] = latest_review_event.sequence
                    cash_sources.append(
                        dict(
                            deal_id=deal_id,
                            source_type="servicing_repay",
                            **receipt,
                            posting_reference=ev.reference,
                            amount_cents=int(ev.data["amount_cents"]),
                        )
                    )
                    already_collected.add(k)
                else:
                    cash_source_exceptions.append({
                        "deal_id": deal_id,
                        "source_type": "servicing_repay",
                        "posting_reference": ev.reference,
                        "receipt_reference": receipt["reference"],
                        "amount_cents": ev.data.get("amount_cents"),
                        "status": "DUPLICATE_RECEIPT_ALREADY_ALLOCATED",
                        "reason": "Receipt source is already allocated to an ABS remittance.",
                        "recorded_at": utc().isoformat(),
                    })
        # 2. Recovery liquidation proceeds
        disps = await s.scalars(
            select(RecoveryDisposition)
            .where(RecoveryDisposition.deal_id == deal_id)
            .order_by(RecoveryDisposition.id)
        )
        for dp in disps:
            events = await s.scalars(select(Event).where(Event.case_id == dp.case_id))
            receipt_reviews = [
                event.data.get("receipt_review")
                for event in events
                if event.data.get("action") == "recovery proceeds receipt reviewed"
            ]
            if len(receipt_reviews) > 1:
                raise HTTPException(422, "Multiple receipt reviews exist for one recovery disposition")
            receipt = None
            if receipt_reviews:
                review = receipt_reviews[0] or {}
                if (
                    review.get("status") != "REVIEWER_ATTESTATION_RECORDED"
                    or type(review.get("amount_cents")) is not int
                    or review.get("amount_cents")
                    != dp.data.get("command", {}).get("proceeds_cents")
                    or review.get("disposition_reference") != dp.reference
                    or review.get("disposition_source_sha256") != dp.data.get("source_sha256")
                    or dp.data.get("synthetic") is not False
                    or review.get("recorded_by") != dp.data.get("officer")
                ):
                    raise HTTPException(422, "Recovery receipt review does not match its disposition")
                reviewed_record = {
                    **dp.data,
                    "receipt_status": review.get("status"),
                    "receipt_reference": review.get("receipt_reference"),
                    "receipt_source_identity": review.get("source_identity"),
                    "receipt_source_authority": review.get("source_authority"),
                    "receipt_source_sha256": review.get("evidence_sha256"),
                    "receipt_settled_at": review.get("settled_at"),
                    "receipt_verified_by": review.get("verified_by"),
                    "receipt_verified_at": review.get("verified_at"),
                }
                receipt = _verified_receipt_fields(
                    reviewed_record,
                    "receipt_status",
                    "officer",
                    expected_status="REVIEWER_ATTESTATION_RECORDED",
                )
                if receipt is None:
                    raise HTTPException(422, "Recovery receipt review is incomplete")
            # Scenario, reported, and legacy-unclassified proceeds are not
            # trustee cash receipts. Preserve the weaker reviewer-attestation
            # status in the cash manifest when the cited artifact stays external.
            if (
                dp.data.get("synthetic") is not False
                or not receipt
            ):
                continue
            proceeds = int(dp.data.get("command", {}).get("proceeds_cents", 0))
            if proceeds > 0:
                k = (deal_id, "recovery_proceeds", receipt["reference"])
                if k not in already_collected:
                    cash_sources.append(
                        dict(
                            deal_id=deal_id,
                            source_type="recovery_proceeds",
                            **receipt,
                            disposition_reference=dp.reference,
                            amount_cents=proceeds,
                        )
                    )
        # 3. Collateral Re-Mark RVI shortfall payouts
        remarks = await s.scalars(
            select(CollateralRemark)
            .where(CollateralRemark.deal_id == deal_id)
            .order_by(CollateralRemark.id)
        )
        for rm in remarks:
            rvi = rm.data.get("rvi_claim")
            receipt_review = await s.scalar(
                select(RviReceiptReview).where(
                    RviReceiptReview.deal_id == deal_id,
                    RviReceiptReview.remark_reference == rm.reference,
                )
            )
            receipt = None
            if receipt_review and rvi:
                review = receipt_review.data
                if (
                    review.get("status") != "REVIEWER_ATTESTATION_RECORDED"
                    or review.get("amount_cents") != rvi.get("rvi_payout_cents")
                    or review.get("remark_sha256") != rm.data.get("remark_sha256")
                    or review.get("remark_reference") != rm.reference
                    or review.get("recorded_by") != rm.data.get("recorded_by")
                ):
                    raise HTTPException(422, "RVI receipt review does not match its collateral remark")
                reviewed_record = {
                    **review,
                    "payment_status": review.get("status"),
                    "receipt_source_identity": review.get("source_identity"),
                    "receipt_source_authority": review.get("source_authority"),
                    "receipt_source_sha256": review.get("evidence_sha256"),
                    "receipt_settled_at": review.get("settled_at"),
                    "receipt_verified_by": review.get("verified_by"),
                    "receipt_verified_at": review.get("verified_at"),
                    "recorded_by": review.get("recorded_by"),
                }
                receipt = _verified_receipt_fields(
                    reviewed_record,
                    "payment_status",
                    "recorded_by",
                    expected_status="REVIEWER_ATTESTATION_RECORDED",
                )
            elif rvi:
                receipt = _verified_receipt_fields(
                    {**rvi, "recorded_by": rm.data.get("recorded_by")},
                    "payment_status",
                    "recorded_by",
                    expected_status="PAID_VERIFIED",
                )
            if (
                rvi
                and receipt
                and int(rvi.get("rvi_payout_cents", 0)) > 0
            ):
                k = (deal_id, "rvi_payout", receipt["reference"])
                if k not in already_collected:
                    cash_sources.append(
                        dict(
                            deal_id=deal_id,
                            source_type="rvi_payout",
                            **receipt,
                            remark_reference=rm.reference,
                            amount_cents=int(rvi["rvi_payout_cents"]),
                        )
                    )

    collected_cash_cents = sum(x["amount_cents"] for x in cash_sources)
    if prior_rows:
        last = prior_rows[-1].data
        opening_balances = last["closing_balances"]
        prev_sha256 = last["remittance_sha256"]
        period_index = prior_rows[-1].period_index + 1
    else:
        opening_balances = {
            t["name"]: t["principal_cents"] for t in pool_row.data["tranches"]
        }
        prev_sha256 = pool_row.data["pool_sha256"]
        period_index = 1

    triggers = await _collect_pool_triggers(s, member_ids, graph_deal_ids)
    wf = run_monthly_waterfall(
        opening_balances=opening_balances,
        collected_cash_cents=collected_cash_cents,
        servicing_fee_bps=body.servicing_fee_bps,
        super_senior_coupon_bps=body.super_senior_coupon_bps,
        mezzanine_coupon_bps=body.mezzanine_coupon_bps,
        scheduled_senior_principal_cents=body.scheduled_senior_principal_cents,
        scheduled_mezz_principal_cents=body.scheduled_mezz_principal_cents,
        trigger_reasons=triggers,
    )
    core = dict(
        pool_id=pool_id,
        period_index=period_index,
        period_ref=body.period_ref,
        prev_sha256=prev_sha256,
        collected_cash_cents=collected_cash_cents,
        cash_source_binding_version=1,
        cash_sources=cash_sources,
        cash_source_exceptions=cash_source_exceptions,
        servicing_fee_bps=body.servicing_fee_bps,
        super_senior_coupon_bps=body.super_senior_coupon_bps,
        mezzanine_coupon_bps=body.mezzanine_coupon_bps,
        scheduled_senior_principal_cents=body.scheduled_senior_principal_cents,
        scheduled_mezz_principal_cents=body.scheduled_mezz_principal_cents,
        **wf,
    )
    digest = sha256(canonical(core)).hexdigest()
    payload = dict(
        **core,
        remittance_sha256=digest,
        recorded_by=identity(request),
        recorded_at=utc().isoformat(),
    )
    key = str(uuid5(NAMESPACE_URL, f"abs_remit/{pool_id}/{body.period_ref}"))
    row = AbsRemittance(
        id=key,
        pool_id=pool_id,
        period_index=period_index,
        period_ref=body.period_ref,
        data=payload,
    )
    s.add(row)
    await s.flush()
    for source in cash_sources:
        source_key = [source["deal_id"], source["source_type"], source["reference"]]
        source_key_bytes = json.dumps(
            source_key, ensure_ascii=False, separators=(",", ":")
        )
        allocation_id = str(
            uuid5(
                NAMESPACE_URL,
                f"abs-cash-source-allocation/{source_key_bytes}",
            )
        )
        s.add(
            AbsCashSourceAllocation(
                id=allocation_id,
                deal_id=source["deal_id"],
                source_type=source["source_type"],
                reference=source["reference"],
                pool_id=pool_id,
                remittance_id=row.id,
                amount_cents=source["amount_cents"],
            )
        )
        link_request_resource(
            s,
            request,
            action="collect_abs_remittance",
            resource_type="abs_cash_source_allocation",
            resource_id=allocation_id,
        )
    try:
        await s.flush()
    except IntegrityError as exc:
        message = str(exc.orig)
        constraint_name = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        if (
            constraint_name == "uq_abs_cash_source_allocation"
            or "UNIQUE constraint failed: abs_cash_source_allocations.deal_id" in message
        ):
            raise HTTPException(
                409, "Cash receipt is already allocated to an ABS remittance"
            ) from exc
        raise
    link_request_resource(s, request, action="collect_abs_remittance", resource_type="abs_remittance", resource_id=row.id)
    link_request_resource(s, request, action="collect_abs_remittance", resource_type="abs_pool", resource_id=pool_id)
    for deal_id in sorted(member_ids):
        link_request_resource(s, request, action="collect_abs_remittance", resource_type="deal", resource_id=deal_id)
    return {"id": row.id, **payload}


class CosignInvestorPackageRequest(RequestModel):
    role: Literal["collateral_agent", "credit_officer"]
    expected_sha256: str = Field(min_length=64, max_length=64)
    note: str | None = Field(default=None, max_length=500)


DistributionComponent = Literal[
    "servicing_fee",
    "super_senior_interest",
    "mezzanine_interest",
    "super_senior_principal",
    "mezzanine_principal",
    "equity_distribution",
]
DISTRIBUTION_COMPONENT_FIELDS = {
    "servicing_fee": "servicing_fee_paid_cents",
    "super_senior_interest": "super_senior_interest_paid_cents",
    "mezzanine_interest": "mezzanine_interest_paid_cents",
    "super_senior_principal": "super_senior_principal_paid_cents",
    "mezzanine_principal": "mezzanine_principal_paid_cents",
    "equity_distribution": "equity_distribution_paid_cents",
}


class DistributionPayment(RequestModel):
    payment_reference: str = Field(min_length=1, max_length=160)
    component: DistributionComponent
    beneficiary_reference: str = Field(min_length=1, max_length=160)
    amount_cents: PositiveCents


class CreateDistributionPlanRequest(RequestModel):
    plan_reference: str = Field(min_length=1, max_length=160)
    supersedes_plan_id: str | None = Field(default=None, min_length=1, max_length=36)
    payments: list[DistributionPayment] = Field(min_length=1, max_length=500)


class VerifyDistributionReceiptRequest(RequestModel):
    receipt_reference: str = Field(min_length=1, max_length=160)
    source_identity: str = Field(min_length=1, max_length=160)
    source_authority: str = Field(min_length=1, max_length=500)
    evidence_sha256: str = Field(pattern="^[0-9a-f]{64}$")
    settled_at: AwareDatetime
    amount_cents: PositiveCents


class CreateDistributionStatementRequest(RequestModel):
    statement_reference: str = Field(min_length=1, max_length=160)
    source_identity: str = Field(min_length=1, max_length=160)
    source_authority: str = Field(min_length=1, max_length=500)
    csv_text: Annotated[
        str,
        StringConstraints(strip_whitespace=False, min_length=1, max_length=2 * 1024 * 1024),
    ]


def _distribution_plan_payload(row: AbsDistributionPlan, reviews: list[AbsDistributionReceiptReview]):
    plan = row.data
    reviews_by_payment = {review.payment_reference: review for review in reviews}
    payment_statuses = [
        {
            "payment_reference": payment["payment_reference"],
            "status": (
                "REVIEWER_ATTESTATION_RECORDED"
                if payment["payment_reference"] in reviews_by_payment
                else "AWAITING_RECEIPT_REVIEW"
            ),
        }
        for payment in plan["payments"]
    ]
    complete = all(
        item["status"] == "REVIEWER_ATTESTATION_RECORDED"
        for item in payment_statuses
    )
    return {
        "id": row.id,
        "row_binding": {
            "pool_id": row.pool_id,
            "remittance_id": row.remittance_id,
            "revision": row.revision,
            "supersedes_plan_id": row.supersedes_plan_id,
        },
        **plan,
        "payment_statuses": payment_statuses,
        "settlement_status": (
            "ALL_RECEIPTS_REVIEWED_UNVERIFIED"
            if complete
            else "AWAITING_RECEIPT_REVIEW"
        ),
        "receipt_reviews": [
            {
                "id": review.id,
                "row_binding": {
                    "plan_id": review.plan_id,
                    "payment_reference": review.payment_reference,
                    "receipt_reference": review.receipt_reference,
                    "source_identity": review.source_identity,
                    "amount_cents": review.amount_cents,
                    "evidence_sha256": review.evidence_sha256,
                },
                **review.data,
            }
            for review in reviews
        ],
    }


@router.get("/{period_index}/distribution-plan")
async def get_distribution_plan(
    pool_id: str, period_index: int, s: AsyncSession = Depends(db)
):
    plan = await s.scalar(
        select(AbsDistributionPlan).where(
            AbsDistributionPlan.pool_id == pool_id,
            AbsDistributionPlan.remittance_id.in_(
                select(AbsRemittance.id).where(
                    AbsRemittance.pool_id == pool_id,
                    AbsRemittance.period_index == period_index,
                )
            ),
        )
        .order_by(AbsDistributionPlan.revision.desc())
        .limit(1)
    )
    if plan is None:
        raise HTTPException(404, "ABS distribution plan not found")
    remittance = await s.scalar(
        select(AbsRemittance).where(AbsRemittance.id == plan.remittance_id)
    )
    reviews = list(
        await s.scalars(
            select(AbsDistributionReceiptReview)
            .where(AbsDistributionReceiptReview.plan_id == plan.id)
            .order_by(AbsDistributionReceiptReview.payment_reference)
        )
    )
    payload = _distribution_plan_payload(plan, reviews)
    statements = list(
        await s.scalars(
            select(AbsDistributionStatement)
            .where(AbsDistributionStatement.plan_id == plan.id)
            .order_by(AbsDistributionStatement.id)
        )
    )
    review_records = [
        {"plan_id": plan.id, **review.data}
        for review in reviews
    ]
    payload["distribution_evidence_summary"] = summarize_distribution_evidence(
        [payload],
        review_records,
        [_distribution_statement_payload(statement) for statement in statements],
        ([{"id": remittance.id, **remittance.data}] if remittance else []),
    )
    return payload


@router.get("/{period_index}/distribution-statements")
async def list_distribution_statements(
    pool_id: str, period_index: int, s: AsyncSession = Depends(db)
):
    rows = list(
        await s.scalars(
            select(AbsDistributionStatement)
            .where(
                AbsDistributionStatement.pool_id == pool_id,
                AbsDistributionStatement.remittance_id.in_(
                    select(AbsRemittance.id).where(
                        AbsRemittance.pool_id == pool_id,
                        AbsRemittance.period_index == period_index,
                    )
                ),
            )
        )
    )
    return sorted(
        [_distribution_statement_payload(row) for row in rows],
        key=lambda item: item["recorded_at"],
        reverse=True,
    )


def _distribution_statement_payload(row: AbsDistributionStatement):
    return {
        "id": row.id,
        "row_binding": {
            "pool_id": row.pool_id,
            "remittance_id": row.remittance_id,
            "plan_id": row.plan_id,
            "statement_reference": row.statement_reference,
        },
        **row.data,
    }


@router.post("/{period_index}/distribution-statements", status_code=201)
async def record_distribution_statement(
    pool_id: str,
    period_index: int,
    body: CreateDistributionStatementRequest,
    request: Request,
    s: AsyncSession = Depends(db),
):
    remittance = await s.scalar(
        select(AbsRemittance).where(
            AbsRemittance.pool_id == pool_id,
            AbsRemittance.period_index == period_index,
        ).with_for_update()
    )
    if remittance is None:
        raise HTTPException(404, "ABS remittance not found")
    plan = await s.scalar(
        select(AbsDistributionPlan)
        .where(AbsDistributionPlan.remittance_id == remittance.id)
        .order_by(AbsDistributionPlan.revision.desc())
        .limit(1)
    )
    if plan is None:
        raise HTTPException(409, "Record a distribution plan before importing its statement")
    try:
        lines = parse_distribution_statement(body.csv_text)
        reconciliation = reconcile_distribution_statement(plan.data, lines)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    source_sha256 = sha256(body.csv_text.encode("utf-8")).hexdigest()
    existing = await s.scalar(
        select(AbsDistributionStatement).where(
            AbsDistributionStatement.remittance_id == remittance.id,
            AbsDistributionStatement.statement_reference == body.statement_reference,
        )
    )
    actor = identity(request)
    if existing is not None:
        if (
            existing.data.get("source_sha256") == source_sha256
            and existing.data.get("plan_sha256") == plan.data.get("plan_sha256")
            and existing.data.get("source_identity") == body.source_identity
            and existing.data.get("source_authority") == body.source_authority
        ):
            return _distribution_statement_payload(existing)
        raise HTTPException(409, "Use a distinct statement reference for changed statement bytes or scope")
    statement_id = str(
        uuid5(
            NAMESPACE_URL,
            f"abs_distribution_statement/{remittance.id}/{body.statement_reference}",
        )
    )
    core = {
        "format": "computecredit-abs-distribution-statement/1",
        "pool_id": pool_id,
        "remittance_id": remittance.id,
        "period_index": period_index,
        "period_ref": remittance.period_ref,
        "plan_id": plan.id,
        "plan_sha256": plan.data["plan_sha256"],
        "statement_reference": body.statement_reference,
        "source_identity": body.source_identity,
        "source_authority": body.source_authority,
        "source_sha256": source_sha256,
        "reconciliation": reconciliation,
        "recorded_by": actor,
        "recorded_at": utc().isoformat(),
    }
    data = {**core, "statement_record_sha256": sha256(canonical(core)).hexdigest()}
    row = AbsDistributionStatement(
        id=statement_id,
        pool_id=pool_id,
        remittance_id=remittance.id,
        plan_id=plan.id,
        statement_reference=body.statement_reference,
        data=data,
    )
    s.add(row)
    link_request_resource(
        s, request, action="record_abs_distribution_statement",
        resource_type="abs_distribution_statement", resource_id=statement_id,
    )
    link_request_resource(
        s, request, action="record_abs_distribution_statement",
        resource_type="abs_pool", resource_id=pool_id,
    )
    link_request_resource(
        s, request, action="record_abs_distribution_statement",
        resource_type="abs_distribution_plan", resource_id=plan.id,
    )
    try:
        await s.flush()
    except IntegrityError:
        raise HTTPException(409, "This distribution statement reference was concurrently recorded") from None
    return _distribution_statement_payload(row)


@router.post("/{period_index}/distribution-plan", status_code=201)
async def create_distribution_plan(
    pool_id: str,
    period_index: int,
    body: CreateDistributionPlanRequest,
    request: Request,
    s: AsyncSession = Depends(db),
):
    pool = await s.get(AbsPool, pool_id)
    if pool is None:
        raise HTTPException(404, "ABS pool not found")
    remittance = await s.scalar(
        select(AbsRemittance).where(
            AbsRemittance.pool_id == pool_id,
            AbsRemittance.period_index == period_index,
        ).with_for_update()
    )
    if remittance is None:
        raise HTTPException(404, "ABS remittance not found")
    prior_plans = list(
        await s.scalars(
            select(AbsDistributionPlan)
            .where(AbsDistributionPlan.remittance_id == remittance.id)
            .order_by(AbsDistributionPlan.revision)
        )
    )
    latest = prior_plans[-1] if prior_plans else None
    payments = [payment.model_dump(mode="json") for payment in body.payments]
    references = [payment["payment_reference"] for payment in payments]
    if len(references) != len(set(references)):
        raise HTTPException(422, "Payment references must be unique within a plan")

    waterfall = remittance.data.get("waterfall") or {}
    expected = {
        component: waterfall.get(field, 0)
        for component, field in DISTRIBUTION_COMPONENT_FIELDS.items()
        if waterfall.get(field, 0) > 0
    }
    planned = {}
    for payment in payments:
        component = payment["component"]
        planned[component] = planned.get(component, 0) + payment["amount_cents"]
    if planned != expected:
        raise HTTPException(
            422,
            {"message": "Distribution plan must allocate every payable waterfall component exactly", "expected_cents": expected, "planned_cents": planned},
        )

    if latest is None:
        if body.supersedes_plan_id is not None:
            raise HTTPException(409, "Initial distribution plan cannot supersede another plan")
        revision = 1
    else:
        if (
            latest.data.get("plan_reference") == body.plan_reference
            and latest.data.get("payments") == payments
            and latest.data.get("supersedes_plan_id") == body.supersedes_plan_id
        ):
            latest_reviews = list(
                await s.scalars(
                    select(AbsDistributionReceiptReview)
                    .where(AbsDistributionReceiptReview.plan_id == latest.id)
                    .order_by(AbsDistributionReceiptReview.payment_reference)
                )
            )
            return _distribution_plan_payload(latest, latest_reviews)
        if body.supersedes_plan_id != latest.id:
            raise HTTPException(409, "A revised plan must name the current plan it supersedes")
        prior_reviews = await s.scalar(
            select(AbsDistributionReceiptReview.id)
            .where(AbsDistributionReceiptReview.plan_id == latest.id)
            .limit(1)
        )
        if prior_reviews is not None:
            raise HTTPException(409, "A distribution plan cannot be revised after receipt review begins")
        prior_statement = await s.scalar(
            select(AbsDistributionStatement.id)
            .where(AbsDistributionStatement.remittance_id == remittance.id)
            .limit(1)
        )
        if prior_statement is not None:
            raise HTTPException(409, "A distribution plan cannot be revised after statement reconciliation begins")
        revision = latest.revision + 1

    plan_id = str(
        uuid5(NAMESPACE_URL, f"abs_distribution_plan/{pool_id}/{remittance.id}/{revision}")
    )
    existing = await s.get(AbsDistributionPlan, plan_id)
    if existing is not None:
        raise HTTPException(409, "Distribution plan revision already exists")

    recorded_by = identity(request)
    core = {
        "pool_id": pool_id,
        "remittance_id": remittance.id,
        "period_index": period_index,
        "period_ref": remittance.period_ref,
        "revision": revision,
        "supersedes_plan_id": body.supersedes_plan_id,
        "plan_reference": body.plan_reference,
        "payments": payments,
        "recorded_by": recorded_by,
        "recorded_at": utc().isoformat(),
    }
    payload = {**core, "plan_sha256": sha256(canonical(core)).hexdigest()}
    row = AbsDistributionPlan(
        id=plan_id,
        pool_id=pool_id,
        remittance_id=remittance.id,
        revision=revision,
        supersedes_plan_id=body.supersedes_plan_id,
        data=payload,
    )
    s.add(row)
    link_request_resource(
        s, request, action="create_abs_distribution_plan",
        resource_type="abs_distribution_plan", resource_id=plan_id,
    )
    link_request_resource(
        s, request, action="create_abs_distribution_plan",
        resource_type="abs_pool", resource_id=pool_id,
    )
    try:
        await s.flush()
    except IntegrityError:
        raise HTTPException(409, "A conflicting immutable distribution plan revision was recorded") from None
    return _distribution_plan_payload(row, [])


@router.post("/{period_index}/distribution-plan/{payment_reference}/verify-receipt", status_code=201)
async def verify_distribution_receipt(
    pool_id: str,
    period_index: int,
    payment_reference: str,
    body: VerifyDistributionReceiptRequest,
    request: Request,
    s: AsyncSession = Depends(db),
):
    plan = await s.scalar(
        select(AbsDistributionPlan).where(
            AbsDistributionPlan.pool_id == pool_id,
            AbsDistributionPlan.remittance_id.in_(
                select(AbsRemittance.id).where(
                    AbsRemittance.pool_id == pool_id,
                    AbsRemittance.period_index == period_index,
                )
            ),
        )
        .order_by(AbsDistributionPlan.revision.desc())
        .limit(1)
    )
    if plan is None:
        raise HTTPException(404, "ABS distribution plan not found")
    payment = next(
        (item for item in plan.data.get("payments", [])
         if item.get("payment_reference") == payment_reference),
        None,
    )
    if payment is None:
        raise HTTPException(404, "ABS distribution payment not found")
    if body.amount_cents != payment["amount_cents"]:
        raise HTTPException(422, "Receipt amount differs from the planned distribution")
    if body.settled_at > utc():
        raise HTTPException(422, "Distribution receipt settlement time cannot be in the future")
    try:
        plan_recorded_at = datetime.fromisoformat(plan.data["recorded_at"].replace("Z", "+00:00"))
    except (KeyError, TypeError, ValueError):
        raise HTTPException(422, "Distribution plan timestamp is invalid") from None
    if body.settled_at < plan_recorded_at:
        raise HTTPException(422, "Distribution receipt settlement must follow its plan")
    verified_by = identity(request)
    if verified_by == plan.data.get("recorded_by"):
        raise HTTPException(403, "Distribution receipt reviewer must differ from the plan preparer")
    existing = await s.scalar(
        select(AbsDistributionReceiptReview).where(
            AbsDistributionReceiptReview.plan_id == plan.id,
            AbsDistributionReceiptReview.payment_reference == payment_reference,
        )
    )
    review_core = {
        **body.model_dump(mode="json"),
        "payment_reference": payment_reference,
        "status": "REVIEWER_ATTESTATION_RECORDED",
        "verified_by": verified_by,
        "verified_at": utc().isoformat(),
        "recorded_by": verified_by,
        "plan_prepared_by": plan.data.get("recorded_by"),
        "plan_sha256": plan.data["plan_sha256"],
        "beneficiary_reference": payment["beneficiary_reference"],
        "component": payment["component"],
    }
    if existing is not None:
        if all(existing.data.get(key) == value for key, value in review_core.items() if key != "verified_at"):
            return {"id": existing.id, **existing.data}
        raise HTTPException(409, "A receipt review already exists for this planned payment")
    review_id = str(
        uuid5(NAMESPACE_URL, f"abs_distribution_receipt/{plan.id}/{payment_reference}")
    )
    row = AbsDistributionReceiptReview(
        id=review_id,
        plan_id=plan.id,
        payment_reference=payment_reference,
        receipt_reference=body.receipt_reference,
        source_identity=body.source_identity,
        amount_cents=body.amount_cents,
        evidence_sha256=body.evidence_sha256,
        data=review_core,
    )
    s.add(row)
    link_request_resource(
        s, request, action="verify_abs_distribution_receipt",
        resource_type="abs_distribution_plan", resource_id=plan.id,
    )
    link_request_resource(
        s, request, action="verify_abs_distribution_receipt",
        resource_type="abs_distribution_receipt", resource_id=review_id,
    )
    try:
        await s.flush()
    except IntegrityError:
        raise HTTPException(409, "This receipt is already allocated to another distribution payment") from None
    return {"id": row.id, **row.data}


def _build_investor_package_record(
    pool_row: AbsPool,
    rows: list[AbsRemittance],
    allocations: list[AbsCashSourceAllocation],
    distribution_plans: list[AbsDistributionPlan],
    distribution_reviews: list[AbsDistributionReceiptReview],
    distribution_statements: list[AbsDistributionStatement],
) -> dict:
    pool_data = {
        k: v for k, v in pool_row.data.items() if k != "package_cosignatures"
    }
    pool_data["id"] = pool_row.id
    remittances = [{"id": r.id, **r.data} for r in rows]
    distribution_plan_records = [
        {
            "id": plan.id,
            "row_binding": {
                "pool_id": plan.pool_id,
                "remittance_id": plan.remittance_id,
                "revision": plan.revision,
                "supersedes_plan_id": plan.supersedes_plan_id,
            },
            **plan.data,
        }
        for plan in distribution_plans
    ]
    distribution_review_records = [
        {
            "id": review.id,
            "row_binding": {
                "plan_id": review.plan_id,
                "payment_reference": review.payment_reference,
                "receipt_reference": review.receipt_reference,
                "source_identity": review.source_identity,
                "amount_cents": review.amount_cents,
                "evidence_sha256": review.evidence_sha256,
            },
            "plan_id": review.plan_id,
            **review.data,
        }
        for review in distribution_reviews
    ]
    distribution_statement_records = [
        _distribution_statement_payload(statement) for statement in distribution_statements
    ]
    seal_events = [
        (item.get("recorded_at", ""), item.get("recorded_by", ""))
        for item in [*remittances, *distribution_plan_records]
    ]
    seal_events.extend(
        (item.get("verified_at", ""), item.get("verified_by", ""))
        for item in distribution_review_records
    )
    seal_events.extend(
        (item.get("recorded_at", ""), item.get("recorded_by", ""))
        for item in distribution_statement_records
    )
    seal_at, sealed_by = max(seal_events, default=("", pool_data.get("created_by", "")))
    sealed_at = seal_at or pool_data.get("created_at", "")
    scope_deal_ids = sorted(
        member["deal_id"] for member in pool_data.get("members", [])
    )
    entries = []
    for allocation in allocations:
        source = {
            "deal_id": allocation.deal_id,
            "source_type": allocation.source_type,
            "reference": allocation.reference,
        }
        owner = {
            "pool_id": allocation.pool_id,
            "remittance_id": allocation.remittance_id,
            "amount_cents": allocation.amount_cents,
        }
        entries.append(
            {
                "source_sha256": sha256(canonical(source)).hexdigest(),
                "owner_sha256": sha256(canonical(owner)).hexdigest(),
            }
        )
    entries.sort(key=lambda entry: (entry["source_sha256"], entry["owner_sha256"]))
    witness_core = {
        "format": "computecredit-abs-cash-allocation-witness/1",
        "scope_deal_ids": scope_deal_ids,
        "entry_count": len(entries),
        "entries": entries,
    }
    witness = {
        **witness_core,
        "sha256": sha256(canonical(witness_core)).hexdigest(),
    }
    return dict(
        format="computecredit-abs-trustee/4",
        sealed_at=sealed_at,
        sealed_by=sealed_by,
        pool=pool_data,
        remittances=remittances,
        cash_allocation_witness=witness,
        distribution_plans=distribution_plan_records,
        distribution_receipt_reviews=distribution_review_records,
        distribution_statements=distribution_statement_records,
    )


async def _investor_package_allocations(s: AsyncSession, pool_row: AbsPool):
    member_ids = sorted(
        member["deal_id"] for member in (pool_row.data or {}).get("members", [])
    )
    if not member_ids:
        return []
    return list(
        await s.scalars(
            select(AbsCashSourceAllocation)
            .where(AbsCashSourceAllocation.deal_id.in_(member_ids))
            .order_by(
                AbsCashSourceAllocation.deal_id,
                AbsCashSourceAllocation.source_type,
                AbsCashSourceAllocation.reference,
            )
        )
    )


async def _investor_distribution_rows(s: AsyncSession, pool_id: str):
    plans = list(
        await s.scalars(
            select(AbsDistributionPlan)
            .join(AbsRemittance, AbsRemittance.id == AbsDistributionPlan.remittance_id)
            .where(AbsDistributionPlan.pool_id == pool_id)
            .order_by(AbsRemittance.period_index)
        )
    )
    if not plans:
        return [], [], []
    reviews = list(
        await s.scalars(
            select(AbsDistributionReceiptReview)
            .where(AbsDistributionReceiptReview.plan_id.in_([plan.id for plan in plans]))
            .order_by(
                AbsDistributionReceiptReview.plan_id,
                AbsDistributionReceiptReview.payment_reference,
            )
        )
    )
    statements = list(
        await s.scalars(
            select(AbsDistributionStatement)
            .where(AbsDistributionStatement.pool_id == pool_id)
            .order_by(AbsDistributionStatement.remittance_id, AbsDistributionStatement.statement_reference)
        )
    )
    return plans, reviews, statements


@router.get("/investor-package")
async def export_investor_package(
    pool_id: str, request: Request, s: AsyncSession = Depends(db)
):
    """Seal a portable computecredit-abs-trustee/4 package for offline replay."""
    pool_row = await s.get(AbsPool, pool_id)
    if not pool_row:
        raise HTTPException(404, "ABS pool not found")
    rows = list(
        await s.scalars(
            select(AbsRemittance)
            .where(AbsRemittance.pool_id == pool_id)
            .order_by(AbsRemittance.period_index)
        )
    )
    allocations = await _investor_package_allocations(s, pool_row)
    distribution_plans, distribution_reviews, distribution_statements = await _investor_distribution_rows(s, pool_id)
    record = _build_investor_package_record(
        pool_row, rows, allocations, distribution_plans, distribution_reviews,
        distribution_statements,
    )
    from .security.attestation import load_cosignatures, sign_digest

    digest = sha256(canonical(record)).hexdigest()
    link_request_resource(
        s,
        request,
        action="export",
        resource_type="abs_pool",
        resource_id=pool_row.id,
    )
    link_request_resource(
        s,
        request,
        action="export",
        resource_type="abs_investor_package",
        resource_id=f"{pool_row.id}:{digest}",
    )
    trustee_att = await sign_digest(digest, role="trustee")
    stored_cosigns = await load_cosignatures(
        s, "abs_investor_package", pool_row.id, digest
    )
    attestations = [trustee_att, *stored_cosigns]
    distinct_roles = {
        a.get("signer_role") for a in attestations if a.get("signer_role")
    }
    quorum_status = "ATTESTED_FINAL" if len(distinct_roles) >= 2 else "PENDING_COSIGN"
    return dict(
        record=record,
        sha256=digest,
        attestation=trustee_att,
        attestations=attestations,
        quorum_status=quorum_status,
    )


@router.post("/investor-package/cosign")
async def cosign_investor_package(
    pool_id: str,
    body: CosignInvestorPackageRequest,
    request: Request,
    s: AsyncSession = Depends(db),
):
    """Co-sign the current ABS investor package digest to achieve 2-party quorum."""
    from .security.attestation import (
        load_cosignatures,
        production_cosigner_subject_hash,
        save_cosignature,
        sign_digest,
    )

    pool_row = await s.get(AbsPool, pool_id)
    if not pool_row:
        raise HTTPException(404, "ABS pool not found")
    rows = list(
        await s.scalars(
            select(AbsRemittance)
            .where(AbsRemittance.pool_id == pool_id)
            .order_by(AbsRemittance.period_index)
        )
    )
    allocations = await _investor_package_allocations(s, pool_row)
    distribution_plans, distribution_reviews, distribution_statements = await _investor_distribution_rows(s, pool_id)
    record = _build_investor_package_record(
        pool_row, rows, allocations, distribution_plans, distribution_reviews,
        distribution_statements,
    )
    digest = sha256(canonical(record)).hexdigest()
    if body.expected_sha256 != digest:
        raise HTTPException(
            409,
            "Investor package digest mismatch; re-fetch the latest investor package before co-signing",
        )

    stored_cosigns = await load_cosignatures(
        s, "abs_investor_package", pool_row.id, digest
    )
    if any(a.get("signer_role") == body.role for a in stored_cosigns):
        raise HTTPException(
            409, f"Role '{body.role}' has already co-signed this investor package"
        )

    subject_hash = production_cosigner_subject_hash(
        request,
        body.role,
        stored_cosigns,
        original_actor=record.get("sealed_by"),
    )
    cosig = await sign_digest(
        digest, role=body.role, signer_subject_hash=subject_hash
    )
    cosig["signed_at"] = utc().isoformat()
    if body.note is not None:
        cosig["note"] = body.note

    await save_cosignature(
        s,
        "abs_investor_package",
        pool_row.id,
        digest,
        body.role,
        len(stored_cosigns) + 1,
        cosig,
    )
    link_request_resource(
        s,
        request,
        action="cosign_investor_package",
        resource_type="abs_pool",
        resource_id=pool_row.id,
    )
    link_request_resource(
        s,
        request,
        action="cosign_investor_package",
        resource_type="abs_investor_package",
        resource_id=f"{pool_row.id}:{digest}",
    )
    for member in pool_row.data["members"]:
        link_request_resource(
            s,
            request,
            action="cosign_investor_package",
            resource_type="deal",
            resource_id=member["deal_id"],
        )
    stored_cosigns.append(cosig)

    trustee_att = await sign_digest(digest, role="trustee")
    attestations = [trustee_att, *stored_cosigns]
    distinct_roles = {
        a.get("signer_role") for a in attestations if a.get("signer_role")
    }
    quorum_status = "ATTESTED_FINAL" if len(distinct_roles) >= 2 else "PENDING_COSIGN"
    return dict(
        pool_id=pool_row.id,
        sha256=digest,
        quorum_status=quorum_status,
        attestations=attestations,
    )
