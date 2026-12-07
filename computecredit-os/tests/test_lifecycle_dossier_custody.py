"""Exact lifecycle dossier bytes must bind to an inventoried export copy."""

import hashlib
import json
from pathlib import Path
import zipfile

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from apps.api.draws import canonical
from packages.reviewer.lifecycle_dossier_custody import evaluate, main
from packages.reviewer.lifecycle_dossier_custody_bundle import (
    INPUT_FORMAT as BUNDLE_INPUT_FORMAT,
    create_bundle,
    main as custody_bundle_main,
    verify_bundle,
)
from packages.reviewer.lifecycle_custody_bundle_review import (
    TRUST_FORMAT as CUSTODY_REVIEW_TRUST_FORMAT,
    sign_review as sign_custody_review,
    verify_review as verify_custody_review,
)
from packages.reviewer.lifecycle_custody_bundle_review_custody import (
    FORMAT as BUNDLE_REVIEW_CUSTODY_FORMAT,
    verify as verify_bundle_review_custody,
)
from packages.reviewer.retention_action_attestation import (
    TRUST_FORMAT,
    canonical_json as action_canonical_json,
    digest as action_digest,
)
from packages.reviewer.retention_action_observation import (
    TRUST_FORMAT as OBSERVATION_TRUST_FORMAT,
    canonical_json as observation_canonical_json,
)
from packages.reviewer.retention_disposition import CopyDisposition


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


