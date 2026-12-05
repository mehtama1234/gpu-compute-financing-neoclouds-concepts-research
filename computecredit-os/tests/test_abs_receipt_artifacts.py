import hashlib

import pytest

from packages.reviewer.verify_abs import (
    check_cash_receipt_artifacts,
    cross_reconcile_cash_sources,
)


def _package(digest):
    return {
        "record": {
            "remittances": [
                {
                    "period_index": 1,
                    "cash_sources": [
                        {
                            "deal_id": "deal-001",
                            "source_type": "recovery_proceeds",
                            "reference": "receipt-001",
                            "evidence_sha256": digest,
                        }
                    ],
                }
            ]
        }
    }


def test_cash_receipt_check_reports_missing_and_matching_bytes(tmp_path):
    artifact = b"synthetic bank receipt; not institutional evidence\n"
    digest = hashlib.sha256(artifact).hexdigest()
    path = tmp_path / "receipt.txt"
    path.write_bytes(artifact)

    missing = check_cash_receipt_artifacts(_package(digest))
    matched = check_cash_receipt_artifacts(_package(digest), {digest: path})

    assert missing[0]["status"] == "CASH_RECEIPT_ARTIFACT_NOT_SUPPLIED"
    assert matched[0]["status"] == "ARTIFACT_DIGEST_MATCHED_UNVERIFIED"
    assert matched[0]["scope"] == (
        "ARTIFACT_BYTES_ONLY; SOURCE_AUTHORITY_AND_SETTLEMENT_NOT_VERIFIED"
    )


def test_cash_receipt_check_rejects_unreferenced_or_changed_bytes(tmp_path):
    digest = "a" * 64
    path = tmp_path / "receipt.txt"
    path.write_text("different bytes", encoding="utf-8")

    with pytest.raises(ValueError, match="not referenced by this package"):
        check_cash_receipt_artifacts(_package(digest), {"b" * 64: path})
    with pytest.raises(ValueError, match="Cash receipt artifact digest differs"):
        check_cash_receipt_artifacts(_package(digest), {digest: path})


def test_cross_reconcile_cash_sources_matches_posting_reference_and_cents():
    abs_record = {
        "remittances": [
            {
                "cash_sources": [
                    {
                        "deal_id": "deal-001",
                        "source_type": "servicing_repay",
                        "reference": "bank-receipt-001",
                        "posting_reference": "repayment-001",
                        "amount_cents": 1200,
                        "receipt_status": "INDEPENDENTLY_VERIFIED",
                    },
                    {
                        "deal_id": "deal-001",
                        "source_type": "servicing_repay",
                        "reference": "bank-receipt-002",
                        "posting_reference": "repayment-001",
                        "amount_cents": 1200,
                        "receipt_status": "INDEPENDENTLY_VERIFIED",
                    },
                ]
            }
        ]
    }
    facilities = [
        {
            "record": {
                "facility": {"id": "deal-001"},
                "servicing": [
                    {
                        "action": "repay",
                        "reference": "repayment-001",
                        "amount_cents": 1200,
                    }
                ],
            }
        }
    ]

    report = cross_reconcile_cash_sources(abs_record, facilities)

    assert report["status_counts"] == {
        "REFERENCE_AND_AMOUNT_MATCHED": 1,
        "FACILITY_EVENT_LINK_REUSED": 1,
    }
    assert report["links"][0]["facility_event_cents"] == 1200
    assert report["scope"] == (
        "PACKAGE_INTEGRITY_AND_INTERNAL_REFERENCE/CENT_MATCHES_ONLY; "
        "SOURCE_AUTHORITY_SETTLEMENT_AND_CASH_CUSTODY_NOT_ESTABLISHED"
    )


def test_cross_reconcile_cash_sources_reports_mismatch_and_missing_link():
    abs_record = {
        "remittances": [
            {
                "cash_sources": [
                    {
                        "deal_id": "deal-001",
                        "source_type": "servicing_repay",
                        "reference": "bank-receipt-001",
                        "posting_reference": "repayment-001",
                        "amount_cents": 1199,
                        "receipt_status": "INDEPENDENTLY_VERIFIED",
                    },
                    {
                        "deal_id": "deal-002",
                        "source_type": "servicing_repay",
                        "reference": "bank-receipt-002",
                        "amount_cents": 1200,
                        "receipt_status": "INDEPENDENTLY_VERIFIED",
                    },
                ]
            }
        ]
    }
    facilities = [
        {
            "record": {
                "facility": {"id": "deal-001"},
                "servicing": [
                    {
                        "action": "repay",
                        "reference": "repayment-001",
                        "amount_cents": 1200,
                    }
                ],
            }
        }
    ]

    report = cross_reconcile_cash_sources(abs_record, facilities)

    assert report["status_counts"] == {
        "EVENT_AMOUNT_MISMATCH": 1,
        "FACILITY_PACKAGE_NOT_SUPPLIED": 1,
    }


def test_cross_reconcile_cash_sources_links_recovery_and_rvi_events():
    abs_record = {
        "remittances": [
            {
                "cash_sources": [
                    {
                        "deal_id": "deal-001",
                        "source_type": "recovery_proceeds",
                        "reference": "recovery-receipt-001",
                        "disposition_reference": "sale-001",
                        "amount_cents": 500,
                        "receipt_status": "REVIEWER_ATTESTATION_RECORDED",
                    },
                    {
                        "deal_id": "deal-001",
                        "source_type": "rvi_payout",
                        "reference": "rvi-receipt-001",
                        "remark_reference": "remark-001",
                        "amount_cents": 300,
                        "receipt_status": "PAID_VERIFIED",
                    },
                ]
            }
        ]
    }
    facilities = [
        {
            "record": {
                "facility": {"id": "deal-001"},
                "recovery": [
                    {
                        "disposition": {
                            "command": {
                                "reference": "sale-001",
                                "proceeds_cents": 500,
                            }
                        }
                    }
                ],
                "collateral_remarks": [
                    {
                        "reference": "remark-001",
                        "rvi_claim": {"rvi_payout_cents": 300},
                    }
                ],
            }
        }
    ]

    report = cross_reconcile_cash_sources(abs_record, facilities)

    assert report["status_counts"] == {"REFERENCE_AND_AMOUNT_MATCHED": 2}
