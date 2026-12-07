import hashlib
import json
from pathlib import Path
import zipfile
import pytest
from packages.reviewer.lifecycle_dossier import create_dossier, verify_dossier
from tools.build_synthetic_stage0_cash_dossier import build


ROOT = Path(__file__).resolve().parents[1]
EXPECTED_ARCHIVE_SHA256 = "f085764d324277406c925a152a7863da4ffb3d0b61c74e65f02095a871979c03"
EXPECTED_DOSSIER_SHA256 = "c03d1a25d3a6d89fef4309f55b8516c7d7e96d463421ed0047d8d261d448ae27"
EXPECTED_RECEIPT_SHA256 = "efad42c5dbc0c75bd3ea3f36cfc824b371fe7c3c4215596edebdf85fd27f8306"
EXPECTED_STATEMENT_SHA256 = "8b0c95af39383386a235ecf21fea55dac21d848232b1aaccf37e71e354fbbe8b"
EXPECTED_DISTRIBUTION_RECEIPT_SHA256 = "7228053266db4e1a6f75732c5ef11b63ed2860a707a3cfd738584a50796d1aa9"


def test_stage0_cash_dossier_rebuilds_and_links_synthetic_cash(tmp_path):
    dossier = tmp_path / "stage0-v8.zip"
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
    correction_basis = ROOT / "fixtures/synthetic-stage0-applied-correction-basis.bin"
    correction_authority = ROOT / "fixtures/synthetic-stage0-applied-correction-authority.bin"
    correction_future_receipts = [
        ROOT / "fixtures/synthetic-stage0-applied-future-receipt-003.bin",
        ROOT / "fixtures/synthetic-stage0-applied-future-receipt-004.bin",
    ]
    correction_future_artifacts = {
        EXPECTED_RECEIPT_SHA256: receipt,
        **{
        hashlib.sha256(path.read_bytes()).hexdigest(): path
        for path in correction_future_receipts
        },
    }
    correction_payout_receipt = ROOT / "fixtures/synthetic-stage0-applied-correction-payout-receipt.bin"
    correction_payout_statement = ROOT / "fixtures/synthetic-stage0-applied-correction-payout-statement.csv"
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
        cash_correction_evidence_artifacts={
            hashlib.sha256(correction_basis.read_bytes()).hexdigest(): correction_basis
        },
        cash_correction_authority_artifacts={
            hashlib.sha256(correction_authority.read_bytes()).hexdigest(): correction_authority
        },
        cash_correction_scenario_cash_receipt_artifacts=correction_future_artifacts,
        cash_correction_scenario_distribution_receipt_artifacts={
            hashlib.sha256(correction_payout_receipt.read_bytes()).hexdigest(): correction_payout_receipt
        },
        cash_correction_scenario_distribution_statement_artifacts={
            hashlib.sha256(correction_payout_statement.read_bytes()).hexdigest(): correction_payout_statement
        },
    )
    cash = report["cash_evidence_summary"]
    assert report["dossier_sha256"] == EXPECTED_DOSSIER_SHA256
    lifecycle = cash["abs_cash_correction_lifecycle"]
    assert lifecycle["status"] == "CASH_CORRECTION_LIFECYCLE_MANIFESTS_REPLAYED"
    assert lifecycle["correction_count"] == 1
    assert lifecycle["application_count"] == 0
    assert lifecycle["legacy_package_count"] == 0
    assert report["cash_correction_scenario_count"] == 2
    applied_scenario = next(
        item["verification"] for item in report["verification"]
        if item["kind"] == "cash_correction_scenario"
        and item["scenario_reference"] == "SYNTHETIC-STAGE0-CORRECTION-PAYOUT-MATCHED-001"
    )
    assert applied_scenario["periods_verified"] == 4
    assert applied_scenario["cash_correction_manifest"]["outstanding_cents"] == 0
    assert applied_scenario["cash_correction_summary"] == {
        "applications_verified": 2,
        "offset_cents": 40_000_000,
        "outstanding_cents": 0,
    }
    assert applied_scenario["cash_correction_lifecycle"]["applications_verified"] == 2
    assert applied_scenario["cash_correction_evidence"][0]["status"] == (
        "ARTIFACT_BYTES_MATCHED_UNVERIFIED"
    )
    assert applied_scenario["cash_correction_authority_documents"][0]["status"] == (
        "ARTIFACT_BYTES_MATCHED_UNVERIFIED"
    )
    assert applied_scenario["cash_receipt_artifact_bytes_status"] == (
        "ALL_REQUIRED_BYTES_MATCHED_UNVERIFIED"
    )
    assert applied_scenario["distribution_receipt_artifact_bytes_status"] == (
        "ALL_REQUIRED_BYTES_MATCHED_UNVERIFIED"
    )
    assert applied_scenario["distribution_statement_artifact_bytes_status"] == (
        "ALL_REQUIRED_BYTES_AND_RECONCILIATIONS_MATCHED_UNVERIFIED"
    )
    applied_payout = applied_scenario["distribution_evidence_summary"]
    assert applied_payout["payment_count"] == 3
    assert applied_payout["receipt_reviewed_count"] == 2
    assert any(
        payment["payment_reference"] == "SYNTHETIC-CORRECTION-PAYOUT-004"
        and payment["planned_cents"] == 15_000_000
        and payment["receipt_review_status"] == "REVIEWER_ATTESTATION_RECORDED"
        and payment["remittance_cash_sources"][0]["facility_link_status"]
        == "REFERENCE_AMOUNT_DIGEST_AND_STATUS_MATCHED"
        for payment in applied_payout["payments"]
    )
    assert applied_scenario["cross_component_cash_links"]["status_counts"] == {
        "REFERENCE_AMOUNT_DIGEST_AND_STATUS_MATCHED": 3
    }
    assert applied_scenario["cross_component_cash_links"]["cash_source_count"] == 3
    assert applied_scenario["scenario_facility_verifications"][0][
        "record_integrity_status"
    ] == "DIGEST_AND_REPLAY_VERIFIED"
    open_exception_scenario = next(
        item["verification"] for item in report["verification"]
        if item["kind"] == "cash_correction_scenario"
        and item["scenario_reference"] == "SYNTHETIC-STAGE0-OPEN-CASH-EXCEPTIONS-001"
    )
    assert open_exception_scenario["integrity_verified"] is True
    assert open_exception_scenario["open_cash_exception_replay_status"] == (
        "OPEN_CASH_LINK_EXCEPTIONS_PRESERVED"
    )
    assert open_exception_scenario["cross_component_cash_links"]["status_counts"] == {
        "EVENT_AMOUNT_MISMATCH": 1,
        "REFERENCE_AMOUNT_DIGEST_AND_STATUS_MATCHED": 2,
    }
    open_entries = open_exception_scenario["cash_exception_ledger"]["entries"]
    missing_receipt_rows = [
        item for item in open_entries
        if item["kind"] == "CASH_RECEIPT_ARTIFACT"
        and item["status"] == "CASH_RECEIPT_ARTIFACT_NOT_SUPPLIED"
        and item["period_index"] == 3
    ]
    mismatch_rows = [
        item for item in open_entries
        if item["kind"] == "FACILITY_TO_ABS_CASH_LINK"
        and item["status"] == "EVENT_AMOUNT_MISMATCH"
        and item["period_index"] == 4
    ]
    assert len(missing_receipt_rows) == len(mismatch_rows) == 1
    assert all(item["exception_sha256"] for item in [*missing_receipt_rows, *mismatch_rows])
    assert open_exception_scenario["cash_exception_ledger_replay"]["exceptions_verified"] == len(open_entries)
    abs_component = next(item for item in report["verification"] if item["kind"] == "abs")
    assert abs_component["verification"]["format"] == "computecredit-abs-trustee/8"
    assert abs_component["verification"]["cash_correction_manifest"]["corrections_verified"] == 1
    assert abs_component["verification"]["cash_correction_manifest"]["outstanding_cents"] == 40_000_000
    origin_links = abs_component["verification"]["cash_exception_followup_replay"]["origin_followup_links"]
    assert len(origin_links) == 1
    assert origin_links[0]["status"] == "ORIGIN_EXCEPTION_AND_FOLLOWUP_REPLAYED"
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
    assert abs_verification["distribution_statement_reconciliation"]["matched_statement_cents"] == 39_999_900
    assert abs_verification["distribution_statement_reconciliation"]["exception_cents"] == 100
    assert abs_verification["distribution_statement_artifact_bytes_status"] == (
        "ALL_REQUIRED_BYTES_AND_RECONCILIATIONS_MATCHED_UNVERIFIED"
    )
    assert abs_verification["distribution_settlement"]["receipt_review_status"] == (
        "PARTIAL_OR_NO_RECEIPT_REVIEWS"
    )
    assert abs_verification["distribution_settlement"]["receipt_reviewed_cents"] == 39_999_900
    assert abs_verification["distribution_receipt_artifact_bytes_status"] == (
        "ALL_REQUIRED_BYTES_MATCHED_UNVERIFIED"
    )
    joined_payout = abs_verification["distribution_evidence_summary"]
    assert joined_payout["planned_cents"] == 40_000_000
    assert joined_payout["receipt_reviewed_count"] == 1
    assert any(
        payment["receipt_review_status"] == "AWAITING_RECEIPT_REVIEW"
        for payment in joined_payout["payments"]
    )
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

    # Exercise the shared dossier's embedded follow-up export path. The export is
    # pinned inside the archive and bound back to its exact ABS component on replay.
    component_paths = {"facility": [], "abs": [], "oracle": []}
    source_paths = []
    replay_paths = []
    with zipfile.ZipFile(dossier) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        for entry in manifest["components"]:
            path = tmp_path / Path(entry["path"]).name
            path.write_bytes(archive.read(entry["path"]))
            component_paths[entry["kind"]].append(path)
        for entry in manifest["servicing_sources"]:
            path = tmp_path / Path(entry["path"]).name
            path.write_bytes(archive.read(entry["path"]))
            source_paths.append(path)
        for entry in manifest["decision_replays"]:
            path = tmp_path / Path(entry["path"]).name
            path.write_bytes(archive.read(entry["path"]))
            replay_paths.append(path)
    abs_package = json.loads(component_paths["abs"][0].read_text(encoding="utf-8"))
    followup_export = {
        "package_sha256": abs_package["sha256"],
        "events": [],
        "evidence_custody": [],
        "package_record": abs_package["record"],
    }
    followup_path = tmp_path / "stage0-cash-exception-followups.json"
    followup_path.write_text(json.dumps(followup_export), encoding="utf-8")
    dossier_with_followups = tmp_path / "stage0-v8-followups.zip"
    create_dossier(
        component_paths["facility"], component_paths["abs"], component_paths["oracle"],
        source_paths, dossier_with_followups,
        decision_replay_paths=replay_paths,
        decision_replay_trust_bundle_sha256=trust_digest,
        facility_receipt_artifacts={EXPECTED_RECEIPT_SHA256: receipt},
        cash_receipt_artifacts={EXPECTED_RECEIPT_SHA256: receipt},
        distribution_receipt_artifacts={EXPECTED_DISTRIBUTION_RECEIPT_SHA256: distribution_receipt},
        distribution_statement_artifacts={EXPECTED_STATEMENT_SHA256: statement},
        disbursement_authorization_trust_bundle=source_trust_bundle,
        disbursement_authorization_trust_bundle_sha256=source_trust_digest,
        servicing_receipt_trust_bundle=receipt_trust_bundle,
        servicing_receipt_trust_bundle_sha256=receipt_trust_digest,
        cash_exception_followup_paths=[followup_path],
    )
    replayed_followup_dossier = verify_dossier(
        dossier_with_followups,
        decision_replay_trust_bundle_sha256=trust_digest,
        facility_receipt_artifacts={EXPECTED_RECEIPT_SHA256: receipt},
        cash_receipt_artifacts={EXPECTED_RECEIPT_SHA256: receipt},
        distribution_receipt_artifacts={EXPECTED_DISTRIBUTION_RECEIPT_SHA256: distribution_receipt},
        distribution_statement_artifacts={EXPECTED_STATEMENT_SHA256: statement},
        disbursement_authorization_trust_bundle=source_trust_bundle,
        disbursement_authorization_trust_bundle_sha256=source_trust_digest,
        servicing_receipt_trust_bundle=receipt_trust_bundle,
        servicing_receipt_trust_bundle_sha256=receipt_trust_digest,
        cash_correction_evidence_artifacts={
            hashlib.sha256(correction_basis.read_bytes()).hexdigest(): correction_basis
        },
        cash_correction_authority_artifacts={
            hashlib.sha256(correction_authority.read_bytes()).hexdigest(): correction_authority
        },
        cash_correction_scenario_cash_receipt_artifacts=correction_future_artifacts,
    )
    abs_followup_report = next(
        item["verification"] for item in replayed_followup_dossier["verification"]
        if item["kind"] == "abs"
    )
    assert abs_followup_report["cash_exception_followup_replay"]["events_verified"] == 0
    with zipfile.ZipFile(dossier_with_followups) as archive:
        followup_manifest = json.loads(archive.read("manifest.json"))
        assert len(followup_manifest["cash_exception_followup_exports"]) == 1
        followup_entry = followup_manifest["cash_exception_followup_exports"][0]
        tampered_archive_path = tmp_path / "stage0-v8-followups-tampered.zip"
        with zipfile.ZipFile(tampered_archive_path, "w", compression=zipfile.ZIP_DEFLATED) as tampered:
            for name in archive.namelist():
                payload = archive.read(name)
                if name == followup_entry["path"]:
                    payload += b" "
                tampered.writestr(name, payload)
    with pytest.raises(ValueError, match="follow-up digest differs"):
        verify_dossier(
            tampered_archive_path,
            decision_replay_trust_bundle_sha256=trust_digest,
            facility_receipt_artifacts={EXPECTED_RECEIPT_SHA256: receipt},
            cash_receipt_artifacts={EXPECTED_RECEIPT_SHA256: receipt},
            distribution_receipt_artifacts={EXPECTED_DISTRIBUTION_RECEIPT_SHA256: distribution_receipt},
            distribution_statement_artifacts={EXPECTED_STATEMENT_SHA256: statement},
            disbursement_authorization_trust_bundle=source_trust_bundle,
            disbursement_authorization_trust_bundle_sha256=source_trust_digest,
            servicing_receipt_trust_bundle=receipt_trust_bundle,
            servicing_receipt_trust_bundle_sha256=receipt_trust_digest,
            cash_correction_evidence_artifacts={
                hashlib.sha256(correction_basis.read_bytes()).hexdigest(): correction_basis
            },
            cash_correction_authority_artifacts={
                hashlib.sha256(correction_authority.read_bytes()).hexdigest(): correction_authority
            },
            cash_correction_scenario_cash_receipt_artifacts=correction_future_artifacts,
        )
