import hashlib
import json
from pathlib import Path
import zipfile
from packages.reviewer.lifecycle_dossier import verify_dossier
from tools.build_synthetic_stage0_cash_dossier import build


ROOT = Path(__file__).resolve().parents[1]
EXPECTED_ARCHIVE_SHA256 = "ce4061b04b1ecd14713eb157cae57312f8d14ada72b05b4b4185097c0f0cc1a5"
EXPECTED_DOSSIER_SHA256 = "ef3ba38dd922702e7599e5bfbb54826869ca87e89c86fd2bac9c5f9bc1869fcc"
EXPECTED_RECEIPT_SHA256 = "efad42c5dbc0c75bd3ea3f36cfc824b371fe7c3c4215596edebdf85fd27f8306"
EXPECTED_STATEMENT_SHA256 = "af1137450090f6eb99a83c09deccd87a071f23786ef16f683301ad92e30ef386"
EXPECTED_DISTRIBUTION_RECEIPT_SHA256 = "7228053266db4e1a6f75732c5ef11b63ed2860a707a3cfd738584a50796d1aa9"


def test_stage0_cash_dossier_rebuilds_and_links_synthetic_cash(tmp_path):
    dossier = tmp_path / "stage0-v7.zip"
    receipt = tmp_path / "synthetic-receipt.bin"
    statement = tmp_path / "synthetic-payout-statement.csv"
    distribution_receipt = tmp_path / "synthetic-distribution-receipt.bin"
    source_trust = tmp_path / "synthetic-disbursement-trust.json"
    source_trust_pin = tmp_path / "synthetic-disbursement-trust.sha256"
    receipt_trust = tmp_path / "synthetic-receipt-trust.json"
    receipt_trust_pin = tmp_path / "synthetic-receipt-trust.sha256"
    result = build(dossier, receipt, statement, distribution_receipt, source_trust, source_trust_pin, receipt_trust, receipt_trust_pin)
    assert result["archive_sha256"] == EXPECTED_ARCHIVE_SHA256
    assert result["receipt_sha256"] == EXPECTED_RECEIPT_SHA256
    assert result["distribution_statement_sha256"] == EXPECTED_STATEMENT_SHA256
    assert result["distribution_receipt_sha256"] == EXPECTED_DISTRIBUTION_RECEIPT_SHA256
    assert hashlib.sha256(receipt.read_bytes()).hexdigest() == EXPECTED_RECEIPT_SHA256

    trust_digest = (
        ROOT / "fixtures/synthetic-lifecycle-dossier-stage0-v6-replay-trust.sha256"
    ).read_text(encoding="ascii").strip()
    source_trust_bundle = json.loads(source_trust.read_text(encoding="utf-8"))
    source_trust_digest = source_trust_pin.read_text(encoding="ascii").strip()
    receipt_trust_bundle = json.loads(receipt_trust.read_text(encoding="utf-8"))
    receipt_trust_digest = receipt_trust_pin.read_text(encoding="ascii").strip()
    report = verify_dossier(
        dossier,
        decision_replay_trust_bundle_sha256=trust_digest,
        facility_receipt_artifacts={EXPECTED_RECEIPT_SHA256: receipt},
        cash_receipt_artifacts={EXPECTED_RECEIPT_SHA256: receipt},
        distribution_receipt_artifacts={EXPECTED_DISTRIBUTION_RECEIPT_SHA256: distribution_receipt},
        distribution_statement_artifacts={EXPECTED_STATEMENT_SHA256: statement},
        disbursement_authorization_trust_bundle=source_trust_bundle,
        disbursement_authorization_trust_bundle_sha256=source_trust_digest,
        servicing_receipt_trust_bundle=receipt_trust_bundle,
        servicing_receipt_trust_bundle_sha256=receipt_trust_digest,
    )
    cash = report["cash_evidence_summary"]
    assert report["dossier_sha256"] == EXPECTED_DOSSIER_SHA256
    replay_lineage = cash["decision_servicing_lineage"]
    assert len(replay_lineage) == 1
    assert replay_lineage[0]["draw_reference"] == "Aster / Draw 04"
    assert replay_lineage[0]["decision_replay_sha256"]
    assert replay_lineage[0]["unmapped_servicing_events"] == []
    assert {rack["rack"] for rack in replay_lineage[0]["racks"]} == {"A-01", "A-02"}
    assert next(
        rack for rack in replay_lineage[0]["racks"] if rack["rack"] == "A-01"
    )["servicing_events"][-1]["reference"] == "SYNTH-ASTER-A01-REPAY"
    assert next(
        rack for rack in replay_lineage[0]["racks"] if rack["rack"] == "A-02"
    )["servicing_events"] == []
    aster_repayment = next(
        item for item in cash["facility_repayment_statement_links"]
        if item["posting_reference"] == "SYNTH-ASTER-A01-REPAY"
    )
    assert aster_repayment["status"] == "STATEMENT_EXCEPTION"
    assert aster_repayment["observations"][0]["line_status"] == "amount_mismatch"
    assert aster_repayment["observations"][0]["affected_cents"] == 100
    assert aster_repayment["observations"][0]["csv_line"] == 4
    assert aster_repayment["observations"][0]["source_record_reference"] == (
        "SYNTH-SOURCE-ASTER-003"
    )
    assert aster_repayment["observations"][0]["source_row_mapping_status"] == (
        "SOURCE_ROW_MAPPED_DECLARED"
    )
    assert aster_repayment["observations"][0]["source_snapshot_status"] == (
        "SNAPSHOT_AND_ALL_ROWS_MATCHED"
    )
    assert "SOURCE_AUTHORITY_AND_CASH_SETTLEMENT_NOT_ESTABLISHED" in (
        aster_repayment["observations"][0]["scope"]
    )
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
    facility_verification = next(item["verification"] for item in report["verification"] if item["kind"] == "facility" and item["deal_id"].startswith("cebf"))
    assert facility_verification["draw_funding_instruction_checks"][0]["source_authorization_status"].startswith(
        "SYNTHETIC_FUNDING_INSTRUCTION_SIGNATURE_VERIFIED"
    )
    assert facility_verification["draw_disbursement_statement_checks"][0]["status"] == (
        "FUNDING_INSTRUCTION_PARTIALLY_RECONCILED_UNVERIFIED"
    )
    assert facility_verification["draw_disbursement_replay_review_checks"][0]["decision"] == "confirmed"
    assert facility_verification["servicing_receipt_source_signature_statuses"] == {
        "SYNTH-ASTER-A01-REPAY": "SYNTHETIC_SOURCE_SIGNATURE_VERIFIED; NO EXTERNAL AUTHORITY OR SETTLEMENT ESTABLISHED"
    }
    assert abs_verification["distribution_statement_reconciliation"]["matched_statement_cents"] == 40_000_000
    assert abs_verification["distribution_statement_reconciliation"]["exception_cents"] == 0
    assert abs_verification["distribution_statement_artifact_bytes_status"] == (
        "ALL_REQUIRED_BYTES_AND_RECONCILIATIONS_MATCHED_UNVERIFIED"
    )
    assert abs_verification["distribution_settlement"]["receipt_review_status"] == (
        "ALL_PLANNED_PAYMENTS_REVIEWED_UNVERIFIED"
    )
    assert abs_verification["distribution_settlement"]["receipt_reviewed_cents"] == 40_000_000
    assert abs_verification["distribution_receipt_artifact_bytes_status"] == (
        "ALL_REQUIRED_BYTES_MATCHED_UNVERIFIED"
    )
    joined_payout = abs_verification["distribution_evidence_summary"]
    assert joined_payout["planned_cents"] == 40_000_000
    assert joined_payout["receipt_reviewed_count"] == 1
    assert joined_payout["payments"][0]["evidence_status"] == (
        "RECEIPT_REVIEWED_AND_STATEMENT_MATCHED_UNVERIFIED"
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
