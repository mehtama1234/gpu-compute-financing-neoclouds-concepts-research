"""Offline verifier for sealed computecredit-abs-trustee investor packages.

Without an independent trust bundle, the CLI reports structural integrity but
does not claim signer trust. Supply one with --trusted-public-keys to verify it.
"""

import hashlib
import base64
import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from apps.api.abs_trustee import (
    CASH_SOURCE_RECEIPT_STATUSES,
    DISTRIBUTION_COMPONENT_FIELDS,
    verify_remittance_chain,
)
from apps.api.draws import canonical
from apps.api.securitization import verify_abs_pool
from packages.servicing.convert_feed import file_sha256
from packages.reviewer.strict_json import loads as strict_json_loads
from packages.reviewer.abs_distribution_statement import (
    parse_distribution_statement,
    reconcile_distribution_statement,
    summarize_distribution_evidence,
)


def check_cash_receipt_artifacts(pkg: dict, supplied_artifacts=None) -> list[dict]:
    supplied = supplied_artifacts or {}
    referenced = []
    for remit in pkg.get("record", {}).get("remittances", []):
        for source in remit.get("cash_sources") or []:
            digest = source.get("evidence_sha256")
            if isinstance(digest, str):
                referenced.append((remit.get("period_index"), source, digest))
    known_digests = {
        digest
        for _, _, digest in referenced
        if len(digest) == 64 and all(c in "0123456789abcdef" for c in digest)
    }
    if set(supplied) - known_digests:
        raise ValueError("A supplied cash receipt is not referenced by this package")
    checks = []
    for period_index, source, digest in referenced:
        if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            continue
        status = "CASH_RECEIPT_ARTIFACT_NOT_SUPPLIED"
        if digest in supplied:
            if file_sha256(supplied[digest]) != digest:
                raise ValueError("Cash receipt artifact digest differs")
            status = "ARTIFACT_DIGEST_MATCHED_UNVERIFIED"
        checks.append(
            {
                "period_index": period_index,
                "deal_id": source.get("deal_id"),
                "source_type": source.get("source_type"),
                "reference": source.get("reference"),
                "sha256": digest,
                "status": status,
                "scope": "ARTIFACT_BYTES_ONLY; SOURCE_AUTHORITY_AND_SETTLEMENT_NOT_VERIFIED",
            }
        )
    return checks


def check_distribution_receipt_artifacts(
    pkg: dict, supplied_artifacts: dict[str, object] | None = None
) -> list[dict]:
    supplied = supplied_artifacts or {}
    reviews = pkg.get("record", {}).get("distribution_receipt_reviews", [])
    referenced = [(review, review.get("evidence_sha256")) for review in reviews]
    known = {digest for _, digest in referenced if _is_sha256(digest)}
    if set(supplied) - known:
        raise ValueError("A supplied distribution receipt is not referenced by this package")
    checks = []
    for review, digest in referenced:
        if not _is_sha256(digest):
            continue
        status = "DISTRIBUTION_RECEIPT_ARTIFACT_NOT_SUPPLIED"
        if digest in supplied:
            if file_sha256(supplied[digest]) != digest:
                raise ValueError("Distribution receipt artifact digest differs")
            status = "ARTIFACT_DIGEST_MATCHED_UNVERIFIED"
        checks.append(
            {
                "payment_reference": review.get("payment_reference"),
                "receipt_reference": review.get("receipt_reference"),
                "source_identity": review.get("source_identity"),
                "amount_cents": review.get("amount_cents"),
                "sha256": digest,
                "status": status,
                "scope": "ARTIFACT_BYTES_ONLY; SOURCE_AUTHORITY_AND_SETTLEMENT_NOT_VERIFIED",
            }
        )
    return checks


def verify_cash_allocation_witness(record: dict) -> dict:
    """Check signer-bound pseudonymous allocation commitments against this pool's sources.

    The witness is an exported database snapshot. Its signature binds the export, but
    completeness of the database query still depends on the exporter's controls.
    """
    witness = record.get("cash_allocation_witness")
    if not isinstance(witness, dict):
        raise ValueError("ABS v2 package is missing its cash allocation witness")
    core = {key: value for key, value in witness.items() if key != "sha256"}
    if witness.get("format") != "computecredit-abs-cash-allocation-witness/1":
        raise ValueError("Unknown ABS cash allocation witness format")
    if witness.get("sha256") != hashlib.sha256(canonical(core)).hexdigest():
        raise ValueError("ABS cash allocation witness digest differs")
    pool = record.get("pool") or {}
    scope = sorted(member["deal_id"] for member in pool.get("members", []))
    scope_set = set(scope)
    if witness.get("scope_deal_ids") != scope:
        raise ValueError("ABS cash allocation witness scope differs from pool membership")
    entries = witness.get("entries")
    if not isinstance(entries, list) or witness.get("entry_count") != len(entries):
        raise ValueError("ABS cash allocation witness entry count differs")
    by_source = {}
    for entry in entries:
        source_hash = entry.get("source_sha256") if isinstance(entry, dict) else None
        owner_hash = entry.get("owner_sha256") if isinstance(entry, dict) else None
        if not all(
            isinstance(value, str)
            and len(value) == 64
            and all(char in "0123456789abcdef" for char in value)
            for value in (source_hash, owner_hash)
        ):
            raise ValueError("Malformed ABS cash allocation witness entry")
        if source_hash in by_source:
            raise ValueError("Duplicate source in ABS cash allocation witness")
        by_source[source_hash] = owner_hash
    if entries != sorted(entries, key=lambda item: (item["source_sha256"], item["owner_sha256"])):
        raise ValueError("ABS cash allocation witness entries are not canonically ordered")

    pool_id = pool.get("id")
    own_sources = 0
    for remit in record.get("remittances", []):
        remit_id = remit.get("id")
        if not isinstance(remit_id, str) or not remit_id:
            raise ValueError("ABS v2 remittance is missing its allocation identity")
        for source in remit.get("cash_sources") or []:
            if source.get("deal_id") not in scope_set:
                raise ValueError("ABS cash source is outside the committed pool scope")
            identity = {
                "deal_id": source["deal_id"],
                "source_type": source["source_type"],
                "reference": source["reference"],
            }
            source_hash = hashlib.sha256(canonical(identity)).hexdigest()
            owner = {
                "pool_id": pool_id,
                "remittance_id": remit_id,
                "amount_cents": source["amount_cents"],
            }
            owner_hash = hashlib.sha256(canonical(owner)).hexdigest()
            if by_source.get(source_hash) != owner_hash:
                raise ValueError(
                    "ABS cash source is missing or misallocated in global witness "
                    f"(source={source_hash}, expected_owner={owner_hash}, "
                    f"witness_owner={by_source.get(source_hash)})"
                )
            own_sources += 1
    return {"entries_verified": len(entries), "pool_sources_verified": own_sources}


def verify_distribution_plans(record: dict) -> dict:
    """Reconcile planned ABS cash-out components and independent receipt reviews."""
    plans = record.get("distribution_plans", [])
    reviews = record.get("distribution_receipt_reviews", [])
    if not isinstance(plans, list) or not isinstance(reviews, list):
        raise ValueError("ABS distribution records must be lists")
    remittances = {item.get("id"): item for item in record.get("remittances", [])}
    pool_id = (record.get("pool") or {}).get("id")
    plans_by_id = {}
    plans_by_remittance = {}
    payments_by_plan = {}
    plan_timestamps = {}
    for plan in plans:
        if not isinstance(plan, dict):
            raise ValueError("Malformed ABS distribution plan")
        plan_id = plan.get("id")
        remittance_id = plan.get("remittance_id")
        remittance = remittances.get(remittance_id)
        if (
            not isinstance(plan_id, str)
            or not plan_id
            or plan_id in plans_by_id
            or remittance is None
        ):
            raise ValueError("ABS distribution plan does not link to a package remittance")
        if plan.get("pool_id") != pool_id or plan.get("period_index") != remittance.get("period_index") or plan.get("period_ref") != remittance.get("period_ref"):
            raise ValueError("ABS distribution plan pool or period link differs")
        if type(plan.get("revision")) is not int or plan["revision"] <= 0:
            raise ValueError("ABS distribution plan revision is invalid")
        if plan.get("row_binding") != {
            "pool_id": pool_id,
            "remittance_id": remittance_id,
            "revision": plan["revision"],
            "supersedes_plan_id": plan.get("supersedes_plan_id"),
        }:
            raise ValueError("ABS distribution plan row binding differs")
        core = {
            key: value
            for key, value in plan.items()
            if key not in {"id", "row_binding", "plan_sha256"}
        }
        if plan.get("plan_sha256") != hashlib.sha256(canonical(core)).hexdigest():
            raise ValueError("ABS distribution plan digest differs")
        if not isinstance(plan.get("plan_reference"), str) or not plan["plan_reference"] or not isinstance(plan.get("recorded_by"), str) or not plan["recorded_by"]:
            raise ValueError("ABS distribution plan is missing its reference or preparer")
        try:
            plan_timestamp = datetime.fromisoformat(plan["recorded_at"].replace("Z", "+00:00"))
        except (KeyError, AttributeError, ValueError):
            raise ValueError("ABS distribution plan timestamp is invalid") from None
        if plan_timestamp.tzinfo is None:
            raise ValueError("ABS distribution plan timestamp must include a timezone")
        plan_timestamps[plan_id] = plan_timestamp
        payments = plan.get("payments")
        if not isinstance(payments, list) or not payments:
            raise ValueError("ABS distribution plan has no payments")
        expected = {
            component: (remittance.get("waterfall") or {}).get(field, 0)
            for component, field in DISTRIBUTION_COMPONENT_FIELDS.items()
            if (remittance.get("waterfall") or {}).get(field, 0) > 0
        }
        planned = {}
        payment_refs = set()
        for payment in payments:
            if not isinstance(payment, dict):
                raise ValueError("Malformed ABS distribution payment")
            payment_ref = payment.get("payment_reference")
            component = payment.get("component")
            amount = payment.get("amount_cents")
            if (
                not isinstance(payment_ref, str)
                or not payment_ref
                or payment_ref in payment_refs
                or component not in DISTRIBUTION_COMPONENT_FIELDS
                or type(amount) is not int
                or amount <= 0
                or not isinstance(payment.get("beneficiary_reference"), str)
                or not payment["beneficiary_reference"]
            ):
                raise ValueError("Invalid or duplicate ABS distribution payment")
            payment_refs.add(payment_ref)
            planned[component] = planned.get(component, 0) + amount
        if planned != expected:
            raise ValueError("ABS distribution plan does not reconcile to waterfall obligations")
        plans_by_id[plan_id] = plan
        payments_by_plan[plan_id] = {p["payment_reference"]: p for p in payments}
        plans_by_remittance.setdefault(remittance_id, []).append(plan)

    superseded_ids = set()
    current_plans = {}
    for remittance_id, revisions in plans_by_remittance.items():
        revisions.sort(key=lambda item: item["revision"])
        for index, plan in enumerate(revisions, start=1):
            expected_parent = revisions[index - 2]["id"] if index > 1 else None
            if plan["revision"] != index or plan.get("supersedes_plan_id") != expected_parent:
                raise ValueError("ABS distribution plan revision chain is broken")
            if index < len(revisions):
                superseded_ids.add(plan["id"])
        current_plans[remittance_id] = revisions[-1]

    planned_cents = {}
    planned_payments = 0
    for current in current_plans.values():
        payments = current["payments"]
        planned_payments += len(payments)
        for payment in payments:
            component = payment["component"]
            planned_cents[component] = planned_cents.get(component, 0) + payment["amount_cents"]
    unplanned_obligations = {}
    payable_remittance_ids = set()
    for remittance_id, remittance in remittances.items():
        waterfall = remittance.get("waterfall") or {}
        for component, field in DISTRIBUTION_COMPONENT_FIELDS.items():
            amount = waterfall.get(field, 0)
            if type(amount) is int and amount > 0:
                payable_remittance_ids.add(remittance_id)
                if remittance_id not in current_plans:
                    unplanned_obligations[component] = (
                        unplanned_obligations.get(component, 0) + amount
                    )

    review_keys = set()
    receipt_keys = set()
    reviewed_cents = 0
    for review in reviews:
        if not isinstance(review, dict):
            raise ValueError("Malformed ABS distribution receipt review")
        key = (review.get("plan_id"), review.get("payment_reference"))
        if key in review_keys:
            raise ValueError("Duplicate ABS distribution receipt review")
        review_keys.add(key)
        plan = plans_by_id.get(key[0])
        payment = payments_by_plan.get(key[0], {}).get(key[1])
        if plan is None or payment is None:
            raise ValueError("ABS receipt review does not link to a planned payment")
        plan_timestamp = plan_timestamps[plan["id"]]
        if plan["id"] in superseded_ids:
            raise ValueError("A superseded ABS distribution plan has a receipt review")
        if (
            review.get("status") != "REVIEWER_ATTESTATION_RECORDED"
            or review.get("plan_sha256") != plan.get("plan_sha256")
            or review.get("plan_prepared_by") != plan.get("recorded_by")
            or review.get("verified_by") == plan.get("recorded_by")
            or review.get("recorded_by") != review.get("verified_by")
            or type(review.get("amount_cents")) is not int
            or review["amount_cents"] <= 0
            or review.get("amount_cents") != payment.get("amount_cents")
            or review.get("beneficiary_reference") != payment.get("beneficiary_reference")
            or review.get("component") != payment.get("component")
        ):
            raise ValueError("ABS distribution receipt review differs from its plan or lacks reviewer separation")
        if review.get("row_binding") != {
            "plan_id": review.get("plan_id"),
            "payment_reference": review.get("payment_reference"),
            "receipt_reference": review.get("receipt_reference"),
            "source_identity": review.get("source_identity"),
            "amount_cents": review.get("amount_cents"),
            "evidence_sha256": review.get("evidence_sha256"),
        }:
            raise ValueError("ABS distribution receipt database binding differs")
        required_text = ("receipt_reference", "source_identity", "source_authority", "settled_at", "verified_at", "verified_by")
        if any(not isinstance(review.get(field), str) or not review[field] for field in required_text):
            raise ValueError("ABS distribution receipt review is missing source or review metadata")
        for field in ("settled_at", "verified_at"):
            try:
                timestamp = datetime.fromisoformat(review[field].replace("Z", "+00:00"))
            except ValueError:
                raise ValueError("ABS distribution receipt review has an invalid timestamp") from None
            if timestamp.tzinfo is None:
                raise ValueError("ABS distribution receipt review timestamps must include a timezone")
            if timestamp < plan_timestamp:
                raise ValueError(
                    "ABS distribution receipt review predates its plan: "
                    f"payment={review.get('payment_reference')}; "
                    f"field={field}; review={timestamp.isoformat()}; "
                    f"plan={plan_timestamp.isoformat()}"
                )
        settled_timestamp = datetime.fromisoformat(review["settled_at"].replace("Z", "+00:00"))
        verified_timestamp = datetime.fromisoformat(review["verified_at"].replace("Z", "+00:00"))
        if verified_timestamp < settled_timestamp:
            raise ValueError("ABS distribution receipt review predates its claimed settlement")
        digest = review.get("evidence_sha256")
        if not _is_sha256(digest):
            raise ValueError("ABS distribution receipt evidence digest is invalid")
        receipt_key = (review["source_identity"], review["receipt_reference"])
        if receipt_key in receipt_keys:
            raise ValueError("ABS distribution receipt is reused")
        receipt_keys.add(receipt_key)
        reviewed_cents += review["amount_cents"]

    return {
        "plans_verified": len(plans),
        "superseded_plans": len(superseded_ids),
        "current_plans": len(current_plans),
        "remittances_without_plan": len(payable_remittance_ids - current_plans.keys()),
        "unplanned_obligations_cents_by_component": unplanned_obligations,
        "plan_coverage_status": (
            "ALL_REMITTANCES_HAVE_DISTRIBUTION_PLANS"
            if payable_remittance_ids == current_plans.keys()
            else "REMITTANCES_WITHOUT_DISTRIBUTION_PLAN"
        ),
        "payments_planned": planned_payments,
        "payments_with_receipt_review": len(review_keys),
        "payments_awaiting_receipt_review": planned_payments - len(review_keys),
        "planned_cents_by_component": planned_cents,
        "receipt_reviewed_cents": reviewed_cents,
        "receipt_review_status": (
            "ALL_PLANNED_PAYMENTS_REVIEWED_UNVERIFIED"
            if planned_payments and planned_payments == len(review_keys)
            else "PARTIAL_OR_NO_RECEIPT_REVIEWS"
        ),
        "scope": "PLAN_AND_REVIEW_LINKAGE_ONLY; RECEIPT_BYTES_AND_SETTLEMENT_NOT_ESTABLISHED",
    }


