"""Permission decision digests remain visible when servicing cash reaches ABS."""

from copy import deepcopy
from hashlib import sha256

import pytest

from apps.api.draws import canonical
from packages.reviewer.verify_abs import cross_reconcile_cash_sources
from packages.reviewer.lifecycle_dossier import (
    _recovery_permission_cash_lineage,
    _servicing_draw_permission_lineage,
)


def _permission_report(status: str, decision_date: str) -> dict:
    report = {
        "format": "computecredit-draw-permission-decision/1",
        "decision_date": decision_date,
        "status": status,
        "blockers": [],
        "remarks": [],
    }
    report["sha256"] = sha256(canonical(report)).hexdigest()
    return report


def _cash_and_facility():
    draw_report = _permission_report("PERMITTED_FOR_CREDIT_DECISION", "2026-12-07")
    funding_report = _permission_report("PERMITTED_FOR_CREDIT_DECISION", "2026-12-08")
    receipt_digest = "a" * 64
    facility = {
        "facility": {"id": "facility-001"},
        "authorizations": [{
            "review_id": "draw-review-001",
            "oracle_permission_decision": draw_report,
        }],
        "draw_funding_instructions": [{
            "review_id": "draw-review-001",
            "instruction_reference": "fund-001",
            "instruction_sha256": "b" * 64,
            "oracle_permission_decision": funding_report,
            "oracle_permission_decision_sha256": funding_report["sha256"],
        }],
        "servicing": [{
            "action": "repay",
            "reference": "posting-001",
            "review_id": "draw-review-001",
            "amount_cents": 12500,
            "receipt_review": {
                "receipt_reference": "receipt-001",
                "evidence_sha256": receipt_digest,
                "status": "REVIEWER_ATTESTATION_RECORDED",
            },
            "receipt_review_history": [],
        }],
    }
    abs_record = {"remittances": [{
        "id": "remittance-001",
        "period_index": 1,
        "period_ref": "2026-12",
        "cash_sources": [{
            "deal_id": "facility-001",
            "source_type": "servicing_repay",
            "reference": "receipt-001",
            "posting_reference": "posting-001",
            "amount_cents": 12500,
            "evidence_sha256": receipt_digest,
            "receipt_status": "REVIEWER_ATTESTATION_RECORDED",
        }],
    }]}
    return abs_record, [{"record": facility}]


def test_abs_servicing_cash_link_carries_draw_and_funding_permission_digests():
    abs_record, facilities = _cash_and_facility()

    cross_links = cross_reconcile_cash_sources(abs_record, facilities)
    link = cross_links["links"][0]

    assert link["status"] == "REFERENCE_AMOUNT_DIGEST_AND_STATUS_MATCHED"
    assert link["draw_permission_lineage"] == {
        "status": "DRAW_PERMISSION_REPORT_DIGEST_MATCHED",
        "draw_review_id": "draw-review-001",
        "draw_permission_status": "PERMITTED_FOR_CREDIT_DECISION",
        "draw_permission_report_sha256": facilities[0]["record"]["authorizations"][0][
            "oracle_permission_decision"
        ]["sha256"],
        "funding_instructions": [{
            "instruction_reference": "fund-001",
            "instruction_sha256": "b" * 64,
            "permission_status": "PERMITTED_FOR_CREDIT_DECISION",
            "permission_report_sha256": facilities[0]["record"]["draw_funding_instructions"][0][
                "oracle_permission_decision"
            ]["sha256"],
        }],
        "scope": (
            "DRAW_AUTHORIZATION_AND_FUNDING_PERMISSION_REPORT_DIGESTS_LINKED_BY_SERVICING_REVIEW_ID; "
            "SOURCE_AUTHORITY_AND_PAYMENT_SETTLEMENT_NOT_ESTABLISHED"
        ),
    }
    summary = _servicing_draw_permission_lineage([{
        "cross_component_cash_links": cross_links,
    }])
    assert summary["status"] == "DRAW_PERMISSION_EVIDENCE_LINKED_TO_SERVICING_CASH"
    assert summary["servicing_repayment_cash_link_count"] == 1
    assert summary["complete_draw_permission_link_count"] == 1