def _assert_independent_bundle_review(bundle, report, tmp_path):
    report_path = tmp_path / "replay-report.json"
    report_path.write_text(json.dumps(report, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    private = Ed25519PrivateKey.from_private_bytes(bytes.fromhex("31" * 32))
    private_path = tmp_path / "reviewer.key"
    private_path.write_text(private.private_bytes(
        serialization.Encoding.Raw,
        serialization.PrivateFormat.Raw,
        serialization.NoEncryption(),
    ).hex(), encoding="ascii")
    private_path.chmod(0o600)
    public_hex = private.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    ).hex()
    key_id = hashlib.sha256(bytes.fromhex(public_hex)).hexdigest()[:16]
    trust_raw = (json.dumps({
        "format": CUSTODY_REVIEW_TRUST_FORMAT,
        "keys": [{
            "reviewer_reference": "reviewer:independent-1",
            "key_id": key_id,
            "public_key_hex": public_hex,
            "status": "active",
        }],
    }, sort_keys=True, indent=2) + "\n").encode()
    trust_path = tmp_path / "reviewer-trust.json"
    trust_path.write_bytes(trust_raw)
    trust_sha = hashlib.sha256(trust_raw).hexdigest()
    review_path = tmp_path / "review-attestation.json"
    signed = sign_custody_review(
        bundle, report_path, "reviewer:independent-1", private_path, review_path,
        operator="operator:bundle-preparer", decision="confirmed",
        rationale="Bundle bytes replayed from the sealed handoff.",
        reviewed_at="2026-11-30T12:00:00Z",
    )
    verified = verify_custody_review(bundle, report_path, review_path, trust_path, trust_sha)
    assert signed["status"] == "OFFLINE_CUSTODY_BUNDLE_REVIEW_SIGNED"
    assert verified["status"] == "OFFLINE_CUSTODY_BUNDLE_REVIEW_VERIFIED"
    assert verified["decision"] == "confirmed"
    assert verified["bundle_sha256"] == hashlib.sha256(bundle.read_bytes()).hexdigest()
    assert verified["replay_report_sha256"] == report["sha256"]
    altered_report = dict(report)
    altered_report["bundle_sha256"] = "0" * 64
    report_path.write_text(json.dumps(altered_report), encoding="utf-8")
    with pytest.raises(ValueError, match="self-digest|differs"):
        verify_custody_review(bundle, report_path, review_path, trust_path, trust_sha)
    report_path.write_text(json.dumps(report, sort_keys=True, indent=2) + "\n", encoding="utf-8")

    # The full envelope links the independent signature to the authenticated
    # API registration, access-audit row, and exact retained copy bytes.
    from apps.api.security.attestation import ROLES

    api_private_keys = {
        role: Ed25519PrivateKey.from_private_bytes(bytes([70 + index]) * 32)
        for index, role in enumerate(ROLES)
    }
    api_keys = []
    for role, key in api_private_keys.items():
        public = key.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw
        )
        api_keys.append({
            "role": role,
            "algorithm": "Ed25519",
            "key_id": hashlib.sha256(public).hexdigest()[:16],
            "public_key_hex": public.hex(),
            "status": "active",
        })
    api_trust_raw = (json.dumps({
        "format": "computecredit-signing-trust-bundle/1", "keys": api_keys,
    }, sort_keys=True, indent=2) + "\n").encode()
    api_trust_path = tmp_path / "api-trust.json"
    api_trust_path.write_bytes(api_trust_raw)
    workspace_id = "workspace-synthetic-01"
    request_id = "request-synthetic-review-01"
    api_claim = {
        "status": "OFFLINE_CUSTODY_BUNDLE_REVIEW_REGISTERED",
        "bundle_sha256": hashlib.sha256(bundle.read_bytes()).hexdigest(),
        "replay_report_sha256": report["sha256"],
        "manifest_sha256": report["manifest_sha256"],
        "custody_report_sha256": hashlib.sha256(canonical(report["custody_report"])).hexdigest(),
        "review_attestation_sha256": hashlib.sha256(review_path.read_bytes()).hexdigest(),
        "reviewer_trust_bundle_sha256": trust_sha,
        "operator_reference": "operator:bundle-preparer",
        "reviewer_reference": "reviewer:independent-1",
        "decision": "confirmed",
        "rationale": "Bundle bytes replayed from the sealed handoff.",
        "verified_by": "reviewer:independent-1",
        "access_request_id": request_id,
        "offline_signature_status": "CALLER_SUPPLIED_DIGEST; OFFLINE REVIEW SIGNATURE NOT VERIFIED BY API",
        "scope": "SYNTHETIC TEST CLAIM",
        "review_version": 2,
        "workspace_id": workspace_id,
        "reviewer_role": "officer",
    }
    api_statement = hashlib.sha256(canonical(api_claim)).hexdigest()
    subject_sha = hashlib.sha256(b"reviewer:independent-1").hexdigest()
    api_claim["statement_sha256"] = api_statement
    api_key = api_private_keys["credit_officer"]
    public_hex = next(row["public_key_hex"] for row in api_keys if row["role"] == "credit_officer")
    api_claim["review_attestation"] = {
        "algorithm": "Ed25519",
        "key_id": hashlib.sha256(bytes.fromhex(public_hex)).hexdigest()[:16],
        "public_key_hex": public_hex,
        "signer_role": "credit_officer",
        "signed_digest": api_statement,
        "signer_subject_hash": subject_sha,
        "signature_hex": api_key.sign(f"credit_officer:{api_statement}:{subject_sha}".encode()).hex(),
    }
    api_claim_path = tmp_path / "api-claim.json"
    api_claim_path.write_text(json.dumps(api_claim, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    review_sha = hashlib.sha256(review_path.read_bytes()).hexdigest()
    audit_path = tmp_path / "review-audit.json"
    audit_path.write_text(json.dumps({"records": [{
        "request_id": request_id,
        "principal": "reviewer:independent-1",
        "workspace_id": workspace_id,
        "method": "POST",
        "resource": "/api/v1/recovery/lifecycle-custody-bundle-reviews",
        "decision": "ALLOW",
        "attempted_at": "2026-12-07T10:00:00Z",
        "response_status": 201,
        "outcome_decision": "ALLOW",
        "completed_at": "2026-12-07T10:00:03Z",
        "outcome_trace": {
            "principal": "reviewer:independent-1", "workspace_id": workspace_id,
            "method": "POST", "resource": "/api/v1/recovery/lifecycle-custody-bundle-reviews",
        },
        "resource_links": [{
            "workspace_id": workspace_id,
            "action": "review_lifecycle_custody_bundle",
            "resource_type": "lifecycle_custody_bundle_review",
            "resource_id": f"{hashlib.sha256(bundle.read_bytes()).hexdigest()}:{review_sha}",
            "principal": "reviewer:independent-1",
            "occurred_at": "2026-12-07T10:00:01Z",
        }],
    }]}, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    runtime_path = tmp_path / "runtime.json"
    retention_path = tmp_path / "retention.json"
    retention = json.loads((tmp_path / "retention.json").read_text(encoding="utf-8"))
    export_class = next(row for row in retention["classes"] if row["domain_id"] == "external_evidence_exports")
    export_class["copies"][0]["artifact_sha256"] = review_sha
    retention_path.write_text(json.dumps(retention, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    refs = {
        "bundle": bundle.read_bytes(),
        "report": report_path.read_bytes(),
        "review": review_path.read_bytes(),
        "review_trust": trust_path.read_bytes(),
        "api_claim": api_claim_path.read_bytes(),
        "api_trust": api_trust_raw,
        "audit": audit_path.read_bytes(),
        "runtime": runtime_path.read_bytes(),
        "retention": retention_path.read_bytes(),
    }
    evidence = []
    ref_values = {}
    for name, raw in refs.items():
        sha = hashlib.sha256(raw).hexdigest()
        ref_values[name] = {"reference": f"protected://review/{name}", "sha256": sha}
        artifact_path = tmp_path / f"artifact-{name}"
        artifact_path.write_bytes(raw)
        evidence.append(f"{sha}={artifact_path}")
    retained_reference = export_class["copies"][0]["inventory_ref"]
    retained_ref = {"reference": retained_reference, "sha256": review_sha}
    review_copy_path = tmp_path / "retained-review.json"
    review_copy_path.write_bytes(review_path.read_bytes())
    packet = {
        "format": BUNDLE_REVIEW_CUSTODY_FORMAT,
        "evidence_classification": "SYNTHETIC_SCENARIO",
        "bundle": ref_values["bundle"],
        "replay_report": ref_values["report"],
        "review_attestation": ref_values["review"],
        "reviewer_trust_bundle": ref_values["review_trust"],
        "api_registration_claim": ref_values["api_claim"],
        "api_signer_trust_bundle": ref_values["api_trust"],
        "access_audit_export": ref_values["audit"],
        "runtime_manifest": ref_values["runtime"],
        "retention_manifest": ref_values["retention"],
        "retained_review_copy": retained_ref,
        "operator_reference": "operator:bundle-preparer",
        "reviewer_reference": "reviewer:independent-1",
        "decision": "confirmed",
        "access_request_id": request_id,
        "retention_copy_reference": retained_reference,
    }
    custody_report = verify_bundle_review_custody(packet, evidence)
    assert custody_report["status"] == "LIFECYCLE_CUSTODY_BUNDLE_REVIEW_CUSTODY_VERIFIED"
    assert custody_report["access_audit"]["resource_link_count"] == 1
    assert custody_report["retention"]["review_copy_bytes_match"] is True
    wrong_request = {**packet, "access_request_id": "request-not-in-export"}
    with pytest.raises(ValueError, match="differs from the offline review evidence"):
        verify_bundle_review_custody(wrong_request, evidence)
    tampered_audit = json.loads(audit_path.read_text(encoding="utf-8"))
    tampered_audit["records"][0]["resource_links"][0]["resource_id"] = "0" * 128
    tampered_audit_path = tmp_path / "tampered-review-audit.json"
    tampered_audit_path.write_text(json.dumps(tampered_audit), encoding="utf-8")
    tampered_audit_sha = hashlib.sha256(tampered_audit_path.read_bytes()).hexdigest()
    tampered_packet = {**packet, "access_audit_export": {
        **packet["access_audit_export"], "sha256": tampered_audit_sha,
    }}
    tampered_evidence = [
        entry for entry in evidence
        if entry.partition("=")[0] != packet["access_audit_export"]["sha256"]
    ]
    tampered_evidence.append(f"{tampered_audit_sha}={tampered_audit_path}")
    with pytest.raises(ValueError, match="lacks the unique custody review resource link"):
        verify_bundle_review_custody(tampered_packet, tampered_evidence)
    wrong_decision = {**packet, "decision": "disputed"}
    with pytest.raises(ValueError, match="differs from custody packet"):
        verify_bundle_review_custody(wrong_decision, evidence)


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

    statement, statement_raw, trust_raw = _signed_action(retention, digest)
    action_path = tmp_path / "external-action.json"
    action_path.write_bytes(statement_raw)
    action_trust_path = tmp_path / "external-action-trust.json"
    action_trust_path.write_bytes(trust_raw)
    observation, observation_raw, observation_trust_raw, observation_evidence = (
        _signed_observation(retention, digest, statement, statement_raw)
    )
    observation_path = tmp_path / "institution-observation.json"
    observation_path.write_bytes(observation_raw)
    observation_trust_path = tmp_path / "institution-observation-trust.json"
    observation_trust_path.write_bytes(observation_trust_raw)
    observation_evidence_path = tmp_path / "institution-observation-evidence.bin"
    observation_evidence_path.write_bytes(observation_evidence)
    argv.extend([
        "--external-action-attestation", str(action_path),
        "--external-action-trust-bundle", str(action_trust_path),
        "--external-action-trust-bundle-sha256", hashlib.sha256(trust_raw).hexdigest(),
        "--institution-observation-attestation", str(observation_path),
        "--institution-observation-trust-bundle", str(observation_trust_path),
        "--institution-observation-trust-bundle-sha256", hashlib.sha256(observation_trust_raw).hexdigest(),
        "--institution-observation-evidence",
        f"{hashlib.sha256(observation_evidence).hexdigest()}={observation_evidence_path}",
    ])

    assert main(argv) == 0
    output = json.loads(capsys.readouterr().out)
    assert output["status"] == "DOSSIER_CUSTODY_REVIEW_OPEN"
    assert output["dossier_archive_sha256"] == digest
    assert output["external_action_evidence"]["status"] == (
        "SYNTHETIC_PROVIDER_STATEMENT_SIGNATURE_VERIFIED"
    )
    assert output["institution_observation_evidence"]["status"] == (
        "SYNTHETIC_INSTITUTION_SIGNED_OBSERVATION_CONFIRMED"
    )
    assert output["institution_observation_evidence"]["observation_evidence_status"] == (
        "BYTES_MATCHED_TO_SIGNED_DIGEST"
    )


def _signed_action(retention, archive_sha256, *, action_override=None):
    export_class = next(item for item in retention["classes"] if item["domain_id"] == "external_evidence_exports")
    source_copy = export_class["copies"][0]
    copy = CopyDisposition.model_validate_json(json.dumps(source_copy))
    action = action_override or {
        "retain": "copy_custody",
        "legal_hold": "legal_hold_custody",
        "delete": "delete",
        "minimize": "minimize",
    }[copy.decision]
    private = Ed25519PrivateKey.from_private_bytes(bytes.fromhex("21" * 32))
    public = private.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    public_hex = public.hex()
    key_id = hashlib.sha256(public).hexdigest()[:16]
    body = {
        "format": "computecredit-retention-action-attestation/1",
        "evidence_classification": "SYNTHETIC_SCENARIO",
        "action": action,
        "institution_ref": retention["institution_ref"],
        "deployment_ref": retention["deployment_ref"],
        "inventory_ref": copy.inventory_ref,
        "artifact_sha256": archive_sha256,
        "copy_disposition_sha256": action_digest(copy.model_dump(mode="json")),
        "action_ref": "synthetic:external-action-001",
        "provider_ref": "synthetic:storage-provider-001",
        "method_ref": copy.approved_method_ref or "synthetic:provider-method-001",
        "actor_ref": "synthetic:provider-operator-001",
        "observer_ref": "synthetic:independent-observer-001",
        "acted_at": "2026-12-01T12:00:00Z",
        "observed_at": "2026-12-01T13:00:00Z",
    }
    statement = {
        **body,
        "attestation": {
            "key_id": key_id,
            "signer_reference": "synthetic:provider-signer-001",
            "signature": private.sign(action_canonical_json(body)).hex(),
        },
    }
    trust = {
        "format": TRUST_FORMAT,
        "keys": [{
            "key_id": key_id,
            "signer_reference": "synthetic:provider-signer-001",
            "provider_reference": "synthetic:storage-provider-001",
            "public_key_hex": public_hex,
            "status": "active",
        }],
    }
    trust_raw = json.dumps(trust, sort_keys=True, indent=2).encode() + b"\n"
    statement_raw = json.dumps(statement, sort_keys=True, indent=2).encode() + b"\n"
    return statement, statement_raw, trust_raw


def _signed_observation(
    retention, archive_sha256, provider_statement, provider_raw, *, overrides=None, private_seed="22"
):
    export_class = next(item for item in retention["classes"] if item["domain_id"] == "external_evidence_exports")
    copy = CopyDisposition.model_validate_json(json.dumps(export_class["copies"][0]))
    provider_body = {key: value for key, value in provider_statement.items() if key != "attestation"}
    evidence = b"synthetic institution inspection note; no storage claim authenticated\n"
    private = Ed25519PrivateKey.from_private_bytes(bytes.fromhex(private_seed * 32))
    public = private.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    public_hex = public.hex()
    key_id = hashlib.sha256(public).hexdigest()[:16]
    body = {
        "format": "computecredit-institution-custody-observation/1",
        "evidence_classification": "SYNTHETIC_SCENARIO",
        "outcome": "confirmed",
        "action": provider_body["action"],
        "institution_ref": retention["institution_ref"],
        "deployment_ref": retention["deployment_ref"],
        "inventory_ref": copy.inventory_ref,
        "artifact_sha256": archive_sha256,
        "copy_disposition_sha256": action_digest(copy.model_dump(mode="json")),
        "provider_ref": provider_body["provider_ref"],
        "provider_action_ref": provider_body["action_ref"],
        "provider_attestation_file_sha256": hashlib.sha256(provider_raw).hexdigest(),
        "provider_statement_sha256": action_digest(provider_body),
        "observer_ref": provider_body["observer_ref"],
        "observation_ref": "synthetic:institution-observation-001",
        "observed_at": "2026-12-01T14:00:00Z",
        "observation_evidence_sha256": hashlib.sha256(evidence).hexdigest(),
    }
    body.update(overrides or {})
    statement = {
        **body,
        "attestation": {
            "key_id": key_id,
            "signer_reference": "synthetic:institution-signer-001",
            "signature": private.sign(observation_canonical_json(body)).hex(),
        },
    }
    trust = {
        "format": OBSERVATION_TRUST_FORMAT,
        "keys": [{
            "key_id": key_id,
            "signer_reference": "synthetic:institution-signer-001",
            "institution_reference": retention["institution_ref"],
            "public_key_hex": public_hex,
            "status": "active",
        }],
    }
    trust_raw = json.dumps(trust, sort_keys=True, indent=2).encode() + b"\n"
    statement_raw = json.dumps(statement, sort_keys=True, indent=2).encode() + b"\n"
    return statement, statement_raw, trust_raw, evidence


def test_signed_external_custody_receipt_binds_exact_dossier_and_copy():
    digest = hashlib.sha256(DOSSIER.read_bytes()).hexdigest()
    runtime, retention, _ = _manifests(digest)
    statement, statement_raw, trust_raw = _signed_action(retention, digest)

    report = evaluate(
        DOSSIER,
        json.dumps(runtime),
        json.dumps(retention),
        _verification_inputs(),
        external_action_attestation_raw=statement_raw,
        external_action_trust_bundle_raw=trust_raw,
        external_action_trust_bundle_sha256=hashlib.sha256(trust_raw).hexdigest(),
    )

    action_report = report["external_action_evidence"]
    assert action_report["status"] == "SYNTHETIC_PROVIDER_STATEMENT_SIGNATURE_VERIFIED"
    assert action_report["action"] == "copy_custody"
    assert action_report["attestation_file_sha256"] == hashlib.sha256(statement_raw).hexdigest()
    assert "STORAGE_TRUTH" in action_report["scope"]


def test_institution_observation_binds_provider_statement_and_exact_evidence_bytes():
    digest = hashlib.sha256(DOSSIER.read_bytes()).hexdigest()
    runtime, retention, _ = _manifests(digest)
    provider_statement, provider_raw, provider_trust = _signed_action(retention, digest)
    _, observation_raw, observation_trust, evidence = _signed_observation(
        retention, digest, provider_statement, provider_raw
    )

    report = evaluate(
        DOSSIER,
        json.dumps(runtime),
        json.dumps(retention),
        _verification_inputs(),
        external_action_attestation_raw=provider_raw,
        external_action_trust_bundle_raw=provider_trust,
        external_action_trust_bundle_sha256=hashlib.sha256(provider_trust).hexdigest(),
        institution_observation_attestation_raw=observation_raw,
        institution_observation_trust_bundle_raw=observation_trust,
        institution_observation_trust_bundle_sha256=hashlib.sha256(observation_trust).hexdigest(),
        institution_observation_evidence_raw=evidence,
    )

    result = report["institution_observation_evidence"]
    assert result["status"] == "SYNTHETIC_INSTITUTION_SIGNED_OBSERVATION_CONFIRMED"
    assert result["attestation_file_sha256"] == hashlib.sha256(observation_raw).hexdigest()
    assert result["observation_evidence_status"] == "BYTES_MATCHED_TO_SIGNED_DIGEST"
    assert result["observer_ref"] == "synthetic:independent-observer-001"
    assert "INSTITUTIONAL_AUTHORITY" in result["scope"]
    report_body = dict(report)
    report_digest = report_body.pop("sha256")
    assert report_digest == hashlib.sha256(canonical(report_body)).hexdigest()


def test_institution_observation_requires_verified_provider_statement():
    digest = hashlib.sha256(DOSSIER.read_bytes()).hexdigest()
    runtime, retention, _ = _manifests(digest)
    provider_statement, provider_raw, _ = _signed_action(retention, digest)
    _, observation_raw, observation_trust, evidence = _signed_observation(
        retention, digest, provider_statement, provider_raw
    )
    with pytest.raises(ValueError, match="requires a verified provider action statement"):
        evaluate(
            DOSSIER,
            json.dumps(runtime),
            json.dumps(retention),
            _verification_inputs(),
            institution_observation_attestation_raw=observation_raw,
            institution_observation_trust_bundle_raw=observation_trust,
            institution_observation_trust_bundle_sha256=hashlib.sha256(observation_trust).hexdigest(),
            institution_observation_evidence_raw=evidence,
        )


def test_institution_observation_requires_a_different_signing_key():
    digest = hashlib.sha256(DOSSIER.read_bytes()).hexdigest()
    runtime, retention, _ = _manifests(digest)
    provider_statement, provider_raw, provider_trust = _signed_action(retention, digest)
    _, observation_raw, observation_trust, evidence = _signed_observation(
        retention, digest, provider_statement, provider_raw, private_seed="21"
    )
    with pytest.raises(ValueError, match="signer key must differ"):
        evaluate(
            DOSSIER,
            json.dumps(runtime),
            json.dumps(retention),
            _verification_inputs(),
            external_action_attestation_raw=provider_raw,
            external_action_trust_bundle_raw=provider_trust,
            external_action_trust_bundle_sha256=hashlib.sha256(provider_trust).hexdigest(),
            institution_observation_attestation_raw=observation_raw,
            institution_observation_trust_bundle_raw=observation_trust,
            institution_observation_trust_bundle_sha256=hashlib.sha256(observation_trust).hexdigest(),
            institution_observation_evidence_raw=evidence,
        )


def test_institution_observation_rejects_provider_substitution_and_tampered_bytes():
    digest = hashlib.sha256(DOSSIER.read_bytes()).hexdigest()
    runtime, retention, _ = _manifests(digest)
    provider_statement, provider_raw, provider_trust = _signed_action(retention, digest)
    _, observation_raw, observation_trust, evidence = _signed_observation(
        retention, digest, provider_statement, provider_raw,
        overrides={"provider_attestation_file_sha256": "0" * 64},
    )

    with pytest.raises(ValueError, match="provider_attestation_file_sha256 differs"):
        evaluate(
            DOSSIER,
            json.dumps(runtime),
            json.dumps(retention),
            _verification_inputs(),
            external_action_attestation_raw=provider_raw,
            external_action_trust_bundle_raw=provider_trust,
            external_action_trust_bundle_sha256=hashlib.sha256(provider_trust).hexdigest(),
            institution_observation_attestation_raw=observation_raw,
            institution_observation_trust_bundle_raw=observation_trust,
            institution_observation_trust_bundle_sha256=hashlib.sha256(observation_trust).hexdigest(),
            institution_observation_evidence_raw=evidence,
        )

    _, observation_raw, observation_trust, evidence = _signed_observation(
        retention, digest, provider_statement, provider_raw
    )
    with pytest.raises(ValueError, match="evidence bytes differ"):
        evaluate(
            DOSSIER,
            json.dumps(runtime),
            json.dumps(retention),
            _verification_inputs(),
            external_action_attestation_raw=provider_raw,
            external_action_trust_bundle_raw=provider_trust,
            external_action_trust_bundle_sha256=hashlib.sha256(provider_trust).hexdigest(),
            institution_observation_attestation_raw=observation_raw,
            institution_observation_trust_bundle_raw=observation_trust,
            institution_observation_trust_bundle_sha256=hashlib.sha256(observation_trust).hexdigest(),
            institution_observation_evidence_raw=evidence + b"tampered",
        )


def test_institution_observation_preserves_nonconfirmation_and_rejects_early_observation():
    digest = hashlib.sha256(DOSSIER.read_bytes()).hexdigest()
    runtime, retention, _ = _manifests(digest)
    provider_statement, provider_raw, provider_trust = _signed_action(retention, digest)
    _, observation_raw, observation_trust, evidence = _signed_observation(
        retention, digest, provider_statement, provider_raw,
        overrides={"outcome": "not_confirmed"},
    )
    report = evaluate(
        DOSSIER,
        json.dumps(runtime),
        json.dumps(retention),
        _verification_inputs(),
        external_action_attestation_raw=provider_raw,
        external_action_trust_bundle_raw=provider_trust,
        external_action_trust_bundle_sha256=hashlib.sha256(provider_trust).hexdigest(),
        institution_observation_attestation_raw=observation_raw,
        institution_observation_trust_bundle_raw=observation_trust,
        institution_observation_trust_bundle_sha256=hashlib.sha256(observation_trust).hexdigest(),
        institution_observation_evidence_raw=evidence,
    )
    assert report["institution_observation_evidence"]["status"] == (
        "SYNTHETIC_INSTITUTION_SIGNED_OBSERVATION_NOT_CONFIRMED"
    )
    assert report["institution_observation_evidence"]["outcome"] == "not_confirmed"

    _, early_raw, early_trust, evidence = _signed_observation(
        retention, digest, provider_statement, provider_raw,
        overrides={"observed_at": "2026-12-01T12:30:00Z"},
    )
    with pytest.raises(ValueError, match="predates the provider's declared observation"):
        evaluate(
            DOSSIER,
            json.dumps(runtime),
            json.dumps(retention),
            _verification_inputs(),
            external_action_attestation_raw=provider_raw,
            external_action_trust_bundle_raw=provider_trust,
            external_action_trust_bundle_sha256=hashlib.sha256(provider_trust).hexdigest(),
            institution_observation_attestation_raw=early_raw,
            institution_observation_trust_bundle_raw=early_trust,
            institution_observation_trust_bundle_sha256=hashlib.sha256(early_trust).hexdigest(),
            institution_observation_evidence_raw=evidence,
        )


def test_portable_bundle_replays_archive_manifests_and_both_signed_custody_statements(tmp_path, capsys):
    digest = hashlib.sha256(DOSSIER.read_bytes()).hexdigest()
    runtime, retention, _ = _manifests(digest)
    provider_statement, provider_raw, provider_trust = _signed_action(retention, digest)
    _, observation_raw, observation_trust, observation_evidence = _signed_observation(
        retention, digest, provider_statement, provider_raw
    )
    provider_path = tmp_path / "provider.json"
    provider_path.write_bytes(provider_raw)
    provider_trust_path = tmp_path / "provider-trust.json"
    provider_trust_path.write_bytes(provider_trust)
    observation_path = tmp_path / "institution.json"
    observation_path.write_bytes(observation_raw)
    observation_trust_path = tmp_path / "institution-trust.json"
    observation_trust_path.write_bytes(observation_trust)
    observation_evidence_path = tmp_path / "observation.bin"
    observation_evidence_path.write_bytes(observation_evidence)
    runtime_path = tmp_path / "runtime.json"
    runtime_path.write_text(json.dumps(runtime), encoding="utf-8")
    retention_path = tmp_path / "retention.json"
    retention_path.write_text(json.dumps(retention), encoding="utf-8")

    source_trust_sha = (ROOT / "fixtures" / "synthetic-stage0-disbursement-trust.sha256").read_text().strip()
    receipt_trust_sha = (ROOT / "fixtures" / "synthetic-stage0-receipt-trust.sha256").read_text().strip()
    replay_trust_sha = (ROOT / "fixtures" / "synthetic-lifecycle-dossier-stage0-v8-replay-trust.sha256").read_text().strip()
    verification = _verification_inputs()
    option_by_input = {
        "facility_receipt_artifacts": "--facility-receipt",
        "cash_receipt_artifacts": "--cash-receipt",
        "facility_recovery_receipt_artifacts": "--facility-recovery-receipt",
        "distribution_receipt_artifacts": "--distribution-receipt",
        "distribution_statement_artifacts": "--distribution-statement",
        "cash_correction_evidence_artifacts": "--cash-correction-evidence",
        "cash_correction_authority_artifacts": "--cash-correction-authority-document",
        "cash_correction_scenario_cash_receipt_artifacts": "--correction-scenario-cash-receipt",
        "cash_correction_scenario_distribution_receipt_artifacts": "--correction-scenario-distribution-receipt",
        "cash_correction_scenario_distribution_statement_artifacts": "--correction-scenario-distribution-statement",
    }
    artifact_inputs = [
        {"option": option, "reference": f"{artifact_digest}={artifact_path}"}
        for input_name, option in option_by_input.items()
        for artifact_digest, artifact_path in verification.get(input_name, {}).items()
    ]
    spec = {
        "format": BUNDLE_INPUT_FORMAT,
        "custody_inputs": {
            "dossier": str(DOSSIER),
            "runtime_manifest": runtime_path.name,
            "retention_manifest": retention_path.name,
            "external_action_attestation": provider_path.name,
            "external_action_trust_bundle": provider_trust_path.name,
            "institution_observation_attestation": observation_path.name,
            "institution_observation_trust_bundle": observation_trust_path.name,
            "institution_observation_evidence": observation_evidence_path.name,
        },
        "verification_inputs": {
            "pins": {
                "decision_replay_trust_bundle_sha256": replay_trust_sha,
                "disbursement_authorization_trust_bundle_sha256": source_trust_sha,
                "servicing_receipt_trust_bundle_sha256": receipt_trust_sha,
                "external_action_trust_bundle_sha256": hashlib.sha256(provider_trust).hexdigest(),
                "institution_observation_trust_bundle_sha256": hashlib.sha256(observation_trust).hexdigest(),
            },
            "disbursement_authorization_trust_bundle": str(SOURCE_TRUST),
            "servicing_receipt_trust_bundle": str(RECEIPT_TRUST),
            "artifact_inputs": artifact_inputs,
            "recovery_cash_replay_records": [],
            "recovery_cash_replay_inputs": [],
        },
    }
    spec_path = tmp_path / "bundle-input.json"
    spec_path.write_text(json.dumps(spec), encoding="utf-8")
    bundle_path = tmp_path / "portable-custody.zip"

    assert custody_bundle_main(["create", str(spec_path), str(bundle_path)]) == 0
    created = json.loads(capsys.readouterr().out)
    report = verify_bundle(bundle_path)
    assert custody_bundle_main(["verify", str(bundle_path)]) == 0
    cli_report = json.loads(capsys.readouterr().out)

    assert created["status"] == "PORTABLE_BUNDLE_CREATED_REPLAY_NOT_YET_PERFORMED"
    assert report["status"] == "BUNDLE_BYTES_VERIFIED_AND_CUSTODY_REPLAYED"
    assert report["custody_report"]["dossier_archive_sha256"] == digest
    assert report["custody_report"]["external_action_evidence"]["status"] == (
        "SYNTHETIC_PROVIDER_STATEMENT_SIGNATURE_VERIFIED"
    )
    assert report["custody_report"]["institution_observation_evidence"]["status"] == (
        "SYNTHETIC_INSTITUTION_SIGNED_OBSERVATION_CONFIRMED"
    )
    assert cli_report["bundle_sha256"] == report["bundle_sha256"]
    body = dict(report)
    report_digest = body.pop("sha256")
    assert report_digest == hashlib.sha256(canonical(body)).hexdigest()
    _assert_independent_bundle_review(bundle_path, report, tmp_path)


def test_portable_bundle_rejects_tampered_evidence_and_unreferenced_members(tmp_path):
    digest = hashlib.sha256(DOSSIER.read_bytes()).hexdigest()
    runtime, retention, _ = _manifests(digest)
    runtime_path = tmp_path / "runtime.json"
    runtime_path.write_text(json.dumps(runtime), encoding="utf-8")
    retention_path = tmp_path / "retention.json"
    retention_path.write_text(json.dumps(retention), encoding="utf-8")
    spec = {
        "format": BUNDLE_INPUT_FORMAT,
        "custody_inputs": {
            "dossier": str(DOSSIER),
            "runtime_manifest": str(runtime_path),
            "retention_manifest": str(retention_path),
        },
        "verification_inputs": {
            "pins": {},
            "artifact_inputs": [],
            "recovery_cash_replay_records": [],
            "recovery_cash_replay_inputs": [],
        },
    }
    spec_path = tmp_path / "input.json"
    spec_path.write_text(json.dumps(spec), encoding="utf-8")
    bundle_path = tmp_path / "portable-custody.zip"
    original_runtime = runtime_path.read_bytes()
    with pytest.raises(ValueError, match="output path must differ"):
        create_bundle(spec_path, runtime_path)
    assert runtime_path.read_bytes() == original_runtime
    create_bundle(spec_path, bundle_path)

    rewritten = tmp_path / "tampered.zip"
    with zipfile.ZipFile(bundle_path) as source, zipfile.ZipFile(rewritten, "w") as target:
        for item in source.infolist():
            raw = source.read(item.filename)
            if item.filename != "bundle.json":
                raw += b"tampered"
            target.writestr(item, raw)
    with pytest.raises(ValueError, match="digest or byte count differs"):
        verify_bundle(rewritten)

    extra_member = tmp_path / "extra.zip"
    with zipfile.ZipFile(bundle_path) as source, zipfile.ZipFile(extra_member, "w") as target:
        for item in source.infolist():
            target.writestr(item, source.read(item.filename))
        target.writestr("unexpected.bin", b"unreferenced")
    with pytest.raises(ValueError, match="missing or unreferenced"):
        verify_bundle(extra_member)


def test_signed_action_rejects_archive_substitution_and_changed_signature():
    digest = hashlib.sha256(DOSSIER.read_bytes()).hexdigest()
    runtime, retention, _ = _manifests(digest)
    statement, statement_raw, trust_raw = _signed_action(retention, digest)
    statement["artifact_sha256"] = "0" * 64
    altered_raw = json.dumps(statement, sort_keys=True, indent=2).encode() + b"\n"

    with pytest.raises(ValueError, match="artifact_sha256 differs"):
        evaluate(
            DOSSIER,
            json.dumps(runtime),
            json.dumps(retention),
            _verification_inputs(),
            external_action_attestation_raw=altered_raw,
            external_action_trust_bundle_raw=trust_raw,
            external_action_trust_bundle_sha256=hashlib.sha256(trust_raw).hexdigest(),
        )

    statement, statement_raw, trust_raw = _signed_action(retention, digest)
    statement["attestation"]["signature"] = "0" * 128
    altered_raw = json.dumps(statement, sort_keys=True, indent=2).encode() + b"\n"
    with pytest.raises(ValueError, match="signature is invalid"):
        evaluate(
            DOSSIER,
            json.dumps(runtime),
            json.dumps(retention),
            _verification_inputs(),
            external_action_attestation_raw=altered_raw,
            external_action_trust_bundle_raw=trust_raw,
            external_action_trust_bundle_sha256=hashlib.sha256(trust_raw).hexdigest(),
        )


def test_signed_disposition_action_is_bound_to_declared_delete_decision():
    digest = hashlib.sha256(DOSSIER.read_bytes()).hexdigest()
    runtime, retention, export_copy = _manifests(digest)
    export_copy.update({
        "decision": "delete",
        "decision_ref": "synthetic:delete-decision",
        "disposition_on": "2026-12-01",
        "approved_by_ref": "synthetic:approver-a",
        "actioned_by_ref": "synthetic:operator-b",
        "approved_method_ref": "synthetic:delete-method",
        "verification_ref": "synthetic:independent-delete-check",
        "verified_by_ref": "synthetic:verifier-c",
        "verified_on": "2026-12-01",
        "expiry_or_review_on": None,
    })
    statement, statement_raw, trust_raw = _signed_action(retention, digest)
    statement["action"] = "copy_custody"
    altered_raw = json.dumps(statement, sort_keys=True, indent=2).encode() + b"\n"

    with pytest.raises(ValueError, match="action differs"):
        evaluate(
            DOSSIER,
            json.dumps(runtime),
            json.dumps(retention),
            _verification_inputs(),
            external_action_attestation_raw=altered_raw,
            external_action_trust_bundle_raw=trust_raw,
            external_action_trust_bundle_sha256=hashlib.sha256(trust_raw).hexdigest(),
        )


def test_revoked_provider_key_and_unpinned_trust_bundle_are_rejected():
    digest = hashlib.sha256(DOSSIER.read_bytes()).hexdigest()
    runtime, retention, _ = _manifests(digest)
    statement, statement_raw, trust_raw = _signed_action(retention, digest)
    trust = json.loads(trust_raw)
    trust["keys"][0]["status"] = "revoked"
    replacement = Ed25519PrivateKey.from_private_bytes(bytes.fromhex("22" * 32))
    replacement_public = replacement.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    trust["keys"].append({
        "key_id": hashlib.sha256(replacement_public).hexdigest()[:16],
        "signer_reference": "synthetic:alternate-signer-001",
        "provider_reference": "synthetic:alternate-provider-001",
        "public_key_hex": replacement_public.hex(),
        "status": "active",
    })
    revoked_bundle = json.dumps(trust, sort_keys=True, indent=2).encode() + b"\n"

    with pytest.raises(ValueError, match="not active for this provider"):
        evaluate(
            DOSSIER,
            json.dumps(runtime),
            json.dumps(retention),
            _verification_inputs(),
            external_action_attestation_raw=statement_raw,
            external_action_trust_bundle_raw=revoked_bundle,
            external_action_trust_bundle_sha256=hashlib.sha256(revoked_bundle).hexdigest(),
        )

    with pytest.raises(ValueError, match="digest pin"):
        evaluate(
            DOSSIER,
            json.dumps(runtime),
            json.dumps(retention),
            _verification_inputs(),
            external_action_attestation_raw=statement_raw,
            external_action_trust_bundle_raw=trust_raw,
            external_action_trust_bundle_sha256="0" * 64,
        )