def verify_distribution_statements(record: dict) -> dict:
    statements = record.get("distribution_statements", [])
    plans = {item.get("id"): item for item in record.get("distribution_plans", [])}
    remittances = {item.get("id"): item for item in record.get("remittances", [])}
    if not isinstance(statements, list):
        raise ValueError("ABS distribution statements must be a list")
    ids = set()
    references = set()
    matched_cents = exception_cents = 0
    exception_count = 0
    for statement in statements:
        if not isinstance(statement, dict):
            raise ValueError("Malformed ABS distribution statement")
        statement_id = statement.get("id")
        plan = plans.get(statement.get("plan_id"))
        remittance = remittances.get(statement.get("remittance_id"))
        binding = statement.get("row_binding") or {}
        if not isinstance(statement_id, str) or not statement_id or statement_id in ids or plan is None or remittance is None:
            raise ValueError("ABS distribution statement does not link to a package plan")
        ids.add(statement_id)
        reference_key = (statement.get("remittance_id"), statement.get("statement_reference"))
        if reference_key in references:
            raise ValueError("Duplicate ABS distribution statement reference")
        references.add(reference_key)
        if statement.get("plan_id") != plan.get("id") or statement.get("plan_sha256") != plan.get("plan_sha256"):
            raise ValueError("ABS distribution statement plan digest binding differs")
        if (
            statement.get("remittance_id") != (plan.get("row_binding") or {}).get("remittance_id")
            or statement.get("period_index") != remittance.get("period_index")
            or statement.get("period_ref") != remittance.get("period_ref")
        ):
            raise ValueError("ABS distribution statement remittance binding differs")
        if statement.get("row_binding") != {
            "pool_id": statement.get("pool_id"),
            "remittance_id": statement.get("remittance_id"),
            "plan_id": statement.get("plan_id"),
            "statement_reference": statement.get("statement_reference"),
        }:
            raise ValueError("ABS distribution statement database binding differs")
        if statement.get("pool_id") != (record.get("pool") or {}).get("id"):
            raise ValueError("ABS distribution statement pool differs")
        core = {
            key: value for key, value in statement.items()
            if key not in {"id", "row_binding", "statement_record_sha256"}
        }
        if statement.get("statement_record_sha256") != hashlib.sha256(canonical(core)).hexdigest():
            raise ValueError("ABS distribution statement record digest differs")
        for field in ("statement_reference", "source_identity", "source_authority", "recorded_by", "recorded_at"):
            if not isinstance(statement.get(field), str) or not statement[field]:
                raise ValueError("ABS distribution statement is missing source metadata")
        if not _is_sha256(statement.get("source_sha256")) or statement.get("format") != "computecredit-abs-distribution-statement/1":
            raise ValueError("ABS distribution statement source format or digest is invalid")
        reconciliation = statement.get("reconciliation")
        if not isinstance(reconciliation, dict):
            raise ValueError("ABS distribution statement reconciliation is malformed")
        expected = reconcile_distribution_statement(plan, [
            {key: line.get(key) for key in ("line_reference", "payment_reference", "beneficiary_reference", "amount_cents", "posted_at")}
            for line in reconciliation.get("lines", [])
            if line.get("status") != "MISSING_FROM_STATEMENT"
        ])
        if expected != reconciliation:
            raise ValueError("ABS distribution statement reconciliation differs from its immutable plan")
        matched_cents += reconciliation["matched_statement_cents"]
        exception_cents += reconciliation["exception_cents"]
        exception_count += sum(
            count for status, count in reconciliation["status_counts"].items()
            if status != "MATCHED_UNVERIFIED"
        )
    return {
        "statements_verified": len(statements),
        "matched_statement_cents": matched_cents,
        "exception_cents": exception_cents,
        "exception_count": exception_count,
        "source_status": "RECONCILIATION_REPLAYED; SOURCE_AUTHORITY_AND_SETTLEMENT_UNVERIFIED",
    }


def check_distribution_statement_artifacts(
    pkg: dict, supplied_artifacts: dict[str, object] | None = None
) -> list[dict]:
    supplied = supplied_artifacts or {}
    record = pkg.get("record", {})
    statements = record.get("distribution_statements", [])
    known = {item.get("source_sha256") for item in statements if _is_sha256(item.get("source_sha256"))}
    if set(supplied) - known:
        raise ValueError("A supplied distribution statement artifact is not referenced by this package")
    plans = {item.get("id"): item for item in record.get("distribution_plans", [])}
    checks = []
    for statement in statements:
        digest = statement["source_sha256"]
        status = "DISTRIBUTION_STATEMENT_ARTIFACT_NOT_SUPPLIED"
        if digest in supplied:
            path = supplied[digest]
            if file_sha256(path) != digest:
                raise ValueError("Distribution statement artifact digest differs")
            try:
                lines = parse_distribution_statement(Path(path).read_text(encoding="utf-8"))
                replay = reconcile_distribution_statement(plans[statement["plan_id"]], lines)
            except (OSError, UnicodeDecodeError, ValueError) as exc:
                raise ValueError(f"Distribution statement artifact cannot be replayed: {exc}") from exc
            if replay != statement.get("reconciliation"):
                raise ValueError("Distribution statement bytes differ from the recorded reconciliation")
            status = "ARTIFACT_DIGEST_AND_RECONCILIATION_MATCHED_UNVERIFIED"
        checks.append({
            "statement_reference": statement.get("statement_reference"),
            "source_identity": statement.get("source_identity"),
            "sha256": digest,
            "status": status,
            "scope": "BYTES_AND_DECLARED_ROW_RECONCILIATION_ONLY; SOURCE_AUTHORITY_AND_SETTLEMENT_NOT_ESTABLISHED",
        })
    return checks


def build_cash_exception_ledger(
    record: dict,
    *,
    package_sha256: str,
    cash_receipt_checks: list[dict] | None = None,
    correction_evidence_checks: list[dict] | None = None,
    authority_document_checks: list[dict] | None = None,
    distribution_receipt_checks: list[dict] | None = None,
    distribution_statement_checks: list[dict] | None = None,
    cross_component_cash_links: dict | None = None,
) -> dict:
    """Build a deterministic cent bridge and separately hashed unresolved exceptions."""
    if not _is_sha256(package_sha256):
        raise ValueError("Cash exception ledger requires the sealed package digest")
    def by_digest(items):
        return {item.get("sha256"): item for item in items or []}

    cash_checks = by_digest(cash_receipt_checks)
    basis_checks = by_digest(correction_evidence_checks)
    authority_checks = by_digest(authority_document_checks)
    payout_checks = by_digest(distribution_receipt_checks)
    statement_checks = by_digest(distribution_statement_checks)
    reviews = {(r.get("plan_id"), r.get("payment_reference")): r for r in record.get("distribution_receipt_reviews", [])}
    plans = {p.get("id"): p for p in record.get("distribution_plans", [])}
    statements_by_remit = {}
    for statement in record.get("distribution_statements", []):
        statements_by_remit.setdefault(statement.get("remittance_id"), []).append(statement)
    entries = []

    def add(kind, status, *, amount_cents=None, **fields):
        row = {"kind": kind, "status": status, "amount_cents": amount_cents, **fields}
        entries.append({**row, "exception_sha256": hashlib.sha256(canonical(row)).hexdigest()})

    periods = []
    for remit in record.get("remittances", []):
        remit_id = remit.get("id")
        period_index = remit.get("period_index")
        collected = remit.get("collected_cash_cents", 0)
        offset = remit.get("cash_correction_offset_cents", 0)
        available = remit.get("cash_available_cents", collected)
        waterfall = remit.get("waterfall") or {}
        distributed = remit.get("total_distributed_cents", 0)
        reserve = waterfall.get("trapped_reserve_cents", 0)
        values = (collected, offset, available, distributed, reserve)
        if any(type(value) is not int or value < 0 for value in values):
            raise ValueError("Cash exception ledger encountered invalid cents")
        if collected - offset != available or available != distributed + reserve:
            raise ValueError("Cash exception ledger cents do not conserve")
        applications = remit.get("cash_adjustments") or []
        if sum((item.get("application") or {}).get("amount_cents", 0) for item in applications) != offset:
            raise ValueError("Cash exception ledger offsets differ from applications")
        remit_plans = [p for p in plans.values() if p.get("row_binding", {}).get("remittance_id") == remit_id]
        planned = sum(pay.get("amount_cents", 0) for p in remit_plans for pay in p.get("payments", []))
        reviewed = sum(
            review.get("amount_cents", 0)
            for p in remit_plans for pay in p.get("payments", [])
            if (review := reviews.get((p.get("id"), pay.get("payment_reference")))) is not None
        )
        periods.append({
            "remittance_id": remit_id, "period_index": period_index,
            "period_ref": remit.get("period_ref"), "source_cash_cents": collected,
            "correction_offset_cents": offset, "cash_available_to_waterfall_cents": available,
            "waterfall_distributed_cents": distributed, "trapped_reserve_cents": reserve,
            "payout_planned_cents": planned, "payout_reviewed_cents": reviewed,
            "payout_awaiting_review_cents": planned - reviewed,
            "cash_conservation_status": "RECONCILED_UNVERIFIED",
        })
        for item in remit.get("cash_source_exceptions") or []:
            add("SOURCE_CASH_EXCEPTION", item.get("status", "UNCLASSIFIED"),
                amount_cents=item.get("amount_cents"), remittance_id=remit_id,
                period_index=period_index, deal_id=item.get("deal_id"),
                source_reference=item.get("receipt_reference"),
                facility_event_reference=item.get("posting_reference"),
                evidence_sha256=item.get("review_event_sha256"),
                prior_remittance_id=item.get("prior_remittance_id"),
                prepared_by=item.get("prepared_by"),
                evidence_custodian=item.get("evidence_custodian"),
                reviewed_by=item.get("reviewed_by"))
        for source in remit.get("cash_sources") or []:
            digest = source.get("evidence_sha256")
            status = cash_checks.get(digest, {}).get("status", "CASH_RECEIPT_ARTIFACT_NOT_SUPPLIED")
            if status != "ARTIFACT_DIGEST_MATCHED_UNVERIFIED":
                add("CASH_RECEIPT_ARTIFACT", status, amount_cents=source.get("amount_cents"),
                    remittance_id=remit_id, period_index=period_index,
                    deal_id=source.get("deal_id"), source_reference=source.get("reference"), evidence_sha256=digest,
                    prepared_by=source.get("recorded_by"), evidence_custodian=source.get("verified_by"),
                    reviewed_by=source.get("receipt_verified_by"))
        for item in applications:
            correction = item.get("correction") or {}
            application = item.get("application") or {}
            review = correction.get("review") or {}
            add("CORRECTION_APPLICATION", "APPLIED_INTERNAL_OFFSET_UNVERIFIED",
                amount_cents=application.get("amount_cents"), remittance_id=remit_id,
                period_index=period_index, correction_id=correction.get("id"),
                correction_sha256=correction.get("correction_sha256"),
                application_sha256=application.get("application_sha256"),
                origin_exception_binding=correction.get("origin_exception_binding"),
                source_receipt_reference=correction.get("source_reference"),
                basis_evidence_sha256=correction.get("basis_evidence_sha256"),
                transaction_authority_evidence_sha256=review.get("transaction_authority_evidence_sha256"))
        for plan in remit_plans:
            for payment in plan.get("payments", []):
                if (plan.get("id"), payment.get("payment_reference")) not in reviews:
                    add("INVESTOR_PAYOUT_RECEIPT_REVIEW", "AWAITING_RECEIPT_REVIEW",
                        amount_cents=payment.get("amount_cents"), remittance_id=remit_id,
                        period_index=period_index, plan_id=plan.get("id"),
                        payment_reference=payment.get("payment_reference"),
                        plan_sha256=plan.get("plan_sha256"), prepared_by=plan.get("recorded_by"))
        planned_by_component = {}
        for plan in remit_plans:
            for payment in plan.get("payments", []):
                component = payment.get("component")
                planned_by_component[component] = planned_by_component.get(component, 0) + payment.get("amount_cents", 0)
        for component, field in DISTRIBUTION_COMPONENT_FIELDS.items():
            payable = (remit.get("waterfall") or {}).get(field, 0)
            if payable > planned_by_component.get(component, 0):
                add("INVESTOR_PAYOUT_PLAN", "PAYABLE_COMPONENT_NOT_FULLY_PLANNED",
                    amount_cents=payable - planned_by_component.get(component, 0),
                    remittance_id=remit_id, period_index=period_index, component=component)
        for statement in statements_by_remit.get(remit_id, []):
            for line in (statement.get("reconciliation") or {}).get("lines", []):
                if line.get("status") != "MATCHED_UNVERIFIED":
                    add("PAYOUT_STATEMENT_EXCEPTION", line.get("status", "UNCLASSIFIED"),
                        amount_cents=line.get("amount_cents"), remittance_id=remit_id,
                        period_index=period_index, statement_id=statement.get("id"),
                        statement_reference=statement.get("statement_reference"),
                        statement_sha256=statement.get("source_sha256"),
                        payment_reference=line.get("payment_reference"), line_reference=line.get("line_reference"),
                        prepared_by=statement.get("recorded_by"), evidence_custodian=statement.get("recorded_by"))
    for correction in record.get("cash_corrections", []) or []:
        review = correction.get("review") or {}
        if correction.get("outstanding_cents", 0):
            add("CORRECTION_BALANCE", "APPROVED_CORRECTION_AWAITING_FUTURE_CASH" if review.get("decision") == "approve_future_offset" else "CORRECTION_NOT_APPROVED",
                amount_cents=correction.get("outstanding_cents"), correction_id=correction.get("id"),
                correction_sha256=correction.get("correction_sha256"),
                origin_exception_binding=correction.get("origin_exception_binding"),
                source_remittance_id=correction.get("source_remittance_id"), source_reference=correction.get("source_reference"),
                prepared_by=correction.get("prepared_by"),
                evidence_custodian=(correction.get("evidence_artifact") or {}).get("uploaded_by"),
                reviewed_by=review.get("reviewed_by"))
        for key, checks, kind in (("evidence_artifact", basis_checks, "CORRECTION_BASIS_ARTIFACT"), ("transaction_authority_artifact", authority_checks, "TRANSACTION_AUTHORITY_DOCUMENT")):
            artifact = correction.get(key) or {}
            digest = artifact.get("evidence_sha256")
            status = checks.get(digest, {}).get("status", artifact.get("status", "ARTIFACT_NOT_RECORDED"))
            if status != "ARTIFACT_BYTES_MATCHED_UNVERIFIED":
                add(kind, status, correction_id=correction.get("id"), correction_sha256=correction.get("correction_sha256"), evidence_sha256=digest,
                    legal_effect_status="UNVERIFIED" if kind == "TRANSACTION_AUTHORITY_DOCUMENT" else None,
                    prepared_by=correction.get("prepared_by"),
                    evidence_custodian=artifact.get("uploaded_by"),
                    reviewed_by=review.get("reviewed_by"))
        basis = correction.get("evidence_artifact") or {}
        if basis.get("source_authorization_status") not in (None, "SOURCE_AUTHORIZATION_NOT_SUPPLIED"):
            add("CORRECTION_SOURCE_AUTHORIZATION", basis.get("source_authorization_status"),
                correction_id=correction.get("id"), correction_sha256=correction.get("correction_sha256"),
                evidence_sha256=basis.get("evidence_sha256"), scope="SOURCE_SIGNATURE_DOES_NOT_ESTABLISH_TRANSACTION_AUTHORITY",
                prepared_by=correction.get("prepared_by"), evidence_custodian=basis.get("uploaded_by"),
                reviewed_by=review.get("reviewed_by"))
        if review:
            add("TRANSACTION_AUTHORITY_REVIEW", review.get("transaction_authority_status", "REVIEW_NOT_RECORDED"),
                correction_id=correction.get("id"), correction_sha256=correction.get("correction_sha256"),
                evidence_sha256=review.get("transaction_authority_evidence_sha256"),
                reviewer_reference=review.get("transaction_authority_reference"), legal_effect_status="UNVERIFIED",
                institutional_acceptance_status="UNVERIFIED", prepared_by=correction.get("prepared_by"),
                evidence_custodian=(correction.get("transaction_authority_artifact") or {}).get("uploaded_by"),
                reviewed_by=review.get("reviewed_by"))
    for review in record.get("distribution_receipt_reviews", []):
        digest = review.get("evidence_sha256")
        status = payout_checks.get(digest, {}).get("status", "DISTRIBUTION_RECEIPT_ARTIFACT_NOT_SUPPLIED")
        if status != "ARTIFACT_DIGEST_MATCHED_UNVERIFIED":
            add("INVESTOR_PAYOUT_RECEIPT_ARTIFACT", status, amount_cents=review.get("amount_cents"),
                plan_id=review.get("plan_id"), payment_reference=review.get("payment_reference"), evidence_sha256=digest,
                prepared_by=review.get("plan_prepared_by"), evidence_custodian=review.get("recorded_by"),
                reviewed_by=review.get("verified_by"))
    for statement in record.get("distribution_statements", []):
        digest = statement.get("source_sha256")
        status = statement_checks.get(digest, {}).get("status", "DISTRIBUTION_STATEMENT_ARTIFACT_NOT_SUPPLIED")
        if status != "ARTIFACT_DIGEST_AND_RECONCILIATION_MATCHED_UNVERIFIED":
            add("PAYOUT_STATEMENT_ARTIFACT", status, remittance_id=statement.get("remittance_id"),
                statement_id=statement.get("id"), statement_reference=statement.get("statement_reference"), evidence_sha256=digest,
                prepared_by=statement.get("recorded_by"), evidence_custodian=statement.get("recorded_by"))
    for link in (cross_component_cash_links or {}).get("links", []):
        if link.get("status") != "REFERENCE_AMOUNT_DIGEST_AND_STATUS_MATCHED":
            add("FACILITY_TO_ABS_CASH_LINK", link.get("status", "UNCLASSIFIED"), amount_cents=link.get("amount_cents"),
                deal_id=link.get("deal_id"), remittance_id=link.get("remittance_id"),
                period_index=link.get("period_index"), period_ref=link.get("period_ref"),
                source_reference=link.get("receipt_reference"), evidence_sha256=link.get("evidence_sha256"),
                prepared_by=link.get("prepared_by"), evidence_custodian=link.get("evidence_custodian"),
                reviewed_by=link.get("reviewed_by"))
    entries.sort(key=lambda item: (item["kind"], item.get("period_index", 0), item.get("remittance_id") or "", item["exception_sha256"]))
    core = {"format": "computecredit-abs-cash-exception-ledger/1", "package_sha256": package_sha256,
            "periods": periods, "entries": entries, "entry_count": len(entries), "open_exception_count": len(entries),
            "scope": "SEALED_PACKAGE_CASH_LINKAGE_AND_EXCEPTION_REPLAY; SOURCE_AUTHORITY_SETTLEMENT_LEGAL_EFFECT_AND_INSTITUTIONAL_ACCEPTANCE_UNVERIFIED"}
    return {**core, "ledger_sha256": hashlib.sha256(canonical(core)).hexdigest()}


