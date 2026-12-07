"""Exact lifecycle dossier bytes must bind to an inventoried export copy."""

import hashlib
import json
from pathlib import Path

import pytest

from apps.api.draws import canonical
from packages.reviewer.lifecycle_dossier_custody import evaluate, main


ROOT = Path(__file__).parents[1]
DOSSIER = ROOT / "fixtures" / "synthetic-lifecycle-dossier-stage0-v8.zip"
RUNTIME = ROOT / "fixtures" / "synthetic-runtime-data-surface-deployment-review.json"
RETENTION = ROOT / "fixtures" / "synthetic-retention-disposition-review.json"
REPAYMENT_RECEIPT = ROOT / "fixtures" / "synthetic-stage0-repayment-receipt.bin"
DISTRIBUTION_RECEIPT = ROOT / "fixtures" / "synthetic-stage0-distribution-receipt.bin"
PAYOUT_STATEMENT = ROOT / "fixtures" / "synthetic-stage0-v8-payout-statement.csv"
SOURCE_TRUST = ROOT / "fixtures" / "synthetic-stage0-disbursement-trust.json"
RECEIPT_TRUST = ROOT / "fixtures" / "synthetic-stage0-receipt-trust.json"


def _verification_inputs():
    service_digest = hashlib.sha256(REPAYMENT_RECEIPT.read_bytes()).hexdigest()
    distribution_digest = hashlib.sha256(DISTRIBUTION_RECEIPT.read_bytes()).hexdigest()
    statement_digest = hashlib.sha256(PAYOUT_STATEMENT.read_bytes()).hexdigest()
    correction_basis = ROOT / "fixtures" / "synthetic-stage0-applied-correction-basis.bin"
    correction_authority = ROOT / "fixtures" / "synthetic-stage0-applied-correction-authority.bin"
    future_receipts = [
        ROOT / "fixtures" / "synthetic-stage0-applied-future-receipt-003.bin",
        ROOT / "fixtures" / "synthetic-stage0-applied-future-receipt-004.bin",
    ]
    correction_payout_receipt = ROOT / "fixtures" / "synthetic-stage0-applied-correction-payout-receipt.bin"
    correction_payout_statement = ROOT / "fixtures" / "synthetic-stage0-applied-correction-payout-statement.csv"
    return {
        "decision_replay_trust_bundle_sha256": (
            ROOT / "fixtures" / "synthetic-lifecycle-dossier-stage0-v8-replay-trust.sha256"
        ).read_text(encoding="utf-8").strip(),
        "facility_receipt_artifacts": {service_digest: REPAYMENT_RECEIPT},
        "cash_receipt_artifacts": {service_digest: REPAYMENT_RECEIPT},
        "distribution_receipt_artifacts": {distribution_digest: DISTRIBUTION_RECEIPT},
        "distribution_statement_artifacts": {statement_digest: PAYOUT_STATEMENT},
        "disbursement_authorization_trust_bundle": json.loads(SOURCE_TRUST.read_text(encoding="utf-8")),
        "disbursement_authorization_trust_bundle_sha256": (
            ROOT / "fixtures" / "synthetic-stage0-disbursement-trust.sha256"
        ).read_text(encoding="utf-8").strip(),
        "servicing_receipt_trust_bundle": json.loads(RECEIPT_TRUST.read_text(encoding="utf-8")),
        "servicing_receipt_trust_bundle_sha256": (
            ROOT / "fixtures" / "synthetic-stage0-receipt-trust.sha256"
        ).read_text(encoding="utf-8").strip(),
        "cash_correction_evidence_artifacts": {
            hashlib.sha256(correction_basis.read_bytes()).hexdigest(): correction_basis
        },
        "cash_correction_authority_artifacts": {
            hashlib.sha256(correction_authority.read_bytes()).hexdigest(): correction_authority
        },
        "cash_correction_scenario_cash_receipt_artifacts": {
            service_digest: REPAYMENT_RECEIPT,
            **{
                hashlib.sha256(path.read_bytes()).hexdigest(): path
                for path in future_receipts
            },
        },
        "cash_correction_scenario_distribution_receipt_artifacts": {
            hashlib.sha256(correction_payout_receipt.read_bytes()).hexdigest(): correction_payout_receipt
        },
        "cash_correction_scenario_distribution_statement_artifacts": {
            hashlib.sha256(correction_payout_statement.read_bytes()).hexdigest(): correction_payout_statement
        },
    }


def _manifests(dossier_digest: str):
    runtime = json.loads(RUNTIME.read_text(encoding="utf-8"))
    retention = json.loads(RETENTION.read_text(encoding="utf-8"))
    export_class = next(
        item for item in retention["classes"]
        if item["domain_id"] == "external_evidence_exports"
    )
    export_copy = export_class["copies"][0]
    export_copy["artifact_sha256"] = dossier_digest
    return runtime, retention, export_copy


