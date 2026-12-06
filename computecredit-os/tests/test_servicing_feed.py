import csv
import hashlib
import io
import json
from datetime import date
from pathlib import Path
import zipfile

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import pytest

from apps.api.reconciliation import ConversionManifest
from apps.api.draws import canonical
from packages.servicing.authorization import TRUST_FORMAT, _canonical_json, authorization_statement
from packages.reviewer.verify import (
    check_authorization_artifacts,
    check_servicing_receipt_artifacts,
    main as verify_main,
    statement_provenance_binding,
    verify as verify_facility_package,
)
from packages.servicing.convert_feed import SOURCE_COLUMNS, convert, main as convert_main, verify_source_rows
from test_facility import facility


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


def _partner_feed():
    feed = json.loads(FEED_PATH.read_text(encoding="utf-8"))
    feed.pop("scenario_label")
    feed.update(
        format="computecredit-servicing-intake/4",
        evidence_classification="PARTNER_AUTHORIZED",
        authorization_reference="approval-record-001",
        authorization_claims={
            "authorization_reference": "approval-record-001",
            "grantor_reference": "party:servicer",
            "recipient_reference": "party:lender",
            "facility_reference": feed["facility_reference"],
            "source_system": feed["source_system"],
            "effective_on": "2026-10-01",
            "valid_until": "2026-12-31",
            "permitted_uses": ["servicing_reconciliation", "evidence_retention"],
        },
        authorization_attestation={
            "key_id": "1234567890abcdef",
            "signer_reference": "synthetic:servicer-exporter",
            "signature": "a" * 128,
        },
    )
    return feed


def _signed_api_manifest(deal_id, csv_text):
    private = Ed25519PrivateKey.from_private_bytes(bytes(range(32)))
    public = private.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    key_id = hashlib.sha256(public).hexdigest()[:16]
    today = date.today().isoformat()
    manifest = {
        "format": "computecredit-servicing-conversion/4",
        "evidence_classification": "PARTNER_AUTHORIZED",
        "scenario_label": None,
        "authorization_reference": "authorization-api-001",
        "authorization_sha256": "1" * 64,
        "authorization_claims": {
            "authorization_reference": "authorization-api-001",
            "grantor_reference": "servicer-legal-entity",
            "recipient_reference": "lender-legal-entity",
            "facility_reference": deal_id,
            "source_system": "servicer-system-api",
            "effective_on": today,
            "valid_until": "2027-12-31",
            "permitted_uses": ["servicing_reconciliation", "evidence_retention"],
        },
        "authorization_attestation": {
            "key_id": key_id,
            "signer_reference": "servicer-exporter-api",
            "signature": "0" * 128,
        },
        "facility_reference": deal_id,
        "source_system": "servicer-system-api",
        "source_snapshot_sha256": "2" * 64,
        "snapshot_at": today + "T12:00:00Z",
        "statement_reference": "signed-statement-api-001",
        "period_start": today,
        "period_end": today,
        "included_source_statuses": ["posted"],
        "included_records": [],
        "excluded_records": [],
        "statement_csv_sha256": hashlib.sha256(csv_text.encode()).hexdigest(),
        "limitations": ["Signature does not establish source truth or legal authority."],
    }
    manifest["authorization_attestation"]["signature"] = private.sign(
        _canonical_json(authorization_statement(manifest))
    ).hex()
    bundle = {
        "format": TRUST_FORMAT,
        "keys": [{
            "key_id": key_id,
            "signer_reference": "servicer-exporter-api",
            "source_system": "servicer-system-api",
            "public_key_hex": public.hex(),
            "status": "active",
        }],
    }
    return manifest, bundle


def _write_servicing_trust(tmp_path, monkeypatch, bundle):
    raw = (json.dumps(bundle, sort_keys=True, separators=(",", ":")) + "\n").encode()
    path = tmp_path / "servicing-authorization-trust.json"
    path.write_bytes(raw)
    monkeypatch.setenv("SERVICING_AUTHORIZATION_TRUST_BUNDLE_PATH", str(path))
    monkeypatch.setenv(
        "SERVICING_AUTHORIZATION_TRUST_BUNDLE_SHA256",
        hashlib.sha256(raw).hexdigest(),
    )