def verify_cash_exception_ledger(ledger: dict) -> dict:
    """Verify the row commitments, sealed summary digest, and cent-conservation bridge."""
    if not isinstance(ledger, dict) or ledger.get("format") != "computecredit-abs-cash-exception-ledger/1":
        raise ValueError("Unknown cash exception ledger format")
    core = {key: value for key, value in ledger.items() if key != "ledger_sha256"}
    if ledger.get("ledger_sha256") != hashlib.sha256(canonical(core)).hexdigest():
        raise ValueError("Cash exception ledger digest differs")
    entries = ledger.get("entries")
    if not isinstance(entries, list) or ledger.get("entry_count") != len(entries) or ledger.get("open_exception_count") != len(entries):
        raise ValueError("Cash exception ledger entry count differs")
    for entry in entries:
        row_core = {key: value for key, value in entry.items() if key != "exception_sha256"}
        if entry.get("exception_sha256") != hashlib.sha256(canonical(row_core)).hexdigest():
            raise ValueError("Cash exception ledger row digest differs")
    for period in ledger.get("periods", []):
        if period.get("source_cash_cents") - period.get("correction_offset_cents") != period.get("cash_available_to_waterfall_cents") or period.get("cash_available_to_waterfall_cents") != period.get("waterfall_distributed_cents") + period.get("trapped_reserve_cents"):
            raise ValueError("Cash exception ledger period cents do not conserve")
    return {"ledger_sha256": ledger["ledger_sha256"], "periods_verified": len(ledger.get("periods", [])), "exceptions_verified": len(entries)}


def build_cash_correction_lifecycle(record: dict) -> dict:
    """Link each correction through period applications to payout review context."""
    remittances = {item.get("id"): item for item in record.get("remittances", [])}
    plans = record.get("distribution_plans", []) or []
    reviews = {
        (item.get("plan_id"), item.get("payment_reference")): item
        for item in record.get("distribution_receipt_reviews", []) or []
    }
    statements_by_remittance = {}
    for statement in record.get("distribution_statements", []) or []:
        statements_by_remittance.setdefault(statement.get("remittance_id"), []).append(statement)
    payouts_by_remittance = {}
    for plan in plans:
        remit_id = (plan.get("row_binding") or {}).get("remittance_id")
        statement_lines = []
        for statement in statements_by_remittance.get(remit_id, []):
            for line in (statement.get("reconciliation") or {}).get("lines", []):
                statement_lines.append({
                    "statement_id": statement.get("id"),
                    "statement_reference": statement.get("statement_reference"),
                    "statement_sha256": statement.get("source_sha256"),
                    "payment_reference": line.get("payment_reference"),
                    "line_reference": line.get("line_reference"),
                    "status": line.get("status"),
                    "amount_cents": line.get("amount_cents"),
                })
        for payment in plan.get("payments", []):
            review = reviews.get((plan.get("id"), payment.get("payment_reference")))
            match_lines = [line for line in statement_lines if line.get("payment_reference") == payment.get("payment_reference")]
            payout = {
                "plan_id": plan.get("id"),
                "plan_sha256": plan.get("plan_sha256"),
                "payment_reference": payment.get("payment_reference"),
                "component": payment.get("component"),
                "amount_cents": payment.get("amount_cents"),
                "receipt_review_id": review.get("id") if review else None,
                "receipt_review_status": review.get("status") if review else "AWAITING_RECEIPT_REVIEW",
                "receipt_review_sha256": review.get("review_sha256") if review else None,
                "receipt_evidence_sha256": review.get("evidence_sha256") if review else None,
                "statement_lines": match_lines,
            }
            payouts_by_remittance.setdefault(remit_id, []).append(payout)
    entries = []
    for correction in sorted(record.get("cash_corrections", []) or [], key=lambda item: item.get("id", "")):
        applications = []
        for remit in record.get("remittances", []):
            for adjustment in remit.get("cash_adjustments", []) or []:
                linked = adjustment.get("correction") or {}
                if linked.get("id") != correction.get("id"):
                    continue
                application = adjustment.get("application") or {}
                applications.append({
                    "remittance_id": remit.get("id"),
                    "period_index": remit.get("period_index"),
                    "period_ref": remit.get("period_ref"),
                    "application_sha256": application.get("application_sha256"),
                    "amount_cents": application.get("amount_cents"),
                    "outstanding_after_cents": application.get("outstanding_after_cents"),
                    "cash_available_cents": remit.get("cash_available_cents"),
                    "waterfall_distributed_cents": remit.get("total_distributed_cents"),
                    "trapped_reserve_cents": (remit.get("waterfall") or {}).get("trapped_reserve_cents"),
                    "period_payout_context": payouts_by_remittance.get(remit.get("id"), []),
                })
        applications.sort(key=lambda item: (item.get("period_index", 0), item.get("application_sha256") or ""))
        core = {
            "correction_id": correction.get("id"),
            "correction_sha256": correction.get("correction_sha256"),
            "origin_exception_binding": correction.get("origin_exception_binding"),
            "amount_cents": correction.get("amount_cents"),
            "application_status": correction.get("application_status"),
            "applied_cents": correction.get("applied_cents"),
            "outstanding_cents": correction.get("outstanding_cents"),
            "review_sha256": (correction.get("review") or {}).get("review_sha256"),
            "applications": applications,
            "trace_scope": "PERIOD_LEVEL_CASH_OFFSET_AND_PAYOUT_CONTEXT; DOES_NOT_ATTRIBUTE_CORRECTION_CENTS_TO_INDIVIDUAL_INVESTORS",
        }
        entries.append({**core, "entry_sha256": hashlib.sha256(canonical(core)).hexdigest()})
    core = {
        "format": "computecredit-abs-cash-correction-lifecycle/1",
        "entries": entries,
        "entry_count": len(entries),
    }
    return {**core, "manifest_sha256": hashlib.sha256(canonical(core)).hexdigest()}


def verify_cash_correction_lifecycle(record: dict) -> dict:
    sealed = record.get("cash_correction_lifecycle")
    expected = build_cash_correction_lifecycle(record)
    if sealed != expected:
        raise ValueError("ABS cash correction lifecycle manifest differs from package records")
    return {
        "manifest_sha256": sealed["manifest_sha256"],
        "corrections_verified": sealed["entry_count"],
        "applications_verified": sum(len(item["applications"]) for item in sealed["entries"]),
        "payout_period_contexts_verified": sum(len(item["applications"]) for item in sealed["entries"]),
        "scope": "ORIGIN_EXCEPTION_TO_CORRECTION_APPLICATION_AND_PERIOD_PAYOUT_CONTEXT_REPLAYED; NO_ONE_TO_ONE_INVESTOR_ALLOCATION_INFERRED",
    }


def verify_cash_exception_followups(
    record: dict, package_sha256: str, events: list[dict] | None
) -> dict:
    """Replay append-only operator follow-up events against exact sealed exception rows."""
    ledger = record.get("cash_exception_ledger") or {}
    evidence_custody = []
    if isinstance(events, dict):
        if events.get("package_sha256") != package_sha256 or not isinstance(events.get("events"), list):
            raise ValueError("Cash exception follow-up export package binding differs")
        evidence_custody = events.get("evidence_custody", [])
        if not isinstance(evidence_custody, list):
            raise ValueError("Cash exception evidence custody list is malformed")
        package_record = events.get("package_record")
        if package_record is not None and (
            package_record != record
            or hashlib.sha256(canonical(package_record)).hexdigest() != package_sha256
        ):
            raise ValueError("Cash exception follow-up package record differs")
        events = events["events"]
    events = events or []
    rows = {row.get("exception_sha256"): row for row in ledger.get("entries", [])}
    sequences = {}
    current_status = {}
    event_count = 0
    custody_reviews = {}
    for artifact in evidence_custody:
        if not isinstance(artifact, dict):
            raise ValueError("Cash exception evidence artifact is malformed")
        row = rows.get(artifact.get("exception_sha256"))
        digest = artifact.get("evidence_sha256")
        if (
            artifact.get("package_sha256") != package_sha256
            or artifact.get("ledger_sha256") != ledger.get("ledger_sha256")
            or row is None
            or artifact.get("exception_kind") != row.get("kind")
            or artifact.get("format") != "computecredit-abs-cash-exception-evidence/1"
            or not _is_sha256(digest)
        ):
            raise ValueError("Cash exception evidence artifact binding differs")
        artifact_core = {key: value for key, value in artifact.items() if key not in {"id", "artifact_manifest_sha256", "content_base64", "custody_review"}}
        if (
            not _is_sha256(artifact.get("artifact_manifest_sha256"))
            or hashlib.sha256(canonical(artifact_core)).hexdigest() != artifact.get("artifact_manifest_sha256")
        ):
            raise ValueError("Cash exception evidence manifest digest differs")
        try:
            content = base64.b64decode(artifact.get("content_base64", ""), validate=True)
        except Exception as exc:
            raise ValueError("Cash exception evidence sidecar is malformed") from exc
        if not content or len(content) != artifact.get("byte_count") or hashlib.sha256(content).hexdigest() != digest:
            raise ValueError("Cash exception evidence bytes differ")
        review = artifact.get("custody_review")
        if review:
            review_core = {key: value for key, value in review.items() if key not in {"id", "review_sha256"}}
            if (
                review.get("format") != "computecredit-abs-cash-exception-evidence-review/1"
                or review.get("package_sha256") != package_sha256
                or review.get("ledger_sha256") != ledger.get("ledger_sha256")
                or review.get("exception_sha256") != artifact.get("exception_sha256")
                or review.get("evidence_sha256") != digest
                or review.get("artifact_manifest_sha256") != artifact.get("artifact_manifest_sha256")
                or review.get("evidence_uploader") != artifact.get("uploaded_by")
                or review.get("reviewer") in {artifact.get("uploaded_by"), row.get("prepared_by"), row.get("evidence_custodian"), row.get("reviewed_by")}
                or review.get("decision") not in {"accept_for_internal_review", "reject"}
                or review.get("status") != ("CUSTODY_REVIEW_ACCEPTED_INTERNAL" if review.get("decision") == "accept_for_internal_review" else "CUSTODY_REVIEW_REJECTED_INTERNAL")
                or any(review.get(key) != "UNVERIFIED" for key in ("source_authority_status", "legal_effect_status", "institutional_acceptance_status"))
                or not _is_sha256(review.get("review_sha256"))
                or hashlib.sha256(canonical(review_core)).hexdigest() != review.get("review_sha256")
            ):
                raise ValueError("Cash exception evidence custody review binding differs")
            custody_reviews[(artifact.get("exception_sha256"), digest)] = review
    allowed = {
        "acknowledge": "ACKNOWLEDGED_INTERNAL_UNVERIFIED",
        "request_evidence": "EVIDENCE_REQUEST_RECORDED",
        "reconciliation_finding": "RECONCILIATION_FINDING_RECORDED",
    }
    dispositions = {
        "keep_open": "DISPOSITION_RETAINED_OPEN",
        "internally_reconciled": "DISPOSITION_RECONCILED_INTERNAL",
        "seek_correction": "DISPOSITION_CORRECTION_REQUESTED",
        "reject_evidence": "DISPOSITION_EVIDENCE_REJECTED_INTERNAL",
    }
    for wrapper in events:
        event = wrapper.get("event", wrapper)
        if not isinstance(event, dict):
            raise ValueError("Cash exception follow-up event is malformed")
        row = rows.get(event.get("exception_sha256"))
        if (
            event.get("package_sha256") != package_sha256
            or event.get("ledger_sha256") != ledger.get("ledger_sha256")
            or row is None
            or event.get("exception_kind") != row.get("kind")
            or event.get("original_exception_status") != row.get("status")
            or event.get("format") != "computecredit-abs-cash-exception-followup/1"
            or event.get("action") not in allowed
            or event.get("source_settlement_status") != "UNVERIFIED"
            or event.get("legal_effect_status") != "UNVERIFIED"
            or event.get("institutional_acceptance_status") != "UNVERIFIED"
            or not _is_sha256(event.get("event_sha256"))
            or not isinstance(event.get("decision_reference"), str)
            or not event["decision_reference"]
            or not isinstance(event.get("reviewer"), str)
            or not event["reviewer"]
        ):
            raise ValueError("Cash exception follow-up binding or status differs")
        disposition = event.get("disposition")
        expected_status = (
            dispositions.get(disposition)
            if disposition is not None
            else allowed.get(event.get("action"))
        )
        if (
            (disposition is not None and event.get("action") != "reconciliation_finding")
            or (disposition is not None and disposition not in dispositions)
            or event.get("status") != expected_status
            or (event.get("action") == "reconciliation_finding" and disposition is None
                and event.get("status") != "RECONCILIATION_FINDING_RECORDED")
        ):
            raise ValueError("Cash exception follow-up disposition differs")
        sequence = event.get("sequence")
        if type(sequence) is not int or sequence <= 0:
            raise ValueError("Cash exception follow-up sequence is invalid")
        key = event["exception_sha256"]
        prior_sequence, prior_digest = sequences.get(key, (0, None))
        if sequence != prior_sequence + 1 or event.get("previous_event_sha256") != prior_digest:
            raise ValueError("Cash exception follow-up event chain differs")
        if event["reviewer"] in {
            row.get("prepared_by"), row.get("evidence_custodian"), row.get("reviewed_by")
        }:
            raise ValueError("Cash exception follow-up reviewer is not independent")
        if event.get("evidence_sha256") is not None and not _is_sha256(event["evidence_sha256"]):
            raise ValueError("Cash exception follow-up evidence digest is invalid")
        evidence_digest = event.get("evidence_sha256")
        evidence_review = custody_reviews.get((event.get("exception_sha256"), evidence_digest)) if evidence_digest else None
        expected_review_decision = "reject" if disposition == "reject_evidence" else "accept_for_internal_review"
        expected_evidence_status = (
            "CITED_BYTES_REJECTED_AT_CUSTODY" if evidence_digest and disposition == "reject_evidence"
            else "CITED_BYTES_AND_CUSTODY_REVIEWED_INTERNAL" if evidence_digest
            else "NO_EVIDENCE_CITED"
        )
        if (
            event.get("evidence_status") != expected_evidence_status
            or (evidence_digest and (
                evidence_review is None
                or evidence_review.get("decision") != expected_review_decision
                or event.get("evidence_custody_review_sha256") != evidence_review.get("review_sha256")
            ))
            or (not evidence_digest and event.get("evidence_custody_review_sha256") is not None)
            or (disposition in {"internally_reconciled", "seek_correction", "reject_evidence"} and not evidence_digest)
        ):
            raise ValueError("Cash exception follow-up evidence status differs")
        evidence_artifact = next((item for item in evidence_custody if item.get("evidence_sha256") == evidence_digest and item.get("exception_sha256") == event.get("exception_sha256")), None) if evidence_digest else None
        if evidence_digest and (
            evidence_artifact is None
            or event.get("reviewer") in {evidence_artifact.get("uploaded_by"), evidence_review.get("reviewer")}
        ):
            raise ValueError("Cash exception follow-up is not independent from evidence custody")
        recovery_binding = event.get("recovery_case_binding")
        if recovery_binding is not None and (
            not isinstance(recovery_binding, dict)
            or event.get("action") != "reconciliation_finding"
            or not isinstance(recovery_binding.get("deal_id"), str)
            or recovery_binding.get("deal_id") != row.get("deal_id")
            or not isinstance(recovery_binding.get("case_id"), str)
            or not recovery_binding.get("case_id")
            or not _is_sha256(recovery_binding.get("facility_file_sha256"))
            or not _is_sha256(recovery_binding.get("case_sha256"))
            or not _is_sha256(recovery_binding.get("disposition_sha256"))
            or not _is_sha256(recovery_binding.get("disposition_source_sha256"))
            or not isinstance(recovery_binding.get("disposition_reference"), str)
            or not recovery_binding.get("disposition_reference")
            or type(recovery_binding.get("proceeds_cents")) is not int
            or recovery_binding.get("proceeds_cents") < 0
            or recovery_binding.get("proceeds_status") not in {"SYNTHETIC_SCENARIO", "REPORTED_UNVERIFIED"}
        ):
            raise ValueError("Cash exception recovery-case binding differs")
        core = {key: value for key, value in event.items() if key not in {"id", "event_sha256"}}
        if hashlib.sha256(canonical(core)).hexdigest() != event["event_sha256"]:
            raise ValueError("Cash exception follow-up event digest differs")
        sequences[key] = (sequence, event["event_sha256"])
        current_status[key] = event["status"]
        event_count += 1
    return {"package_sha256": package_sha256, "events_verified": event_count,
            "exceptions_with_followups": len(sequences), "evidence_artifacts_verified": len(evidence_custody),
            "evidence_custody_reviews_verified": len(custody_reviews), "current_status_by_exception": current_status}


