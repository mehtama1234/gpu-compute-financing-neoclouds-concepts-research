import pytest

from packages.reviewer.abs_distribution_statement import (
    parse_distribution_statement,
    reconcile_distribution_statement,
)


def test_statement_reconciliation_keeps_cash_and_missing_payment_exceptions_visible():
    plan = {
        "payments": [
            {"payment_reference": "pay-1", "beneficiary_reference": "beneficiary-1", "amount_cents": 1000},
            {"payment_reference": "pay-2", "beneficiary_reference": "beneficiary-2", "amount_cents": 500},
        ]
    }
    lines = parse_distribution_statement(
        "line_reference,payment_reference,beneficiary_reference,amount_cents,posted_at\n"
        "line-1,pay-1,beneficiary-1,1000,2027-01-01T12:00:00Z\n"
        "line-2,unknown-pay,unknown-beneficiary,25,2027-01-01T12:01:00+00:00\n"
    )

    result = reconcile_distribution_statement(plan, lines)

    assert result["status_counts"] == {
        "MATCHED_UNVERIFIED": 1,
        "UNPLANNED_STATEMENT_PAYMENT": 1,
        "MISSING_FROM_STATEMENT": 1,
    }
    assert result["matched_statement_cents"] == 1000
    assert result["exception_cents"] == 525
    assert "SETTLEMENT_AND_SOURCE_AUTHORITY_NOT_ESTABLISHED" in result["scope"]


@pytest.mark.parametrize(
    "csv_text",
    [
        "payment_reference,amount_cents\npay-1,100\n",
        "line_reference,payment_reference,beneficiary_reference,amount_cents,posted_at\n"
        "same,pay-1,b-1,10,2027-01-01T00:00:00Z\nsame,pay-2,b-2,10,2027-01-01T00:00:00Z\n",
        "line_reference,payment_reference,beneficiary_reference,amount_cents,posted_at\n"
        "line,pay-1,b-1,0,2027-01-01T00:00:00Z\n",
        "line_reference,payment_reference,beneficiary_reference,amount_cents,posted_at\n"
        "line,pay-1,b-1,10,2027-01-01T00:00:00\n",
    ],
)
def test_statement_parser_rejects_malformed_or_ambiguous_rows(csv_text):
    with pytest.raises(ValueError):
        parse_distribution_statement(csv_text)
