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