def verify_cash_exception_followup_bundle(
    record: dict, package_sha256: str, sidecars: dict | list | None,
    facility_packages: list[dict] | None = None,
) -> dict:
    """Replay current follow-ups and any earlier packages anchoring corrections."""
    if sidecars is None:
        sidecar_list = []
    elif isinstance(sidecars, list):
        sidecar_list = sidecars
    elif isinstance(sidecars, dict):
        sidecar_list = [sidecars]
    else:
        raise ValueError("Cash exception follow-up sidecar bundle is malformed")
    nested_sidecars = []
    for sidecar in sidecar_list:
        if not isinstance(sidecar, dict):
            raise ValueError("Cash exception follow-up sidecar is malformed")
        origins = sidecar.get("origin_packages", [])
        if not isinstance(origins, list) or any(not isinstance(item, dict) for item in origins):
            raise ValueError("Cash exception origin follow-up list is malformed")
        nested_sidecars.extend(origins)
    sidecar_list = [*sidecar_list, *nested_sidecars]
    verified = {}
    for sidecar in sidecar_list:
        if not isinstance(sidecar, dict):
            raise ValueError("Cash exception follow-up sidecar is malformed")
        sidecar_sha = sidecar.get("package_sha256")
        sidecar_record = sidecar.get("package_record")
        if sidecar_record is None and sidecar_sha == package_sha256:
            sidecar_record = record
        if not _is_sha256(sidecar_sha) or not isinstance(sidecar_record, dict):
            raise ValueError("Cash exception follow-up sidecar package record is missing")
        if hashlib.sha256(canonical(sidecar_record)).hexdigest() != sidecar_sha:
            raise ValueError("Cash exception follow-up sidecar package digest differs")
        verified[sidecar_sha] = (sidecar_record, verify_cash_exception_followups(
            sidecar_record, sidecar_sha, sidecar
        ))
    current = verified.get(package_sha256, (record, verify_cash_exception_followups(record, package_sha256, None)))[1]
    origin_links = []
    recovery_case_links = []
    supplied_facilities = facility_packages or []
    for sidecar in sidecar_list:
        sidecar_record = sidecar.get("package_record")
        if sidecar_record is None and sidecar.get("package_sha256") == package_sha256:
            sidecar_record = record
        if not isinstance(sidecar_record, dict):
            continue
        ledger_rows = {
            row.get("exception_sha256"): row
            for row in (sidecar_record.get("cash_exception_ledger") or {}).get("entries", [])
        }
        for wrapper in sidecar.get("events", []):
            event = wrapper.get("event", wrapper)
            binding = event.get("recovery_case_binding") if isinstance(event, dict) else None
            if not binding:
                continue
            row = ledger_rows.get(event.get("exception_sha256"))
            candidate = next((item for item in supplied_facilities
                              if item.get("sha256") == binding.get("facility_file_sha256")
                              or (
                                  item.get("sha256") is None
                                  and hashlib.sha256(canonical(item.get("record") or item)).hexdigest()
                                  == binding.get("facility_file_sha256")
                              )), None)
            if candidate is None:
                recovery_case_links.append({
                    "exception_sha256": event.get("exception_sha256"),
                    "case_id": binding.get("case_id"),
                    "facility_file_sha256": binding.get("facility_file_sha256"),
                    "status": "RECOVERY_FACILITY_FILE_NOT_SUPPLIED",
                })
                continue
            facility_record = candidate.get("record") or candidate
            if hashlib.sha256(canonical(facility_record)).hexdigest() != binding.get("facility_file_sha256"):
                raise ValueError("Cash exception recovery facility-file digest differs")
            case = next((item for item in facility_record.get("recovery", [])
                         if item.get("case_id") == binding.get("case_id")), None)
            disposition = (case or {}).get("disposition") or {}
            disposition_core = {key: value for key, value in disposition.items() if key not in {"id", "reference"}}
            breach_id = (case or {}).get("breach_id")
            breach = next((item for item in (facility_record.get("facility") or {}).get("covenant_breaches", [])
                           if item.get("id") == breach_id), None) if breach_id else None
            notice_cure = None
            if breach is not None:
                notice_cure = {
                    "breach_id": breach.get("id"),
                    "reference": breach.get("reference"),
                    "notice_status": "CURE_WINDOW_OPENED" if breach.get("opened_at") and breach.get("cure_deadline") else "NOTICE_TIMING_INCOMPLETE",
                    "opened_at": breach.get("opened_at"),
                    "cure_deadline": breach.get("cure_deadline"),
                    "status": breach.get("status"),
                    "cure_payment_count": len(breach.get("cure_payments", [])),
                    "cured_amount_cents": breach.get("cured_amount_cents"),
                    "remaining_shortfall_cents": breach.get("remaining_shortfall_cents"),
                    "recovery_case_id": breach.get("recovery_case_id"),
                }
            receipt_events = [
                item.get("receipt_review")
                for item in (case or {}).get("history", [])
                if item.get("action") == "recovery proceeds receipt reviewed"
                and isinstance(item.get("receipt_review"), dict)
            ]
            receipt_review = next((item for item in receipt_events
                                  if item.get("receipt_reference") == binding.get("receipt_reference")), None)
            receipt_review_core = {
                key: value for key, value in (receipt_review or {}).items()
                if key != "access_audit"
            }
            audit = (receipt_review or {}).get("access_audit") or {}
            audit_link = audit.get("resource_link") or {}
            audit_attempt = audit.get("attempt") or {}
            audit_outcome = audit.get("outcome") or {}
            access_audit_linked = bool(
                receipt_review
                and audit_link.get("request_id") == receipt_review.get("access_request_id")
                and audit_link.get("action") == "verify_proceeds_receipt"
                and audit_link.get("resource_type") == "recovery_case"
                and audit_link.get("resource_id") == binding.get("case_id")
                and audit_attempt.get("request_id") == receipt_review.get("access_request_id")
                and audit_outcome.get("request_id") == receipt_review.get("access_request_id")
                and audit_outcome.get("response_status") == 201
            )
            receipt_access_audit_status = (
                "RECOVERY_RECEIPT_ACCESS_AUDIT_LINKED"
                if access_audit_linked
                else "NO_PRODUCTION_ACCESS_REQUEST_CONTEXT"
                if receipt_review and not receipt_review.get("access_request_id") and not audit
                else "RECOVERY_RECEIPT_ACCESS_AUDIT_INCOMPLETE"
            )
            recovery_link_errors = []
            sale_observations = (case or {}).get("sale_observations", [])
            if not isinstance(sale_observations, list):
                recovery_link_errors.append("recovery sale observation list is malformed")
                sale_observations = []
            if any(
                not isinstance(item, dict)
                or not isinstance(item.get("observation"), dict)
                or item["observation"].get("disposition_id") != binding.get("disposition_id")
                for item in sale_observations
            ):
                recovery_link_errors.append("recovery sale observation disposition ID differs")
            if row is None:
                recovery_link_errors.append("exception row missing")
            elif (
                row.get("deal_id") != binding.get("deal_id")
                or row.get("kind") != "CASH_RECEIPT_ARTIFACT"
                or row.get("source_reference") != binding.get("receipt_reference")
                or row.get("evidence_sha256") != binding.get("receipt_evidence_sha256")
                or row.get("amount_cents") != binding.get("receipt_amount_cents")
            ):
                recovery_link_errors.append("exception cash receipt tuple differs")
            if receipt_access_audit_status == "RECOVERY_RECEIPT_ACCESS_AUDIT_INCOMPLETE":
                recovery_link_errors.append("receipt access audit link is incomplete")
            if receipt_review is None:
                recovery_link_errors.append("receipt review missing")
            elif (
                receipt_review.get("receipt_reference") != row.get("source_reference")
                or receipt_review.get("evidence_sha256") != row.get("evidence_sha256")
                or receipt_review.get("amount_cents") != row.get("amount_cents")
                or receipt_review.get("amount_cents") != binding.get("proceeds_cents")
                or receipt_review.get("disposition_reference") != binding.get("disposition_reference")
                or receipt_review.get("disposition_source_sha256") != binding.get("disposition_source_sha256")
                or receipt_review.get("status") != binding.get("receipt_status")
                or receipt_review.get("status") != "REVIEWER_ATTESTATION_RECORDED"
                or hashlib.sha256(canonical(receipt_review_core)).hexdigest() != binding.get("receipt_review_sha256")
            ):
                recovery_link_errors.append("receipt review differs from exception or disposition")
            if (
                facility_record.get("facility", {}).get("id") != binding.get("deal_id")
                or case is None
                or hashlib.sha256(canonical(case)).hexdigest() != binding.get("case_sha256")
                or disposition.get("reference") != binding.get("disposition_reference")
                or disposition.get("id") != binding.get("disposition_id")
                or disposition.get("source_sha256") != binding.get("disposition_source_sha256")
                or hashlib.sha256(canonical(disposition_core)).hexdigest() != binding.get("disposition_sha256")
                or disposition.get("command", {}).get("proceeds_cents") != binding.get("proceeds_cents")
                or disposition.get("proceeds_status") != binding.get("proceeds_status")
            ):
                recovery_link_errors.append("case or disposition digest differs")
            if breach_id and (
                breach is None
                or breach.get("recovery_case_id") != binding.get("case_id")
                or breach.get("status") != "ESCALATED_TO_DEFAULT"
                or not isinstance(breach.get("opened_at"), str)
                or not isinstance(breach.get("cure_deadline"), str)
                or not isinstance(breach.get("cure_payments"), list)
                or type(breach.get("remaining_shortfall_cents")) is not int
            ):
                recovery_link_errors.append("covenant notice, cure, or default link differs")
            if recovery_link_errors:
                raise ValueError("Cash exception recovery link invalid: " + "; ".join(recovery_link_errors))
            recovery_case_links.append({
                "package_sha256": sidecar.get("package_sha256"),
                "exception_sha256": event.get("exception_sha256"),
                "followup_event_sha256": event.get("event_sha256"),
                "case_id": binding.get("case_id"),
                "deal_id": binding.get("deal_id"),
                "facility_file_sha256": binding.get("facility_file_sha256"),
                "case_sha256": binding.get("case_sha256"),
                "disposition_sha256": binding.get("disposition_sha256"),
                "disposition_id": binding.get("disposition_id"),
                "disposition_reference": binding.get("disposition_reference"),
                "receipt_reference": receipt_review.get("receipt_reference"),
                "receipt_evidence_sha256": receipt_review.get("evidence_sha256"),
                "receipt_amount_cents": receipt_review.get("amount_cents"),
                "receipt_status": receipt_review.get("status"),
                "receipt_review_sha256": binding.get("receipt_review_sha256"),
                "receipt_reviewer": receipt_review.get("verified_by"),
                "receipt_access_audit_status": receipt_access_audit_status,
                "notice_cure_status": (
                    "COVENANT_NOTICE_CURE_AND_DEFAULT_LINKED"
                    if notice_cure is not None
                    else "NO_COVENANT_NOTICE_CURE_LINKED"
                ),
                "notice_cure": notice_cure,
                "recovery_step_count": case.get("step"),
                "backup_operator_escrow_release_status": (
                    "ESCROW_RELEASE_EVENT_PRESENT"
                    if any(item.get("action") == "credential release" for item in case.get("history", []))
                    else "ESCROW_RELEASE_EVENT_NOT_PRESENT"
                ),
                "sale_evidence_status": (
                    "SALE_OBSERVATION_AND_REVIEW_METADATA_PRESENT; OFFLINE_ORACLE_WITNESS_NOT_BOUND"
                    if sale_observations
                    else "SALE_AUTHORITY_PROVENANCE_AND_REVIEW_NOT_BOUND_TO_THIS_REPLAY"
                ),
                "next_required_evidence": [
                    "OFFLINE_PERMISSION_GRANTOR_TRUST_PIN_AND_SALE_BYTES",
                    "ORACLE_RECOVERY_WITNESS_JOIN",
                ],
                "sale_observation_status": (
                    "SALE_OBSERVATION_METADATA_PRESENT"
                    if sale_observations
                    else "SALE_OBSERVATION_NOT_SUPPLIED"
                ),
                "sale_observation_count": len(sale_observations),
                "sale_observations": [
                    {
                        "observation_id": item["observation"].get("id"),
                        "sku": item["observation"].get("sku"),
                        "sale_day": item["observation"].get("sale_day"),
                        "proceeds_cents": item["observation"].get("proceeds_cents"),
                        "evidence_sha256": (item["observation"].get("data") or {}).get("evidence_sha256"),
                        "review_count": len(item.get("reviews", [])),
                        "review_decisions": [review.get("decision") for review in item.get("reviews", [])],
                        "permission_status": (item["observation"].get("data") or {}).get("permission_status"),
                        "source_artifact_status": "NOT_INCLUDED; VERIFY_WITH_ORACLE_RECOVERY_WITNESS",
                    }
                    for item in sale_observations
                ],
                "recovery_history_event_count": len(case.get("history", [])),
                "access_review_event_count": sum(
                    1 for event_item in case.get("history", [])
                    if (event_item.get("receipt_review") or {}).get("access_audit")
                ),
                "status": "EXCEPTION_TO_RECOVERY_CASE_REPLAYED",
            })
    for correction in record.get("cash_corrections", []) or []:
        origin = correction.get("origin_exception_binding")
        if origin is None:
            continue
        candidate = verified.get(origin.get("package_sha256"))
        if candidate is None:
            origin_links.append({
                "correction_id": correction.get("id"),
                "origin_package_sha256": origin.get("package_sha256"),
                "origin_exception_sha256": origin.get("exception_sha256"),
                "origin_followup_event_sha256": origin.get("followup_event_sha256"),
                "status": "ORIGIN_FOLLOWUP_SIDECAR_NOT_SUPPLIED",
            })
            continue
        origin_record, _ = candidate
        ledger = origin_record.get("cash_exception_ledger") or {}
        row = next((item for item in ledger.get("entries", []) if item.get("exception_sha256") == origin.get("exception_sha256")), None)
        events = []
        for sidecar in sidecar_list:
            if sidecar.get("package_sha256") == origin.get("package_sha256"):
                events.extend(wrapper.get("event", wrapper) for wrapper in sidecar.get("events", []))
        event = next((item for item in events if item.get("event_sha256") == origin.get("followup_event_sha256")), None)
        if (
            row is None or event is None
            or event.get("package_sha256") != origin.get("package_sha256")
            or event.get("ledger_sha256") != origin.get("ledger_sha256")
            or event.get("exception_sha256") != origin.get("exception_sha256")
            or event.get("action") != "reconciliation_finding"
            or event.get("disposition") not in {None, "seek_correction"}
            or event.get("sequence") != origin.get("followup_sequence")
            or event.get("decision_reference") != origin.get("decision_reference")
            or row.get("kind") != origin.get("exception_kind")
            or row.get("status") != origin.get("exception_status")
            or row.get("prior_remittance_id") != correction.get("source_remittance_id")
            or row.get("facility_event_reference") != correction.get("posting_reference")
            or row.get("amount_cents") != correction.get("amount_cents")
        ):
            raise ValueError("ABS correction origin follow-up chain differs")
        origin_links.append({
            "correction_id": correction.get("id"),
            "origin_package_sha256": origin.get("package_sha256"),
            "origin_exception_sha256": origin.get("exception_sha256"),
            "origin_followup_event_sha256": origin.get("followup_event_sha256"),
            "origin_exception_row": row,
            "origin_followup_event": event,
            "origin_evidence_custody": [
                {
                    "evidence_sha256": artifact.get("evidence_sha256"),
                    "artifact_manifest_sha256": artifact.get("artifact_manifest_sha256"),
                    "uploaded_by": artifact.get("uploaded_by"),
                    "custody_review_sha256": (artifact.get("custody_review") or {}).get("review_sha256"),
                    "custody_review_status": (artifact.get("custody_review") or {}).get("status", "NOT_REVIEWED"),
                    "custody_reviewer": (artifact.get("custody_review") or {}).get("reviewer"),
                }
                for artifact in next(
                    (item.get("evidence_custody", []) for item in sidecar_list
                     if item.get("package_sha256") == origin.get("package_sha256")), []
                )
                if artifact.get("exception_sha256") == origin.get("exception_sha256")
            ],
            "status": "ORIGIN_EXCEPTION_AND_FOLLOWUP_REPLAYED",
        })
    return {**current, "origin_followup_links": origin_links, "recovery_case_links": recovery_case_links}


