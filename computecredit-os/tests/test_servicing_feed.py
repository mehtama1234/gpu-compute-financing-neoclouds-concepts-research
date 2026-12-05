import csv
import hashlib
import io
import json
from pathlib import Path
import zipfile

import pytest

from apps.api.reconciliation import ConversionManifest
from apps.api.draws import canonical
from packages.reviewer.verify import (
    check_authorization_artifacts,
    check_servicing_receipt_artifacts,
    main as verify_main,
    statement_provenance_binding,
    verify as verify_facility_package,
)
from packages.servicing.convert_feed import SOURCE_COLUMNS, convert, verify_source_rows


ROOT = Path(__file__).resolve().parents[1]
FEED_PATH = ROOT / "fixtures/synthetic-minimum-servicing-feed.json"
SOURCE_PATH = ROOT / "fixtures/synthetic-servicer-source.csv"


def _convert(feed, authorization_path=None, source_path=SOURCE_PATH):
    return convert(
        feed,
        source_snapshot_path=source_path,
        source_snapshot_sha256=hashlib.sha256(source_path.read_bytes()).hexdigest(),
        authorization_record_path=authorization_path,
        statement_reference="TEST-STATEMENT-001",
        period_start="2026-10-01",
        period_end="2026-10-31",
        include_statuses={"posted"},
    )


def test_synthetic_feed_keeps_v1_manifest_without_authorization_digest():
    feed = json.loads(FEED_PATH.read_text(encoding="utf-8"))

    _, manifest = _convert(feed)

    assert manifest["format"] == "computecredit-servicing-conversion/1"
    assert manifest["authorization_sha256"] is None
    assert ConversionManifest.model_validate(manifest).authorization_sha256 is None
    assert verify_source_rows(SOURCE_PATH, feed["records"]) == 2


def test_partner_feed_binds_supplied_authorization_artifact_digest(tmp_path):
    feed = json.loads(FEED_PATH.read_text(encoding="utf-8"))
    feed.pop("scenario_label")
    feed.update(
        format="computecredit-servicing-intake/2",
        evidence_classification="PARTNER_AUTHORIZED",
        authorization_reference="approval-record-001",
    )
    artifact = b"synthetic approval artifact; not institutional evidence\n"
    digest = hashlib.sha256(artifact).hexdigest()
    feed["authorization_sha256"] = digest
    authorization_path = tmp_path / "authorization.txt"
    authorization_path.write_bytes(artifact)

    _, manifest = _convert(feed, authorization_path=authorization_path)

    assert manifest["format"] == "computecredit-servicing-conversion/2"
    assert manifest["authorization_reference"] == "approval-record-001"
    assert manifest["authorization_sha256"] == digest
    assert any("does not authenticate the grantor" in item for item in manifest["limitations"])
    assert ConversionManifest.model_validate(manifest).authorization_sha256 == digest


def test_partner_feed_rejects_missing_or_mismatched_authorization_artifact(tmp_path):
    feed = json.loads(FEED_PATH.read_text(encoding="utf-8"))
    feed.pop("scenario_label")
    feed.update(
        format="computecredit-servicing-intake/2",
        evidence_classification="PARTNER_AUTHORIZED",
        authorization_reference="approval-record-001",
        authorization_sha256="a" * 64,
    )

    with pytest.raises(ValueError, match="Authorization record file is required"):
        _convert(feed)
    wrong_artifact = tmp_path / "wrong-authorization.txt"
    wrong_artifact.write_text("different artifact bytes", encoding="utf-8")
    with pytest.raises(ValueError, match="Authorization record file digest"):
        _convert(feed, authorization_path=wrong_artifact)


def test_partner_feed_cannot_use_synthetic_format():
    feed = json.loads(FEED_PATH.read_text(encoding="utf-8"))
    feed.pop("scenario_label")
    feed.update(
        evidence_classification="PARTNER_AUTHORIZED",
        authorization_reference="approval-record-001",
        authorization_sha256="a" * 64,
    )

    with pytest.raises(ValueError, match="Partner feeds must use"):
        _convert(feed)