def test_synthetic_feed_keeps_v1_manifest_without_authorization_digest():
    feed = json.loads(FEED_PATH.read_text(encoding="utf-8"))

    _, manifest = _convert(feed)

    assert manifest["format"] == "computecredit-servicing-conversion/1"
    assert manifest["authorization_sha256"] is None
    assert ConversionManifest.model_validate(manifest).authorization_sha256 is None
    assert verify_source_rows(SOURCE_PATH, feed["records"]) == 2


def test_partner_feed_binds_supplied_authorization_artifact_digest(tmp_path):
    feed = _partner_feed()
    artifact = b"synthetic approval artifact; not institutional evidence\n"
    digest = hashlib.sha256(artifact).hexdigest()
    feed["authorization_sha256"] = digest
    authorization_path = tmp_path / "authorization.txt"
    authorization_path.write_bytes(artifact)

    _, manifest = _convert(feed, authorization_path=authorization_path)

    assert manifest["format"] == "computecredit-servicing-conversion/4"
    assert manifest["authorization_reference"] == "approval-record-001"
    assert manifest["authorization_sha256"] == digest
    assert manifest["authorization_claims"]["facility_reference"] == feed["facility_reference"]
    assert any("operator-declared" in item for item in manifest["limitations"])
    assert ConversionManifest.model_validate(manifest).authorization_sha256 == digest
    binding = statement_provenance_binding(
        {"reference": "TEST-STATEMENT-001", "conversion_manifest": manifest}
    )
    assert binding["authorization_claims"] == feed["authorization_claims"]
    assert "SIGNATURE_REQUIRES_PINNED_SOURCE_TRUST_VERIFICATION" in binding["authorization_artifact_scope"]


def test_partner_manifest_model_rejects_rebound_scope(tmp_path):
    feed = _partner_feed()
    artifact = b"synthetic authorization source bytes"
    digest = hashlib.sha256(artifact).hexdigest()
    feed["authorization_sha256"] = digest
    authorization_path = tmp_path / "authorization.txt"
    authorization_path.write_bytes(artifact)
    _, manifest = _convert(feed, authorization_path=authorization_path)
    manifest["authorization_claims"]["facility_reference"] = "facility:another"

    with pytest.raises(ValueError, match="Authorization claims do not match"):
        ConversionManifest.model_validate(manifest)


def test_legacy_partner_manifest_remains_replayable_but_unscoped(tmp_path):
    feed = _partner_feed()
    artifact = b"synthetic legacy authorization bytes"
    digest = hashlib.sha256(artifact).hexdigest()
    feed["authorization_sha256"] = digest
    authorization_path = tmp_path / "authorization.txt"
    authorization_path.write_bytes(artifact)
    _, manifest = _convert(feed, authorization_path=authorization_path)
    manifest["format"] = "computecredit-servicing-conversion/2"
    manifest["authorization_claims"] = None
    manifest["authorization_attestation"] = None

    parsed = ConversionManifest.model_validate(manifest)
    binding = statement_provenance_binding(
        {"reference": "TEST-STATEMENT-001", "conversion_manifest": parsed.model_dump(mode="json")}
    )
    assert binding["authorization_claims"] is None
    assert "LEGACY_UNSCOPED" in binding["authorization_artifact_scope"]


def test_partner_feed_rejects_missing_or_mismatched_authorization_artifact(tmp_path):
    feed = _partner_feed()
    feed["authorization_sha256"] = "a" * 64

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
        format="computecredit-servicing-intake/1",
        evidence_classification="PARTNER_AUTHORIZED",
        authorization_reference="approval-record-001",
        authorization_sha256="a" * 64,
        authorization_claims=_partner_feed()["authorization_claims"],
    )

    with pytest.raises(ValueError, match="New partner feeds must use"):
        _convert(feed)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"facility_reference": "other-facility"}, "do not cover the declared facility"),
        ({"source_system": "other-source"}, "do not cover the declared facility"),
        ({"effective_on": "2026-11-01", "valid_until": "2026-11-30"}, "does not cover the source snapshot date"),
        ({"permitted_uses": ["index_use"]}, "must declare servicing reconciliation"),
        ({"recipient_reference": "party:servicer"}, "grantor and recipient references must differ"),
    ],
)
def test_partner_feed_rejects_scope_mismatch(tmp_path, change, message):
    feed = _partner_feed()
    feed["authorization_claims"].update(change)
    artifact = b"synthetic authorization source bytes"
    digest = hashlib.sha256(artifact).hexdigest()
    feed["authorization_sha256"] = digest
    authorization_path = tmp_path / "authorization.txt"
    authorization_path.write_bytes(artifact)
    with pytest.raises(ValueError, match=message):
        _convert(feed, authorization_path=authorization_path)