def build_cash_exception_lifecycle_trace(
    record: dict, package_sha256: str, followup_replay: dict
) -> dict:
    """Compose origin custody, independent follow-up, correction and payout context."""
    lifecycle = record.get("cash_correction_lifecycle") or {}
    lifecycle_by_id = {
        item.get("correction_id"): item for item in lifecycle.get("entries", [])
    }
    links_by_id = {
        item.get("correction_id"): item
        for item in followup_replay.get("origin_followup_links", [])
    }
    traces = []
    for correction in sorted(record.get("cash_corrections", []) or [], key=lambda item: item.get("id", "")):
        origin = correction.get("origin_exception_binding")
        if not origin:
            continue
        link = links_by_id.get(correction.get("id"), {})
        lifecycle_entry = lifecycle_by_id.get(correction.get("id"), {})
        applications = lifecycle_entry.get("applications", [])
        trace_status = (
            "COMPLETE_INTERNAL_TRACE"
            if link.get("status") == "ORIGIN_EXCEPTION_AND_FOLLOWUP_REPLAYED"
            and (link.get("origin_followup_event") or {}).get("disposition") == "seek_correction"
            and lifecycle_entry.get("entry_sha256")
            and applications
            and any(application.get("period_payout_context") for application in applications)
            else "INCOMPLETE_INTERNAL_TRACE"
        )
        core = {
            "format": "computecredit-abs-cash-exception-lifecycle-trace/1",
            "current_package_sha256": package_sha256,
            "origin_package_sha256": origin.get("package_sha256"),
            "origin_ledger_sha256": origin.get("ledger_sha256"),
            "origin_exception_sha256": origin.get("exception_sha256"),
            "origin_exception_row": link.get("origin_exception_row"),
            "evidence_custody": link.get("origin_evidence_custody", []),
            "followup_event": link.get("origin_followup_event"),
            "exception_disposition": (link.get("origin_followup_event") or {}).get("disposition"),
            "origin_replay_status": link.get("status", "ORIGIN_FOLLOWUP_SIDECAR_NOT_SUPPLIED"),
            "correction_id": correction.get("id"),
            "correction_sha256": correction.get("correction_sha256"),
            "correction_review_sha256": (correction.get("review") or {}).get("review_sha256"),
            "application_status": correction.get("application_status"),
            "applied_cents": correction.get("applied_cents"),
            "outstanding_cents": correction.get("outstanding_cents"),
            "applications": applications,
            "correction_lifecycle_entry_sha256": lifecycle_entry.get("entry_sha256"),
            "trace_status": trace_status,
            "trace_scope": "ORIGIN_EXCEPTION_TO_CUSTODY_FOLLOWUP_CORRECTION_AND_PERIOD_PAYOUT_CONTEXT; NO_INVESTOR_LEVEL_CORRECTION_ALLOCATION_OR_EXTERNAL_SETTLEMENT_INFERRED",
        }
        traces.append({**core, "trace_sha256": hashlib.sha256(canonical(core)).hexdigest()})
    trace_core = {
        "format": "computecredit-abs-cash-exception-lifecycle-traces/1",
        "current_package_sha256": package_sha256,
        "traces": traces,
        "trace_count": len(traces),
        "replayed_count": sum(
            trace.get("trace_status") == "COMPLETE_INTERNAL_TRACE"
            for trace in traces
        ),
    }
    return {**trace_core, "manifest_sha256": hashlib.sha256(canonical(trace_core)).hexdigest()}


def verify_cash_correction_evidence(
    record: dict,
    supplied_artifacts: dict[str, object] | None = None,
    authorization_trust_bundle: dict | None = None,
    authorization_trust_bundle_sha256: str | None = None,
) -> list[dict]:
    """Match separately held correction basis bytes to package commitments."""
    supplied = supplied_artifacts or {}
    known: dict[str, dict] = {}
    for correction in record.get("cash_corrections", []) or []:
        evidence = correction.get("evidence_artifact") or {}
        if evidence.get("status") == "ARTIFACT_BYTES_NOT_SUPPLIED":
            continue
        digest = evidence.get("evidence_sha256")
        if not _is_sha256(digest) or digest != correction.get("basis_evidence_sha256"):
            raise ValueError("Cash correction evidence commitment differs")
        if evidence.get("status") != "BYTES_RETAINED_AUTHORITY_UNVERIFIED":
            raise ValueError("Cash correction evidence status is not admissible")
        if evidence.get("evidence_classification") != correction.get("evidence_classification"):
            raise ValueError("Cash correction evidence classification differs")
        if type(evidence.get("byte_count")) is not int or evidence["byte_count"] <= 0:
            raise ValueError("Cash correction evidence byte count is invalid")
        known[digest] = evidence
    for remittance in record.get("remittances", []):
        for item in remittance.get("cash_adjustments", []) or []:
            correction = item.get("correction") or {}
            evidence = correction.get("evidence_artifact")
            if evidence is None:
                continue
            digest = evidence.get("evidence_sha256")
            if not _is_sha256(digest) or digest != correction.get("basis_evidence_sha256"):
                raise ValueError("Cash correction evidence commitment differs")
            if evidence.get("status") != "BYTES_RETAINED_AUTHORITY_UNVERIFIED":
                raise ValueError("Cash correction evidence status is not admissible")
            if evidence.get("evidence_classification") != correction.get("evidence_classification"):
                raise ValueError("Cash correction evidence classification differs")
            if type(evidence.get("byte_count")) is not int or evidence["byte_count"] <= 0:
                raise ValueError("Cash correction evidence byte count is invalid")
            previous = known.get(digest)
            if previous is not None and previous != evidence:
                raise ValueError("Cash correction evidence metadata differs across periods")
            known[digest] = evidence
    if set(supplied) - set(known):
        raise ValueError("A supplied cash correction evidence artifact is not referenced by this package")
    checks = []
    for digest, evidence in sorted(known.items()):
        value = supplied.get(digest)
        status = "ARTIFACT_BYTES_NOT_SUPPLIED"
        if value is not None:
            try:
                content = value if isinstance(value, bytes) else Path(value).read_bytes()
            except OSError as exc:
                raise ValueError(f"Cash correction evidence artifact cannot be read: {exc}") from exc
            if hashlib.sha256(content).hexdigest() != digest:
                raise ValueError("Cash correction evidence artifact digest differs")
            if len(content) != evidence["byte_count"]:
                raise ValueError("Cash correction evidence artifact byte count differs")
            status = "ARTIFACT_BYTES_MATCHED_UNVERIFIED"
        auth_manifest = evidence.get("authorization_manifest")
        auth_verification = None
        auth_status = evidence.get(
            "source_authorization_status", "SOURCE_AUTHORIZATION_NOT_SUPPLIED"
        )
        if auth_manifest is not None:
            from packages.servicing.abs_correction_authorization import (
                validate_manifest_binding,
                canonical_json as correction_authorization_canonical,
                verify_attestation,
            )

            correction = next(
                correction for correction in record.get("cash_corrections", [])
                if correction.get("basis_evidence_sha256") == digest
            )
            try:
                authorization_statement = validate_manifest_binding(
                    auth_manifest,
                    pool_id=correction["pool_id"],
                    correction_id=correction["id"],
                    evidence_classification=correction["evidence_classification"],
                    evidence_sha256=digest,
                )
            except (KeyError, ValueError) as exc:
                raise ValueError("ABS correction authorization manifest binding differs") from exc
            expected_statement_digest = hashlib.sha256(
                correction_authorization_canonical(authorization_statement)
            ).hexdigest()
            if (
                evidence.get("source_authorization_status")
                != "SOURCE_AUTHORIZATION_SIGNATURE_NOT_CHECKED"
                or evidence.get("authorization_statement_sha256") != expected_statement_digest
            ):
                raise ValueError("ABS correction authorization statement commitment differs")
            auth_status = "SOURCE_AUTHORIZATION_SIGNATURE_NOT_CHECKED"
            if authorization_trust_bundle is not None:
                if not _is_sha256(authorization_trust_bundle_sha256):
                    raise ValueError("Pinned ABS correction authorization trust bundle digest is required")
                try:
                    auth_verification = verify_attestation(
                        auth_manifest,
                        authorization_trust_bundle,
                        expected_bundle_sha256=authorization_trust_bundle_sha256,
                        pool_id=correction["pool_id"],
                        correction_id=correction["id"],
                        evidence_classification=correction["evidence_classification"],
                        evidence_sha256=digest,
                    )
                except ValueError as exc:
                    raise ValueError("ABS correction authorization signature is invalid") from exc
                auth_status = auth_verification["status"]
        elif (
            auth_status != "SOURCE_AUTHORIZATION_NOT_SUPPLIED"
            or evidence.get("authorization_statement_sha256") is not None
        ):
            raise ValueError("ABS correction source authorization status has no manifest")
        checks.append({
            "sha256": digest,
            "byte_count": evidence["byte_count"],
            "evidence_classification": evidence.get("evidence_classification"),
            "status": status,
            "source_authorization_status": auth_status,
            "source_authorization_verification": auth_verification,
            "scope": "BYTE_INTEGRITY_ONLY; SOURCE_AUTHORITY_AND_CONFIDENTIALITY_CLASSIFICATION_NOT_ESTABLISHED",
        })
    return checks


def verify_cash_correction_authority_evidence(
    record: dict, supplied_artifacts: dict[str, object] | None = None
) -> list[dict]:
    """Match transaction-authority document bytes separately from correction basis bytes."""
    supplied = supplied_artifacts or {}
    known: dict[str, dict] = {}
    for correction in record.get("cash_corrections", []) or []:
        artifact = correction.get("transaction_authority_artifact") or {}
        review = correction.get("review") or {}
        if not artifact:
            # Historical /6 records predate separate transaction-authority custody.
            continue
        if artifact.get("status") == "AUTHORITY_DOCUMENT_BYTES_NOT_SUPPLIED":
            if review.get("transaction_authority_evidence_sha256") not in (None, artifact.get("evidence_sha256")):
                raise ValueError("Transaction-authority review commitment differs from document metadata")
            continue
        digest = artifact.get("evidence_sha256")
        if (
            not _is_sha256(digest)
            or artifact.get("status") != "BYTES_RETAINED_TRANSACTION_AUTHORITY_UNVERIFIED"
            or artifact.get("evidence_classification") != correction.get("evidence_classification")
            or type(artifact.get("byte_count")) is not int
            or artifact["byte_count"] <= 0
            or review.get("decision") != "approve_future_offset"
            or review.get("transaction_authority_decision") != "permitted_for_future_offset"
            or review.get("transaction_authority_status") != "REVIEWER_ASSERTED_UNVERIFIED"
            or review.get("transaction_authority_document_status") != artifact.get("status")
            or review.get("transaction_authority_evidence_sha256") != digest
            or not isinstance(review.get("transaction_authority_reference"), str)
            or not review["transaction_authority_reference"].strip()
            or artifact.get("uploaded_by") == review.get("reviewed_by")
        ):
            raise ValueError("Transaction-authority document is not bound to an independent review")
        known[digest] = artifact
    for remittance in record.get("remittances", []):
        for item in remittance.get("cash_adjustments") or []:
            correction = item.get("correction") or {}
            artifact = correction.get("transaction_authority_artifact")
            if artifact is None:
                continue
            digest = artifact.get("evidence_sha256")
            if not _is_sha256(digest):
                raise ValueError("Applied correction has no transaction-authority document commitment")
            previous = known.get(digest)
            if previous is not None and previous != artifact:
                raise ValueError("Transaction-authority document metadata differs across periods")
            known[digest] = artifact
    if set(supplied) - set(known):
        raise ValueError("A supplied transaction-authority document is not referenced by this package")
    checks = []
    for digest, artifact in sorted(known.items()):
        status = "AUTHORITY_DOCUMENT_BYTES_NOT_SUPPLIED"
        if digest in supplied:
            value = supplied[digest]
            try:
                content = value if isinstance(value, bytes) else Path(value).read_bytes()
            except OSError as exc:
                raise ValueError(f"Transaction-authority document cannot be read: {exc}") from exc
            if hashlib.sha256(content).hexdigest() != digest:
                raise ValueError("Transaction-authority document digest differs")
            if len(content) != artifact["byte_count"]:
                raise ValueError("Transaction-authority document byte count differs")
            status = "ARTIFACT_BYTES_MATCHED_UNVERIFIED"
        checks.append({
            "sha256": digest,
            "byte_count": artifact["byte_count"],
            "evidence_classification": artifact.get("evidence_classification"),
            "review_reference": next(
                (correction.get("review", {}).get("transaction_authority_reference")
                 for correction in record.get("cash_corrections", [])
                 if correction.get("transaction_authority_artifact", {}).get("evidence_sha256") == digest),
                None,
            ),
            "status": status,
            "scope": "DOCUMENT_BYTE_INTEGRITY_ONLY; LEGAL_EFFECT_AND_INSTITUTIONAL_ACCEPTANCE_UNVERIFIED",
        })
    return checks


def verify_cash_correction_manifest(record: dict) -> dict:
    """Verify every correction proposal/review, including corrections with no current offset."""
    corrections = record.get("cash_corrections", [])
    if not isinstance(corrections, list):
        raise ValueError("ABS cash correction manifest is malformed")
    applications_by_correction: dict[str, list[dict]] = {}
    embedded_by_correction: dict[str, dict] = {}
    for remittance in record.get("remittances", []):
        for item in remittance.get("cash_adjustments", []) or []:
            correction = item.get("correction") or {}
            application = item.get("application") or {}
            correction_id = correction.get("id")
            applications_by_correction.setdefault(correction_id, []).append(application)
            embedded_by_correction[correction_id] = correction
    manifest_ids = set()
    total_outstanding = 0
    for correction in corrections:
        correction_id = correction.get("id")
        row_binding = correction.get("row_binding") or {}
        core = {
            key: value for key, value in correction.items()
            if key not in {
                "id", "row_binding", "review", "application_status", "applied_cents",
                "outstanding_cents", "application_count", "correction_sha256",
                "evidence_artifact", "transaction_authority_artifact",
            }
        }
        digest = correction.get("correction_sha256")
        if (
            not isinstance(correction_id, str)
            or correction_id in manifest_ids
            or correction.get("format") != "computecredit-abs-cash-correction/1"
            or not _is_sha256(digest)
            or hashlib.sha256(canonical(core)).hexdigest() != digest
            or row_binding.get("pool_id") != correction.get("pool_id")
            or row_binding.get("source_remittance_id") != correction.get("source_remittance_id")
            or row_binding.get("deal_id") != correction.get("deal_id")
            or row_binding.get("source_type") != correction.get("source_type")
            or row_binding.get("source_reference") != correction.get("source_reference")
            or row_binding.get("amount_cents") != correction.get("amount_cents")
        ):
            raise ValueError("ABS cash correction proposal binding or digest differs")
        origin = correction.get("origin_exception_binding")
        if origin is not None and (
            not _is_sha256(origin.get("package_sha256"))
            or not _is_sha256(origin.get("ledger_sha256"))
            or not _is_sha256(origin.get("exception_sha256"))
            or not _is_sha256(origin.get("followup_event_sha256"))
            or origin.get("exception_kind") != "SOURCE_CASH_EXCEPTION"
            or origin.get("exception_status") != "RECEIPT_DISPUTED_AFTER_ALLOCATION"
            or type(origin.get("followup_sequence")) is not int
            or origin.get("followup_sequence") < 1
            or not isinstance(origin.get("decision_reference"), str)
            or not origin.get("decision_reference")
        ):
            raise ValueError("ABS cash correction origin exception binding differs")
        manifest_ids.add(correction_id)
        review = correction.get("review")
        if review is not None:
            review_core = {
                key: value for key, value in review.items()
                if key not in {"id", "review_sha256"}
            }
            if (
                review.get("correction_id") != correction_id
                or review.get("correction_sha256") != digest
                or review.get("decision") not in {"approve_future_offset", "reject"}
                or not _is_sha256(review.get("review_sha256"))
                or hashlib.sha256(canonical(review_core)).hexdigest() != review.get("review_sha256")
                or review.get("transaction_authority_status") != "REVIEWER_ASSERTED_UNVERIFIED"
                or (
                    review.get("decision") == "approve_future_offset"
                    and review.get("transaction_authority_evidence_sha256")
                    != (correction.get("transaction_authority_artifact") or {}).get("evidence_sha256")
                )
                or review.get("source_authorization_status") != (
                    (correction.get("evidence_artifact") or {}).get(
                        "source_authorization_status", "SOURCE_AUTHORIZATION_NOT_SUPPLIED"
                    )
                )
                or review.get("reviewed_by") in {
                    correction.get("prepared_by"),
                    correction.get("source_receipt_verified_by"),
                    correction.get("dispute_reviewed_by"),
                    (correction.get("evidence_artifact") or {}).get("uploaded_by"),
                    (correction.get("transaction_authority_artifact") or {}).get("uploaded_by"),
                }
            ):
                raise ValueError("ABS cash correction independent review binding differs")
            if review.get("decision") == "approve_future_offset" and (
                (correction.get("evidence_artifact") or {}).get("status")
                != "BYTES_RETAINED_AUTHORITY_UNVERIFIED"
                or review.get("evidence_sha256") != correction.get("basis_evidence_sha256")
                or review.get("transaction_authority_decision") != "permitted_for_future_offset"
                or (correction.get("transaction_authority_artifact") or {}).get("status")
                != "BYTES_RETAINED_TRANSACTION_AUTHORITY_UNVERIFIED"
                or review.get("transaction_authority_document_status")
                != "BYTES_RETAINED_TRANSACTION_AUTHORITY_UNVERIFIED"
            ):
                raise ValueError("Approved cash correction is missing its evidence commitment")
        embedded = embedded_by_correction.get(correction_id)
        if embedded is not None and any(
            embedded.get(key) != correction.get(key)
            for key in ("correction_sha256", "review", "evidence_artifact", "transaction_authority_artifact")
        ):
            raise ValueError("ABS cash correction application differs from its manifest")
        applications = applications_by_correction.get(correction_id, [])
        if len(applications) != correction.get("application_count"):
            raise ValueError("ABS cash correction application count differs from its manifest")
        applied = sum(
            item.get("amount_cents", 0) for item in applications
            if type(item.get("amount_cents")) is int
        )
        outstanding = max(0, correction.get("amount_cents", 0) - applied)
        if (
            applied != correction.get("applied_cents")
            or outstanding != correction.get("outstanding_cents")
        ):
            raise ValueError("ABS cash correction balance differs from its period applications")
        total_outstanding += outstanding
    if set(applications_by_correction) - manifest_ids:
        raise ValueError("ABS correction application is missing its manifest proposal")
    return {
        "corrections_verified": len(corrections),
        "corrections_with_applications": len(applications_by_correction),
        "outstanding_cents": total_outstanding,
        "scope": "PROPOSAL_REVIEW_APPLICATION_AND_EVIDENCE_COMMITMENTS_REPLAYED; SOURCE_AUTHORITY_AND_ACCEPTANCE_UNVERIFIED",
    }


