import hashlib
import json
from pathlib import Path
import zipfile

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


def test_abs_verifier_forwards_recovery_receipt_bytes_to_facility_check(
    tmp_path, monkeypatch
):
    from packages.reviewer import verify as facility_verifier
    from packages.reviewer.verify_abs import verify_abs_package

    fixture = Path(__file__).parents[1] / "fixtures" / "synthetic-lifecycle-dossier-stage0-v3.zip"
    with zipfile.ZipFile(fixture) as archive:
        abs_path = next(
            name for name in archive.namelist()
            if name.startswith("components/abs-")
        )
        abs_package = json.loads(archive.read(abs_path))

    receipt = tmp_path / "recovery-receipt.bin"
    receipt.write_bytes(b"synthetic private recovery receipt")
    digest = hashlib.sha256(receipt.read_bytes()).hexdigest()
    facility_package = {
        "record": {
            "facility": {"id": "deal-001"},
            "statements": [],
            "servicing": [],
            "recovery": [{
                "case_id": "case-001",
                "history": [{
                    "action": "recovery proceeds receipt reviewed",
                    "receipt_review": {
                        "status": "REVIEWER_ATTESTATION_RECORDED",
                        "receipt_reference": "receipt-001",
                        "evidence_sha256": digest,
                    },
                }],
            }],
        }
    }
    observed = {}

    def fake_verify(_package, **kwargs):
        observed.update(kwargs)
        return {
            "servicing_receipt_artifact_bytes_status": "NO_RECEIPT_ARTIFACTS_REQUIRED",
            "recovery_receipt_artifact_bytes_status": "ALL_REQUIRED_BYTES_MATCHED_UNVERIFIED",
            "recovery_receipt_artifact_checks": [],
        }

    monkeypatch.setattr(facility_verifier, "verify", fake_verify)
    report = verify_abs_package(
        abs_package,
        facility_packages=[facility_package],
        facility_recovery_receipt_artifacts={digest: receipt},
    )

    assert observed["recovery_receipt_artifacts"] == {digest: receipt}
    assert observed["require_recovery_receipt_artifacts"] is True
    assert report["facility_package_verifications"][0][
        "recovery_receipt_artifact_bytes_status"
    ] == "ALL_REQUIRED_BYTES_MATCHED_UNVERIFIED"


def test_abs_cli_accepts_facility_recovery_receipt_argument(
    tmp_path, monkeypatch, capsys
):
    import packages.reviewer.verify_abs as abs_cli

    package_path = tmp_path / "abs-package.json"
    facility_path = tmp_path / "facility-package.json"
    receipt_path = tmp_path / "recovery-receipt.bin"
    package_path.write_text("{}", encoding="utf-8")
    facility_path.write_text(json.dumps({"record": {}}), encoding="utf-8")
    receipt_path.write_bytes(b"recovery receipt bytes")
    digest = hashlib.sha256(receipt_path.read_bytes()).hexdigest()
    observed = {}

    def fake_verify(_package, **kwargs):
        observed.update(kwargs)
        return {"integrity_verified": True}

    monkeypatch.setattr(abs_cli, "verify_abs_package", fake_verify)
    assert abs_cli.main([
        str(package_path),
        "--facility-file", str(facility_path),
        "--facility-recovery-receipt", f"{digest}={receipt_path}",
    ]) == 0
    assert observed["facility_recovery_receipt_artifacts"] == {
        digest: receipt_path
    }
    assert observed["require_facility_recovery_receipt_artifacts"] is True
    assert json.loads(capsys.readouterr().out)["integrity_verified"] is True


def test_cross_reconcile_cash_sources_matches_posting_reference_and_cents():
    receipt_digest = "a" * 64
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
                        "evidence_sha256": receipt_digest,
                        "receipt_status": "INDEPENDENTLY_VERIFIED",
                    },
                    {
                        "deal_id": "deal-001",
                        "source_type": "servicing_repay",
                        "reference": "bank-receipt-002",
                        "posting_reference": "repayment-001",
                        "amount_cents": 1200,
                        "evidence_sha256": receipt_digest,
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
                        "receipt_review": {
                            "status": "INDEPENDENTLY_VERIFIED",
                            "evidence_sha256": receipt_digest,
                            "receipt_reference": "bank-receipt-001",
                        },
                    }
                ],
            }
        }
    ]

    report = cross_reconcile_cash_sources(abs_record, facilities)

    assert report["status_counts"] == {
        "REFERENCE_AMOUNT_DIGEST_AND_STATUS_MATCHED": 1,
        "FACILITY_EVENT_LINK_REUSED": 1,
    }
    assert report["links"][0]["facility_event_cents"] == 1200
    assert report["scope"] == (
        "PACKAGE_INTEGRITY_AND_INTERNAL_REFERENCE/CENT/RECEIPT_DIGEST/STATUS_MATCHES_ONLY; "
        "SOURCE_AUTHORITY_SETTLEMENT_AND_CASH_CUSTODY_NOT_ESTABLISHED"
    )