def test_dossier_archive_digest_binds_to_runtime_inventory_and_retention_copy():
    digest = hashlib.sha256(DOSSIER.read_bytes()).hexdigest()
    runtime, retention, expected_copy = _manifests(digest)

    report = evaluate(
        DOSSIER, json.dumps(runtime), json.dumps(retention), _verification_inputs()
    )

    assert report["status"] == "DOSSIER_CUSTODY_REVIEW_OPEN"
    assert report["dossier_archive_sha256"] == digest
    assert report["dossier_integrity_verified"] is True
    assert report["export_copy_disposition"]["artifact_sha256"] == digest
    assert report["export_copy_disposition"]["inventory_ref"] == expected_copy["inventory_ref"]
    assert report["export_copy_disposition"]["decision_status"] == (
        "DECLARED_RETAINED_COPY_REVIEWED"
    )
    report_body = dict(report)
    report_digest = report_body.pop("sha256")
    assert report_digest == hashlib.sha256(canonical(report_body)).hexdigest()
    assert "STORAGE_CUSTODY" in report["scope"]


def test_dossier_copy_digest_mismatch_is_rejected():
    runtime, retention, _ = _manifests("0" * 64)

    with pytest.raises(ValueError, match="exactly one external export copy"):
        evaluate(
            DOSSIER, json.dumps(runtime), json.dumps(retention), _verification_inputs()
        )


def test_declared_deletion_does_not_claim_execution_was_authenticated():
    digest = hashlib.sha256(DOSSIER.read_bytes()).hexdigest()
    runtime, retention, export_copy = _manifests(digest)
    export_copy.update({
        "decision": "delete",
        "decision_ref": "synthetic:delete-decision",
        "disposition_on": "2026-12-06",
        "approved_by_ref": "synthetic:approver-a",
        "actioned_by_ref": "synthetic:operator-b",
        "approved_method_ref": "synthetic:delete-method",
        "verification_ref": "synthetic:independent-delete-check",
        "verified_by_ref": "synthetic:verifier-c",
        "verified_on": "2026-12-06",
        "expiry_or_review_on": None,
    })

    report = evaluate(
        DOSSIER, json.dumps(runtime), json.dumps(retention), _verification_inputs()
    )

    assert report["export_copy_disposition"]["decision"] == "delete"
    assert report["export_copy_disposition"]["decision_status"] == (
        "DECLARED_DELETE_REQUIRES_EXTERNAL_ACTION_VERIFICATION"
    )
    assert "DISPOSAL_EXECUTION_NOT_AUTHENTICATED" in report["scope"]


def test_custody_cli_replays_dossier_and_retention_manifests(tmp_path, capsys):
    digest = hashlib.sha256(DOSSIER.read_bytes()).hexdigest()
    runtime, retention, _ = _manifests(digest)
    runtime_path = tmp_path / "runtime.json"
    retention_path = tmp_path / "retention.json"
    runtime_path.write_text(json.dumps(runtime), encoding="utf-8")
    retention_path.write_text(json.dumps(retention), encoding="utf-8")
    argv = [str(DOSSIER), str(runtime_path), str(retention_path)]
    argv.extend([
        "--decision-replay-trust-bundle-sha256",
        (ROOT / "fixtures" / "synthetic-lifecycle-dossier-stage0-v8-replay-trust.sha256").read_text().strip(),
        "--disbursement-authorization-trust-bundle",
        str(SOURCE_TRUST),
        "--disbursement-authorization-trust-bundle-sha256",
        (ROOT / "fixtures" / "synthetic-stage0-disbursement-trust.sha256").read_text().strip(),
        "--servicing-receipt-trust-bundle",
        str(RECEIPT_TRUST),
        "--servicing-receipt-trust-bundle-sha256",
        (ROOT / "fixtures" / "synthetic-stage0-receipt-trust.sha256").read_text().strip(),
    ])
    option_by_input = {
        "facility_receipt_artifacts": "--facility-receipt",
        "cash_receipt_artifacts": "--cash-receipt",
        "distribution_receipt_artifacts": "--distribution-receipt",
        "distribution_statement_artifacts": "--distribution-statement",
        "cash_correction_evidence_artifacts": "--cash-correction-evidence",
        "cash_correction_authority_artifacts": "--cash-correction-authority-document",
        "cash_correction_scenario_cash_receipt_artifacts": "--correction-scenario-cash-receipt",
        "cash_correction_scenario_distribution_receipt_artifacts": "--correction-scenario-distribution-receipt",
        "cash_correction_scenario_distribution_statement_artifacts": "--correction-scenario-distribution-statement",
    }
    for input_name, option in option_by_input.items():
        for artifact_digest, artifact_path in _verification_inputs()[input_name].items():
            argv.extend([option, f"{artifact_digest}={artifact_path}"])

    assert main(argv) == 0
    output = json.loads(capsys.readouterr().out)
    assert output["status"] == "DOSSIER_CUSTODY_REVIEW_OPEN"
    assert output["dossier_archive_sha256"] == digest