def cross_reconcile_cash_sources(
    abs_record: dict, facility_packages: list[dict]
) -> dict:
    """Match ABS cash sources to facility events by deal, reference, cents, digest, and status.

    This checks byte-integrity-protected internal links only. It does not establish
    who produced a record, whether a receipt settled, or whether a source was authorized.
    """
    facilities = {}
    for package in facility_packages:
        record = package["record"]
        deal_id = (record.get("facility") or {}).get("id")
        if not deal_id:
            deal_id = record.get("deal_id") or package.get("deal_id")
        if not isinstance(deal_id, str) or not deal_id:
            raise ValueError("Facility package is missing its deal ID")
        if deal_id in facilities:
            raise ValueError("Duplicate facility package supplied for cash linkage")
        facilities[deal_id] = record

    links = []
    used_targets = set()
    exceptions = []
    for remittance in abs_record.get("remittances", []):
        for exception in remittance.get("cash_source_exceptions") or []:
            exceptions.append({
                "remittance_id": remittance.get("id"),
                "period_index": remittance.get("period_index"),
                "deal_id": exception.get("deal_id"),
                "facility_event_reference": exception.get("posting_reference"),
                "receipt_reference": exception.get("receipt_reference"),
                "amount_cents": exception.get("amount_cents"),
                "status": exception.get("status"),
                "review_event_sha256": exception.get("review_event_sha256"),
                "prior_remittance_id": exception.get("prior_remittance_id"),
                "prior_period_index": exception.get("prior_period_index"),
                "prior_receipt_reference": exception.get("prior_receipt_reference"),
                "prior_amount_cents": exception.get("prior_amount_cents"),
                "reason": exception.get("reason"),
            })
        for source in remittance.get("cash_sources") or []:
            deal_id = source.get("deal_id")
            source_type = source.get("source_type")
            if source_type not in {
                "servicing_repay",
                "recovery_proceeds",
                "rvi_payout",
            }:
                status = "SOURCE_TYPE_NOT_LINKED"
                match = None
            elif deal_id not in facilities:
                status = "FACILITY_PACKAGE_NOT_SUPPLIED"
                match = None
            else:
                reference_field, target_amount, target_records = {
                    "servicing_repay": (
                        "posting_reference",
                        lambda item: item.get("amount_cents"),
                        [
                            {**event, "_effective_receipt_review": _effective_servicing_receipt_review(event)}
                            for event in facilities[deal_id].get("servicing", [])
                            if event.get("action") == "repay"
                        ],
                    ),
                    "recovery_proceeds": (
                        "disposition_reference",
                        lambda item: (item.get("command") or {}).get("proceeds_cents"),
                        [
                            {
                                **case["disposition"],
                                "_case_id": case.get("case_id"),
                                "_disposition_id": case["disposition"].get("id"),
                                "_receipt_evidence_sha256": next(
                                    (
                                        (event.get("receipt_review") or {}).get(
                                            "evidence_sha256"
                                        )
                                        for event in case.get("history", [])
                                        if event.get("action")
                                        == "recovery proceeds receipt reviewed"
                                    ),
                                    None,
                                ),
                                "_receipt_status": next(
                                    (
                                        (event.get("receipt_review") or {}).get("status")
                                        for event in case.get("history", [])
                                        if event.get("action")
                                        == "recovery proceeds receipt reviewed"
                                    ),
                                    None,
                                ),
                                "_receipt_reference": next(
                                    (
                                        (event.get("receipt_review") or {}).get(
                                            "receipt_reference"
                                        )
                                        for event in case.get("history", [])
                                        if event.get("action")
                                        == "recovery proceeds receipt reviewed"
                                    ),
                                    None,
                                ),
                                "_receipt_review_count": sum(
                                    1
                                    for event in case.get("history", [])
                                    if event.get("action")
                                    == "recovery proceeds receipt reviewed"
                                ),
                                "_receipt_disposition_sha256": next(
                                    (
                                        (event.get("receipt_review") or {}).get(
                                            "disposition_source_sha256"
                                        )
                                        for event in case.get("history", [])
                                        if event.get("action")
                                        == "recovery proceeds receipt reviewed"
                                    ),
                                    None,
                                ),
                            }
                            for case in facilities[deal_id].get("recovery", [])
                            if isinstance(case.get("disposition"), dict)
                        ],
                    ),
                    "rvi_payout": (
                        "remark_reference",
                        lambda item: (item.get("rvi_claim") or {}).get("rvi_payout_cents"),
                        facilities[deal_id].get("collateral_remarks", []),
                    ),
                }[source_type]
                source_reference = source.get(reference_field)
                if not isinstance(source_reference, str) or not source_reference:
                    status = "SOURCE_REFERENCE_MISSING"
                    match = None
                else:
                    matches = [
                        item for item in target_records
                        if (
                            ((item.get("command") or {}).get("reference"))
                            if source_type == "recovery_proceeds"
                            else item.get("reference")
                        ) == source_reference
                    ]
                    if not matches:
                        status = "NO_MATCHING_FACILITY_EVENT"
                        match = None
                    elif len(matches) > 1:
                        status = "AMBIGUOUS_FACILITY_EVENT"
                        match = None
                    else:
                        match = matches[0]
                        target = (deal_id, source_type, source_reference)
                        if target in used_targets:
                            status = "FACILITY_EVENT_LINK_REUSED"
                        else:
                            used_targets.add(target)
                            if source.get("amount_cents") != target_amount(match):
                                status = "EVENT_AMOUNT_MISMATCH"
                            else:
                                source_digest = source.get("evidence_sha256")
                                facility_digest = _facility_receipt_digest(
                                    source_type, match
                                )
                                if not _is_sha256(source_digest):
                                    status = "ABS_RECEIPT_DIGEST_MISSING"
                                elif not _is_sha256(facility_digest):
                                    status = "FACILITY_RECEIPT_DIGEST_MISSING"
                                elif source_digest != facility_digest:
                                    status = "RECEIPT_DIGEST_MISMATCH"
                                elif not _facility_receipt_status(source_type, match):
                                    status = "FACILITY_RECEIPT_STATUS_MISSING"
                                elif source.get("receipt_status") != _facility_receipt_status(
                                    source_type, match
                                ):
                                    status = "RECEIPT_STATUS_MISMATCH"
                                elif source.get("reference") != _facility_receipt_reference(
                                    source_type, match
                                ):
                                    status = "RECEIPT_REFERENCE_MISMATCH"
                                elif (
                                    source_type == "servicing_repay"
                                    and source.get("source_attestation")
                                    != (match.get("_effective_receipt_review") or match.get("receipt_review") or {}).get("source_attestation")
                                ):
                                    status = "SOURCE_RECEIPT_ATTESTATION_MISMATCH"
                                elif (
                                    source_type == "servicing_repay"
                                    and source.get("receipt_review_event_sha256")
                                    != ((match.get("receipt_review_history") or [])[-1].get("event_sha256") if match.get("receipt_review_history") else None)
                                ):
                                    status = "RECEIPT_REVIEW_REVISION_MISMATCH"
                                elif (
                                    source_type == "recovery_proceeds"
                                    and match.get("_receipt_review_count") != 1
                                ):
                                    status = "FACILITY_RECEIPT_REVIEW_COUNT_MISMATCH"
                                elif (
                                    source_type == "recovery_proceeds"
                                    and match.get("_receipt_disposition_sha256")
                                    != match.get("source_sha256")
                                ):
                                    status = "DISPOSITION_DIGEST_MISMATCH"
                                else:
                                    status = (
                                        "REFERENCE_AMOUNT_DIGEST_AND_STATUS_MATCHED"
                                    )
            draw_permission_lineage = {
                "status": "NOT_LINKED_TO_DRAW_AUTHORIZATION",
                "draw_review_id": None,
                "draw_permission_status": None,
                "draw_permission_report_sha256": None,
                "funding_instructions": [],
                "scope": "NO_DIRECT_DRAW_REVIEW_REFERENCE_ON_THIS_CASH_SOURCE",
            }
            if source_type == "servicing_repay" and match is not None:
                draw_review_id = match.get("review_id")
                authorization = next(
                    (
                        item for item in facilities[deal_id].get("authorizations", [])
                        if item.get("review_id") == draw_review_id
                    ),
                    None,
                )
                if authorization is None:
                    draw_permission_lineage.update(
                        status="DRAW_AUTHORIZATION_NOT_FOUND",
                        draw_review_id=draw_review_id,
                        scope="SERVICING_EVENT_REFERENCES_A_DRAW_REVIEW_WITHOUT_EXPORTED_AUTHORIZATION",
                    )
                else:
                    permission_report = authorization.get("oracle_permission_decision")
                    permission_status = (
                        permission_report.get("status")
                        if isinstance(permission_report, dict)
                        else None
                    )
                    permission_digest = (
                        permission_report.get("sha256")
                        if isinstance(permission_report, dict)
                        else None
                    )
                    if isinstance(permission_report, dict):
                        report_body = dict(permission_report)
                        claimed_digest = report_body.pop("sha256", None)
                        if not _is_sha256(claimed_digest) or hashlib.sha256(
                            canonical(report_body)
                        ).hexdigest() != claimed_digest:
                            raise ValueError(
                                "Servicing cash source draw permission report digest differs"
                            )
                        permission_link_status = "DRAW_PERMISSION_REPORT_DIGEST_MATCHED"
                    else:
                        permission_link_status = "DRAW_PERMISSION_REPORT_NOT_RECORDED"
                    funding_instruction_links = []
                    for instruction in facilities[deal_id].get("draw_funding_instructions", []):
                        if instruction.get("review_id") != draw_review_id:
                            continue
                        funding_report = instruction.get("oracle_permission_decision")
                        funding_report_digest = (
                            funding_report.get("sha256")
                            if isinstance(funding_report, dict)
                            else None
                        )
                        if isinstance(funding_report, dict):
                            funding_report_body = dict(funding_report)
                            funding_claimed_digest = funding_report_body.pop("sha256", None)
                            if (
                                not _is_sha256(funding_claimed_digest)
                                or hashlib.sha256(canonical(funding_report_body)).hexdigest()
                                != funding_claimed_digest
                                or instruction.get("oracle_permission_decision_sha256")
                                != funding_claimed_digest
                            ):
                                raise ValueError(
                                    "Servicing cash source funding permission report digest differs"
                                )
                        funding_instruction_links.append({
                            "instruction_reference": instruction.get("instruction_reference"),
                            "instruction_sha256": instruction.get("instruction_sha256"),
                            "permission_status": (
                                funding_report.get("status")
                                if isinstance(funding_report, dict)
                                else "PERMISSION_REPORT_NOT_RECORDED"
                            ),
                            "permission_report_sha256": funding_report_digest,
                        })
                    draw_permission_lineage.update(
                        status=permission_link_status,
                        draw_review_id=draw_review_id,
                        draw_permission_status=permission_status or "PERMISSION_REPORT_NOT_RECORDED",
                        draw_permission_report_sha256=permission_digest,
                        funding_instructions=funding_instruction_links,
                        scope=(
                            "DRAW_AUTHORIZATION_AND_FUNDING_PERMISSION_REPORT_DIGESTS_LINKED_BY_SERVICING_REVIEW_ID; "
                            "SOURCE_AUTHORITY_AND_PAYMENT_SETTLEMENT_NOT_ESTABLISHED"
                        ),
                    )
            links.append(
                {
                    "remittance_id": remittance.get("id"),
                    "period_index": remittance.get("period_index"),
                    "period_ref": remittance.get("period_ref"),
                    "deal_id": deal_id,
                    "source_type": source.get("source_type"),
                    "receipt_reference": source.get("reference"),
                    "facility_event_reference": next(
                        (
                            source.get(field)
                            for field in (
                                "posting_reference",
                                "disposition_reference",
                                "remark_reference",
                            )
                            if source.get(field)
                        ),
                        None,
                    ),
                    "recovery_case_id": (
                        match.get("_case_id")
                        if source_type == "recovery_proceeds" and match is not None
                        else None
                    ),
                    "recovery_disposition_id": (
                        match.get("_disposition_id")
                        if source_type == "recovery_proceeds" and match is not None
                        else None
                    ),
                    "amount_cents": source.get("amount_cents"),
                    "evidence_sha256": source.get("evidence_sha256"),
                    "prepared_by": source.get("recorded_by"),
                    "evidence_custodian": source.get("verified_by"),
                    "reviewed_by": source.get("receipt_verified_by"),
                    "facility_evidence_sha256": (
                        _facility_receipt_digest(source_type, match)
                        if match is not None
                        else None
                    ),
                    "receipt_status": source.get("receipt_status"),
                    "facility_receipt_status": (
                        _facility_receipt_status(source_type, match)
                        if match is not None
                        else None
                    ),
                    "facility_event_cents": (
                        (
                            match.get("amount_cents")
                            if source_type == "servicing_repay"
                            else (match.get("command") or {}).get("proceeds_cents")
                            if source_type == "recovery_proceeds"
                            else (match.get("rvi_claim") or {}).get("rvi_payout_cents")
                        )
                        if match is not None
                        else None
                    ),
                    "draw_permission_lineage": draw_permission_lineage,
                    "status": status,
                }
            )
    counts = {}
    for link in links:
        counts[link["status"]] = counts.get(link["status"], 0) + 1
    return {
        "facility_packages_supplied": len(facility_packages),
        "cash_source_count": len(links),
        "status_counts": counts,
        "links": links,
        "exception_count": len(exceptions),
        "exceptions": exceptions,
        "scope": (
            "PACKAGE_INTEGRITY_AND_INTERNAL_REFERENCE/CENT/RECEIPT_DIGEST/STATUS_MATCHES_ONLY; "
            "SOURCE_AUTHORITY_SETTLEMENT_AND_CASH_CUSTODY_NOT_ESTABLISHED"
        ),
    }


def _is_sha256(value) -> bool:
    return isinstance(value, str) and len(value) == 64 and all(
        char in "0123456789abcdef" for char in value
    )


def _effective_servicing_receipt_review(event: dict) -> dict | None:
    review = event.get("receipt_review")
    disputed = False
    for change in event.get("receipt_review_history") or []:
        if change.get("action") == "amend":
            review = change.get("replacement_review")
            disputed = False
        elif change.get("action") == "dispute":
            disputed = True
    if review is not None and disputed:
        return {**review, "status": "RECEIPT_DISPUTED_NOT_COLLECTIBLE"}
    return review


def _facility_receipt_digest(source_type: str, event: dict) -> str | None:
    if source_type == "servicing_repay":
        review = event.get("_effective_receipt_review") or event.get("receipt_review") or {}
        receipt_evidence = event.get("receipt_evidence") or {}
        return (
            review.get("evidence_sha256")
            or event.get("receipt_source_sha256")
            or event.get("evidence_sha256")
            or receipt_evidence.get("artifact_sha256")
        )
    if source_type == "recovery_proceeds":
        return event.get("_receipt_evidence_sha256")
    if source_type == "rvi_payout":
        review = event.get("receipt_review") or {}
        claim = event.get("rvi_claim") or {}
        return (
            review.get("evidence_sha256")
            or claim.get("receipt_source_sha256")
            or claim.get("evidence_sha256")
        )
    return None


def _facility_receipt_reference(source_type: str, event: dict) -> str | None:
    if source_type == "recovery_proceeds":
        return event.get("_receipt_reference")
    if source_type == "servicing_repay":
        return (event.get("_effective_receipt_review") or event.get("receipt_review") or {}).get("receipt_reference") or event.get(
            "receipt_reference"
        )
    if source_type == "rvi_payout":
        return (event.get("receipt_review") or {}).get("receipt_reference") or (
            event.get("rvi_claim") or {}
        ).get("receipt_reference")
    return None


def _facility_receipt_status(source_type: str, event: dict) -> str | None:
    if source_type == "servicing_repay":
        review = event.get("_effective_receipt_review") or event.get("receipt_review") or {}
        if review.get("evidence_sha256"):
            return review.get("status")
        return event.get("receipt_status")
    if source_type == "recovery_proceeds":
        return event.get("_receipt_status")
    if source_type == "rvi_payout":
        review = event.get("receipt_review") or {}
        claim = event.get("rvi_claim") or {}
        if review.get("evidence_sha256"):
            return review.get("status")
        return claim.get("payment_status")
    return None