def test_cross_reconcile_cash_sources_reports_mismatch_and_missing_link():
    receipt_digest = "a" * 64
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
                        "evidence_sha256": receipt_digest,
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
                        "receipt_review": {
                            "status": "INDEPENDENTLY_VERIFIED",
                            "evidence_sha256": receipt_digest,
                        },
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


def test_cross_reconcile_cash_sources_rejects_receipt_digest_mismatch():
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
                        "evidence_sha256": "a" * 64,
                        "receipt_status": "REVIEWER_ATTESTATION_RECORDED",
                    }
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
                        "receipt_review": {
                            "status": "REVIEWER_ATTESTATION_RECORDED",
                            "evidence_sha256": "b" * 64,
                        },
                    }
                ],
            }
        }
    ]

    report = cross_reconcile_cash_sources(abs_record, facilities)

    assert report["status_counts"] == {"RECEIPT_DIGEST_MISMATCH": 1}
    assert report["links"][0]["evidence_sha256"] == "a" * 64
    assert report["links"][0]["facility_evidence_sha256"] == "b" * 64


def test_cross_reconcile_cash_sources_rejects_changed_source_attestation():
    digest = "a" * 64
    source_attestation = {"format": "computecredit-servicing-receipt-attestation/1", "signature": "source-A"}
    facilities = [{"record": {
        "facility": {"id": "deal-001"},
        "servicing": [{
            "action": "repay", "reference": "repayment-001", "amount_cents": 1200,
            "receipt_review": {
                "status": "REVIEWER_ATTESTATION_RECORDED", "evidence_sha256": digest,
                "receipt_reference": "bank-receipt-001", "source_attestation": source_attestation,
            },
        }],
    }}]
    abs_record = {"remittances": [{"cash_sources": [{
        "deal_id": "deal-001", "source_type": "servicing_repay",
        "reference": "bank-receipt-001", "posting_reference": "repayment-001",
        "amount_cents": 1200, "evidence_sha256": digest,
        "receipt_status": "REVIEWER_ATTESTATION_RECORDED",
        "source_attestation": {**source_attestation, "signature": "source-B"},
    }]}]}

    report = cross_reconcile_cash_sources(abs_record, facilities)

    assert report["status_counts"] == {"SOURCE_RECEIPT_ATTESTATION_MISMATCH": 1}