def test_offline_verifier_checks_artifact_bytes_and_reports_limited_scope(tmp_path):
    artifact = b"synthetic approval artifact; not institutional evidence\n"
    digest = hashlib.sha256(artifact).hexdigest()
    statements = [
        {
            "reference": "PARTNER-STATEMENT-001",
            "conversion_manifest": {
                "authorization_reference": "approval-record-001",
                "authorization_sha256": digest,
            },
        }
    ]
    path = tmp_path / "authorization.txt"
    path.write_bytes(artifact)

    missing = check_authorization_artifacts(statements)
    matched = check_authorization_artifacts(statements, {digest: path})

    assert missing[0]["status"] == "AUTHORIZATION_ARTIFACT_NOT_SUPPLIED"
    assert matched[0]["status"] == "ARTIFACT_DIGEST_MATCHED_UNVERIFIED"
    assert matched[0]["scope"] == (
        "ARTIFACT_BYTES_ONLY; GRANTOR_AUTHORITY_AND_APPROVED_SCOPE_NOT_VERIFIED"
    )


def test_offline_verifier_rejects_unreferenced_or_changed_authorization_artifact(tmp_path):
    statements = [
        {
            "reference": "PARTNER-STATEMENT-001",
            "conversion_manifest": {"authorization_sha256": "a" * 64},
        }
    ]
    path = tmp_path / "authorization.txt"
    path.write_text("not the matching bytes", encoding="utf-8")

    with pytest.raises(ValueError, match="not referenced by this facility file"):
        check_authorization_artifacts(statements, {"b" * 64: path})
    with pytest.raises(ValueError, match="Authorization artifact digest differs"):
        check_authorization_artifacts(statements, {"a" * 64: path})


def test_offline_verifier_checks_reported_servicing_receipt_bytes(tmp_path):
    feed = json.loads(FEED_PATH.read_text(encoding="utf-8"))
    artifact = b"synthetic repayment receipt; not evidence of settled cash\n"
    digest = hashlib.sha256(artifact).hexdigest()
    feed["records"][1]["receipt_evidence"]["artifact_sha256"] = digest
    _, manifest = _convert(feed)
    statements = [
        {
            "reference": "SYNTHETIC-STATEMENT-001",
            "conversion_manifest": manifest,
        }
    ]
    path = tmp_path / "receipt.txt"
    path.write_bytes(artifact)

    missing = check_servicing_receipt_artifacts(statements)
    matched = check_servicing_receipt_artifacts(statements, {digest: path})

    assert missing[0]["status"] == "RECEIPT_ARTIFACT_NOT_SUPPLIED"
    assert matched[0]["status"] == "ARTIFACT_DIGEST_MATCHED_UNVERIFIED"
    assert matched[0]["row_disposition"] == "included"
    assert matched[0]["scope"] == (
        "ARTIFACT_BYTES_ONLY; SOURCE_AUTHORITY_AND_CASH_SETTLEMENT_NOT_VERIFIED"
    )