def verify_abs_package(
    pkg: dict,
    trusted_pubkeys: set[str] | None = None,
    trust_bundle: dict | None = None,
    require_quorum: bool = False,
    required_roles: set[str] | None = None,
    cash_receipt_artifacts: dict[str, object] | None = None,
    facility_packages: list[dict] | None = None,
    require_cash_receipt_artifacts: bool = True,
    distribution_receipt_artifacts: dict[str, object] | None = None,
    require_distribution_receipt_artifacts: bool = True,
    distribution_statement_artifacts: dict[str, object] | None = None,
    require_distribution_statement_artifacts: bool = True,
    facility_receipt_artifacts: dict[str, object] | None = None,
    require_facility_receipt_artifacts: bool = True,
    facility_recovery_receipt_artifacts: dict[str, object] | None = None,
    require_facility_recovery_receipt_artifacts: bool = True,
    servicing_receipt_trust_bundle: dict | None = None,
    servicing_receipt_trust_bundle_sha256: str | None = None,
    cash_correction_evidence_artifacts: dict[str, object] | None = None,
    cash_correction_authority_artifacts: dict[str, object] | None = None,
    correction_authorization_trust_bundle: dict | None = None,
    correction_authorization_trust_bundle_sha256: str | None = None,
    cash_exception_followups: dict | list | None = None,
) -> dict:
    if (
        require_quorum or pkg.get("quorum_status") == "ATTESTED_FINAL"
    ) and trusted_pubkeys is None and trust_bundle is None:
        raise ValueError("Trusted public keys are required to verify signer quorum")
    record = pkg["record"]
    if pkg["sha256"] != hashlib.sha256(canonical(record)).hexdigest():
        raise ValueError("ABS investor package digest differs")
    package_format = record.get("format")
    if package_format not in {
        "computecredit-abs-trustee/1",
        "computecredit-abs-trustee/2",
        "computecredit-abs-trustee/3",
        "computecredit-abs-trustee/4",
        "computecredit-abs-trustee/5",
        "computecredit-abs-trustee/6",
        "computecredit-abs-trustee/7",
        "computecredit-abs-trustee/8",
    }:
        raise ValueError("Unknown ABS investor package format")
    if package_format == "computecredit-abs-trustee/3" and any(
        field not in record
        for field in ("distribution_plans", "distribution_receipt_reviews")
    ):
        raise ValueError("ABS v3 package is missing distribution settlement manifests")
    if package_format in {"computecredit-abs-trustee/4", "computecredit-abs-trustee/5", "computecredit-abs-trustee/6", "computecredit-abs-trustee/7", "computecredit-abs-trustee/8"} and any(
        field not in record
        for field in ("distribution_plans", "distribution_receipt_reviews", "distribution_statements")
    ):
        raise ValueError("ABS v4 package is missing payout statement manifests")
    if package_format in {"computecredit-abs-trustee/6", "computecredit-abs-trustee/7", "computecredit-abs-trustee/8"} and "cash_corrections" not in record:
        raise ValueError("ABS correction package is missing its cash correction manifest")
    if package_format in {"computecredit-abs-trustee/7", "computecredit-abs-trustee/8"}:
        sealed_ledger = record.get("cash_exception_ledger")
        if not isinstance(sealed_ledger, dict):
            raise ValueError("ABS v7 package is missing its sealed cash exception ledger")
    allocation_witness = (
        verify_cash_allocation_witness(record)
        if package_format in {"computecredit-abs-trustee/2", "computecredit-abs-trustee/3", "computecredit-abs-trustee/4", "computecredit-abs-trustee/5", "computecredit-abs-trustee/6", "computecredit-abs-trustee/7", "computecredit-abs-trustee/8"}
        else None
    )
    distribution_summary = (
        verify_distribution_plans(record)
        if package_format in {"computecredit-abs-trustee/3", "computecredit-abs-trustee/4", "computecredit-abs-trustee/5", "computecredit-abs-trustee/6", "computecredit-abs-trustee/7", "computecredit-abs-trustee/8"}
        else {
            "plans_verified": 0,
            "payments_planned": 0,
            "payments_with_receipt_review": 0,
            "payments_awaiting_receipt_review": 0,
            "planned_cents_by_component": {},
            "receipt_reviewed_cents": 0,
            "receipt_review_status": "NO_DISTRIBUTION_PLANS",
            "scope": "NO_DISTRIBUTION_PLANS_IN_LEGACY_PACKAGE",
        }
    )
    distribution_statement_summary = (
        verify_distribution_statements(record)
        if package_format in {"computecredit-abs-trustee/4", "computecredit-abs-trustee/5", "computecredit-abs-trustee/6", "computecredit-abs-trustee/7", "computecredit-abs-trustee/8"}
        else {
            "statements_verified": 0,
            "matched_statement_cents": 0,
            "exception_cents": 0,
            "exception_count": 0,
            "source_status": "NO_DISTRIBUTION_STATEMENTS_IN_LEGACY_PACKAGE",
        }
    )

    pool_check = verify_abs_pool(record["pool"])
    seen_receipt_keys = set()
    receipt_status_counts = {}
    receipt_status_cents = {}
    collected_cash_cents = 0
    for remit in record["remittances"]:
        sources = remit.get("cash_sources")
        if (
            remit.get("collected_cash_cents", 0) > 0 or sources
        ) and remit.get("cash_source_binding_version") not in {1, 2}:
            raise ValueError(
                f"Remittance period {remit['period_index']} has cash sources not bound by its hash chain"
            )
        if sources is not None:
            source_sum = 0
            for src in sources:
                key = (src["deal_id"], src["source_type"], src["reference"])
                if key in seen_receipt_keys:
                    raise ValueError(f"Duplicate cash receipt across periods: {key}")
                if src.get("receipt_status") not in CASH_SOURCE_RECEIPT_STATUSES.get(
                    src["source_type"], ()
                ):
                    raise ValueError(f"Cash receipt status is not admissible for source type: {key}")
                seen_receipt_keys.add(key)
                status = src["receipt_status"]
                receipt_status_counts[status] = receipt_status_counts.get(status, 0) + 1
                receipt_status_cents[status] = (
                    receipt_status_cents.get(status, 0) + src["amount_cents"]
                )
                source_sum += src["amount_cents"]
            if source_sum != remit["collected_cash_cents"]:
                raise ValueError(
                    f"Remittance period {remit['period_index']} collected cash differs from underlying facility receipts"
                )
        collected_cash_cents += remit["collected_cash_cents"]

    chain_check = verify_remittance_chain(record["pool"], record["remittances"])
    cash_correction_manifest = (
        verify_cash_correction_manifest(record)
        if package_format in {"computecredit-abs-trustee/6", "computecredit-abs-trustee/7", "computecredit-abs-trustee/8"}
        else {
            "corrections_verified": 0,
            "corrections_with_applications": chain_check["cash_correction_applications_verified"],
            "outstanding_cents": chain_check["cash_correction_outstanding_cents"],
            "scope": "LEGACY_PACKAGE_WITHOUT_CORRECTION_MANIFEST",
        }
    )
    cash_correction_lifecycle = (
        verify_cash_correction_lifecycle(record)
        if package_format == "computecredit-abs-trustee/8"
        else {
            "corrections_verified": 0,
            "applications_verified": 0,
            "scope": "LEGACY_PACKAGE_WITHOUT_CASH_CORRECTION_LIFECYCLE_MANIFEST",
        }
    )
    cash_correction_evidence_checks = verify_cash_correction_evidence(
        record,
        cash_correction_evidence_artifacts,
        correction_authorization_trust_bundle,
        correction_authorization_trust_bundle_sha256,
    )
    cash_correction_authority_checks = verify_cash_correction_authority_evidence(
        record, cash_correction_authority_artifacts
    )
    if package_format in {"computecredit-abs-trustee/6", "computecredit-abs-trustee/7", "computecredit-abs-trustee/8"} and any(
        not (item.get("correction") or {}).get("evidence_artifact")
        for remit in record.get("remittances", [])
        for item in remit.get("cash_adjustments", []) or []
    ):
        raise ValueError("ABS v6 correction applications must bind retained evidence metadata")
    receipt_artifact_checks = check_cash_receipt_artifacts(
        pkg, cash_receipt_artifacts
    )
    distribution_receipt_checks = check_distribution_receipt_artifacts(
        pkg, distribution_receipt_artifacts
    )
    distribution_statement_checks = check_distribution_statement_artifacts(
        pkg, distribution_statement_artifacts
    )
    cash_sources = [
        source
        for remit in record["remittances"]
        for source in (remit.get("cash_sources") or [])
    ]
    cash_artifact_bytes_matched = (
        len(receipt_artifact_checks) == len(cash_sources)
        and all(
            item["status"] == "ARTIFACT_DIGEST_MATCHED_UNVERIFIED"
            for item in receipt_artifact_checks
        )
    )
    if require_cash_receipt_artifacts and not cash_artifact_bytes_matched:
        raise ValueError(
            "Required cash receipt artifacts must all be supplied and digest-matched"
        )
    distribution_receipt_bytes_matched = (
        len(distribution_receipt_checks) == len(record.get("distribution_receipt_reviews", []))
        and all(item["status"] == "ARTIFACT_DIGEST_MATCHED_UNVERIFIED" for item in distribution_receipt_checks)
    )
    if require_distribution_receipt_artifacts and distribution_receipt_checks and not distribution_receipt_bytes_matched:
        raise ValueError("Required distribution receipt artifacts must all be supplied and digest-matched")
    distribution_statement_bytes_matched = (
        len(distribution_statement_checks) == len(record.get("distribution_statements", []))
        and all(
            item["status"] == "ARTIFACT_DIGEST_AND_RECONCILIATION_MATCHED_UNVERIFIED"
            for item in distribution_statement_checks
        )
    )
    if require_distribution_statement_artifacts and distribution_statement_checks and not distribution_statement_bytes_matched:
        raise ValueError("Required distribution statement artifacts must all be supplied and reconciliation-matched")
    attestation_info = None
    verified_attestations = []
    quorum_info = None
    raw_attestations = pkg.get("attestations")
    if pkg.get("attestation") is not None or raw_attestations is not None:
        from apps.api.security.attestation import verify_attestation

        if pkg.get("attestation") is not None:
            attestation_info = verify_attestation(
                pkg["sha256"],
                pkg["attestation"],
                trusted_pubkeys=trusted_pubkeys,
                trust_bundle=trust_bundle,
            )
        if raw_attestations is not None:
            verified_attestations = [
                verify_attestation(
                    pkg["sha256"],
                    att,
                    trusted_pubkeys=trusted_pubkeys,
                    trust_bundle=trust_bundle,
                )
                for att in raw_attestations
            ]
        elif attestation_info is not None:
            verified_attestations = [attestation_info]
    elif trusted_pubkeys is not None or trust_bundle is not None:
        raise ValueError("Missing Ed25519 attestation")

    integrity_verified = True
    signature_verified = bool(verified_attestations)
    trust_established = signature_verified and (
        trusted_pubkeys is not None or trust_bundle is not None
    )
    verification_complete = integrity_verified and trust_established

    if require_quorum or pkg.get("quorum_status") == "ATTESTED_FINAL":
        from apps.api.security.attestation import verify_quorum

        att_list = (
            raw_attestations
            if raw_attestations is not None
            else ([pkg["attestation"]] if pkg.get("attestation") is not None else [])
        )
        quorum_info = verify_quorum(
            pkg["sha256"],
            att_list,
            required_roles=required_roles,
            min_signers=2,
            trusted_pubkeys=trusted_pubkeys,
            trust_bundle=trust_bundle,
        )

    if package_format in {"computecredit-abs-trustee/7", "computecredit-abs-trustee/8"}:
        verify_cash_exception_ledger(sealed_ledger)
        ledger_input_record = {key: value for key, value in record.items() if key != "cash_exception_ledger"}
        expected_sealed_ledger = build_cash_exception_ledger(
            ledger_input_record,
            package_sha256=hashlib.sha256(canonical(ledger_input_record)).hexdigest(),
        )
        if sealed_ledger != expected_sealed_ledger:
            raise ValueError("ABS v7 sealed cash exception ledger differs from its package inputs")
    cash_exception_followup_replay = verify_cash_exception_followup_bundle(
        record, pkg["sha256"], cash_exception_followups, facility_packages
    )

    result = dict(
        verified=verification_complete,
        integrity_verified=integrity_verified,
        signature_verified=signature_verified,
        signer_trust_established=trust_established,
        trust_bundle_status=(
            "TRUST_BUNDLE_CHECKED" if trust_bundle is not None else None
        ),
        format=record["format"],
        cash_allocation_witness=allocation_witness,
        distribution_settlement=distribution_summary,
        distribution_statement_reconciliation=distribution_statement_summary,
        distribution_evidence_summary=summarize_distribution_evidence(
            record.get("distribution_plans", []),
            record.get("distribution_receipt_reviews", []),
            record.get("distribution_statements", []),
            record.get("remittances", []),
        ),
        distribution_statement_artifact_bytes_status=(
            "ALL_REQUIRED_BYTES_AND_RECONCILIATIONS_MATCHED_UNVERIFIED"
            if distribution_statement_checks and distribution_statement_bytes_matched
            else "NOT_SUPPLIED_OR_INCOMPLETE"
            if distribution_statement_checks
            else "NO_DISTRIBUTION_STATEMENT_ARTIFACTS_REFERENCED"
        ),
        distribution_receipt_artifact_bytes_status=(
            "ALL_REQUIRED_BYTES_MATCHED_UNVERIFIED"
            if distribution_receipt_checks and distribution_receipt_bytes_matched
            else "NOT_SUPPLIED_OR_INCOMPLETE"
            if distribution_receipt_checks
            else "NO_DISTRIBUTION_RECEIPT_ARTIFACTS_REFERENCED"
        ),
        pool=pool_check["reference"],
        periods_verified=chain_check["periods_verified"],
        receipts_reconciled=len(seen_receipt_keys),
        receipt_status_counts=receipt_status_counts,
        receipt_status_cents=receipt_status_cents,
        collected_cash_cents=collected_cash_cents,
        cash_correction_summary={
            "applications_verified": chain_check["cash_correction_applications_verified"],
            "offset_cents": chain_check["cash_correction_offset_cents"],
            "outstanding_cents": chain_check["cash_correction_outstanding_cents"],
        },
        cash_correction_manifest=cash_correction_manifest,
        cash_correction_lifecycle=cash_correction_lifecycle,
        cash_correction_evidence=cash_correction_evidence_checks,
        cash_correction_authority_documents=cash_correction_authority_checks,
        cash_source_manifests_bound=chain_check["cash_source_manifests_bound"],
        legacy_unbound_source_manifests=chain_check[
            "legacy_unbound_source_manifests"
        ],
        final_balances=chain_check["final_balances"],
        chain_head_sha256=chain_check["chain_head_sha256"],
        attestation=attestation_info,
        attestations=verified_attestations,
        quorum_status=pkg.get("quorum_status"),
        quorum=quorum_info,
        cash_receipt_artifact_bytes_status=(
            "ALL_REQUIRED_BYTES_MATCHED_UNVERIFIED"
            if cash_sources and cash_artifact_bytes_matched
            else "NOT_SUPPLIED_OR_INCOMPLETE"
            if cash_sources
            else "NO_CASH_RECEIPT_ARTIFACTS_REQUIRED"
        ),
    )
    if receipt_artifact_checks:
        result["cash_receipt_artifact_checks"] = receipt_artifact_checks
    if distribution_receipt_checks:
        result["distribution_receipt_artifact_checks"] = distribution_receipt_checks
    if distribution_statement_checks:
        result["distribution_statement_artifact_checks"] = distribution_statement_checks
    if facility_packages is None and facility_recovery_receipt_artifacts:
        raise ValueError(
            "Facility recovery receipt artifacts require included facility files"
        )
    if facility_packages is not None:
        from packages.reviewer.verify import (
            check_recovery_receipt_artifacts,
            referenced_servicing_receipt_artifact_digests,
            verify as verify_facility,
        )

        receipt_digests_by_facility = [
            referenced_servicing_receipt_artifact_digests(
                (facility_package.get("record") or {}).get("statements", []),
                (facility_package.get("record") or {}).get("servicing", []),
            )
            for facility_package in facility_packages
        ]
        referenced_facility_receipt_digests = set().union(
            *receipt_digests_by_facility
        )
        if set(facility_receipt_artifacts or {}) - referenced_facility_receipt_digests:
            raise ValueError(
                "A supplied facility receipt artifact is not referenced by the included facility files"
            )
        recovery_receipt_digests_by_facility = [
            {
                item["evidence_sha256"]
                for item in check_recovery_receipt_artifacts(
                    (facility_package.get("record") or {}).get("recovery", [])
                )
            }
            for facility_package in facility_packages
        ]
        referenced_facility_recovery_receipt_digests = set().union(
            *recovery_receipt_digests_by_facility
        )
        if set(facility_recovery_receipt_artifacts or {}) - referenced_facility_recovery_receipt_digests:
            raise ValueError(
                "A supplied facility recovery receipt artifact is not referenced by the included facility files"
            )
        facility_verifications = []
        for facility_package, referenced_digests, referenced_recovery_digests in zip(
            facility_packages,
            receipt_digests_by_facility,
            recovery_receipt_digests_by_facility,
            strict=True,
        ):
            facility_artifacts = {
                digest: artifact
                for digest, artifact in (facility_receipt_artifacts or {}).items()
                if digest in referenced_digests
            }
            facility_report = verify_facility(
                facility_package,
                trusted_pubkeys=trusted_pubkeys,
                trust_bundle=trust_bundle,
                servicing_receipt_artifacts=facility_artifacts,
                require_servicing_receipt_artifacts=(
                    require_facility_receipt_artifacts
                ),
                servicing_receipt_trust_bundle=servicing_receipt_trust_bundle,
                servicing_receipt_trust_bundle_sha256=servicing_receipt_trust_bundle_sha256,
                recovery_receipt_artifacts={
                    digest: artifact
                    for digest, artifact in (
                        facility_recovery_receipt_artifacts or {}
                    ).items()
                    if digest in referenced_recovery_digests
                },
                require_recovery_receipt_artifacts=(
                    require_facility_recovery_receipt_artifacts
                ),
            )
            facility_verifications.append(
                {
                    "deal_id": (
                        ((facility_package.get("record") or {}).get("facility") or {}).get(
                            "id"
                        )
                    ),
                    "receipt_artifact_bytes_status": facility_report.get(
                        "servicing_receipt_artifact_bytes_status"
                    ),
                    "receipt_artifact_checks": facility_report.get(
                        "statement_receipt_artifact_checks", []
                    ),
                    "servicing_receipt_review_signature_statuses": sorted(
                        {
                            posting["receipt_review_signature_status"]
                            for posting in facility_report.get(
                                "repayment_postings", []
                            )
                            if posting.get("receipt_review_signature_status")
                        }
                    ),
                    "servicing_receipt_source_signature_statuses": sorted(
                        set(facility_report.get("servicing_receipt_source_signature_statuses", {}).values())
                    ),
                    "recovery_receipt_artifact_bytes_status": facility_report.get(
                        "recovery_receipt_artifact_bytes_status"
                    ),
                    "recovery_receipt_artifact_checks": facility_report.get(
                        "recovery_receipt_artifact_checks", []
                    ),
                    "recovery_receipt_review_signature_statuses": sorted(
                        {
                            review.get("signature_status", "LEGACY_UNSIGNED_REVIEW")
                            for review in facility_report.get(
                                "recovery_proceeds_receipt_reviews", []
                            )
                        }
                    ),
                }
            )
        result["cross_component_cash_links"] = cross_reconcile_cash_sources(
            record, facility_packages
        )
        result["distribution_evidence_summary"] = summarize_distribution_evidence(
            record.get("distribution_plans", []),
            record.get("distribution_receipt_reviews", []),
            record.get("distribution_statements", []),
            record.get("remittances", []),
            result["cross_component_cash_links"].get("links", []),
        )
        result["facility_package_verifications"] = facility_verifications
    exception_ledger = build_cash_exception_ledger(
        record,
        package_sha256=pkg["sha256"],
        cash_receipt_checks=receipt_artifact_checks,
        correction_evidence_checks=cash_correction_evidence_checks,
        authority_document_checks=cash_correction_authority_checks,
        distribution_receipt_checks=distribution_receipt_checks,
        distribution_statement_checks=distribution_statement_checks,
        cross_component_cash_links=result.get("cross_component_cash_links"),
    )
    result["cash_exception_ledger"] = exception_ledger
    result["cash_exception_ledger_replay"] = verify_cash_exception_ledger(exception_ledger)
    result["cash_exception_followup_replay"] = cash_exception_followup_replay
    remittances_by_id = {
        item.get("id"): item for item in record.get("remittances", [])
    }
    payout_payments = result.get("distribution_evidence_summary", {}).get("payments", [])
    cash_links = result.get("cross_component_cash_links", {}).get("links", [])
    exception_rows = {
        item.get("exception_sha256"): item
        for item in (record.get("cash_exception_ledger") or exception_ledger).get("entries", [])
    }
    for recovery_link in cash_exception_followup_replay.get("recovery_case_links", []):
        exception_row = exception_rows.get(recovery_link.get("exception_sha256"))
        if recovery_link.get("status") != "EXCEPTION_TO_RECOVERY_CASE_REPLAYED" or exception_row is None:
            continue
        remittance = remittances_by_id.get(exception_row.get("remittance_id"))
        matching_cash_link = next((item for item in cash_links if (
            item.get("deal_id") == exception_row.get("deal_id")
            and item.get("receipt_reference") == recovery_link.get("receipt_reference")
            and item.get("amount_cents") == recovery_link.get("receipt_amount_cents")
            and item.get("evidence_sha256") == recovery_link.get("receipt_evidence_sha256")
        )), None)
        period_payments = [
            item for item in payout_payments
            if remittance and item.get("remittance_id") == remittance.get("id")
        ]
        recovery_link["facility_cash_link_status"] = (
            matching_cash_link.get("status") if matching_cash_link else "FACILITY_CASH_LINK_NOT_REPLAYED"
        )
        recovery_link["period_payout_context"] = (
            {
                "remittance_id": remittance.get("id"),
                "period_index": remittance.get("period_index"),
                "period_ref": remittance.get("period_ref"),
                "collected_cash_cents": remittance.get("collected_cash_cents"),
                "waterfall": remittance.get("waterfall"),
                "payments": period_payments,
                "scope": "PERIOD_LEVEL_CASH_AND_PAYOUT_CONTEXT; NO_ONE_TO_ONE_RECOVERY_PROCEEDS_TO_INVESTOR_ALLOCATION_INFERRED",
            }
            if remittance else {
                "status": "ABS_REMITTANCE_NOT_FOUND",
                "scope": "PERIOD_LEVEL_CASH_AND_PAYOUT_CONTEXT_UNAVAILABLE",
            }
        )
    result["cash_exception_lifecycle_trace"] = build_cash_exception_lifecycle_trace(
        record, pkg["sha256"], cash_exception_followup_replay
    )
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description="Verify an ABS investor package")
    parser.add_argument("package", type=Path)
    parser.add_argument("--trust-bundle", type=Path)
    parser.add_argument("--trust-bundle-sha256")
    parser.add_argument(
        "--trusted-public-keys",
        type=Path,
        help="JSON trust bundle containing public_key_hex values from an independent source",
    )
    parser.add_argument(
        "--require-quorum",
        action="store_true",
        help="Require a trusted multi-signer quorum",
    )
    parser.add_argument(
        "--cash-receipt",
        action="append",
        default=[],
        metavar="SHA256=PATH",
        help="Compare private cash receipt bytes with receipt digests in the package; required by default when cash receipts are referenced",
    )
    parser.add_argument(
        "--cash-correction-evidence",
        action="append",
        default=[],
        metavar="SHA256=PATH",
        help="Supply separately held correction basis bytes for offline digest and size verification; repeat as needed",
    )
    parser.add_argument(
        "--cash-correction-authority-document",
        action="append",
        default=[],
        metavar="SHA256=PATH",
        help="Supply separately held transaction-authority document bytes for independent digest and size verification; repeat as needed",
    )
    parser.add_argument(
        "--abs-correction-authorization-trust-bundle",
        type=Path,
        help="Supply the separately pinned trust bundle for correction evidence source signatures",
    )
    parser.add_argument("--abs-correction-authorization-trust-bundle-sha256")
    parser.add_argument(
        "--cash-exception-followups",
        type=Path,
        help="Replay append-only follow-up events exported for this exact package digest",
    )
    parser.add_argument(
        "--allow-missing-cash-receipts",
        action="store_true",
        help="Inspection only: permit referenced receipt bytes to be absent",
    )
    parser.add_argument(
        "--distribution-receipt",
        action="append",
        default=[],
        metavar="SHA256=PATH",
        help="Supply payout receipt bytes referenced by an ABS distribution review; repeat as needed",
    )
    parser.add_argument(
        "--allow-missing-distribution-receipts",
        action="store_true",
        help="Inspection only: permit reviewed distribution receipt bytes to be absent",
    )
    parser.add_argument(
        "--distribution-statement",
        action="append",
        default=[],
        metavar="SHA256=PATH",
        help="Supply the original trustee/bank statement CSV so its digest and row reconciliation can be replayed offline",
    )
    parser.add_argument(
        "--allow-missing-distribution-statements",
        action="store_true",
        help="Inspection only: permit statement CSV bytes to be absent",
    )
    parser.add_argument(
        "--facility-file",
        action="append",
        default=[],
        type=Path,
        help="Optionally include and verify facility exports for cross-component servicing, recovery, and RVI reference/cents checks; repeat as needed",
    )
    parser.add_argument(
        "--servicing-receipt-trust-bundle",
        type=Path,
        help="Supply a separately pinned source-key bundle for amended servicing receipt statements in included facility files.",
    )
    parser.add_argument("--servicing-receipt-trust-bundle-sha256")
    parser.add_argument(
        "--facility-receipt",
        action="append",
        default=[],
        metavar="SHA256=PATH",
        help="Supply separately held receipt bytes referenced by included facility files; repeat as needed",
    )
    parser.add_argument(
        "--facility-recovery-receipt",
        action="append",
        default=[],
        metavar="SHA256=PATH",
        help="Supply separately held recovery proceeds receipt bytes referenced by included facility files; repeat as needed",
    )
    parser.add_argument(
        "--allow-missing-facility-receipts",
        action="store_true",
        help="Inspection only: permit receipt bytes referenced by facility files to be absent",
    )
    args = parser.parse_args(argv)
    if bool(args.trust_bundle) != bool(args.trust_bundle_sha256):
        parser.error("--trust-bundle and --trust-bundle-sha256 must be supplied together")
    trust_bundle = None
    trust_bundle_digest = None
    if args.trust_bundle:
        from packages.reviewer.signing_trust import load_pinned_bundle

        trust_bundle, trust_bundle_digest = load_pinned_bundle(
            args.trust_bundle, args.trust_bundle_sha256
        )
    correction_authorization_trust_bundle = None
    correction_authorization_trust_bundle_digest = None
    if bool(args.abs_correction_authorization_trust_bundle) != bool(
        args.abs_correction_authorization_trust_bundle_sha256
    ):
        parser.error(
            "--abs-correction-authorization-trust-bundle and its SHA-256 pin must be supplied together"
        )
    if args.abs_correction_authorization_trust_bundle:
        bundle_path = args.abs_correction_authorization_trust_bundle
        raw_bundle = bundle_path.read_bytes()
        if (
            len(raw_bundle) > 1024 * 1024
            or hashlib.sha256(raw_bundle).hexdigest()
            != args.abs_correction_authorization_trust_bundle_sha256
        ):
            parser.error("ABS correction authorization trust bundle pin mismatch")
        from packages.servicing.abs_correction_authorization import validate_trust_bundle

        correction_authorization_trust_bundle = validate_trust_bundle(
            strict_json_loads(raw_bundle.decode("utf-8"))
        )
        correction_authorization_trust_bundle_digest = args.abs_correction_authorization_trust_bundle_sha256
    if bool(args.servicing_receipt_trust_bundle) != bool(args.servicing_receipt_trust_bundle_sha256):
        parser.error("--servicing-receipt-trust-bundle and --servicing-receipt-trust-bundle-sha256 must be supplied together")
    servicing_receipt_trust_bundle = None
    servicing_receipt_trust_bundle_digest = None
    if args.servicing_receipt_trust_bundle:
        from packages.servicing.receipt_attestation import load_pinned_trust_bundle

        servicing_receipt_trust_bundle = load_pinned_trust_bundle(
            args.servicing_receipt_trust_bundle,
            args.servicing_receipt_trust_bundle_sha256,
        )
        servicing_receipt_trust_bundle_digest = args.servicing_receipt_trust_bundle_sha256
    trusted_pubkeys = None
    if args.trusted_public_keys:
        legacy_key_export = strict_json_loads(
            args.trusted_public_keys.read_text(encoding="utf-8")
        )
        keys = (
            legacy_key_export.get("keys", [])
            if isinstance(legacy_key_export, dict)
            else legacy_key_export
        )
        if not isinstance(keys, list) or not keys:
            raise ValueError("Trusted public key bundle must contain a nonempty keys list")
        trusted_pubkeys = {
            item if isinstance(item, str) else item["public_key_hex"] for item in keys
        }
    cash_receipt_artifacts = {}
    for value in args.cash_receipt:
        digest, separator, path = value.partition("=")
        if not separator or not path:
            parser.error("--cash-receipt must use SHA256=PATH")
        if digest in cash_receipt_artifacts:
            parser.error("Each cash-receipt digest may be supplied only once")
        cash_receipt_artifacts[digest] = Path(path)
    cash_correction_evidence_artifacts = {}
    for value in args.cash_correction_evidence:
        digest, separator, path = value.partition("=")
        if not separator or len(digest) != 64 or any(character not in "0123456789abcdef" for character in digest) or not path:
            parser.error("--cash-correction-evidence must use SHA256=PATH")
        if digest in cash_correction_evidence_artifacts:
            parser.error("Each cash-correction-evidence digest may be supplied only once")
        cash_correction_evidence_artifacts[digest] = Path(path)
    cash_correction_authority_artifacts = {}
    for value in args.cash_correction_authority_document:
        digest, separator, path = value.partition("=")
        if not separator or len(digest) != 64 or any(character not in "0123456789abcdef" for character in digest) or not path:
            parser.error("--cash-correction-authority-document must use SHA256=PATH")
        if digest in cash_correction_authority_artifacts:
            parser.error("Each cash-correction-authority-document digest may be supplied only once")
        cash_correction_authority_artifacts[digest] = Path(path)
    distribution_receipt_artifacts = {}
    for value in args.distribution_receipt:
        digest, separator, path = value.partition("=")
        if not separator or len(digest) != 64 or any(character not in "0123456789abcdef" for character in digest) or not path:
            parser.error("--distribution-receipt must use SHA256=PATH")
        if digest in distribution_receipt_artifacts:
            parser.error("Each distribution-receipt digest may be supplied only once")
        distribution_receipt_artifacts[digest] = Path(path)
    distribution_statement_artifacts = {}
    for value in args.distribution_statement:
        digest, separator, path = value.partition("=")
        if not separator or len(digest) != 64 or any(character not in "0123456789abcdef" for character in digest) or not path:
            parser.error("--distribution-statement must use SHA256=PATH")
        if digest in distribution_statement_artifacts:
            parser.error("Each distribution-statement digest may be supplied only once")
        distribution_statement_artifacts[digest] = Path(path)
    facility_receipt_artifacts = {}
    for value in args.facility_receipt:
        digest, separator, path = value.partition("=")
        if not separator or not path:
            parser.error("--facility-receipt must use SHA256=PATH")
        if digest in facility_receipt_artifacts:
            parser.error("Each facility-receipt digest may be supplied only once")
        facility_receipt_artifacts[digest] = Path(path)
    facility_recovery_receipt_artifacts = {}
    for value in args.facility_recovery_receipt:
        digest, separator, path = value.partition("=")
        if (
            not separator
            or len(digest) != 64
            or any(character not in "0123456789abcdef" for character in digest)
            or not path
        ):
            parser.error("--facility-recovery-receipt must use SHA256=PATH")
        if digest in facility_recovery_receipt_artifacts:
            parser.error("Each facility-recovery-receipt digest may be supplied only once")
        facility_recovery_receipt_artifacts[digest] = Path(path)
    facility_packages = [
        strict_json_loads(path.read_text(encoding="utf-8")) for path in args.facility_file
    ]
    if facility_recovery_receipt_artifacts and not facility_packages:
        parser.error("--facility-recovery-receipt requires --facility-file")
    try:
        result = verify_abs_package(
            strict_json_loads(args.package.read_text(encoding="utf-8")),
            trusted_pubkeys=trusted_pubkeys,
            trust_bundle=trust_bundle,
            require_quorum=args.require_quorum,
            cash_receipt_artifacts=cash_receipt_artifacts,
            facility_packages=facility_packages if args.facility_file else None,
            require_cash_receipt_artifacts=not args.allow_missing_cash_receipts,
            distribution_receipt_artifacts=distribution_receipt_artifacts,
            require_distribution_receipt_artifacts=(
                not args.allow_missing_distribution_receipts
            ),
            distribution_statement_artifacts=distribution_statement_artifacts,
            require_distribution_statement_artifacts=(
                not args.allow_missing_distribution_statements
            ),
            facility_receipt_artifacts=facility_receipt_artifacts,
            require_facility_receipt_artifacts=(
                not args.allow_missing_facility_receipts
            ),
            facility_recovery_receipt_artifacts=facility_recovery_receipt_artifacts,
            require_facility_recovery_receipt_artifacts=(
                not args.allow_missing_facility_receipts
            ),
            servicing_receipt_trust_bundle=servicing_receipt_trust_bundle,
            servicing_receipt_trust_bundle_sha256=servicing_receipt_trust_bundle_digest,
            cash_correction_evidence_artifacts=cash_correction_evidence_artifacts,
            cash_correction_authority_artifacts=cash_correction_authority_artifacts,
            correction_authorization_trust_bundle=correction_authorization_trust_bundle,
            correction_authorization_trust_bundle_sha256=correction_authorization_trust_bundle_digest,
            cash_exception_followups=(
                strict_json_loads(args.cash_exception_followups.read_text(encoding="utf-8"))
                if args.cash_exception_followups
                else None
            ),
        )
        if trust_bundle_digest:
            result["trust_bundle_sha256"] = trust_bundle_digest
        if servicing_receipt_trust_bundle_digest:
            result["servicing_receipt_trust_bundle_sha256"] = servicing_receipt_trust_bundle_digest
        if correction_authorization_trust_bundle_digest:
            result["correction_authorization_trust_bundle_sha256"] = correction_authorization_trust_bundle_digest
        print(json.dumps(result, indent=2))
        return 0
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        print(f"INVALID: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