def test_cross_reconcile_cash_sources_links_recovery_and_rvi_events():
    recovery_digest = "b" * 64
    rvi_digest = "c" * 64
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
                        "evidence_sha256": recovery_digest,
                        "receipt_status": "REVIEWER_ATTESTATION_RECORDED",
                    },
                    {
                        "deal_id": "deal-001",
                        "source_type": "rvi_payout",
                        "reference": "rvi-receipt-001",
                        "remark_reference": "remark-001",
                        "amount_cents": 300,
                        "evidence_sha256": rvi_digest,
                        "receipt_status": "REVIEWER_ATTESTATION_RECORDED",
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
                            "synthetic": False,
                            "source_sha256": "d" * 64,
                            "command": {
                                "reference": "sale-001",
                                "proceeds_cents": 500,
                            }
                        },
                        "history": [
                            {
                                "action": "recovery proceeds receipt reviewed",
                                "receipt_review": {
                                    "status": "REVIEWER_ATTESTATION_RECORDED",
                                    "evidence_sha256": recovery_digest,
                                    "receipt_reference": "recovery-receipt-001",
                                    "disposition_source_sha256": "d" * 64,
                                },
                            }
                        ],
                    }
                ],
                "collateral_remarks": [
                    {
                        "reference": "remark-001",
                        "rvi_claim": {"rvi_payout_cents": 300},
                        "receipt_review": {
                            "status": "REVIEWER_ATTESTATION_RECORDED",
                            "evidence_sha256": rvi_digest,
                            "receipt_reference": "rvi-receipt-001",
                        },
                    }
                ],
            }
        }
    ]

    report = cross_reconcile_cash_sources(abs_record, facilities)

    assert report["status_counts"] == {
        "REFERENCE_AMOUNT_DIGEST_AND_STATUS_MATCHED": 2
    }

    # The ABS source must name the same receipt the recovery officer reviewed.
    wrong_receipt = {"remittances": [dict(abs_record["remittances"][0])]}
    wrong_receipt["remittances"][0]["cash_sources"] = [
        dict(item) for item in abs_record["remittances"][0]["cash_sources"]
    ]
    wrong_receipt["remittances"][0]["cash_sources"][0]["reference"] = "other-receipt"
    assert cross_reconcile_cash_sources(wrong_receipt, facilities)["status_counts"] == {
        "RECEIPT_REFERENCE_MISMATCH": 1,
        "REFERENCE_AMOUNT_DIGEST_AND_STATUS_MATCHED": 1,
    }

    wrong_disposition_link = [
        {"record": dict(facilities[0]["record"])}
    ]
    wrong_disposition_link[0]["record"]["recovery"] = [
        dict(facilities[0]["record"]["recovery"][0])
    ]
    wrong_disposition_link[0]["record"]["recovery"][0]["history"] = [
        dict(event, receipt_review=dict(event["receipt_review"], disposition_source_sha256="e" * 64))
        for event in facilities[0]["record"]["recovery"][0]["history"]
    ]
    assert cross_reconcile_cash_sources(
        abs_record, wrong_disposition_link
    )["status_counts"] == {
        "DISPOSITION_DIGEST_MISMATCH": 1,
        "REFERENCE_AMOUNT_DIGEST_AND_STATUS_MATCHED": 1,
    }

    duplicate_review = [{"record": dict(facilities[0]["record"])}]
    duplicate_review[0]["record"]["recovery"] = [
        dict(facilities[0]["record"]["recovery"][0])
    ]
    duplicate_review[0]["record"]["recovery"][0]["history"] = [
        dict(event) for event in facilities[0]["record"]["recovery"][0]["history"]
    ]
    duplicate_review[0]["record"]["recovery"][0]["history"].append(
        dict(duplicate_review[0]["record"]["recovery"][0]["history"][0])
    )
    assert cross_reconcile_cash_sources(abs_record, duplicate_review)[
        "status_counts"
    ] == {
        "FACILITY_RECEIPT_REVIEW_COUNT_MISMATCH": 1,
        "REFERENCE_AMOUNT_DIGEST_AND_STATUS_MATCHED": 1,
    }


def test_cross_reconcile_cash_sources_rejects_receipt_status_escalation():
    digest = "d" * 64
    abs_record = {
        "remittances": [
            {
                "cash_sources": [
                    {
                        "deal_id": "deal-001",
                        "source_type": "servicing_repay",
                        "reference": "receipt-001",
                        "posting_reference": "repayment-001",
                        "amount_cents": 100,
                        "evidence_sha256": digest,
                        "receipt_status": "INDEPENDENTLY_VERIFIED",
                    }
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
                        "amount_cents": 100,
                        "receipt_review": {
                            "status": "REVIEWER_ATTESTATION_RECORDED",
                            "evidence_sha256": digest,
                        },
                    }
                ],
            }
        }
    ]

    report = cross_reconcile_cash_sources(abs_record, facilities)

    assert report["status_counts"] == {"RECEIPT_STATUS_MISMATCH": 1}
    assert report["links"][0]["receipt_status"] == "INDEPENDENTLY_VERIFIED"
    assert report["links"][0]["facility_receipt_status"] == (
        "REVIEWER_ATTESTATION_RECORDED"
    )


def test_cross_reconcile_cash_sources_requires_status_on_digest_source():
    digest = "e" * 64
    abs_record = {
        "remittances": [
            {
                "cash_sources": [
                    {
                        "deal_id": "deal-001",
                        "source_type": "servicing_repay",
                        "reference": "receipt-001",
                        "posting_reference": "repayment-001",
                        "amount_cents": 100,
                        "evidence_sha256": digest,
                        "receipt_status": "INDEPENDENTLY_VERIFIED",
                    }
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
                        "amount_cents": 100,
                        "receipt_status": "INDEPENDENTLY_VERIFIED",
                        "receipt_review": {"evidence_sha256": digest},
                    }
                ],
            }
        }
    ]

    report = cross_reconcile_cash_sources(abs_record, facilities)

    assert report["status_counts"] == {"FACILITY_RECEIPT_STATUS_MISSING": 1}
