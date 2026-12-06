import hashlib
import json
from pathlib import Path
import zipfile

from packages.reviewer.lifecycle_dossier import verify_dossier
from tools.build_synthetic_stage0_cash_dossier import build


ROOT = Path(__file__).resolve().parents[1]
EXPECTED_ARCHIVE_SHA256 = "92f3bebac6b105c4715fb0ef683b5d2459b17c37dfa44281105766dee1a15b1d"
EXPECTED_RECEIPT_SHA256 = "efad42c5dbc0c75bd3ea3f36cfc824b371fe7c3c4215596edebdf85fd27f8306"
EXPECTED_STATEMENT_SHA256 = "40631285b1866f9d8fa6fc0797e155a6c9283868dfb96c1cdb4770ec9f95354c"


def test_stage0_cash_dossier_rebuilds_and_links_synthetic_cash(tmp_path):
    dossier = tmp_path / "stage0-v5.zip"
    receipt = tmp_path / "synthetic-receipt.bin"
    statement = tmp_path / "synthetic-payout-statement.csv"
    result = build(dossier, receipt, statement)
    assert result["archive_sha256"] == EXPECTED_ARCHIVE_SHA256
    assert result["receipt_sha256"] == EXPECTED_RECEIPT_SHA256
    assert result["distribution_statement_sha256"] == EXPECTED_STATEMENT_SHA256
    assert hashlib.sha256(receipt.read_bytes()).hexdigest() == EXPECTED_RECEIPT_SHA256

    trust_digest = (
        ROOT / "fixtures/synthetic-lifecycle-dossier-stage0-v5-replay-trust.sha256"
    ).read_text(encoding="ascii").strip()
    report = verify_dossier(
        dossier,
        decision_replay_trust_bundle_sha256=trust_digest,
        facility_receipt_artifacts={EXPECTED_RECEIPT_SHA256: receipt},
        cash_receipt_artifacts={EXPECTED_RECEIPT_SHA256: receipt},
        distribution_statement_artifacts={EXPECTED_STATEMENT_SHA256: statement},
    )
    cash = report["cash_evidence_summary"]
    assert cash["facility_repayment_posted_cents"] == 44_000_000
    assert cash["abs_collected_cash_cents"] == 40_000_000
    assert cash["abs_to_facility_cash_links"] == {
        "source_count": 1,
        "status_counts": {"REFERENCE_AMOUNT_DIGEST_AND_STATUS_MATCHED": 1},
        "matched_amount_cents": 40_000_000,
        "all_links_match": True,
    }
    assert cash["facility_repayment_statuses"] == ["ALL_REPAYMENT_POSTINGS_UNVERIFIED"]
    assert cash["abs_receipt_status_cents"] == {
        "REVIEWER_ATTESTATION_RECORDED": 40_000_000
    }
    assert cash["recovery_receipt_review_statuses"] == [
        "NO_DISPOSITION", "SYNTHETIC_SCENARIO"
    ]
    abs_verification = next(item["verification"] for item in report["verification"] if item["kind"] == "abs")
    assert abs_verification["distribution_statement_reconciliation"]["matched_statement_cents"] == 40_000_000
    assert abs_verification["distribution_statement_reconciliation"]["exception_cents"] == 0
    assert abs_verification["distribution_statement_artifact_bytes_status"] == (
        "ALL_REQUIRED_BYTES_AND_RECONCILIATIONS_MATCHED_UNVERIFIED"
    )
    with zipfile.ZipFile(dossier) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        aster_component = next(
            item for item in manifest["components"]
            if item["kind"] == "facility"
            and json.loads(archive.read(item["path"]))["record"]["facility"]["name"].startswith("Aster")
        )
        aster = json.loads(archive.read(aster_component["path"]))["record"]
    dispositions = [case["disposition"] for case in aster["recovery"] if case.get("disposition")]
    assert len(dispositions) == 1
    assert dispositions[0]["synthetic"] is True
    assert dispositions[0]["proceeds_status"] == "SYNTHETIC_SCENARIO"
    assert dispositions[0]["command"]["proceeds_cents"] == 5_000_000
    assert "no sale or proceeds evidence" in dispositions[0]["command"]["evidence"].lower()
    assert report["source_authenticity"] == "NOT_ESTABLISHED_BY_DOSSIER"
