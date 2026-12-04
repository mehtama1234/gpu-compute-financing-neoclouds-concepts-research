import hashlib

import pytest

from packages.reviewer.verify_abs import check_cash_receipt_artifacts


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
