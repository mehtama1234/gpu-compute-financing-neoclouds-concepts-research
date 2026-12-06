import pytest

from packages.reviewer.abs_distribution_statement import (
    parse_distribution_statement,
    reconcile_distribution_statement,
    summarize_distribution_evidence,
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


def test_distribution_summary_does_not_treat_duplicate_statement_observations_as_one_match():
    plan = {
        "id": "plan-1",
        "remittance_id": "remit-1",
        "revision": 1,
        "period_index": 1,
        "plan_reference": "plan-ref-1",
        "payments": [{
            "payment_reference": "pay-1",
            "component": "equity_distribution",
            "beneficiary_reference": "beneficiary-1",
            "amount_cents": 1000,
        }],
    }
    line = {
        "line_reference": "line-1",
        "payment_reference": "pay-1",
        "beneficiary_reference": "beneficiary-1",
        "amount_cents": 1000,
        "status": "MATCHED_UNVERIFIED",
    }
    statements = [
        {"id": f"statement-{i}", "plan_id": "plan-1", "statement_reference": f"bank-{i}",
         "source_identity": f"SYNTHETIC-BANK-{i}", "reconciliation": {"lines": [{**line, "line_reference": f"line-{i}"}]}}
        for i in (1, 2)
    ]

    summary = summarize_distribution_evidence([plan], [], statements)

    assert summary["statement_observation_count"] == 2
    assert summary["payments"][0]["statement_status"] == "MULTIPLE_MATCHED_STATEMENT_OBSERVATIONS"
    assert summary["payments"][0]["evidence_status"] == (
        "MULTIPLE_STATEMENT_OBSERVATIONS_RECEIPT_REVIEW_PENDING"
    )


def test_distribution_summary_limits_top_level_exception_counts_to_current_plan():
    old_plan = {
        "id": "plan-old", "remittance_id": "remit-1", "revision": 1,
        "period_index": 1, "payments": [{
            "payment_reference": "pay-old", "component": "equity_distribution",
            "beneficiary_reference": "beneficiary-old", "amount_cents": 100,
        }],
    }
    current_plan = {
        "id": "plan-current", "remittance_id": "remit-1", "revision": 2,
        "period_index": 1, "payments": [{
            "payment_reference": "pay-current", "component": "equity_distribution",
            "beneficiary_reference": "beneficiary-current", "amount_cents": 200,
        }],
    }
    statements = [
        {"id": "old-statement", "plan_id": "plan-old", "reconciliation": {"lines": [{
            "payment_reference": "unplanned", "status": "UNPLANNED_STATEMENT_PAYMENT",
        }]}},
        {"id": "current-statement", "plan_id": "plan-current", "reconciliation": {"lines": [{
            "payment_reference": "pay-current", "status": "MATCHED_UNVERIFIED",
        }]}},
    ]

    summary = summarize_distribution_evidence([old_plan, current_plan], [], statements)

    assert summary["current_plan_count"] == 1
    assert summary["payment_count"] == 1
    assert summary["statement_exception_count"] == 0
    assert summary["unplanned_statement_payment_count"] == 0
    assert summary["payments"][0]["payment_reference"] == "pay-current"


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
