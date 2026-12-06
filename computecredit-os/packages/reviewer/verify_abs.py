"""Offline verifier for sealed computecredit-abs-trustee investor packages.

Without an independent trust bundle, the CLI reports structural integrity but
does not claim signer trust. Supply one with --trusted-public-keys to verify it.
"""

import hashlib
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
                    "amount_cents": source.get("amount_cents"),
                    "evidence_sha256": source.get("evidence_sha256"),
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
    }:
        raise ValueError("Unknown ABS investor package format")
    if package_format == "computecredit-abs-trustee/3" and any(
        field not in record
        for field in ("distribution_plans", "distribution_receipt_reviews")
    ):
        raise ValueError("ABS v3 package is missing distribution settlement manifests")
    if package_format == "computecredit-abs-trustee/4" and any(
        field not in record
        for field in ("distribution_plans", "distribution_receipt_reviews", "distribution_statements")
    ):
        raise ValueError("ABS v4 package is missing payout statement manifests")
    allocation_witness = (
        verify_cash_allocation_witness(record)
        if package_format in {"computecredit-abs-trustee/2", "computecredit-abs-trustee/3", "computecredit-abs-trustee/4"}
        else None
    )
    distribution_summary = (
        verify_distribution_plans(record)
        if package_format in {"computecredit-abs-trustee/3", "computecredit-abs-trustee/4"}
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
        if package_format == "computecredit-abs-trustee/4"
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
        ) and remit.get("cash_source_binding_version") != 1:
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
        )
        if trust_bundle_digest:
            result["trust_bundle_sha256"] = trust_bundle_digest
        if servicing_receipt_trust_bundle_digest:
            result["servicing_receipt_trust_bundle_sha256"] = servicing_receipt_trust_bundle_digest
        print(json.dumps(result, indent=2))
        return 0
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        print(f"INVALID: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