def test_lifecycle_summary_keeps_legacy_permission_lineage_open():
    abs_record, facilities = _cash_and_facility()
    record = facilities[0]["record"]
    record["authorizations"][0].pop("oracle_permission_decision")
    record["draw_funding_instructions"].clear()

    cross_links = cross_reconcile_cash_sources(abs_record, facilities)
    summary = _servicing_draw_permission_lineage([{
        "cross_component_cash_links": cross_links,
    }])

    assert summary["status"] == "DRAW_PERMISSION_LINEAGE_HAS_OPEN_OR_UNRECORDED_ITEMS"
    assert summary["complete_draw_permission_link_count"] == 0
    assert summary["draw_permission_status_counts"] == {
        "PERMISSION_REPORT_NOT_RECORDED": 1
    }


def test_recovery_permission_history_replay_joins_exact_abs_cash_disposition():
    abs_reports = [{"cross_component_cash_links": {"links": [{
        "source_type": "recovery_proceeds",
        "deal_id": "facility-001",
        "recovery_case_id": "case-001",
        "recovery_disposition_id": "disposition-001",
        "receipt_reference": "recovery-receipt-001",
        "facility_event_reference": "sale-001",
        "amount_cents": 9100,
        "status": "REFERENCE_AMOUNT_DIGEST_AND_STATUS_MATCHED",
    }]}}]
    recovery_reports = [{
        "kind": "recovery_cash_replay",
        "replay_report_sha256": "c" * 64,
        "verification": {
            "permission_history_replay": {
                "withdrawal_coverage": "COMPLETE_FOR_SUPPLIED_CLAIMS",
            },
            "recovery_to_cash_trace": {
                "permission_history_link": {
                    "permission_history_report_sha256": "d" * 64,
                    "evaluation_date": "2026-12-07",
                    "facility_case_link_status": "MATCHED",
                },
                "abs_cash_exception_recovery_trace": {
                    "deal_id": "facility-001",
                    "case_id": "case-001",
                    "disposition_id": "disposition-001",
                },
            },
        },
    }]

    summary = _recovery_permission_cash_lineage(abs_reports, recovery_reports)

    assert summary["status"] == "RECOVERY_PERMISSION_HISTORY_LINKED_TO_CASH"
    assert summary["recovery_proceeds_cash_link_count"] == 1
    assert summary["links"][0]["amount_cents"] == 9100
    assert summary["links"][0]["permission_history_report_sha256"] == "d" * 64


def test_recovery_permission_cash_link_without_replay_stays_open():
    abs_reports = [{"cross_component_cash_links": {"links": [{
        "source_type": "recovery_proceeds",
        "deal_id": "facility-001",
        "recovery_case_id": "case-001",
        "recovery_disposition_id": "disposition-001",
        "receipt_reference": "recovery-receipt-001",
        "facility_event_reference": "sale-001",
        "amount_cents": 9100,
        "status": "REFERENCE_AMOUNT_DIGEST_AND_STATUS_MATCHED",
    }]}}]

    summary = _recovery_permission_cash_lineage(abs_reports, [])

    assert summary["status"] == "RECOVERY_PERMISSION_LINEAGE_HAS_OPEN_ITEMS"
    assert summary["permission_lineage_status_counts"] == {
        "RECOVERY_PERMISSION_REPLAY_NOT_SUPPLIED": 1
    }


def test_abs_servicing_cash_link_rejects_tampered_funding_permission_report():
    abs_record, facilities = _cash_and_facility()
    corrupted = deepcopy(facilities)
    corrupted[0]["record"]["draw_funding_instructions"][0][
        "oracle_permission_decision"
    ]["status"] = "HOLD_PERMISSION_NOT_ESTABLISHED"

    with pytest.raises(ValueError, match="funding permission report digest differs"):
        cross_reconcile_cash_sources(abs_record, corrupted)
