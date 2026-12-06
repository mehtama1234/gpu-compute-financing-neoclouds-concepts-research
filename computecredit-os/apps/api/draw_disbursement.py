"""Parse and reconcile declared lender disbursement allocations to booked draws."""

import csv
from datetime import datetime
import hashlib
from io import StringIO

from .draws import canonical


DISBURSEMENT_HEADERS = (
    "line_reference",
    "payment_reference",
    "payment_amount_cents",
    "posting_reference",
    "rack",
    "allocated_cents",
    "paid_at",
)
DISBURSEMENT_HEADERS_WITH_INSTRUCTION = (
    "line_reference", "payment_reference", "instruction_reference",
    "payment_amount_cents", "posting_reference", "rack", "allocated_cents", "paid_at",
)


def _positive_cents(value: str, field: str) -> int:
    if not value or not value.isascii() or not value.isdecimal():
        raise ValueError(f"{field} must be a positive integer number of cents")
    amount = int(value)
    if amount <= 0 or amount > 9_000_000_000_000_000:
        raise ValueError(f"{field} is outside the supported positive-cent range")
    return amount


def reconcile_draw_disbursements(
    csv_text: str, booked_events: list[dict], funding_instructions: list[dict] | None = None
) -> dict:
    """Reconcile statement allocations with exact booked posting references.

    A bank payment can be split across multiple racks and a booking can be funded
    by multiple payments. Allocation rows are declared mappings, not independent
    proof of lender authority or bank settlement.
    """
    if not isinstance(csv_text, str) or len(csv_text.encode("utf-8")) > 10_000_000:
        raise ValueError("Disbursement statement CSV is missing or exceeds 10 MB")
    reader = csv.DictReader(StringIO(csv_text, newline=""), strict=True)
    headers = tuple(reader.fieldnames or ())
    has_instruction_reference = headers == DISBURSEMENT_HEADERS_WITH_INSTRUCTION
    if headers != DISBURSEMENT_HEADERS and not has_instruction_reference:
        raise ValueError(
            "Disbursement CSV header must be exactly " + ",".join(DISBURSEMENT_HEADERS)
            + " or " + ",".join(DISBURSEMENT_HEADERS_WITH_INSTRUCTION)
        )
    funding_instructions = funding_instructions or []
    instruction_allocations = {}
    for instruction in funding_instructions:
        reference = instruction.get("instruction_reference")
        for allocation in instruction.get("allocations", []):
            key = (reference, allocation.get("rack"))
            instruction_allocations[key] = instruction_allocations.get(key, 0) + allocation.get("amount_cents", 0)
    known = {}
    for event in booked_events:
        reference = event.get("reference")
        if event.get("action") != "book" or not isinstance(reference, str):
            continue
        if reference in known:
            raise ValueError("Duplicate booked posting reference in draw history")
        known[reference] = event

    line_references = set()
    payment_amounts = {}
    payment_allocations = {}
    by_posting = {}
    by_instruction_rack = {}
    lines = []
    for line_number, row in enumerate(reader, start=2):
        if None in row or any(value is None for value in row.values()):
            raise ValueError(f"Disbursement CSV line {line_number} has malformed columns")
        values = {key: (value or "").strip() for key, value in row.items()}
        line_reference = values["line_reference"]
        payment_reference = values["payment_reference"]
        instruction_reference = values.get("instruction_reference", "")
        posting_reference = values["posting_reference"]
        rack = values["rack"]
        if not all((line_reference, payment_reference, posting_reference, rack)):
            raise ValueError(f"Disbursement CSV line {line_number} has a blank reference")
        if len(line_reference) > 160 or len(payment_reference) > 160 or len(posting_reference) > 160 or len(rack) > 100:
            raise ValueError(f"Disbursement CSV line {line_number} exceeds a reference limit")
        if line_reference in line_references:
            raise ValueError(f"Duplicate disbursement line reference: {line_reference}")
        line_references.add(line_reference)
        payment_amount = _positive_cents(values["payment_amount_cents"], "payment_amount_cents")
        allocation = _positive_cents(values["allocated_cents"], "allocated_cents")
        try:
            paid_at = datetime.fromisoformat(values["paid_at"].replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError(f"Disbursement CSV line {line_number} has an invalid paid_at") from exc
        if paid_at.tzinfo is None or paid_at.utcoffset() is None:
            raise ValueError(f"Disbursement CSV line {line_number} paid_at must include a timezone")
        prior_amount = payment_amounts.setdefault(payment_reference, payment_amount)
        if prior_amount != payment_amount:
            raise ValueError(f"Payment {payment_reference} declares conflicting total amounts")
        payment_allocations[payment_reference] = payment_allocations.get(payment_reference, 0) + allocation
        if funding_instructions:
            if not has_instruction_reference or not instruction_reference:
                instruction_status = "FUNDING_INSTRUCTION_REFERENCE_MISSING"
            elif not any(ref == instruction_reference for ref, _rack in instruction_allocations):
                instruction_status = "UNPLANNED_FUNDING_INSTRUCTION_REFERENCE"
            elif (instruction_reference, rack) not in instruction_allocations:
                instruction_status = "INSTRUCTION_RACK_MISMATCH"
            else:
                instruction_status = "DECLARED_FUNDING_INSTRUCTION_LINKED_UNVERIFIED"
                by_instruction_rack[(instruction_reference, rack)] = by_instruction_rack.get((instruction_reference, rack), 0) + allocation
        else:
            instruction_status = "FUNDING_INSTRUCTION_NOT_INCLUDED"
        event = known.get(posting_reference)
        line_status = (
            "UNPLANNED_BOOKING_REFERENCE"
            if event is None
            else "RACK_MISMATCH"
            if rack != event.get("rack")
            else "DECLARED_ALLOCATION_LINKED_UNVERIFIED"
        )
        line_record = {
            "line_number": line_number,
            "line_reference": line_reference,
            "payment_reference": payment_reference,
            "instruction_reference": instruction_reference or None,
            "payment_amount_cents": payment_amount,
            "posting_reference": posting_reference,
            "rack": rack,
            "allocated_cents": allocation,
            "paid_at": paid_at.isoformat(),
            "status": line_status,
            "instruction_status": instruction_status,
        }
        lines.append(line_record)
        by_posting.setdefault(posting_reference, []).append(line_record)

    payment_rows = [
        {
            "payment_reference": reference,
            "payment_amount_cents": amount,
            "allocated_cents": payment_allocations[reference],
            "status": (
                "PAYMENT_ALLOCATION_TOTAL_MATCHED_UNVERIFIED"
                if payment_allocations[reference] == amount
                else "PAYMENT_ALLOCATION_TOTAL_MISMATCH"
            ),
        }
        for reference, amount in sorted(payment_amounts.items())
    ]
    instruction_rows = []
    for (instruction_reference, rack), expected_cents in sorted(instruction_allocations.items()):
        allocated_cents = by_instruction_rack.get((instruction_reference, rack), 0)
        instruction_rows.append({
            "instruction_reference": instruction_reference,
            "rack": rack,
            "instructed_cents": expected_cents,
            "allocated_cents": allocated_cents,
            "status": (
                "MISSING_DISBURSEMENT_ALLOCATION" if allocated_cents == 0
                else "UNDERFUNDED" if allocated_cents < expected_cents
                else "OVERALLOCATED" if allocated_cents > expected_cents
                else "INSTRUCTION_AMOUNT_MATCHED_UNVERIFIED"
            ),
        })
    posting_rows = []
    for reference, event in sorted(known.items()):
        allocations = by_posting.get(reference, [])
        allocated = sum(row["allocated_cents"] for row in allocations)
        has_rack_mismatch = any(row["status"] == "RACK_MISMATCH" for row in allocations)
        status = (
            "MISSING_DISBURSEMENT_ALLOCATION"
            if not allocations
            else "RACK_MISMATCH"
            if has_rack_mismatch
            else "UNDERFUNDED"
            if allocated < event.get("amount_cents", 0)
            else "OVERALLOCATED"
            if allocated > event.get("amount_cents", 0)
            else "BOOKING_AMOUNT_MATCHED_UNVERIFIED"
        )
        posting_rows.append({
            "posting_reference": reference,
            "rack": event.get("rack"),
            "booked_cents": event.get("amount_cents"),
            "allocated_cents": allocated,
            "allocation_count": len(allocations),
            "status": status,
            "line_references": [row["line_reference"] for row in allocations],
        })
    unplanned_payment_rows = [
        row for row in lines if row["status"] == "UNPLANNED_BOOKING_REFERENCE"
    ]
    all_reconciled = (
        bool(posting_rows)
        and all(row["status"] == "BOOKING_AMOUNT_MATCHED_UNVERIFIED" for row in posting_rows)
        and all(row["status"] == "PAYMENT_ALLOCATION_TOTAL_MATCHED_UNVERIFIED" for row in payment_rows)
        and not unplanned_payment_rows
        and (not funding_instructions or (
            has_instruction_reference
            and all(row["status"] == "INSTRUCTION_AMOUNT_MATCHED_UNVERIFIED" for row in instruction_rows)
            and all(row["instruction_status"] == "DECLARED_FUNDING_INSTRUCTION_LINKED_UNVERIFIED" for row in lines)
        ))
    )
    status = "ALL_BOOKINGS_RECONCILED_UNVERIFIED" if all_reconciled else "EXCEPTIONS_REMAIN"
    if (funding_instructions and has_instruction_reference and not unplanned_payment_rows
        and all(row["status"] == "BOOKING_AMOUNT_MATCHED_UNVERIFIED" for row in posting_rows)
        and all(row["status"] == "PAYMENT_ALLOCATION_TOTAL_MATCHED_UNVERIFIED" for row in payment_rows)
        and any(row["status"] == "UNDERFUNDED" for row in instruction_rows)
        and all(row["instruction_status"] == "DECLARED_FUNDING_INSTRUCTION_LINKED_UNVERIFIED" for row in lines)):
        status = "FUNDING_INSTRUCTION_PARTIALLY_RECONCILED_UNVERIFIED"
    return {
        "format": "computecredit-draw-disbursement-reconciliation/1",
        "status": status,
        "booked_posting_count": len(posting_rows),
        "booked_cents": sum(row.get("amount_cents", 0) for row in known.values()),
        "allocated_cents": sum(row["allocated_cents"] for row in posting_rows),
        "payment_count": len(payment_rows),
        "statement_line_count": len(lines),
        "posting_reconciliations": posting_rows,
        "payments": payment_rows,
        "funding_instruction_reconciliations": instruction_rows,
        "unplanned_payment_rows": unplanned_payment_rows,
        "lines": lines,
        "scope": (
            "DECLARED_PAYMENT_ALLOCATIONS_RECONCILED_TO_INTERNAL_BOOKINGS; "
            "BANK_SOURCE_AUTHORITY_AND_SETTLEMENT_NOT_ESTABLISHED"
        ),
    }


BOOKING_SNAPSHOT_FIELDS = (
    "review_id", "sequence", "reference", "rack", "action", "amount_cents",
    "officer", "recorded_at",
)


def booking_events_snapshot(booked_events: list[dict]) -> list[dict]:
    return [
        {key: event.get(key) for key in BOOKING_SNAPSHOT_FIELDS}
        for event in sorted(booked_events, key=lambda item: item.get("sequence", 0))
    ]


def disbursement_replay_commitment(
    *, facility_id: str, review_id: str, statement_id: str,
    statement: dict, booked_events: list[dict],
) -> dict:
    """Return stable hashes binding an offline check to its source records."""
    instruction_snapshot = statement.get("funding_instructions_snapshot", [])
    instructions = [item["instruction"] for item in instruction_snapshot]
    reconciliation = reconcile_draw_disbursements(
        statement["csv_text"], booked_events, instructions
    )
    reconciliation_sha256 = hashlib.sha256(canonical(reconciliation)).hexdigest()
    authorization_manifest = statement.get("authorization_manifest")
    replay_basis = {
        "format": "computecredit-draw-disbursement-replay-basis/1",
        "facility_id": facility_id,
        "review_id": review_id,
        "statement_id": statement_id,
        "statement_reference": statement["statement_reference"],
        "source_sha256": statement["source_sha256"],
        "authorization_manifest_sha256": (
            hashlib.sha256(canonical(authorization_manifest)).hexdigest()
            if authorization_manifest is not None
            else None
        ),
        "booked_events": booking_events_snapshot(booked_events),
        "funding_instructions": instruction_snapshot,
        "reconciliation_sha256": reconciliation_sha256,
    }
    return {
        "replay_basis_sha256": hashlib.sha256(canonical(replay_basis)).hexdigest(),
        "reconciliation_sha256": reconciliation_sha256,
        "reconciliation": reconciliation,
    }
