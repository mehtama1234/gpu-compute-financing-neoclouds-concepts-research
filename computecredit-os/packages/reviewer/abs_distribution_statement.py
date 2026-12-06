"""Parse and deterministically reconcile a trustee/bank payout statement."""

import csv
import io
from datetime import datetime


STATEMENT_HEADERS = (
    "line_reference",
    "payment_reference",
    "beneficiary_reference",
    "amount_cents",
    "posted_at",
)
MAX_STATEMENT_BYTES = 2 * 1024 * 1024
MAX_STATEMENT_LINES = 5000


def parse_distribution_statement(csv_text: str) -> list[dict]:
    if not isinstance(csv_text, str) or len(csv_text.encode("utf-8")) > MAX_STATEMENT_BYTES:
        raise ValueError("Distribution statement is missing or exceeds the 2 MiB limit")
    try:
        rows = list(csv.reader(io.StringIO(csv_text, newline=""), strict=True))
    except csv.Error as exc:
        raise ValueError("Distribution statement CSV is malformed") from exc
    if not rows or tuple(rows[0]) != STATEMENT_HEADERS:
        raise ValueError("Distribution statement must use the exact documented CSV header")
    if len(rows) - 1 > MAX_STATEMENT_LINES:
        raise ValueError("Distribution statement exceeds the 5,000 line limit")
    parsed = []
    references = set()
    for line_number, row in enumerate(rows[1:], start=2):
        if len(row) != len(STATEMENT_HEADERS) or any(not value.strip() for value in row):
            raise ValueError(f"Distribution statement line {line_number} is incomplete")
        line_ref, payment_ref, beneficiary_ref, amount_text, posted_at_text = (
            value.strip() for value in row
        )
        if line_ref in references:
            raise ValueError("Distribution statement line references must be unique")
        references.add(line_ref)
        try:
            amount_cents = int(amount_text)
            posted_at = datetime.fromisoformat(posted_at_text.replace("Z", "+00:00"))
        except (ValueError, OverflowError):
            raise ValueError(f"Distribution statement line {line_number} has an invalid amount or timestamp") from None
        if amount_cents <= 0 or amount_cents > 9_000_000_000_000_000:
            raise ValueError(f"Distribution statement line {line_number} has an unsupported amount")
        if posted_at.tzinfo is None:
            raise ValueError(f"Distribution statement line {line_number} timestamp must include a timezone")
        parsed.append(
            {
                "line_reference": line_ref,
                "payment_reference": payment_ref,
                "beneficiary_reference": beneficiary_ref,
                "amount_cents": amount_cents,
                "posted_at": posted_at.isoformat(),
            }
        )
    return parsed


def reconcile_distribution_statement(plan: dict, lines: list[dict]) -> dict:
    payments = plan.get("payments")
    if not isinstance(payments, list):
        raise ValueError("Distribution plan payments are malformed")
    planned = {item["payment_reference"]: item for item in payments}
    observed: dict[str, list[dict]] = {}
    for line in lines:
        observed.setdefault(line["payment_reference"], []).append(line)
    results = []
    matched_cents = 0
    exception_cents = 0
    counts: dict[str, int] = {}
    for line in lines:
        ref = line["payment_reference"]
        target = planned.get(ref)
        if target is None:
            status = "UNPLANNED_STATEMENT_PAYMENT"
        elif len(observed[ref]) > 1:
            status = "DUPLICATE_PAYMENT_REFERENCE"
        elif line["amount_cents"] != target["amount_cents"]:
            status = "AMOUNT_MISMATCH"
        elif line["beneficiary_reference"] != target["beneficiary_reference"]:
            status = "BENEFICIARY_MISMATCH"
        else:
            status = "MATCHED_UNVERIFIED"
        matched = status == "MATCHED_UNVERIFIED"
        matched_cents += line["amount_cents"] if matched else 0
        exception_cents += line["amount_cents"] if not matched else 0
        counts[status] = counts.get(status, 0) + 1
        results.append({**line, "status": status, "expected_payment": target})
    for payment in payments:
        if payment["payment_reference"] not in observed:
            status = "MISSING_FROM_STATEMENT"
            counts[status] = counts.get(status, 0) + 1
            exception_cents += payment["amount_cents"]
            results.append(
                {
                    "line_reference": f"missing:{payment['payment_reference']}",
                    "payment_reference": payment["payment_reference"],
                    "beneficiary_reference": payment["beneficiary_reference"],
                    "amount_cents": 0,
                    "posted_at": None,
                    "status": status,
                    "expected_payment": payment,
                }
            )
    results.sort(key=lambda item: item["line_reference"])
    return {
        "lines": results,
        "status_counts": counts,
        "matched_statement_cents": matched_cents,
        "exception_cents": exception_cents,
        "matched_status": "MATCHED_UNVERIFIED",
        "scope": "DECLARED_STATEMENT_ROWS_MATCHED_TO_PLAN_REFERENCES_AND_CENTS_ONLY; SETTLEMENT_AND_SOURCE_AUTHORITY_NOT_ESTABLISHED",
    }