def test_excluded_feed_rows_preserve_unverified_receipt_claims(tmp_path):
    feed = json.loads(FEED_PATH.read_text(encoding="utf-8"))
    source_rows = list(csv.DictReader(SOURCE_PATH.read_text(encoding="utf-8").splitlines()))
    source_rows[1]["source_status"] = "pending"
    feed["records"][1]["source_status"] = "pending"

    source_buffer = io.StringIO(newline="")
    writer = csv.DictWriter(source_buffer, fieldnames=SOURCE_COLUMNS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(source_rows)
    source_path = tmp_path / "source.csv"
    source_path.write_text(source_buffer.getvalue(), encoding="utf-8", newline="")
    for feed_record, source_row in zip(feed["records"], source_rows, strict=True):
        row_buffer = io.StringIO(newline="")
        csv.writer(row_buffer, lineterminator="\n").writerow(
            source_row[column] for column in SOURCE_COLUMNS
        )
        feed_record["source_record_sha256"] = hashlib.sha256(
            row_buffer.getvalue().encode("utf-8")
        ).hexdigest()
    feed["source_snapshot_sha256"] = hashlib.sha256(
        source_path.read_bytes()
    ).hexdigest()

    statement_csv, manifest = _convert(feed, source_path=source_path)
    ConversionManifest.model_validate(manifest)

    excluded = manifest["excluded_records"][0]
    assert excluded["transaction_reference"] == feed["records"][1]["transaction_reference"]
    assert excluded["receipt_status"] == "REPORTED_UNVERIFIED"
    assert excluded["receipt_evidence"]["evidence_reference"] == "SYNTHETIC-CASH-RECEIPT-001"
    assert feed["records"][1]["transaction_reference"] not in statement_csv
    binding = statement_provenance_binding(
        {"reference": "TEST-STATEMENT-001", "conversion_manifest": manifest}
    )
    assert binding["reported_unverified_receipt_claims"] == 1
    receipt_check = check_servicing_receipt_artifacts(
        [{"reference": "TEST-STATEMENT-001", "conversion_manifest": manifest}]
    )[0]
    assert receipt_check["row_disposition"] == "excluded"
    assert receipt_check["source_status"] == "pending"
    assert receipt_check["evidence_classification"] == "SYNTHETIC_SCENARIO"


def test_offline_verifier_rejects_unreferenced_or_changed_servicing_receipt(tmp_path):
    feed = json.loads(FEED_PATH.read_text(encoding="utf-8"))
    feed["records"][1]["receipt_evidence"]["artifact_sha256"] = "a" * 64
    _, manifest = _convert(feed)
    statements = [{"reference": "SYNTHETIC-STATEMENT-001", "conversion_manifest": manifest}]
    path = tmp_path / "receipt.txt"
    path.write_text("different bytes", encoding="utf-8")

    with pytest.raises(ValueError, match="not referenced by this facility file"):
        check_servicing_receipt_artifacts(statements, {"b" * 64: path})
    with pytest.raises(ValueError, match="Servicing receipt artifact digest differs"):
        check_servicing_receipt_artifacts(statements, {"a" * 64: path})


def test_full_facility_replay_reports_matching_servicing_receipt_bytes(tmp_path, capsys):
    dossier_path = ROOT / "fixtures/synthetic-lifecycle-dossier-stage0-v2.zip"
    with zipfile.ZipFile(dossier_path) as archive:
        package = json.loads(archive.read("components/facility-01.json"))
    statement = package["record"]["statements"][0]
    manifest = statement["conversion_manifest"]
    repayment = next(
        row for row in manifest["included_records"] if row["action"] == "repay"
    )
    artifact = b"synthetic servicing repayment receipt; not settlement evidence\n"
    digest = hashlib.sha256(artifact).hexdigest()
    repayment["receipt_status"] = "REPORTED_UNVERIFIED"
    repayment["receipt_evidence"] = {
        "evidence_reference": "SYNTHETIC-RECEIPT-001",
        "artifact_sha256": digest,
        "source": "SYNTHETIC-BANK-STATEMENT",
        "related_transaction_reference": repayment["transaction_reference"],
        "source_payment_reference": "SYNTHETIC-PAYMENT-001",
        "amount_cents": repayment["amount_cents"],
        "currency": "USD",
        "settled_at": "2026-12-04T00:00:00Z",
    }
    reviewed_event = next(
        event
        for event in package["record"]["servicing"]
        if event.get("action") == "repay"
    )
    reviewed_receipt = b"synthetic independently reviewed receipt; not settlement proof\n"
    reviewed_digest = hashlib.sha256(reviewed_receipt).hexdigest()
    reviewed_event["receipt_review"] = {
        "status": "REVIEWER_ATTESTATION_RECORDED",
        "posting_reference": reviewed_event["reference"],
        "posting_sha256": hashlib.sha256(
            canonical(
                {
                    key: value
                    for key, value in reviewed_event.items()
                    if key != "receipt_review"
                }
            )
        ).hexdigest(),
        "amount_cents": reviewed_event["amount_cents"],
        "recorded_by": reviewed_event["officer"],
        "verified_by": f"{reviewed_event['officer']}-independent-test-reviewer",
        "receipt_reference": "SYNTHETIC-SECOND-PERSON-RECEIPT-001",
        "source_identity": "SYNTHETIC-TEST-SOURCE",
        "source_authority": "SYNTHETIC-TEST-FIXTURE",
        "evidence_sha256": reviewed_digest,
    }
    package.pop("attestation", None)
    package.pop("attestations", None)
    package.pop("quorum_status", None)
    package["sha256"] = hashlib.sha256(canonical(package["record"])).hexdigest()
    package_path = tmp_path / "facility.json"
    package_path.write_text(json.dumps(package), encoding="utf-8")
    receipt_path = tmp_path / "synthetic-receipt.txt"
    receipt_path.write_bytes(artifact)
    reviewed_receipt_path = tmp_path / "synthetic-reviewed-receipt.txt"
    reviewed_receipt_path.write_bytes(reviewed_receipt)
    receipt_artifacts = {
        digest: receipt_path,
        reviewed_digest: reviewed_receipt_path,
    }

    with pytest.raises(
        ValueError, match="Required servicing receipt artifacts"
    ):
        verify_facility_package(package)
    api_report = verify_facility_package(
        package, servicing_receipt_artifacts=receipt_artifacts
    )
    assert api_report["servicing_receipt_artifact_bytes_status"] == (
        "ALL_REQUIRED_BYTES_MATCHED_UNVERIFIED"
    )

    with pytest.raises(
        ValueError, match="Required servicing receipt artifacts"
    ):
        verify_main([str(package_path)])

    assert verify_main(
        [str(package_path), "--allow-missing-receipt-records"]
    ) == 0
    inspection_report = json.loads(capsys.readouterr().out)
    assert inspection_report["servicing_receipt_artifact_bytes_status"] == (
        "NOT_SUPPLIED_OR_INCOMPLETE"
    )

    assert verify_main(
        [
            str(package_path),
            "--receipt-record",
            f"{digest}={receipt_path}",
            "--receipt-record",
            f"{reviewed_digest}={reviewed_receipt_path}",
        ]
    ) == 0
    report = json.loads(capsys.readouterr().out)

    assert report["reported_unverified_receipt_claim_count"] == 1
    assert report["servicing_receipt_artifact_bytes_status"] == (
        "ALL_REQUIRED_BYTES_MATCHED_UNVERIFIED"
    )
    assert report["reported_unverified_receipt_claim_cents"] == repayment["amount_cents"]
    assert len(report["statement_receipt_artifact_checks"]) == 2
    assert {
        check["status"] for check in report["statement_receipt_artifact_checks"]
    } == {"ARTIFACT_DIGEST_MATCHED_UNVERIFIED"}
    check = next(
        check
        for check in report["statement_receipt_artifact_checks"]
        if check["transaction_reference"] == repayment["transaction_reference"]
    )
    assert check["status"] == "ARTIFACT_DIGEST_MATCHED_UNVERIFIED"
    assert check["transaction_reference"] == repayment["transaction_reference"]
    assert check["evidence_classification"] == "SYNTHETIC_SCENARIO"
    assert check["claim_status"] == "REPORTED_UNVERIFIED"
    assert check["scope"] == (
        "ARTIFACT_BYTES_ONLY; SOURCE_AUTHORITY_AND_CASH_SETTLEMENT_NOT_VERIFIED"
    )
    review_check = next(
        check
        for check in report["statement_receipt_artifact_checks"]
        if check["row_disposition"] == "servicing_event"
    )
    assert review_check["claim_status"] == "REVIEWER_ATTESTATION_RECORDED"
    assert review_check["evidence_reference"] == "SYNTHETIC-SECOND-PERSON-RECEIPT-001"
