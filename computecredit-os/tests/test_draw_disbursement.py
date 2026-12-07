import pytest

from apps.api.draw_disbursement import reconcile_draw_disbursements


HEADERS = "line_reference,payment_reference,payment_amount_cents,posting_reference,rack,allocated_cents,paid_at\n"
BOOKINGS = [
    {"action": "book", "reference": "BOOK-A", "rack": "A-01", "amount_cents": 600},
    {"action": "book", "reference": "BOOK-B", "rack": "B-01", "amount_cents": 400},
]


def test_split_payment_reconciles_across_bookings_with_exact_allocation():
    csv_text = HEADERS + (
        "line-1,wire-1,1000,BOOK-A,A-01,600,2026-12-01T12:00:00Z\n"
        "line-2,wire-1,1000,BOOK-B,B-01,400,2026-12-01T12:00:00Z\n"
    )
    result = reconcile_draw_disbursements(csv_text, BOOKINGS)

    assert result["status"] == "ALL_BOOKINGS_RECONCILED_UNVERIFIED"
    assert result["booked_cents"] == result["allocated_cents"] == 1000
    assert result["payment_count"] == 1
    assert {row["status"] for row in result["posting_reconciliations"]} == {
        "BOOKING_AMOUNT_MATCHED_UNVERIFIED"
    }


def test_multiple_payments_can_fund_one_booking():
    csv_text = HEADERS + (
        "line-1,wire-1,250,BOOK-A,A-01,250,2026-12-01T12:00:00Z\n"
        "line-2,wire-2,350,BOOK-A,A-01,350,2026-12-02T12:00:00Z\n"
        "line-3,wire-3,400,BOOK-B,B-01,400,2026-12-03T12:00:00Z\n"
    )
    result = reconcile_draw_disbursements(csv_text, BOOKINGS)
    assert result["status"] == "ALL_BOOKINGS_RECONCILED_UNVERIFIED"
    assert result["payment_count"] == 3


@pytest.mark.parametrize(
    ("rows", "expected"),
    [
        ("line-1,wire-1,600,BOOK-A,A-01,500,2026-12-01T12:00:00Z\n", "UNDERFUNDED"),
        ("line-1,wire-1,700,BOOK-A,A-01,700,2026-12-01T12:00:00Z\n", "OVERALLOCATED"),
        ("line-1,wire-1,600,BOOK-A,B-01,600,2026-12-01T12:00:00Z\n", "RACK_MISMATCH"),
    ],
)
def test_posting_mismatch_remains_visible(rows, expected):
    result = reconcile_draw_disbursements(HEADERS + rows, BOOKINGS[:1])
    assert result["status"] == "EXCEPTIONS_REMAIN"
    assert result["posting_reconciliations"][0]["status"] == expected


def test_unplanned_payment_and_payment_total_mismatch_remain_visible():
    csv_text = HEADERS + (
        "line-1,wire-1,900,BOOK-A,A-01,600,2026-12-01T12:00:00Z\n"
        "line-2,wire-1,900,UNKNOWN,C-01,300,2026-12-01T12:00:00Z\n"
    )
    result = reconcile_draw_disbursements(csv_text, BOOKINGS[:1])
    assert result["payments"][0]["status"] == "PAYMENT_ALLOCATION_TOTAL_MATCHED_UNVERIFIED"
    assert result["unplanned_payment_rows"][0]["posting_reference"] == "UNKNOWN"
    assert result["status"] == "EXCEPTIONS_REMAIN"


@pytest.mark.parametrize(
    "csv_text",
    [
        "line_reference,payment_reference,amount_cents\nx,y,1\n",
        HEADERS + "line-1,wire-1,abc,BOOK-A,A-01,600,2026-12-01T12:00:00Z\n",
        HEADERS + "line-1,wire-1,600,BOOK-A,A-01,600,2026-12-01T12:00:00Z\nline-1,wire-2,400,BOOK-B,B-01,400,2026-12-01T12:00:00Z\n",
        HEADERS + "line-1,wire-1,600,BOOK-A,A-01,600,2026-12-01T12:00:00\n",
    ],
)
def test_malformed_or_ambiguous_source_rows_are_rejected(csv_text):
    with pytest.raises(ValueError):
        reconcile_draw_disbursements(csv_text, BOOKINGS)


def test_conflicting_payment_totals_rejected():
    csv_text = HEADERS + (
        "line-1,wire-1,1000,BOOK-A,A-01,600,2026-12-01T12:00:00Z\n"
        "line-2,wire-1,999,BOOK-B,B-01,400,2026-12-01T12:00:00Z\n"
    )
    with pytest.raises(ValueError, match="conflicting total amounts"):
        reconcile_draw_disbursements(csv_text, BOOKINGS)


def test_disbursement_lines_reconcile_to_funding_instruction():
    headers = "line_reference,payment_reference,instruction_reference,payment_amount_cents,posting_reference,rack,allocated_cents,paid_at\n"
    csv_text = headers + (
        "line-1,wire-1,instruction-1,1000,BOOK-A,A-01,600,2026-12-01T12:00:00Z\n"
        "line-2,wire-1,instruction-1,1000,BOOK-B,B-01,400,2026-12-01T12:00:00Z\n"
    )
    instruction = {
        "instruction_reference": "instruction-1",
        "allocations": [
            {"rack": "A-01", "amount_cents": 600},
            {"rack": "B-01", "amount_cents": 400},
        ],
    }
    result = reconcile_draw_disbursements(csv_text, BOOKINGS, [instruction])
    assert result["status"] == "ALL_BOOKINGS_RECONCILED_UNVERIFIED"
    assert {row["status"] for row in result["funding_instruction_reconciliations"]} == {
        "INSTRUCTION_AMOUNT_MATCHED_UNVERIFIED"
    }

    partial = csv_text.replace(",B-01,400,", ",B-01,300,")
    partial_result = reconcile_draw_disbursements(partial, BOOKINGS, [instruction])
    assert partial_result["funding_instruction_reconciliations"][1]["status"] == "UNDERFUNDED"
    unknown = csv_text.replace("instruction-1,1000", "unknown-instruction,1000")
    assert reconcile_draw_disbursements(unknown, BOOKINGS, [instruction])["status"] == "EXCEPTIONS_REMAIN"