def summarize_distribution_evidence(
    plans: list[dict],
    reviews: list[dict],
    statements: list[dict],
    remittances: list[dict] | None = None,
    facility_cash_links: list[dict] | None = None,
) -> dict:
    """Join current payout obligations to receipt reviews and statement rows.

    The result is a navigation and reconciliation aid. A reviewer attestation and
    a statement-row match remain claims; neither proves source authority or cash
    settlement.
    """
    by_remittance: dict[str, list[dict]] = {}
    plans_by_id: dict[str, dict] = {}
    for plan in plans:
        plan_id = plan.get("id")
        remittance_id = plan.get("remittance_id")
        if not isinstance(plan_id, str) or not isinstance(remittance_id, str):
            continue
        plans_by_id[plan_id] = plan
        by_remittance.setdefault(remittance_id, []).append(plan)
    current_plans = []
    for versions in by_remittance.values():
        current_plans.append(max(versions, key=lambda item: item.get("revision", 0)))
    current_plans.sort(key=lambda item: (item.get("period_index", 0), item.get("id", "")))

    review_by_payment = {
        (review.get("plan_id"), review.get("payment_reference")): review
        for review in reviews
    }
    statements_by_plan: dict[str, list[dict]] = {}
    for statement in statements:
        plan_id = statement.get("plan_id")
        if plan_id in plans_by_id:
            statements_by_plan.setdefault(plan_id, []).append(statement)
    remittances_by_id = {
        item.get("id"): item for item in (remittances or []) if isinstance(item, dict)
    }
    facility_links_by_source = {
        (
            item.get("remittance_id"),
            item.get("deal_id"),
            item.get("source_type"),
            item.get("receipt_reference"),
        ): item
        for item in (facility_cash_links or [])
    }

    payment_rows = []
    for plan in current_plans:
        plan_id = plan["id"]
        remittance = remittances_by_id.get(plan.get("remittance_id"), {})
        remittance_sources = []
        for source in remittance.get("cash_sources", []):
            facility_link = facility_links_by_source.get(
                (
                    remittance.get("id"),
                    source.get("deal_id"),
                    source.get("source_type"),
                    source.get("reference"),
                )
            )
            event_reference = next((
                source.get(field)
                for field in ("posting_reference", "disposition_reference", "remark_reference")
                if source.get(field)
            ), None)
            remittance_sources.append({
                "deal_id": source.get("deal_id"),
                "source_type": source.get("source_type"),
                "receipt_reference": source.get("reference"),
                "facility_event_reference": (
                    facility_link.get("facility_event_reference") if facility_link else event_reference
                ),
                "amount_cents": source.get("amount_cents"),
                "receipt_status": source.get("receipt_status"),
                "evidence_sha256": source.get("evidence_sha256"),
                "facility_link_status": (
                    facility_link.get("status") if facility_link else "FACILITY_PACKAGE_NOT_SUPPLIED"
                ),
            })
        for payment in sorted(
            plan.get("payments", []), key=lambda item: item.get("payment_reference", "")
        ):
            payment_ref = payment.get("payment_reference")
            receipt = review_by_payment.get((plan_id, payment_ref))
            observations = []
            for statement in sorted(
                statements_by_plan.get(plan_id, []),
                key=lambda item: (item.get("recorded_at", ""), item.get("id", "")),
            ):
                matches = [
                    line for line in (statement.get("reconciliation") or {}).get("lines", [])
                    if line.get("payment_reference") == payment_ref
                ]
                for line in matches:
                    observations.append({
                        "statement_reference": statement.get("statement_reference"),
                        "source_identity": statement.get("source_identity"),
                        "line_reference": line.get("line_reference"),
                        "amount_cents": line.get("amount_cents"),
                        "status": line.get("status"),
                    })
            statement_statuses = {item["status"] for item in observations}
            if not observations:
                statement_status = "NO_STATEMENT_MATCH"
            elif statement_statuses != {"MATCHED_UNVERIFIED"}:
                statement_status = "STATEMENT_EXCEPTION"
            elif len(observations) > 1:
                statement_status = "MULTIPLE_MATCHED_STATEMENT_OBSERVATIONS"
            else:
                statement_status = "MATCHED_UNVERIFIED"
            receipt_reviewed = receipt is not None
            if receipt_reviewed and statement_status == "MATCHED_UNVERIFIED":
                combined_status = "RECEIPT_REVIEWED_AND_STATEMENT_MATCHED_UNVERIFIED"
            elif receipt_reviewed and statement_status == "STATEMENT_EXCEPTION":
                combined_status = "RECEIPT_REVIEWED_WITH_STATEMENT_EXCEPTION"
            elif receipt_reviewed and statement_status == "MULTIPLE_MATCHED_STATEMENT_OBSERVATIONS":
                combined_status = "RECEIPT_REVIEWED_WITH_MULTIPLE_STATEMENT_OBSERVATIONS"
            elif receipt_reviewed:
                combined_status = "RECEIPT_REVIEWED_STATEMENT_PENDING"
            elif statement_status == "MATCHED_UNVERIFIED":
                combined_status = "STATEMENT_MATCHED_RECEIPT_REVIEW_PENDING"
            elif statement_status == "STATEMENT_EXCEPTION":
                combined_status = "STATEMENT_EXCEPTION_RECEIPT_REVIEW_PENDING"
            elif statement_status == "MULTIPLE_MATCHED_STATEMENT_OBSERVATIONS":
                combined_status = "MULTIPLE_STATEMENT_OBSERVATIONS_RECEIPT_REVIEW_PENDING"
            else:
                combined_status = "AWAITING_RECEIPT_AND_STATEMENT"
            payment_rows.append({
                "plan_id": plan_id,
                "plan_reference": plan.get("plan_reference"),
                "plan_revision": plan.get("revision"),
                "remittance_id": plan.get("remittance_id"),
                "period_index": remittance.get("period_index", plan.get("period_index")),
                "period_ref": remittance.get("period_ref", plan.get("period_ref")),
                "remittance_collected_cash_cents": remittance.get("collected_cash_cents"),
                "remittance_cash_sources": remittance_sources,
                "payment_reference": payment_ref,
                "component": payment.get("component"),
                "beneficiary_reference": payment.get("beneficiary_reference"),
                "planned_cents": payment.get("amount_cents"),
                "receipt_review_status": (
                    "REVIEWER_ATTESTATION_RECORDED" if receipt_reviewed else "AWAITING_RECEIPT_REVIEW"
                ),
                "receipt_reference": receipt.get("receipt_reference") if receipt else None,
                "receipt_evidence_sha256": receipt.get("evidence_sha256") if receipt else None,
                "statement_status": statement_status,
                "statement_observations": observations,
                "evidence_status": combined_status,
            })
    current_plan_ids = {plan["id"] for plan in current_plans}
    statement_lines = [
        line
        for statement in statements
        if statement.get("plan_id") in current_plan_ids
        for line in (statement.get("reconciliation") or {}).get("lines", [])
    ]
    return {
        "format": "computecredit-abs-distribution-evidence-summary/1",
        "current_plan_count": len(current_plans),
        "payment_count": len(payment_rows),
        "planned_cents": sum(row["planned_cents"] for row in payment_rows),
        "receipt_reviewed_count": sum(
            row["receipt_review_status"] == "REVIEWER_ATTESTATION_RECORDED"
            for row in payment_rows
        ),
        "statement_observation_count": sum(
            len(row["statement_observations"]) for row in payment_rows
        ),
        "statement_exception_count": sum(
            line.get("status") != "MATCHED_UNVERIFIED" for line in statement_lines
        ),
        "unplanned_statement_payment_count": sum(
            line.get("status") == "UNPLANNED_STATEMENT_PAYMENT"
            for line in statement_lines
        ),
        "payments": payment_rows,
        "remittance_source_scope": (
            "PERIOD_LEVEL_CASH_INPUT_CONTEXT; NOT_ALLOCATED_ONE_TO_ONE_TO_PAYOUTS"
        ),
        "scope": "CURRENT_PLAN_LINKAGE_AND_DECLARED_EVIDENCE_ONLY; RECEIPT_AUTHORITY_AND_SETTLEMENT_NOT_ESTABLISHED",
    }
