"""Monthly ABS Trustee Priority-of-Payments Waterfall, Rapid-Amortization Triggers & Hash-Chained Replay."""

from hashlib import sha256
import base64
import binascii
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
    Case,
    FacilityFile,
    AbsInvestorPackageSnapshot,
    AbsCashExceptionFollowup,
    AbsCashExceptionEvidence,
    AbsCashExceptionEvidenceReview,
    AbsCashSourceAllocation,
    AbsCashCorrection,
    AbsCashCorrectionApplication,
    AbsCashCorrectionAuthorityEvidence,
    AbsCashCorrectionEvidence,
    AbsCashCorrectionReview,
    AbsDistributionPlan,
    AbsDistributionReceiptReview,
    AbsDistributionStatement,
    AbsRemittance,
    CollateralRemark,
    DrawGateSnapshot,
    Event,
    RviReceiptReview,
    RecoveryDisposition,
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
    retroactive_disputes = {}
    correction_applied_cents = {}
    correction_amounts = {}
    correction_application_count = 0
    cash_correction_offset_total = 0

    for idx, r in enumerate(remittances, start=1):
        if r["period_index"] != idx:
            raise ValueError(f"Non-contiguous period_index at {idx}")
        if r["prev_sha256"] != prev_hash:
            raise ValueError(f"Hash chain broken at period {idx}")
        if r["opening_balances"] != expected_balances:
            raise ValueError(f"Opening balances mismatch at period {idx}")

        binding_version = r.get("cash_source_binding_version")
        if binding_version in {1, 2}:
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
                if status == "RECEIPT_DISPUTED_AFTER_ALLOCATION":
                    retroactive_disputes[key] = {
                        "review_event_sha256": exception.get("review_event_sha256"),
                        "prior_remittance_id": exception.get("prior_remittance_id"),
                        "prior_receipt_reference": exception.get("prior_receipt_reference"),
                        "amount_cents": exception.get("prior_amount_cents"),
                    }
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
            if binding_version == 2:
                adjustments = r.get("cash_adjustments")
                if not isinstance(adjustments, list):
                    raise ValueError(f"Cash correction applications are missing at period {idx}")
                available_cash = r["collected_cash_cents"]
                offset_total = 0
                period_corrections = set()
                for item in adjustments:
                    if not isinstance(item, dict):
                        raise ValueError(f"Malformed cash correction application at period {idx}")
                    correction = item.get("correction") or {}
                    review = correction.get("review") or {}
                    application = item.get("application") or {}
                    correction_id = correction.get("id")
                    row_binding = correction.get("row_binding") or {}
                    correction_core = {
                        key: value
                        for key, value in correction.items()
                        if key not in {
                            "id", "row_binding", "review", "application_status",
                            "applied_cents", "outstanding_cents", "application_count",
                            "correction_sha256", "evidence_artifact",
                            "transaction_authority_artifact",
                        }
                    }
                    review_core = {
                        key: value
                        for key, value in review.items()
                        if key not in {"id", "review_sha256"}
                    }
                    application_core = {
                        key: value
                        for key, value in application.items()
                        if key != "application_sha256"
                    }
                    evidence_artifact = correction.get("evidence_artifact") or {}
                    authority_artifact = correction.get("transaction_authority_artifact") or {}
                    has_evidence_artifact = bool(evidence_artifact)
                    evidence_binding_valid = (
                        evidence_artifact.get("status") == "BYTES_RETAINED_AUTHORITY_UNVERIFIED"
                        and evidence_artifact.get("evidence_sha256") == correction.get("basis_evidence_sha256")
                        and evidence_artifact.get("evidence_classification") == correction.get("evidence_classification")
                        and review.get("evidence_sha256") == correction.get("basis_evidence_sha256")
                        and review.get("evidence_status") == "BYTES_RETAINED_AUTHORITY_UNVERIFIED"
                        and review.get("source_authorization_status") == evidence_artifact.get(
                            "source_authorization_status", "SOURCE_AUTHORIZATION_NOT_SUPPLIED"
                        )
                        and review.get("transaction_authority_status") == "REVIEWER_ASSERTED_UNVERIFIED"
                        and (
                            (
                                authority_artifact.get("status") == "BYTES_RETAINED_TRANSACTION_AUTHORITY_UNVERIFIED"
                                and authority_artifact.get("evidence_classification") == correction.get("evidence_classification")
                                and review.get("transaction_authority_evidence_sha256") == authority_artifact.get("evidence_sha256")
                                and review.get("transaction_authority_document_status") == authority_artifact.get("status")
                                and authority_artifact.get("uploaded_by") != review.get("reviewed_by")
                            )
                            or (
                                not authority_artifact
                                and review.get("transaction_authority_evidence_sha256") == correction.get("basis_evidence_sha256")
                            )
                        )
                        and (
                            review.get("decision") != "approve_future_offset"
                            or review.get("transaction_authority_decision") == "permitted_for_future_offset"
                        )
                    )
                    legacy_evidence_binding_valid = (
                        not has_evidence_artifact
                        and correction.get("basis_evidence_status") == "ARTIFACT_BYTES_NOT_SUPPLIED"
                        and review.get("evidence_sha256") is None
                        and review.get("evidence_status") is None
                    )
                    correction_amount = correction.get("amount_cents")
                    applied = application.get("amount_cents")
                    source_key = (
                        correction.get("deal_id"),
                        correction.get("posting_reference"),
                    )
                    allocated = prior_collected_postings.get(source_key)
                    disputed = retroactive_disputes.get(source_key)
                    prior_applied = correction_applied_cents.get(correction_id, 0)
                    remaining = correction_amount - prior_applied if type(correction_amount) is int else 0
                    if (
                        not isinstance(correction_id, str)
                        or correction_id in period_corrections
                        or item.get("id") != application.get("id")
                        or correction.get("format") != "computecredit-abs-cash-correction/1"
                        or correction.get("pool_id") != r.get("pool_id")
                        or row_binding.get("pool_id") != r.get("pool_id")
                        or row_binding.get("amount_cents") != correction_amount
                        or row_binding.get("source_remittance_id") != correction.get("source_remittance_id")
                        or row_binding.get("deal_id") != correction.get("deal_id")
                        or row_binding.get("source_type") != correction.get("source_type")
                        or row_binding.get("source_reference") != correction.get("source_reference")
                        or correction.get("source_type") != "servicing_repay"
                        or correction.get("evidence_classification") not in {
                            "SYNTHETIC_SCENARIO", "REPORTED_UNVERIFIED"
                        }
                        or not (evidence_binding_valid or legacy_evidence_binding_valid)
                        or correction.get("source_remittance_id") != (allocated or {}).get("remittance_id")
                        or correction.get("source_period_index") != (allocated or {}).get("period_index")
                        or correction.get("source_reference") != (allocated or {}).get("receipt_reference")
                        or correction.get("amount_cents") != (allocated or {}).get("amount_cents")
                        or correction.get("dispute_event_sha256") != (disputed or {}).get("review_event_sha256")
                        or correction.get("source_remittance_id") != (disputed or {}).get("prior_remittance_id")
                        or correction.get("source_reference") != (disputed or {}).get("prior_receipt_reference")
                        or correction.get("amount_cents") != (disputed or {}).get("amount_cents")
                        or review.get("decision") != "approve_future_offset"
                        or review.get("correction_id") != correction_id
                        or review.get("correction_sha256") != correction.get("correction_sha256")
                        or correction.get("correction_sha256") != sha256(canonical(correction_core)).hexdigest()
                        or review.get("review_sha256") != sha256(canonical(review_core)).hexdigest()
                        or application.get("correction_id") != correction_id
                        or application.get("correction_sha256") != correction.get("correction_sha256")
                        or application.get("review_id") != review.get("id")
                        or application.get("review_sha256") != review.get("review_sha256")
                        or application.get("pool_id") != r.get("pool_id")
                        or application.get("remittance_id") != r.get("id")
                        or application.get("period_index") != idx
                        or application.get("outstanding_before_cents") != remaining
                        or type(applied) is not int
                        or applied <= 0
                        or applied != min(remaining, available_cash)
                        or application.get("outstanding_after_cents") != remaining - applied
                        or application.get("application_sha256") != sha256(canonical(application_core)).hexdigest()
                    ):
                        raise ValueError(f"Cash correction application binding or review differs at period {idx}")
                    distinct_reviewers = {
                        correction.get("prepared_by"),
                        correction.get("source_receipt_verified_by"),
                        correction.get("dispute_reviewed_by"),
                        review.get("reviewed_by"),
                        authority_artifact.get("uploaded_by"),
                    }
                    expected_reviewer_count = 5 if authority_artifact else 4
                    if None in distinct_reviewers or len(distinct_reviewers) != expected_reviewer_count:
                        raise ValueError(f"Cash correction reviewer separation differs at period {idx}")
                    period_corrections.add(correction_id)
                    correction_applied_cents[correction_id] = prior_applied + applied
                    correction_amounts[correction_id] = correction_amount
                    correction_application_count += 1
                    cash_correction_offset_total += applied
                    available_cash -= applied
                    offset_total += applied
                if (
                    r.get("cash_correction_offset_cents") != offset_total
                    or r.get("cash_available_cents") != available_cash
                    or r["collected_cash_cents"] - offset_total != available_cash
                ):
                    raise ValueError(f"Cash correction offset total differs at period {idx}")
            elif any(key in r for key in ("cash_adjustments", "cash_available_cents", "cash_correction_offset_cents")):
                raise ValueError(f"Unexpected cash correction fields at period {idx}")
        elif binding_version is not None:
            raise ValueError(f"Unknown cash source binding version at period {idx}")
        elif r.get("cash_sources") or r.get("collected_cash_cents", 0) > 0:
            legacy_unbound_source_manifests += 1

        cash_for_waterfall = (
            r["cash_available_cents"] if binding_version == 2 else r["collected_cash_cents"]
        )
        replayed = run_monthly_waterfall(
            opening_balances=r["opening_balances"],
            collected_cash_cents=cash_for_waterfall,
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
        if binding_version in {1, 2}:
            core["cash_source_binding_version"] = binding_version
            core["cash_sources"] = r["cash_sources"]
            if "cash_source_exceptions" in r:
                core["cash_source_exceptions"] = r["cash_source_exceptions"]
            if binding_version == 2:
                core["cash_available_cents"] = r["cash_available_cents"]
                core["cash_correction_offset_cents"] = r["cash_correction_offset_cents"]
                core["cash_adjustments"] = r["cash_adjustments"]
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
        cash_correction_applications_verified=correction_application_count,
        cash_correction_offset_cents=cash_correction_offset_total,
        cash_correction_outstanding_cents=sum(
            amount - correction_applied_cents.get(correction_id, 0)
            for correction_id, amount in correction_amounts.items()
        ),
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
    return verify_remittance_chain(
        pool_row.data, [{"id": row.id, **row.data} for row in rows]
    )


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
                    "prepared_by": (prior_allocation[1].get("recorded_by") if prior_allocation else (effective_review or {}).get("recorded_by")),
                    "evidence_custodian": (prior_allocation[1].get("verified_by") if prior_allocation else (effective_review or {}).get("verified_by")),
                    "reviewed_by": latest_review_event.data.get("verified_by"),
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
                        "prepared_by": receipt.get("recorded_by"),
                        "evidence_custodian": receipt.get("verified_by"),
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

    available_cash_cents = collected_cash_cents
    cash_correction_applications = []
    corrections = list(
        await s.scalars(
            select(AbsCashCorrection)
            .where(AbsCashCorrection.pool_id == pool_id)
            .order_by(AbsCashCorrection.id)
        )
    )
    for correction in corrections:
        if available_cash_cents <= 0:
            break
        review = await s.scalar(
            select(AbsCashCorrectionReview).where(
                AbsCashCorrectionReview.correction_id == correction.id
            )
        )
        if review is None or review.data.get("decision") != "approve_future_offset":
            continue
        evidence = await s.scalar(
            select(AbsCashCorrectionEvidence).where(
                AbsCashCorrectionEvidence.correction_id == correction.id
            )
        )
        authority_evidence = await s.scalar(
            select(AbsCashCorrectionAuthorityEvidence).where(
                AbsCashCorrectionAuthorityEvidence.correction_id == correction.id
            )
        )
        if (
            evidence is None
            or evidence.evidence_sha256 != correction.data.get("basis_evidence_sha256")
            or authority_evidence is None
            or authority_evidence.evidence_sha256
            != review.data.get("transaction_authority_evidence_sha256")
        ):
            continue
        applied_rows = list(
            await s.scalars(
                select(AbsCashCorrectionApplication).where(
                    AbsCashCorrectionApplication.correction_id == correction.id
                )
            )
        )
        outstanding = correction.amount_cents - sum(
            row.amount_cents for row in applied_rows
        )
        if outstanding <= 0:
            continue
        applied_cents = min(available_cash_cents, outstanding)
        remittance_id = str(uuid5(NAMESPACE_URL, f"abs_remit/{pool_id}/{body.period_ref}"))
        application_id = str(
            uuid5(
                NAMESPACE_URL,
                f"abs-cash-correction-application/{correction.id}/{remittance_id}",
            )
        )
        application_core = {
            "format": "computecredit-abs-cash-correction-application/1",
            "id": application_id,
            "correction_id": correction.id,
            "correction_sha256": correction.data["correction_sha256"],
            "review_id": review.id,
            "review_sha256": review.data["review_sha256"],
            "pool_id": pool_id,
            "remittance_id": remittance_id,
            "period_index": period_index,
            "amount_cents": applied_cents,
            "outstanding_before_cents": outstanding,
            "outstanding_after_cents": outstanding - applied_cents,
            "recorded_at": utc().isoformat(),
        }
        application_data = {
            **application_core,
            "application_sha256": sha256(canonical(application_core)).hexdigest(),
        }
        cash_correction_applications.append(
            {
                "id": application_id,
                "correction": _cash_correction_payload(
                    correction, review, evidence=evidence,
                    authority_evidence=authority_evidence,
                ),
                "application": application_data,
            }
        )
        available_cash_cents -= applied_cents

    triggers = await _collect_pool_triggers(s, member_ids, graph_deal_ids)
    wf = run_monthly_waterfall(
        opening_balances=opening_balances,
        collected_cash_cents=available_cash_cents,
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
        cash_available_cents=available_cash_cents,
        cash_correction_offset_cents=collected_cash_cents - available_cash_cents,
        cash_source_binding_version=2,
        cash_sources=cash_sources,
        cash_adjustments=cash_correction_applications,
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
    for item in cash_correction_applications:
        application = item["application"]
        s.add(
            AbsCashCorrectionApplication(
                id=item["id"],
                correction_id=item["correction"]["id"],
                pool_id=pool_id,
                remittance_id=row.id,
                amount_cents=application["amount_cents"],
                data=application,
            )
        )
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


class CashExceptionFollowupRequest(RequestModel):
    exception_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    action: Literal["acknowledge", "request_evidence", "reconciliation_finding"]
    disposition: Literal["keep_open", "internally_reconciled", "seek_correction", "reject_evidence"] | None = None
    decision_reference: str = Field(min_length=1, max_length=200)
    note: str = Field(min_length=1, max_length=2000)
    evidence_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    recovery_case_id: str | None = Field(default=None, min_length=1, max_length=160)
    recovery_facility_file_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")


class CashExceptionEvidenceRequest(RequestModel):
    evidence_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    evidence_classification: Literal["SYNTHETIC_SCENARIO", "REPORTED_UNVERIFIED"]
    media_type: str = Field(min_length=1, max_length=160)
    label: str = Field(min_length=1, max_length=160)
    content_base64: str = Field(min_length=4, max_length=1_398_104)


class CashExceptionEvidenceReviewRequest(RequestModel):
    decision: Literal["accept_for_internal_review", "reject"]
    decision_reference: str = Field(min_length=1, max_length=200)
    reason: str = Field(min_length=1, max_length=1000)


def _is_lower_sha256(value: str) -> bool:
    return len(value) == 64 and all(char in "0123456789abcdef" for char in value)


def _cash_exception_followup_payload(row: AbsCashExceptionFollowup) -> dict:
    return {"id": row.id, **row.data}


async def _store_investor_package_snapshot(
    s: AsyncSession, *, pool_id: str, package_sha256: str, record: dict, recorded_by: str
) -> AbsInvestorPackageSnapshot:
    snapshot_id = str(
        uuid5(NAMESPACE_URL, f"abs-investor-package-snapshot/{pool_id}/{package_sha256}")
    )
    snapshot = await s.get(AbsInvestorPackageSnapshot, snapshot_id)
    if snapshot is not None:
        return snapshot
    snapshot = AbsInvestorPackageSnapshot(
        id=snapshot_id,
        pool_id=pool_id,
        package_sha256=package_sha256,
        recorded_by=recorded_by,
        data={
            "format": "computecredit-abs-investor-package-snapshot/1",
            "pool_id": pool_id,
            "package_sha256": package_sha256,
            "recorded_by": recorded_by,
            "recorded_at": utc().isoformat(),
            "record": record,
        },
    )
    s.add(snapshot)
    try:
        await s.flush()
    except IntegrityError:
        snapshot = await s.scalar(
            select(AbsInvestorPackageSnapshot).where(
                AbsInvestorPackageSnapshot.pool_id == pool_id,
                AbsInvestorPackageSnapshot.package_sha256 == package_sha256,
            )
        )
        if snapshot is None:
            raise HTTPException(409, "A conflicting immutable investor package snapshot was recorded") from None
    return snapshot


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


class CreateCashCorrectionRequest(RequestModel):
    source_remittance_id: str = Field(min_length=1, max_length=36)
    deal_id: str = Field(min_length=1, max_length=36)
    source_type: Literal["servicing_repay"]
    posting_reference: str = Field(min_length=1, max_length=160)
    amount_cents: PositiveCents
    evidence_classification: Literal["SYNTHETIC_SCENARIO", "REPORTED_UNVERIFIED"]
    dispute_event_sha256: str = Field(pattern="^[0-9a-f]{64}$")
    origin_package_sha256: str = Field(pattern="^[0-9a-f]{64}$")
    origin_exception_sha256: str = Field(pattern="^[0-9a-f]{64}$")
    origin_followup_event_sha256: str = Field(pattern="^[0-9a-f]{64}$")
    basis_evidence_sha256: str = Field(pattern="^[0-9a-f]{64}$")
    reason: str = Field(min_length=1, max_length=1000)


class ReviewCashCorrectionRequest(RequestModel):
    decision: Literal["approve_future_offset", "reject"]
    reason: str = Field(min_length=1, max_length=1000)
    transaction_authority_decision: Literal[
        "permitted_for_future_offset", "not_established", "prohibited"
    ]
    transaction_authority_reference: str = Field(min_length=1, max_length=200)
    transaction_authority_evidence_sha256: str = Field(pattern="^[0-9a-f]{64}$")


class CreateCashCorrectionEvidenceRequest(RequestModel):
    evidence_sha256: str = Field(pattern="^[0-9a-f]{64}$")
    evidence_classification: Literal["SYNTHETIC_SCENARIO", "REPORTED_UNVERIFIED"]
    media_type: str = Field(min_length=1, max_length=160)
    label: str = Field(min_length=1, max_length=160)
    content_base64: str = Field(min_length=4, max_length=1_398_104)
    authorization_manifest: dict | None = None


class CreateCashCorrectionAuthorityEvidenceRequest(RequestModel):
    evidence_sha256: str = Field(pattern="^[0-9a-f]{64}$")
    evidence_classification: Literal["SYNTHETIC_SCENARIO", "REPORTED_UNVERIFIED"]
    media_type: str = Field(min_length=1, max_length=160)
    label: str = Field(min_length=1, max_length=160)
    content_base64: str = Field(min_length=4, max_length=1_398_104)


def _cash_correction_payload(
    correction: AbsCashCorrection,
    review: AbsCashCorrectionReview | None = None,
    applications: list[AbsCashCorrectionApplication] | None = None,
    evidence: AbsCashCorrectionEvidence | None = None,
    authority_evidence: AbsCashCorrectionAuthorityEvidence | None = None,
) -> dict:
    applied_cents = sum(item.amount_cents for item in applications or [])
    outstanding_cents = max(0, correction.amount_cents - applied_cents)
    if review is None:
        application_status = "AWAITING_INDEPENDENT_REVIEW"
    elif review.data.get("decision") == "reject":
        application_status = "REVIEW_REJECTED"
    elif outstanding_cents:
        application_status = "APPROVED_AWAITING_FUTURE_CASH"
    else:
        application_status = "FULLY_APPLIED_TO_FUTURE_REMITTANCES"
    return {
        "id": correction.id,
        "row_binding": {
            "pool_id": correction.pool_id,
            "source_remittance_id": correction.source_remittance_id,
            "deal_id": correction.deal_id,
            "source_type": correction.source_type,
            "source_reference": correction.source_reference,
            "amount_cents": correction.amount_cents,
        },
        **correction.data,
        "review": (
            {"id": review.id, **review.data}
            if review is not None
            else None
        ),
        "application_status": application_status,
        "applied_cents": applied_cents,
        "outstanding_cents": outstanding_cents,
        "application_count": len(applications or []),
        "evidence_artifact": (
            {
                "id": evidence.id,
                "evidence_sha256": evidence.evidence_sha256,
                "byte_count": len(evidence.content_bytes),
                "evidence_classification": evidence.evidence_classification,
                "media_type": evidence.media_type,
                "label": evidence.label,
                "uploaded_by": evidence.uploaded_by,
                "recorded_at": evidence.data.get("recorded_at"),
                "status": "BYTES_RETAINED_AUTHORITY_UNVERIFIED",
                "source_authorization_status": evidence.data.get(
                    "source_authorization_status", "SOURCE_AUTHORIZATION_NOT_SUPPLIED"
                ),
                "authorization_manifest": evidence.data.get("authorization_manifest"),
                "authorization_statement_sha256": evidence.data.get(
                    "authorization_statement_sha256"
                ),
            }
            if evidence is not None
            else {
                "evidence_sha256": correction.data.get("basis_evidence_sha256"),
                "status": "ARTIFACT_BYTES_NOT_SUPPLIED",
            }
        ),
        "transaction_authority_artifact": (
            {
                "id": authority_evidence.id,
                "evidence_sha256": authority_evidence.evidence_sha256,
                "byte_count": len(authority_evidence.content_bytes),
                "evidence_classification": authority_evidence.evidence_classification,
                "media_type": authority_evidence.media_type,
                "label": authority_evidence.label,
                "uploaded_by": authority_evidence.uploaded_by,
                "recorded_at": authority_evidence.data.get("recorded_at"),
                "status": "BYTES_RETAINED_TRANSACTION_AUTHORITY_UNVERIFIED",
            }
            if authority_evidence is not None
            else {
                "evidence_sha256": (
                    review.data.get("transaction_authority_evidence_sha256")
                    if review is not None
                    else None
                ),
                "status": "AUTHORITY_DOCUMENT_BYTES_NOT_SUPPLIED",
            }
        ),
    }


@router.get("/cash-corrections")
async def list_cash_corrections(
    pool_id: str,
    s: AsyncSession = Depends(db),
):
    if await s.get(AbsPool, pool_id) is None:
        raise HTTPException(404, "ABS pool not found")
    corrections = list(
        await s.scalars(
            select(AbsCashCorrection)
            .where(AbsCashCorrection.pool_id == pool_id)
            .order_by(AbsCashCorrection.id)
        )
    )
    rows = []
    for correction in corrections:
        review = await s.scalar(
            select(AbsCashCorrectionReview).where(
                AbsCashCorrectionReview.correction_id == correction.id
            )
        )
        applications = list(
            await s.scalars(
                select(AbsCashCorrectionApplication).where(
                    AbsCashCorrectionApplication.correction_id == correction.id
                )
            )
        )
        evidence = await s.scalar(
            select(AbsCashCorrectionEvidence).where(
                AbsCashCorrectionEvidence.correction_id == correction.id
            )
        )
        authority_evidence = await s.scalar(
            select(AbsCashCorrectionAuthorityEvidence).where(
                AbsCashCorrectionAuthorityEvidence.correction_id == correction.id
            )
        )
        rows.append(_cash_correction_payload(
            correction, review, applications, evidence, authority_evidence
        ))
    return rows


@router.post("/cash-corrections", status_code=201)
async def create_cash_correction(
    pool_id: str,
    body: CreateCashCorrectionRequest,
    request: Request,
    s: AsyncSession = Depends(db),
):
    pool = await s.get(AbsPool, pool_id)
    if pool is None:
        raise HTTPException(404, "ABS pool not found")
    member_ids = [member["deal_id"] for member in pool.data["members"]]
    await _authorize_pool_collection_scope(s, member_ids, request)
    prior_remittance = await s.scalar(
        select(AbsRemittance).where(
            AbsRemittance.id == body.source_remittance_id,
            AbsRemittance.pool_id == pool_id,
        )
    )
    if prior_remittance is None:
        raise HTTPException(404, "Prior ABS remittance not found")
    source = next(
        (
            item
            for item in prior_remittance.data.get("cash_sources", [])
            if item.get("deal_id") == body.deal_id
            and item.get("source_type") == body.source_type
            and item.get("posting_reference") == body.posting_reference
        ),
        None,
    )
    if source is None or source.get("amount_cents") != body.amount_cents:
        raise HTTPException(422, "Correction must bind the exact prior allocated cash source")
    dispute_event = await s.scalar(
        select(ServicingReceiptReviewEvent).where(
            ServicingReceiptReviewEvent.deal_id == body.deal_id,
            ServicingReceiptReviewEvent.posting_reference == body.posting_reference,
            ServicingReceiptReviewEvent.event_sha256 == body.dispute_event_sha256,
        )
    )
    if (
        dispute_event is None
        or dispute_event.data.get("action") != "dispute"
        or dispute_event.data.get("status") != "RECEIPT_DISPUTED_NOT_COLLECTIBLE"
    ):
        raise HTTPException(409, "Correction requires the exact recorded receipt dispute event")

    origin_snapshot = await s.scalar(select(AbsInvestorPackageSnapshot).where(
        AbsInvestorPackageSnapshot.pool_id == pool_id,
        AbsInvestorPackageSnapshot.package_sha256 == body.origin_package_sha256,
    ))
    if origin_snapshot is None or sha256(canonical(origin_snapshot.data.get("record") or {})).hexdigest() != body.origin_package_sha256:
        raise HTTPException(409, "Correction origin package snapshot is missing or invalid")
    try:
        from packages.reviewer.verify_abs import verify_cash_exception_followups

        origin_exception = _sealed_exception(origin_snapshot, body.origin_exception_sha256)
        if (
            origin_exception.get("kind") != "SOURCE_CASH_EXCEPTION"
            or origin_exception.get("status") != "RECEIPT_DISPUTED_AFTER_ALLOCATION"
            or origin_exception.get("prior_remittance_id") != body.source_remittance_id
            or origin_exception.get("facility_event_reference") != body.posting_reference
            or origin_exception.get("amount_cents") != body.amount_cents
        ):
            raise HTTPException(409, "Correction origin exception does not match the disputed prior allocation")
        origin_export = await _cash_exception_followup_export(s, origin_snapshot)
        verify_cash_exception_followups(
            origin_snapshot.data["record"], body.origin_package_sha256, origin_export
        )
    except (KeyError, ValueError) as exc:
        raise HTTPException(409, "Correction origin follow-up history is invalid") from exc
    origin_event = await s.scalar(select(AbsCashExceptionFollowup).where(
        AbsCashExceptionFollowup.snapshot_id == origin_snapshot.id,
        AbsCashExceptionFollowup.exception_sha256 == body.origin_exception_sha256,
        AbsCashExceptionFollowup.event_sha256 == body.origin_followup_event_sha256,
    ))
    if (
        origin_event is None
        or origin_event.data.get("action") != "reconciliation_finding"
        or origin_event.data.get("disposition") != "seek_correction"
    ):
        raise HTTPException(409, "Correction requires an independently reviewed seek-correction disposition on the exact origin exception")
    origin_binding = {
        "package_sha256": body.origin_package_sha256,
        "ledger_sha256": origin_snapshot.data["record"]["cash_exception_ledger"]["ledger_sha256"],
        "exception_sha256": body.origin_exception_sha256,
        "exception_kind": origin_exception["kind"],
        "exception_status": origin_exception["status"],
        "followup_event_sha256": origin_event.event_sha256,
        "followup_sequence": origin_event.sequence,
        "decision_reference": origin_event.data["decision_reference"],
    }

    correction_id = str(
        uuid5(
            NAMESPACE_URL,
            f"abs-cash-correction/{pool_id}/{body.deal_id}/{body.source_type}/{source['reference']}",
        )
    )
    existing = await s.get(AbsCashCorrection, correction_id)
    prepared_by = identity(request)
    core = {
        "format": "computecredit-abs-cash-correction/1",
        "pool_id": pool_id,
        "source_remittance_id": prior_remittance.id,
        "source_period_index": prior_remittance.period_index,
        "deal_id": body.deal_id,
        "source_type": body.source_type,
        "posting_reference": body.posting_reference,
        "source_reference": source["reference"],
        "amount_cents": body.amount_cents,
        "evidence_classification": body.evidence_classification,
        "basis_evidence_status": "ARTIFACT_BYTES_NOT_SUPPLIED",
        "dispute_event_sha256": body.dispute_event_sha256,
        "origin_exception_binding": origin_binding,
        "source_receipt_verified_by": source.get("verified_by"),
        "dispute_reviewed_by": dispute_event.data.get("verified_by"),
        "basis_evidence_sha256": body.basis_evidence_sha256,
        "reason": body.reason,
        "prepared_by": prepared_by,
        "recorded_at": utc().isoformat(),
    }
    if existing is not None:
        if any(existing.data.get(key) != value for key, value in core.items() if key != "recorded_at"):
            raise HTTPException(409, "A different correction is already recorded for this receipt")
        review = await s.scalar(
            select(AbsCashCorrectionReview).where(
                AbsCashCorrectionReview.correction_id == existing.id
            )
        )
        evidence = await s.scalar(
            select(AbsCashCorrectionEvidence).where(
                AbsCashCorrectionEvidence.correction_id == existing.id
            )
        )
        authority_evidence = await s.scalar(
            select(AbsCashCorrectionAuthorityEvidence).where(
                AbsCashCorrectionAuthorityEvidence.correction_id == existing.id
            )
        )
        return _cash_correction_payload(
            existing, review, evidence=evidence, authority_evidence=authority_evidence
        )
    core["correction_sha256"] = sha256(canonical(core)).hexdigest()
    correction = AbsCashCorrection(
        id=correction_id,
        pool_id=pool_id,
        source_remittance_id=prior_remittance.id,
        deal_id=body.deal_id,
        source_type=body.source_type,
        source_reference=source["reference"],
        amount_cents=body.amount_cents,
        data=core,
    )
    s.add(correction)
    link_request_resource(
        s, request, action="create_abs_cash_correction",
        resource_type="abs_cash_correction", resource_id=correction_id,
    )
    link_request_resource(
        s, request, action="create_abs_cash_correction",
        resource_type="abs_pool", resource_id=pool_id,
    )
    try:
        await s.flush()
    except IntegrityError:
        raise HTTPException(409, "A conflicting correction was recorded for this receipt") from None
    return _cash_correction_payload(correction)


@router.post("/cash-corrections/{correction_id}/evidence", status_code=201)
async def create_cash_correction_evidence(
    pool_id: str,
    correction_id: str,
    body: CreateCashCorrectionEvidenceRequest,
    request: Request,
    s: AsyncSession = Depends(db),
):
    correction = await s.scalar(
        select(AbsCashCorrection).where(
            AbsCashCorrection.id == correction_id,
            AbsCashCorrection.pool_id == pool_id,
        )
    )
    if correction is None:
        raise HTTPException(404, "ABS cash correction not found")
    pool = await s.get(AbsPool, pool_id)
    if pool is None:
        raise HTTPException(404, "ABS pool not found")
    member_ids = [member["deal_id"] for member in pool.data["members"]]
    await _authorize_pool_collection_scope(s, member_ids, request)
    if body.evidence_classification != correction.data.get("evidence_classification"):
        raise HTTPException(422, "Evidence classification must match the correction proposal")
    if body.evidence_sha256 != correction.data.get("basis_evidence_sha256"):
        raise HTTPException(422, "Evidence digest must match the correction proposal commitment")
    try:
        content_bytes = base64.b64decode(body.content_base64, validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(422, "Evidence content must be valid base64") from None
    if not content_bytes or len(content_bytes) > 1_048_576:
        raise HTTPException(413, "Correction evidence must be between 1 byte and 1 MiB")
    if sha256(content_bytes).hexdigest() != body.evidence_sha256:
        raise HTTPException(422, "Evidence bytes do not match their SHA-256 commitment")
    authorization_statement = None
    authorization_status = "SOURCE_AUTHORIZATION_NOT_SUPPLIED"
    if body.authorization_manifest is not None:
        from packages.servicing.abs_correction_authorization import validate_manifest_binding

        try:
            authorization_statement = validate_manifest_binding(
                body.authorization_manifest,
                pool_id=pool_id,
                correction_id=correction_id,
                evidence_classification=body.evidence_classification,
                evidence_sha256=body.evidence_sha256,
            )
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        authorization_status = "SOURCE_AUTHORIZATION_SIGNATURE_NOT_CHECKED"
    existing = await s.scalar(
        select(AbsCashCorrectionEvidence).where(
            AbsCashCorrectionEvidence.correction_id == correction_id
        )
    )
    if existing is not None:
        if existing.evidence_sha256 != body.evidence_sha256 or existing.content_bytes != content_bytes:
            raise HTTPException(409, "Correction evidence is immutable once recorded")
        if existing.data.get("authorization_manifest") != body.authorization_manifest:
            raise HTTPException(409, "Correction source authorization is immutable once recorded")
        return _cash_correction_payload(correction, evidence=existing)
    review = await s.scalar(
        select(AbsCashCorrectionReview).where(
            AbsCashCorrectionReview.correction_id == correction_id
        )
    )
    if review is not None:
        raise HTTPException(409, "Correction evidence must be recorded before independent review")
    artifact_id = str(uuid5(NAMESPACE_URL, f"abs-cash-correction-evidence/{correction_id}"))
    actor = identity(request)
    recorded_at = utc().isoformat()
    evidence = AbsCashCorrectionEvidence(
        id=artifact_id,
        correction_id=correction_id,
        pool_id=pool_id,
        evidence_sha256=body.evidence_sha256,
        evidence_classification=body.evidence_classification,
        media_type=body.media_type,
        label=body.label,
        content_bytes=content_bytes,
        uploaded_by=actor,
        data={
            "format": "computecredit-abs-cash-correction-evidence/1",
            "correction_id": correction_id,
            "correction_sha256": correction.data["correction_sha256"],
            "evidence_sha256": body.evidence_sha256,
            "byte_count": len(content_bytes),
            "evidence_classification": body.evidence_classification,
            "status": "BYTES_RETAINED_AUTHORITY_UNVERIFIED",
            "source_authorization_status": authorization_status,
            "authorization_manifest": body.authorization_manifest,
            "authorization_statement_sha256": (
                sha256(canonical(authorization_statement)).hexdigest()
                if authorization_statement is not None
                else None
            ),
            "recorded_at": recorded_at,
            "uploaded_by": actor,
        },
    )
    s.add(evidence)
    link_request_resource(
        s, request, action="create_abs_cash_correction_evidence",
        resource_type="abs_cash_correction_evidence", resource_id=artifact_id,
    )
    link_request_resource(
        s, request, action="create_abs_cash_correction_evidence",
        resource_type="abs_cash_correction", resource_id=correction_id,
    )
    try:
        await s.flush()
    except IntegrityError:
        raise HTTPException(409, "A conflicting immutable correction evidence artifact was recorded") from None
    return _cash_correction_payload(correction, evidence=evidence)


@router.get("/cash-corrections/{correction_id}/evidence")
async def get_cash_correction_evidence(
    pool_id: str,
    correction_id: str,
    request: Request,
    s: AsyncSession = Depends(db),
):
    correction = await s.scalar(
        select(AbsCashCorrection).where(
            AbsCashCorrection.id == correction_id,
            AbsCashCorrection.pool_id == pool_id,
        )
    )
    if correction is None:
        raise HTTPException(404, "ABS cash correction not found")
    pool = await s.get(AbsPool, pool_id)
    if pool is None:
        raise HTTPException(404, "ABS pool not found")
    member_ids = [member["deal_id"] for member in pool.data["members"]]
    await _authorize_pool_collection_scope(s, member_ids, request)
    evidence = await s.scalar(
        select(AbsCashCorrectionEvidence).where(
            AbsCashCorrectionEvidence.correction_id == correction_id
        )
    )
    if evidence is None:
        raise HTTPException(404, "Correction evidence bytes have not been supplied")
    link_request_resource(
        s, request, action="read_abs_cash_correction_evidence",
        resource_type="abs_cash_correction_evidence", resource_id=evidence.id,
    )
    return {
        **_cash_correction_payload(correction, evidence=evidence)["evidence_artifact"],
        "content_base64": base64.b64encode(evidence.content_bytes).decode("ascii"),
    }


@router.post("/cash-corrections/{correction_id}/authority-evidence", status_code=201)
async def create_cash_correction_authority_evidence(
    pool_id: str,
    correction_id: str,
    body: CreateCashCorrectionAuthorityEvidenceRequest,
    request: Request,
    s: AsyncSession = Depends(db),
):
    correction = await s.scalar(
        select(AbsCashCorrection).where(
            AbsCashCorrection.id == correction_id,
            AbsCashCorrection.pool_id == pool_id,
        )
    )
    if correction is None:
        raise HTTPException(404, "ABS cash correction not found")
    pool = await s.get(AbsPool, pool_id)
    if pool is None:
        raise HTTPException(404, "ABS pool not found")
    member_ids = [member["deal_id"] for member in pool.data["members"]]
    await _authorize_pool_collection_scope(s, member_ids, request)
    if body.evidence_classification != correction.data.get("evidence_classification"):
        raise HTTPException(422, "Authority document classification must match the correction proposal")
    try:
        content_bytes = base64.b64decode(body.content_base64, validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(422, "Authority document content must be valid base64") from None
    if not content_bytes or len(content_bytes) > 1_048_576:
        raise HTTPException(413, "Authority document must be between 1 byte and 1 MiB")
    if sha256(content_bytes).hexdigest() != body.evidence_sha256:
        raise HTTPException(422, "Authority document bytes do not match their SHA-256 commitment")
    existing = await s.scalar(
        select(AbsCashCorrectionAuthorityEvidence).where(
            AbsCashCorrectionAuthorityEvidence.correction_id == correction_id
        )
    )
    if existing is not None:
        if (
            existing.evidence_sha256 != body.evidence_sha256
            or existing.content_bytes != content_bytes
            or existing.evidence_classification != body.evidence_classification
            or existing.media_type != body.media_type
            or existing.label != body.label
        ):
            raise HTTPException(409, "Transaction-authority document is immutable once recorded")
        return _cash_correction_payload(correction, authority_evidence=existing)
    review = await s.scalar(
        select(AbsCashCorrectionReview).where(
            AbsCashCorrectionReview.correction_id == correction_id
        )
    )
    if review is not None:
        raise HTTPException(409, "Transaction-authority document must be recorded before independent review")
    artifact_id = str(
        uuid5(NAMESPACE_URL, f"abs-cash-correction-authority-evidence/{correction_id}")
    )
    actor = identity(request)
    recorded_at = utc().isoformat()
    evidence = AbsCashCorrectionAuthorityEvidence(
        id=artifact_id,
        correction_id=correction_id,
        pool_id=pool_id,
        evidence_sha256=body.evidence_sha256,
        evidence_classification=body.evidence_classification,
        media_type=body.media_type,
        label=body.label,
        content_bytes=content_bytes,
        uploaded_by=actor,
        data={
            "format": "computecredit-abs-cash-correction-authority-evidence/1",
            "correction_id": correction_id,
            "correction_sha256": correction.data["correction_sha256"],
            "evidence_sha256": body.evidence_sha256,
            "byte_count": len(content_bytes),
            "evidence_classification": body.evidence_classification,
            "status": "BYTES_RETAINED_TRANSACTION_AUTHORITY_UNVERIFIED",
            "recorded_at": recorded_at,
            "uploaded_by": actor,
        },
    )
    s.add(evidence)
    link_request_resource(
        s, request, action="create_abs_cash_correction_authority_evidence",
        resource_type="abs_cash_correction_authority_evidence", resource_id=artifact_id,
    )
    link_request_resource(
        s, request, action="create_abs_cash_correction_authority_evidence",
        resource_type="abs_cash_correction", resource_id=correction_id,
    )
    try:
        await s.flush()
    except IntegrityError:
        raise HTTPException(409, "A conflicting immutable authority document was recorded") from None
    return _cash_correction_payload(correction, authority_evidence=evidence)


@router.get("/cash-corrections/{correction_id}/authority-evidence")
async def get_cash_correction_authority_evidence(
    pool_id: str,
    correction_id: str,
    request: Request,
    s: AsyncSession = Depends(db),
):
    correction = await s.scalar(
        select(AbsCashCorrection).where(
            AbsCashCorrection.id == correction_id,
            AbsCashCorrection.pool_id == pool_id,
        )
    )
    if correction is None:
        raise HTTPException(404, "ABS cash correction not found")
    pool = await s.get(AbsPool, pool_id)
    if pool is None:
        raise HTTPException(404, "ABS pool not found")
    member_ids = [member["deal_id"] for member in pool.data["members"]]
    await _authorize_pool_collection_scope(s, member_ids, request)
    evidence = await s.scalar(
        select(AbsCashCorrectionAuthorityEvidence).where(
            AbsCashCorrectionAuthorityEvidence.correction_id == correction_id
        )
    )
    if evidence is None:
        raise HTTPException(404, "Transaction-authority document bytes have not been supplied")
    link_request_resource(
        s, request, action="read_abs_cash_correction_authority_evidence",
        resource_type="abs_cash_correction_authority_evidence", resource_id=evidence.id,
    )
    return {
        **_cash_correction_payload(correction, authority_evidence=evidence)[
            "transaction_authority_artifact"
        ],
        "content_base64": base64.b64encode(evidence.content_bytes).decode("ascii"),
    }


@router.post("/cash-corrections/{correction_id}/review", status_code=201)
async def review_cash_correction(
    pool_id: str,
    correction_id: str,
    body: ReviewCashCorrectionRequest,
    request: Request,
    s: AsyncSession = Depends(db),
):
    correction = await s.scalar(
        select(AbsCashCorrection).where(
            AbsCashCorrection.id == correction_id,
            AbsCashCorrection.pool_id == pool_id,
        )
    )
    if correction is None:
        raise HTTPException(404, "ABS cash correction not found")
    pool = await s.get(AbsPool, pool_id)
    if pool is None:
        raise HTTPException(404, "ABS pool not found")
    member_ids = [member["deal_id"] for member in pool.data["members"]]
    await _authorize_pool_collection_scope(s, member_ids, request)
    existing = await s.scalar(
        select(AbsCashCorrectionReview).where(
            AbsCashCorrectionReview.correction_id == correction_id
        )
    )
    reviewer = identity(request)
    evidence = await s.scalar(
        select(AbsCashCorrectionEvidence).where(
            AbsCashCorrectionEvidence.correction_id == correction_id
        )
    )
    authority_evidence = await s.scalar(
        select(AbsCashCorrectionAuthorityEvidence).where(
            AbsCashCorrectionAuthorityEvidence.correction_id == correction_id
        )
    )
    excluded_reviewers = {
        correction.data.get("prepared_by"),
        correction.data.get("source_receipt_verified_by"),
        correction.data.get("dispute_reviewed_by"),
        evidence.uploaded_by if evidence is not None else None,
        authority_evidence.uploaded_by if authority_evidence is not None else None,
    }
    if reviewer in excluded_reviewers:
        raise HTTPException(
            403,
            "Correction reviewer must differ from its preparer and receipt reviewers",
        )
    if body.decision == "approve_future_offset" and (
        evidence is None
        or evidence.evidence_sha256 != correction.data.get("basis_evidence_sha256")
        or evidence.evidence_classification != correction.data.get("evidence_classification")
    ):
        raise HTTPException(409, "Correction evidence bytes must be retained before approval")
    if body.decision == "approve_future_offset" and (
        body.transaction_authority_decision != "permitted_for_future_offset"
        or authority_evidence is None
        or body.transaction_authority_evidence_sha256 != authority_evidence.evidence_sha256
        or authority_evidence.evidence_classification != correction.data.get("evidence_classification")
    ):
        raise HTTPException(
            409,
            "Approval requires an independent transaction-authority decision bound to the retained evidence digest",
        )
    if existing is not None:
        if (
            existing.data.get("decision") == body.decision
            and existing.data.get("reason") == body.reason
            and existing.data.get("transaction_authority_decision") == body.transaction_authority_decision
            and existing.data.get("transaction_authority_reference") == body.transaction_authority_reference
            and existing.data.get("transaction_authority_evidence_sha256") == body.transaction_authority_evidence_sha256
            and existing.reviewer == reviewer
        ):
            return _cash_correction_payload(
                correction, existing, evidence=evidence,
                authority_evidence=authority_evidence,
            )
        raise HTTPException(409, "Correction review is already fixed")
    review_id = str(uuid5(NAMESPACE_URL, f"abs-cash-correction-review/{correction_id}"))
    core = {
        "format": "computecredit-abs-cash-correction-review/1",
        "correction_id": correction_id,
        "correction_sha256": correction.data["correction_sha256"],
        "evidence_sha256": evidence.evidence_sha256 if evidence else None,
        "evidence_status": (
            evidence.data.get("status", "BYTES_RETAINED_AUTHORITY_UNVERIFIED")
            if evidence
            else "ARTIFACT_BYTES_NOT_SUPPLIED"
        ),
        "source_authorization_status": (
            evidence.data.get("source_authorization_status", "SOURCE_AUTHORIZATION_NOT_SUPPLIED")
            if evidence
            else "SOURCE_AUTHORIZATION_NOT_SUPPLIED"
        ),
        "transaction_authority_decision": body.transaction_authority_decision,
        "transaction_authority_reference": body.transaction_authority_reference,
        "transaction_authority_evidence_sha256": body.transaction_authority_evidence_sha256,
        "transaction_authority_status": "REVIEWER_ASSERTED_UNVERIFIED",
        "transaction_authority_document_status": (
            authority_evidence.data.get(
                "status", "BYTES_RETAINED_TRANSACTION_AUTHORITY_UNVERIFIED"
            )
            if authority_evidence is not None
            else "AUTHORITY_DOCUMENT_BYTES_NOT_SUPPLIED"
        ),
        "decision": body.decision,
        "reason": body.reason,
        "reviewed_by": reviewer,
        "reviewed_at": utc().isoformat(),
    }
    data = {**core, "review_sha256": sha256(canonical(core)).hexdigest()}
    review = AbsCashCorrectionReview(
        id=review_id,
        correction_id=correction_id,
        reviewer=reviewer,
        data=data,
    )
    s.add(review)
    link_request_resource(
        s, request, action="review_abs_cash_correction",
        resource_type="abs_cash_correction_review", resource_id=review_id,
    )
    link_request_resource(
        s, request, action="review_abs_cash_correction",
        resource_type="abs_cash_correction", resource_id=correction_id,
    )
    try:
        await s.flush()
    except IntegrityError:
        raise HTTPException(409, "A conflicting immutable correction review was recorded") from None
    return _cash_correction_payload(
        correction, review, evidence=evidence,
        authority_evidence=authority_evidence,
    )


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
    cash_corrections: list[dict],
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
    record = dict(
        format="computecredit-abs-trustee/8",
        sealed_at=sealed_at,
        sealed_by=sealed_by,
        pool=pool_data,
        remittances=remittances,
        cash_allocation_witness=witness,
        distribution_plans=distribution_plan_records,
        distribution_receipt_reviews=distribution_review_records,
        distribution_statements=distribution_statement_records,
        cash_corrections=cash_corrections,
    )
    from packages.reviewer.verify_abs import build_cash_correction_lifecycle, build_cash_exception_ledger

    record["cash_correction_lifecycle"] = build_cash_correction_lifecycle(record)

    record["cash_exception_ledger"] = build_cash_exception_ledger(
        record,
        package_sha256=sha256(canonical(record)).hexdigest(),
    )
    return record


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


async def _investor_cash_corrections(s: AsyncSession, pool_id: str):
    corrections = list(
        await s.scalars(
            select(AbsCashCorrection)
            .where(AbsCashCorrection.pool_id == pool_id)
            .order_by(AbsCashCorrection.id)
        )
    )
    results = []
    for correction in corrections:
        review = await s.scalar(
            select(AbsCashCorrectionReview).where(
                AbsCashCorrectionReview.correction_id == correction.id
            )
        )
        applications = list(
            await s.scalars(
                select(AbsCashCorrectionApplication)
                .where(AbsCashCorrectionApplication.correction_id == correction.id)
                .order_by(AbsCashCorrectionApplication.id)
            )
        )
        evidence = await s.scalar(
            select(AbsCashCorrectionEvidence).where(
                AbsCashCorrectionEvidence.correction_id == correction.id
            )
        )
        authority_evidence = await s.scalar(
            select(AbsCashCorrectionAuthorityEvidence).where(
                AbsCashCorrectionAuthorityEvidence.correction_id == correction.id
            )
        )
        results.append(
            _cash_correction_payload(
                correction, review, applications, evidence, authority_evidence
            )
        )
    return results


@router.get("/investor-package")
async def export_investor_package(
    pool_id: str, request: Request, s: AsyncSession = Depends(db)
):
    """Seal a portable computecredit-abs-trustee/8 package for offline replay."""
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
    cash_corrections = await _investor_cash_corrections(s, pool_id)
    record = _build_investor_package_record(
        pool_row, rows, allocations, distribution_plans, distribution_reviews,
        distribution_statements, cash_corrections,
    )
    from .security.attestation import load_cosignatures, sign_digest

    digest = sha256(canonical(record)).hexdigest()
    snapshot = await _store_investor_package_snapshot(
        s, pool_id=pool_row.id, package_sha256=digest, record=record,
        recorded_by=identity(request),
    )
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
    link_request_resource(
        s, request, action="export_abs_investor_package_snapshot",
        resource_type="abs_investor_package_snapshot", resource_id=snapshot.id,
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


def _exception_followup_events_payload(snapshot, rows):
    current = {}
    for row in rows:
        current[row.exception_sha256] = row.data
    return {
        "package_sha256": snapshot.package_sha256,
        "events": [_cash_exception_followup_payload(row) for row in rows],
        "current_status_by_exception": {
            digest: event["status"] for digest, event in current.items()
        },
        "scope": "INTERNAL_OPERATOR_FOLLOW_UP_ONLY; DOES_NOT_ESTABLISH_SOURCE_SETTLEMENT_LEGAL_EFFECT_OR_INSTITUTIONAL_ACCEPTANCE",
    }


def _sealed_exception(snapshot, exception_sha256: str) -> dict:
    record = snapshot.data.get("record") or {}
    ledger = record.get("cash_exception_ledger") or {}
    try:
        from packages.reviewer.verify_abs import verify_cash_exception_ledger

        verify_cash_exception_ledger(ledger)
    except ValueError as exc:
        raise HTTPException(409, "Stored cash exception ledger is invalid") from exc
    exception = next(
        (row for row in ledger.get("entries", []) if row.get("exception_sha256") == exception_sha256),
        None,
    )
    if exception is None:
        raise HTTPException(404, "Cash exception row is not in the sealed package")
    return exception


def _exception_evidence_payload(evidence: AbsCashExceptionEvidence, review=None, *, include_bytes=False):
    result = {
        "id": evidence.id,
        **evidence.data,
        "custody_review": (review.data if review else None),
    }
    if include_bytes:
        result["content_base64"] = base64.b64encode(evidence.content_bytes).decode("ascii")
    return result


async def _cash_exception_followup_export(s: AsyncSession, snapshot: AbsInvestorPackageSnapshot) -> dict:
    rows = list(await s.scalars(
        select(AbsCashExceptionFollowup)
        .where(AbsCashExceptionFollowup.snapshot_id == snapshot.id)
        .order_by(AbsCashExceptionFollowup.exception_sha256, AbsCashExceptionFollowup.sequence)
    ))
    payload = _exception_followup_events_payload(snapshot, rows)
    evidence_rows = list(await s.scalars(
        select(AbsCashExceptionEvidence)
        .where(AbsCashExceptionEvidence.snapshot_id == snapshot.id)
        .order_by(AbsCashExceptionEvidence.exception_sha256, AbsCashExceptionEvidence.evidence_sha256)
    ))
    custody = []
    for evidence in evidence_rows:
        review = await s.scalar(select(AbsCashExceptionEvidenceReview).where(
            AbsCashExceptionEvidenceReview.evidence_id == evidence.id
        ))
        custody.append(_exception_evidence_payload(evidence, review, include_bytes=True))
    payload["evidence_custody"] = custody
    payload["package_record"] = snapshot.data["record"]
    return payload


@router.get("/cash-exception-ledger/{package_sha256}/follow-ups")
async def list_cash_exception_followups(
    pool_id: str,
    package_sha256: str,
    request: Request,
    s: AsyncSession = Depends(db),
):
    if len(package_sha256) != 64 or any(char not in "0123456789abcdef" for char in package_sha256):
        raise HTTPException(422, "Package digest must be lowercase SHA-256")
    pool = await s.get(AbsPool, pool_id)
    if pool is None:
        raise HTTPException(404, "ABS pool not found")
    await _authorize_pool_collection_scope(
        s, [member["deal_id"] for member in pool.data["members"]], request
    )
    snapshot = await s.scalar(
        select(AbsInvestorPackageSnapshot).where(
            AbsInvestorPackageSnapshot.pool_id == pool_id,
            AbsInvestorPackageSnapshot.package_sha256 == package_sha256,
        )
    )
    if snapshot is None:
        raise HTTPException(404, "Investor package snapshot not found")
    if sha256(canonical(snapshot.data.get("record") or {})).hexdigest() != package_sha256:
        raise HTTPException(409, "Stored investor package snapshot digest differs")
    try:
        from packages.reviewer.verify_abs import verify_cash_exception_ledger, verify_cash_exception_followups

        verify_cash_exception_ledger(snapshot.data["record"]["cash_exception_ledger"])
    except (KeyError, ValueError) as exc:
        raise HTTPException(409, "Stored cash exception follow-up history is invalid") from exc
    link_request_resource(
        s, request, action="read_cash_exception_followups",
        resource_type="abs_investor_package_snapshot", resource_id=snapshot.id,
    )
    payload = await _cash_exception_followup_export(s, snapshot)
    try:
        verify_cash_exception_followups(snapshot.data["record"], package_sha256, payload)
    except (KeyError, ValueError) as exc:
        raise HTTPException(409, "Stored exception evidence custody history is invalid") from exc
    return payload


@router.post("/cash-exception-ledger/{package_sha256}/follow-ups", status_code=201)
async def record_cash_exception_followup(
    pool_id: str,
    package_sha256: str,
    body: CashExceptionFollowupRequest,
    request: Request,
    s: AsyncSession = Depends(db),
):
    if len(package_sha256) != 64 or any(char not in "0123456789abcdef" for char in package_sha256):
        raise HTTPException(422, "Package digest must be lowercase SHA-256")
    pool = await s.get(AbsPool, pool_id)
    if pool is None:
        raise HTTPException(404, "ABS pool not found")
    await _authorize_pool_collection_scope(
        s, [member["deal_id"] for member in pool.data["members"]], request
    )
    snapshot = await s.scalar(
        select(AbsInvestorPackageSnapshot).where(
            AbsInvestorPackageSnapshot.pool_id == pool_id,
            AbsInvestorPackageSnapshot.package_sha256 == package_sha256,
        )
    )
    if snapshot is None:
        raise HTTPException(404, "Investor package snapshot not found")
    record = snapshot.data.get("record") or {}
    if sha256(canonical(record)).hexdigest() != package_sha256:
        raise HTTPException(409, "Stored investor package snapshot digest differs")
    ledger = record.get("cash_exception_ledger") or {}
    try:
        from packages.reviewer.verify_abs import verify_cash_exception_ledger

        verify_cash_exception_ledger(ledger)
    except ValueError as exc:
        raise HTTPException(409, "Stored cash exception ledger is invalid") from exc
    exception = next(
        (item for item in ledger.get("entries", []) if item.get("exception_sha256") == body.exception_sha256),
        None,
    )
    if exception is None:
        raise HTTPException(404, "Cash exception row is not in the sealed package")
    if (body.action == "reconciliation_finding") != (body.disposition is not None):
        raise HTTPException(422, "A reconciliation finding requires exactly one explicit exception disposition")
    if body.disposition in {"internally_reconciled", "seek_correction", "reject_evidence"} and not body.evidence_sha256:
        raise HTTPException(422, "This exception disposition requires cited evidence")
    if bool(body.recovery_case_id) != bool(body.recovery_facility_file_sha256):
        raise HTTPException(422, "Recovery linkage requires both a case ID and its sealed facility-file digest")
    recovery_case_binding = None
    if body.recovery_case_id:
        if (
            body.action != "reconciliation_finding"
            or not exception.get("deal_id")
            or exception.get("kind") != "CASH_RECEIPT_ARTIFACT"
        ):
            raise HTTPException(409, "Recovery linkage requires a facility-specific exception finding")
        if body.recovery_case_id == "":
            raise HTTPException(422, "Recovery case ID is invalid")
        recovery_case = await s.get(Case, body.recovery_case_id)
        if recovery_case is None or recovery_case.deal_id != exception.get("deal_id"):
            raise HTTPException(409, "Recovery case must belong to the exception's facility")
        recovery_disposition = await s.scalar(select(RecoveryDisposition).where(
            RecoveryDisposition.case_id == recovery_case.id
        ))
        if recovery_disposition is None:
            raise HTTPException(409, "Recovery linkage requires a recorded collateral disposition")
        facility_files = list(await s.scalars(select(FacilityFile).where(
            FacilityFile.deal_id == recovery_case.deal_id
        )))
        facility_file = next((item for item in facility_files
                              if item.data.get("sha256") == body.recovery_facility_file_sha256), None)
        if facility_file is None:
            raise HTTPException(409, "Recovery linkage facility file was not found for this facility")
        facility_record = facility_file.data.get("record") or {}
        if sha256(canonical(facility_record)).hexdigest() != body.recovery_facility_file_sha256:
            raise HTTPException(409, "Recovery linkage facility-file digest differs")
        case_record = next((item for item in facility_record.get("recovery", [])
                            if item.get("case_id") == recovery_case.id), None)
        if case_record is None or case_record.get("disposition", {}).get("source_sha256") != recovery_disposition.data.get("source_sha256"):
            raise HTTPException(409, "Sealed facility file does not contain this recovery disposition")
        receipt_review_event = None
        recovery_events = list(await s.scalars(select(Event).where(Event.case_id == recovery_case.id)))
        for recovery_event in recovery_events:
            if recovery_event.data.get("action") == "recovery proceeds receipt reviewed":
                receipt_review_event = recovery_event.data.get("receipt_review")
                break
        if receipt_review_event is None or (
            receipt_review_event.get("receipt_reference") != exception.get("source_reference")
            or receipt_review_event.get("evidence_sha256") != exception.get("evidence_sha256")
            or receipt_review_event.get("amount_cents") != exception.get("amount_cents")
            or receipt_review_event.get("amount_cents") != (recovery_disposition.data.get("command") or {}).get("proceeds_cents")
            or receipt_review_event.get("disposition_reference") != recovery_disposition.reference
            or receipt_review_event.get("status") != "REVIEWER_ATTESTATION_RECORDED"
        ):
            raise HTTPException(409, "Recovery receipt review must match the exact ABS exception and disposition")
        recovery_case_binding = {
            "facility_file_sha256": body.recovery_facility_file_sha256,
            "deal_id": recovery_case.deal_id,
            "case_id": recovery_case.id,
            "case_sha256": sha256(canonical(case_record)).hexdigest(),
            "disposition_id": recovery_disposition.id,
            "disposition_reference": recovery_disposition.reference,
            "disposition_sha256": sha256(canonical(recovery_disposition.data)).hexdigest(),
            "disposition_source_sha256": recovery_disposition.data.get("source_sha256"),
            "proceeds_cents": (recovery_disposition.data.get("command") or {}).get("proceeds_cents"),
            "proceeds_status": recovery_disposition.data.get("proceeds_status"),
            "receipt_reference": receipt_review_event["receipt_reference"],
            "receipt_evidence_sha256": receipt_review_event["evidence_sha256"],
            "receipt_review_sha256": sha256(canonical(receipt_review_event)).hexdigest(),
            "receipt_status": receipt_review_event["status"],
            "receipt_amount_cents": receipt_review_event["amount_cents"],
        }
    reviewer = identity(request)
    if reviewer in {
        exception.get("prepared_by"), exception.get("evidence_custodian"), exception.get("reviewed_by")
    }:
        raise HTTPException(403, "Follow-up reviewer must differ from the preparer and evidence custodian")
    evidence_review_sha256 = None
    if body.evidence_sha256:
        evidence_record = await s.scalar(select(AbsCashExceptionEvidence).where(
            AbsCashExceptionEvidence.snapshot_id == snapshot.id,
            AbsCashExceptionEvidence.exception_sha256 == body.exception_sha256,
            AbsCashExceptionEvidence.evidence_sha256 == body.evidence_sha256,
        ))
        evidence_review = await s.scalar(select(AbsCashExceptionEvidenceReview).where(
            AbsCashExceptionEvidenceReview.evidence_id == evidence_record.id
        )) if evidence_record else None
        expected_evidence_decision = "reject" if body.disposition == "reject_evidence" else "accept_for_internal_review"
        if evidence_record is None or evidence_review is None or evidence_review.data.get("decision") != expected_evidence_decision:
            raise HTTPException(409, "Cited evidence must have the independent custody decision required by this disposition")
        if reviewer in {evidence_record.uploaded_by, evidence_review.reviewer}:
            raise HTTPException(403, "Follow-up reviewer must differ from the cited evidence custodian and custody reviewer")
        evidence_review_sha256 = evidence_review.data.get("review_sha256")
    existing_reference = await s.scalar(
        select(AbsCashExceptionFollowup).where(
            AbsCashExceptionFollowup.snapshot_id == snapshot.id,
            AbsCashExceptionFollowup.exception_sha256 == body.exception_sha256,
            AbsCashExceptionFollowup.decision_reference == body.decision_reference,
        )
    )
    if existing_reference is not None:
        prior = existing_reference.data
        if (
            prior.get("action") == body.action
            and prior.get("note") == body.note
            and prior.get("evidence_sha256") == body.evidence_sha256
            and prior.get("disposition") == body.disposition
            and prior.get("recovery_case_binding") == recovery_case_binding
            and prior.get("reviewer") == reviewer
        ):
            return _cash_exception_followup_payload(existing_reference)
        raise HTTPException(409, "Decision reference is already bound to a different immutable follow-up")
    rows = list(await s.scalars(
        select(AbsCashExceptionFollowup)
        .where(
            AbsCashExceptionFollowup.snapshot_id == snapshot.id,
            AbsCashExceptionFollowup.exception_sha256 == body.exception_sha256,
        )
        .order_by(AbsCashExceptionFollowup.sequence)
    ))
    try:
        from packages.reviewer.verify_abs import verify_cash_exception_followups

        custody_rows = list(await s.scalars(select(AbsCashExceptionEvidence).where(
            AbsCashExceptionEvidence.snapshot_id == snapshot.id
        ).order_by(AbsCashExceptionEvidence.exception_sha256, AbsCashExceptionEvidence.evidence_sha256)))
        custody = []
        for custody_row in custody_rows:
            custody_review = await s.scalar(select(AbsCashExceptionEvidenceReview).where(
                AbsCashExceptionEvidenceReview.evidence_id == custody_row.id
            ))
            custody.append(_exception_evidence_payload(custody_row, custody_review, include_bytes=True))
        verify_cash_exception_followups(
            record, package_sha256,
            {"package_sha256": package_sha256,
             "events": [_cash_exception_followup_payload(row) for row in rows],
             "evidence_custody": custody},
        )
    except ValueError as exc:
        raise HTTPException(409, "Stored exception follow-up history is invalid") from exc
    sequence = len(rows) + 1
    previous_sha256 = rows[-1].event_sha256 if rows else None
    status = {
        "acknowledge": "ACKNOWLEDGED_INTERNAL_UNVERIFIED",
        "request_evidence": "EVIDENCE_REQUEST_RECORDED",
        "reconciliation_finding": "RECONCILIATION_FINDING_RECORDED",
    }[body.action]
    if body.disposition:
        status = {
            "keep_open": "DISPOSITION_RETAINED_OPEN",
            "internally_reconciled": "DISPOSITION_RECONCILED_INTERNAL",
            "seek_correction": "DISPOSITION_CORRECTION_REQUESTED",
            "reject_evidence": "DISPOSITION_EVIDENCE_REJECTED_INTERNAL",
        }[body.disposition]
    core = {
        "format": "computecredit-abs-cash-exception-followup/1",
        "package_sha256": package_sha256,
        "ledger_sha256": ledger.get("ledger_sha256"),
        "exception_sha256": body.exception_sha256,
        "exception_kind": exception.get("kind"),
        "original_exception_status": exception.get("status"),
        "sequence": sequence,
        "previous_event_sha256": previous_sha256,
        "action": body.action,
        "disposition": body.disposition,
        "recovery_case_binding": recovery_case_binding,
        "status": status,
        "decision_reference": body.decision_reference,
        "note": body.note,
        "evidence_sha256": body.evidence_sha256,
        "evidence_status": (
            "CITED_BYTES_REJECTED_AT_CUSTODY" if body.evidence_sha256 and body.disposition == "reject_evidence"
            else "CITED_BYTES_AND_CUSTODY_REVIEWED_INTERNAL" if body.evidence_sha256
            else "NO_EVIDENCE_CITED"
        ),
        "evidence_custody_review_sha256": evidence_review_sha256,
        "reviewer": reviewer,
        "recorded_at": utc().isoformat(),
        "source_settlement_status": "UNVERIFIED",
        "legal_effect_status": "UNVERIFIED",
        "institutional_acceptance_status": "UNVERIFIED",
    }
    event_sha256 = sha256(canonical(core)).hexdigest()
    event_id = str(uuid5(
        NAMESPACE_URL,
        f"abs-cash-exception-followup/{snapshot.id}/{body.exception_sha256}/{sequence}",
    ))
    event = AbsCashExceptionFollowup(
        id=event_id,
        snapshot_id=snapshot.id,
        pool_id=pool_id,
        exception_sha256=body.exception_sha256,
        sequence=sequence,
        decision_reference=body.decision_reference,
        previous_event_sha256=previous_sha256,
        event_sha256=event_sha256,
        action=body.action,
        reviewer=reviewer,
        evidence_sha256=body.evidence_sha256,
        data={**core, "event_sha256": event_sha256},
    )
    s.add(event)
    link_request_resource(
        s, request, action="record_cash_exception_followup",
        resource_type="abs_cash_exception_followup", resource_id=event_id,
    )
    link_request_resource(
        s, request, action="record_cash_exception_followup",
        resource_type="abs_investor_package_snapshot", resource_id=snapshot.id,
    )
    if recovery_case_binding:
        link_request_resource(
            s, request, action="record_cash_exception_followup",
            resource_type="recovery_case", resource_id=recovery_case_binding["case_id"],
        )
        link_request_resource(
            s, request, action="record_cash_exception_followup",
            resource_type="facility_file", resource_id=facility_file.id,
        )
    try:
        await s.flush()
    except IntegrityError:
        raise HTTPException(409, "A conflicting immutable exception follow-up was recorded") from None
    return _cash_exception_followup_payload(event)


@router.post("/cash-exception-ledger/{package_sha256}/follow-ups/{exception_sha256}/evidence", status_code=201)
async def retain_cash_exception_evidence(
    pool_id: str,
    package_sha256: str,
    exception_sha256: str,
    body: CashExceptionEvidenceRequest,
    request: Request,
    s: AsyncSession = Depends(db),
):
    if not _is_lower_sha256(package_sha256) or not _is_lower_sha256(exception_sha256):
        raise HTTPException(422, "Package and exception digests must be lowercase SHA-256")
    pool = await s.get(AbsPool, pool_id)
    if pool is None:
        raise HTTPException(404, "ABS pool not found")
    await _authorize_pool_collection_scope(s, [member["deal_id"] for member in pool.data["members"]], request)
    snapshot = await s.scalar(select(AbsInvestorPackageSnapshot).where(
        AbsInvestorPackageSnapshot.pool_id == pool_id,
        AbsInvestorPackageSnapshot.package_sha256 == package_sha256,
    ))
    if snapshot is None:
        raise HTTPException(404, "Investor package snapshot not found")
    if sha256(canonical(snapshot.data.get("record") or {})).hexdigest() != package_sha256:
        raise HTTPException(409, "Stored investor package snapshot digest differs")
    exception = _sealed_exception(snapshot, exception_sha256)
    try:
        content = base64.b64decode(body.content_base64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(422, "Evidence content must be valid base64") from exc
    if not content or len(content) > 1024 * 1024:
        raise HTTPException(413, "Exception evidence must contain 1 byte to 1 MiB")
    if sha256(content).hexdigest() != body.evidence_sha256:
        raise HTTPException(422, "Exception evidence bytes differ from the declared digest")
    uploader = identity(request)
    existing = await s.scalar(select(AbsCashExceptionEvidence).where(
        AbsCashExceptionEvidence.snapshot_id == snapshot.id,
        AbsCashExceptionEvidence.exception_sha256 == exception_sha256,
        AbsCashExceptionEvidence.evidence_sha256 == body.evidence_sha256,
    ))
    if existing:
        if existing.content_bytes != content or existing.uploaded_by != uploader:
            raise HTTPException(409, "Evidence digest is already bound to different immutable custody data")
        review = await s.scalar(select(AbsCashExceptionEvidenceReview).where(
            AbsCashExceptionEvidenceReview.evidence_id == existing.id
        ))
        return _exception_evidence_payload(existing, review)
    core = {
        "format": "computecredit-abs-cash-exception-evidence/1",
        "package_sha256": package_sha256,
        "ledger_sha256": snapshot.data["record"]["cash_exception_ledger"]["ledger_sha256"],
        "exception_sha256": exception_sha256,
        "exception_kind": exception["kind"],
        "evidence_sha256": body.evidence_sha256,
        "byte_count": len(content),
        "evidence_classification": body.evidence_classification,
        "media_type": body.media_type,
        "label": body.label,
        "uploaded_by": uploader,
        "recorded_at": utc().isoformat(),
        "source_authority_status": "UNVERIFIED",
        "legal_effect_status": "UNVERIFIED",
        "institutional_acceptance_status": "UNVERIFIED",
    }
    artifact_manifest_sha256 = sha256(canonical(core)).hexdigest()
    evidence = AbsCashExceptionEvidence(
        id=str(uuid5(NAMESPACE_URL, f"abs-cash-exception-evidence/{snapshot.id}/{exception_sha256}/{body.evidence_sha256}")),
        snapshot_id=snapshot.id,
        pool_id=pool_id,
        exception_sha256=exception_sha256,
        evidence_sha256=body.evidence_sha256,
        evidence_classification=body.evidence_classification,
        media_type=body.media_type,
        label=body.label,
        content_bytes=content,
        uploaded_by=uploader,
        data={**core, "artifact_manifest_sha256": artifact_manifest_sha256},
    )
    s.add(evidence)
    link_request_resource(s, request, action="upload_cash_exception_evidence", resource_type="abs_cash_exception_evidence", resource_id=evidence.id)
    link_request_resource(s, request, action="upload_cash_exception_evidence", resource_type="abs_investor_package_snapshot", resource_id=snapshot.id)
    try:
        await s.flush()
    except IntegrityError:
        raise HTTPException(409, "Conflicting immutable exception evidence was retained") from None
    return _exception_evidence_payload(evidence)


@router.get("/cash-exception-ledger/{package_sha256}/follow-ups/{exception_sha256}/evidence/{evidence_sha256}")
async def retrieve_cash_exception_evidence(
    pool_id: str,
    package_sha256: str,
    exception_sha256: str,
    evidence_sha256: str,
    request: Request,
    s: AsyncSession = Depends(db),
):
    pool = await s.get(AbsPool, pool_id)
    if pool is None:
        raise HTTPException(404, "ABS pool not found")
    await _authorize_pool_collection_scope(s, [member["deal_id"] for member in pool.data["members"]], request)
    evidence = await s.scalar(select(AbsCashExceptionEvidence).join(
        AbsInvestorPackageSnapshot, AbsInvestorPackageSnapshot.id == AbsCashExceptionEvidence.snapshot_id
    ).where(
        AbsInvestorPackageSnapshot.pool_id == pool_id,
        AbsInvestorPackageSnapshot.package_sha256 == package_sha256,
        AbsCashExceptionEvidence.exception_sha256 == exception_sha256,
        AbsCashExceptionEvidence.evidence_sha256 == evidence_sha256,
    ))
    if evidence is None:
        raise HTTPException(404, "Retained exception evidence not found")
    snapshot = await s.get(AbsInvestorPackageSnapshot, evidence.snapshot_id)
    if sha256(canonical(snapshot.data.get("record") or {})).hexdigest() != package_sha256:
        raise HTTPException(409, "Stored investor package snapshot digest differs")
    review = await s.scalar(select(AbsCashExceptionEvidenceReview).where(
        AbsCashExceptionEvidenceReview.evidence_id == evidence.id
    ))
    link_request_resource(s, request, action="read_cash_exception_evidence", resource_type="abs_cash_exception_evidence", resource_id=evidence.id)
    return _exception_evidence_payload(evidence, review, include_bytes=True)


@router.post("/cash-exception-ledger/{package_sha256}/follow-ups/{exception_sha256}/evidence/{evidence_sha256}/review", status_code=201)
async def review_cash_exception_evidence(
    pool_id: str,
    package_sha256: str,
    exception_sha256: str,
    evidence_sha256: str,
    body: CashExceptionEvidenceReviewRequest,
    request: Request,
    s: AsyncSession = Depends(db),
):
    if not _is_lower_sha256(package_sha256) or not _is_lower_sha256(exception_sha256) or not _is_lower_sha256(evidence_sha256):
        raise HTTPException(422, "Package, exception, and evidence digests must be lowercase SHA-256")
    pool = await s.get(AbsPool, pool_id)
    if pool is None:
        raise HTTPException(404, "ABS pool not found")
    await _authorize_pool_collection_scope(s, [member["deal_id"] for member in pool.data["members"]], request)
    snapshot = await s.scalar(select(AbsInvestorPackageSnapshot).where(
        AbsInvestorPackageSnapshot.pool_id == pool_id,
        AbsInvestorPackageSnapshot.package_sha256 == package_sha256,
    ))
    if snapshot is None or sha256(canonical(snapshot.data.get("record") or {})).hexdigest() != package_sha256:
        raise HTTPException(404, "Valid investor package snapshot not found")
    exception = _sealed_exception(snapshot, exception_sha256)
    evidence = await s.scalar(select(AbsCashExceptionEvidence).where(
        AbsCashExceptionEvidence.snapshot_id == snapshot.id,
        AbsCashExceptionEvidence.exception_sha256 == exception_sha256,
        AbsCashExceptionEvidence.evidence_sha256 == evidence_sha256,
    ))
    if evidence is None:
        raise HTTPException(404, "Retained exception evidence not found")
    if sha256(evidence.content_bytes).hexdigest() != evidence_sha256:
        raise HTTPException(409, "Retained exception evidence digest differs")
    reviewer = identity(request)
    if reviewer in {evidence.uploaded_by, exception.get("prepared_by"), exception.get("evidence_custodian"), exception.get("reviewed_by")}:
        raise HTTPException(403, "Custody reviewer must differ from evidence uploader and known exception actors")
    existing = await s.scalar(select(AbsCashExceptionEvidenceReview).where(
        AbsCashExceptionEvidenceReview.evidence_id == evidence.id
    ))
    if existing:
        if existing.data.get("decision_reference") == body.decision_reference and existing.reviewer == reviewer and existing.data.get("decision") == body.decision and existing.data.get("reason") == body.reason:
            return {"id": existing.id, **existing.data}
        raise HTTPException(409, "An immutable custody decision already exists for this evidence")
    core = {
        "format": "computecredit-abs-cash-exception-evidence-review/1",
        "package_sha256": package_sha256,
        "ledger_sha256": snapshot.data["record"]["cash_exception_ledger"]["ledger_sha256"],
        "exception_sha256": exception_sha256,
        "evidence_sha256": evidence_sha256,
        "artifact_manifest_sha256": evidence.data["artifact_manifest_sha256"],
        "evidence_uploader": evidence.uploaded_by,
        "reviewer": reviewer,
        "decision": body.decision,
        "status": "CUSTODY_REVIEW_ACCEPTED_INTERNAL" if body.decision == "accept_for_internal_review" else "CUSTODY_REVIEW_REJECTED_INTERNAL",
        "decision_reference": body.decision_reference,
        "reason": body.reason,
        "recorded_at": utc().isoformat(),
        "source_authority_status": "UNVERIFIED",
        "legal_effect_status": "UNVERIFIED",
        "institutional_acceptance_status": "UNVERIFIED",
    }
    review_sha256 = sha256(canonical(core)).hexdigest()
    review = AbsCashExceptionEvidenceReview(
        id=str(uuid5(NAMESPACE_URL, f"abs-cash-exception-evidence-review/{evidence.id}")),
        evidence_id=evidence.id,
        snapshot_id=snapshot.id,
        exception_sha256=exception_sha256,
        reviewer=reviewer,
        data={**core, "review_sha256": review_sha256},
    )
    s.add(review)
    link_request_resource(s, request, action="review_cash_exception_evidence", resource_type="abs_cash_exception_evidence", resource_id=evidence.id)
    try:
        await s.flush()
    except IntegrityError:
        raise HTTPException(409, "Conflicting immutable custody decision was recorded") from None
    return {"id": review.id, **review.data}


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
    cash_corrections = await _investor_cash_corrections(s, pool_id)
    record = _build_investor_package_record(
        pool_row, rows, allocations, distribution_plans, distribution_reviews,
        distribution_statements, cash_corrections,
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