def test_partner_feed_v2_is_rejected_as_unscoped():
    feed = _partner_feed()
    feed["format"] = "computecredit-servicing-intake/2"
    with pytest.raises(ValueError, match="New partner feeds must use computecredit-servicing-intake/4"):
        _convert(feed)


def test_partner_feed_schema_requires_declared_scope():
    schema = json.loads((ROOT / "contracts/servicing-feed.schema.json").read_text())
    assert schema["properties"]["format"]["enum"] == [
        "computecredit-servicing-intake/1",
        "computecredit-servicing-intake/3",
        "computecredit-servicing-intake/4",
    ]
    partner_branch = schema["allOf"][1]["then"]
    assert "authorization_claims" in partner_branch["required"]
    assert "authorization_attestation" in partner_branch["required"]
    assert set(schema["$defs"]["authorizationClaims"]["required"]) == {
        "authorization_reference",
        "grantor_reference",
        "recipient_reference",
        "facility_reference",
        "source_system",
        "effective_on",
        "valid_until",
        "permitted_uses",
    }


def test_partner_statement_import_requires_signed_pinned_authorization(
    client, tmp_path, monkeypatch
):
    monkeypatch.delenv("SERVICING_AUTHORIZATION_TRUST_BUNDLE_PATH", raising=False)
    monkeypatch.delenv("SERVICING_AUTHORIZATION_TRUST_BUNDLE_SHA256", raising=False)
    base = facility(client)
    csv_text = "reference,rack,action,amount_cents\n"
    manifest, bundle = _signed_api_manifest(base.rsplit("/", 1)[-1], csv_text)
    body = {
        "reference": manifest["statement_reference"],
        "period_start": manifest["period_start"],
        "period_end": manifest["period_end"],
        "csv_text": csv_text,
        "conversion_manifest": manifest,
    }

    unavailable = client.post(base + "/statements", json=body)
    assert unavailable.status_code == 503

    _write_servicing_trust(tmp_path, monkeypatch, bundle)
    accepted = client.post(base + "/statements", json=body)
    assert accepted.status_code == 201, accepted.text
    saved = client.get(base + "/statements").json()[0]
    assert saved["conversion_manifest_status"].startswith(
        "AUTHORIZATION_SIGNATURE_VERIFIED"
    )
    assert saved["conversion_manifest_verification"]["key_id"] == bundle["keys"][0]["key_id"]


def test_partner_statement_import_rejects_a_tampered_scope_signature(
    client, tmp_path, monkeypatch
):
    base = facility(client)
    csv_text = "reference,rack,action,amount_cents\n"
    manifest, bundle = _signed_api_manifest(base.rsplit("/", 1)[-1], csv_text)
    _write_servicing_trust(tmp_path, monkeypatch, bundle)
    manifest["authorization_sha256"] = "9" * 64
    body = {
        "reference": manifest["statement_reference"],
        "period_start": manifest["period_start"],
        "period_end": manifest["period_end"],
        "csv_text": csv_text,
        "conversion_manifest": manifest,
    }

    rejected = client.post(base + "/statements", json=body)
    assert rejected.status_code == 422
    assert "signature is invalid" in rejected.text


def test_feed_cli_rejects_duplicate_json_keys(tmp_path):
    feed_path = tmp_path / "ambiguous-feed.json"
    feed_path.write_text('{"facility_reference":"facility:A","facility_reference":"facility:B"}')
    output_base = tmp_path / "converted"

    assert convert_main([
        str(feed_path),
        "--source-snapshot", str(SOURCE_PATH),
        "--output-base", str(output_base),
        "--statement-reference", "SYNTHETIC-STATEMENT-001",
        "--period-start", "2026-10-01",
        "--period-end", "2026-10-31",
        "--include-status", "posted",
    ]) == 2
    assert not output_base.with_suffix(".csv").exists()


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
    assert matched[0]["authorization_claims"] is None
    assert matched[0]["scope"] == (
        "ARTIFACT_BYTES_MATCH_ONLY; DECLARED_SCOPE_CLAIM_TRUTH_AND_PARTY_AUTHORITY_NOT_VERIFIED"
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
