import hashlib
import json
import asyncio
from pathlib import Path
import base64
import time

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from apps.api.draws import canonical
from packages.reviewer.recovery_replay_review import sign_record
from packages.reviewer.recovery_tabletop import (
    _write_replay_record,
    verify as verify_tabletop_packet,
)
from packages.reviewer.recovery_tabletop_custody import (
    AUDIT_ACTION,
    AUDIT_RESOURCE_TYPE,
    TabletopReplayCustody,
    verify,
)


def _reference(name, raw):
    return {"reference": f"protected://tabletop-custody/{name}", "sha256": hashlib.sha256(raw).hexdigest()}


def custody_artifacts(tmp_path):
    tabletop_packet_path = Path("fixtures/synthetic-recovery-tabletop.json")
    tabletop_packet_raw = tabletop_packet_path.read_bytes()
    report = verify_tabletop_packet(json.loads(tabletop_packet_raw))
    record_path = tmp_path / "tabletop-replay-record.json"
    _write_replay_record(record_path, tabletop_packet_raw, report, [], "operator-1")
    record = json.loads(record_path.read_text())

    private_key = Ed25519PrivateKey.from_private_bytes(bytes.fromhex("56" * 32))
    private_key_path = tmp_path / "reviewer.key"
    private_key_path.write_text("56" * 32)
    private_key_path.chmod(0o600)
    public_key = private_key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    trust = {
        "format": "computecredit-recovery-replay-review-trust/1",
        "keys": [{
            "reviewer_reference": "reviewer-1",
            "key_id": hashlib.sha256(public_key).hexdigest()[:16],
            "public_key_hex": public_key.hex(),
            "status": "active",
        }],
    }
    trust_path = tmp_path / "reviewer-trust.json"
    trust_path.write_text(json.dumps(trust, sort_keys=True, indent=2) + "\n")
    review_path = tmp_path / "review-attestation.json"
    sign_record(
        record_path, "reviewer-1", private_key_path, review_path,
        decision="confirmed", rationale="Synthetic review for custody verifier test.",
    )

    from apps.api.security.attestation import ROLES, public_key_info, sign_digest
    from packages.reviewer.signing_trust import create_bundle

    api_trust = create_bundle({"keys": [public_key_info(role) for role in ROLES]})
    api_trust_path = tmp_path / "api-signing-trust.json"
    api_trust_path.write_text(json.dumps(api_trust, sort_keys=True, indent=2) + "\n")

    request_id = "request-001"
    api_claim = {
        "status": "OFFLINE_TABLETOP_REVIEW_REGISTERED",
        "replay_record_sha256": record["record_sha256"],
        "replay_report_sha256": record["replay_report_sha256"],
        "review_attestation_sha256": hashlib.sha256(review_path.read_bytes()).hexdigest(),
        "reviewer_trust_bundle_sha256": hashlib.sha256(trust_path.read_bytes()).hexdigest(),
        "operator_reference": "operator-1",
        "reviewer_reference": "reviewer-1",
        "verified_by": "reviewer-1",
        "decision": "confirmed",
        "rationale": "Synthetic test registration.",
        "access_request_id": request_id,
        "offline_signature_status": "CALLER_SUPPLIED_DIGEST; OFFLINE REVIEWER SIGNATURE NOT VERIFIED BY API",
        "scope": "SYNTHETIC TEST CLAIM",
        "review_version": 2,
        "workspace_id": "workspace-1",
        "reviewer_role": "officer",
    }
    api_statement_sha = hashlib.sha256(canonical(api_claim)).hexdigest()
    api_claim["statement_sha256"] = api_statement_sha
    api_claim["review_attestation"] = asyncio.run(sign_digest(
        api_statement_sha, "credit_officer",
        signer_subject_hash=hashlib.sha256(b"reviewer-1").hexdigest(),
    ))
    api_claim_path = tmp_path / "api-registration-claim.json"
    api_claim_path.write_text(json.dumps(api_claim, sort_keys=True, indent=2) + "\n")
    access_audit = {
        "records": [{
            "request_id": request_id,
            "principal": "reviewer-1",
            "workspace_id": "workspace-1",
            "method": "POST",
            "resource": "/api/v1/recovery/tabletop-replay-reviews",
            "decision": "ALLOW",
            "policy_version": "workspace-access/1",
            "attempted_at": "2026-12-07T10:00:00Z",
            "response_status": 201,
            "outcome_decision": "ALLOW",
            "completed_at": "2026-12-07T10:00:03Z",
            "outcome_trace": {
                "principal": "reviewer-1",
                "workspace_id": "workspace-1",
                "method": "POST",
                "resource": "/api/v1/recovery/tabletop-replay-reviews",
                "policy_version": "workspace-access/1",
            },
            "resource_links": [{
                "workspace_id": "workspace-1",
                "action": AUDIT_ACTION,
                "resource_type": AUDIT_RESOURCE_TYPE,
                "resource_id": f"{record['record_sha256']}:{hashlib.sha256(review_path.read_bytes()).hexdigest()}",
                "principal": "reviewer-1",
                "occurred_at": "2026-12-07T10:00:01Z",
            }],
        }],
    }
    audit_path = tmp_path / "access-audit.json"
    audit_path.write_text(json.dumps(access_audit, sort_keys=True, indent=2) + "\n")

    runtime_path = Path("fixtures/synthetic-runtime-data-surface-deployment-review.json")
    retention = json.loads(Path("fixtures/synthetic-retention-disposition-review.json").read_text())
    selected_copy = retention["classes"][0]["copies"][0]
    retention_ref = selected_copy["inventory_ref"]
    record_bytes = record_path.read_bytes()
    selected_copy["artifact_sha256"] = hashlib.sha256(record_bytes).hexdigest()
    retention_path = tmp_path / "retention.json"
    retention_path.write_text(json.dumps(retention, sort_keys=True, indent=2) + "\n")
    retained_path = tmp_path / "retained-record.json"
    retained_path.write_bytes(record_bytes)

    artifacts = {
        "record": record_path.read_bytes(),
        "packet": tabletop_packet_raw,
        "review": review_path.read_bytes(),
        "trust": trust_path.read_bytes(),
        "api_claim": api_claim_path.read_bytes(),
        "api_trust": api_trust_path.read_bytes(),
        "audit": audit_path.read_bytes(),
        "runtime": runtime_path.read_bytes(),
        "retention": retention_path.read_bytes(),
        "copy": retained_path.read_bytes(),
    }
    paths = {
        "record": record_path,
        "packet": tabletop_packet_path,
        "review": review_path,
        "trust": trust_path,
        "api_claim": api_claim_path,
        "api_trust": api_trust_path,
        "audit": audit_path,
        "runtime": runtime_path,
        "retention": retention_path,
        "copy": retained_path,
    }
    refs = {name: _reference(name, raw) for name, raw in artifacts.items()}
    refs["copy"]["reference"] = f"ref:{retention_ref}"
    packet = {
        "format": "computecredit-recovery-tabletop-custody/1",
        "evidence_classification": "SYNTHETIC_SCENARIO",
        "replay_record": refs["record"],
        "tabletop_packet": refs["packet"],
        "review_attestation": refs["review"],
        "reviewer_trust_bundle": refs["trust"],
        "api_registration_claim": refs["api_claim"],
        "api_signer_trust_bundle": refs["api_trust"],
        "access_audit_export": refs["audit"],
        "runtime_manifest": refs["runtime"],
        "retention_manifest": refs["retention"],
        "retained_replay_copy": refs["copy"],
        "operator_reference": "operator-1",
        "reviewer_reference": "reviewer-1",
        "decision": "confirmed",
        "access_request_id": request_id,
        "retention_copy_reference": refs["copy"]["reference"],
    }
    evidence_args = []
    seen_digests = set()
    for name in artifacts:
        digest = refs[name]["sha256"]
        if digest not in seen_digests:
            evidence_args.append(f"{digest}={paths[name]}")
            seen_digests.add(digest)
    return packet, evidence_args, audit_path


def _signed_assertion(private_key, claims):
    encode = lambda value: base64.urlsafe_b64encode(
        json.dumps(value, separators=(",", ":")).encode()
    ).rstrip(b"=").decode()
    header = encode({"alg": "EdDSA", "typ": "JWT", "kid": "test-gateway"})
    payload = encode(claims)
    signing_input = f"{header}.{payload}"
    signature = base64.urlsafe_b64encode(
        private_key.sign(signing_input.encode("ascii"))
    ).rstrip(b"=").decode()
    return f"{signing_input}.{signature}"


def test_tabletop_custody_verifies_signature_audit_and_retained_bytes(tmp_path):
    packet, evidence_args, _ = custody_artifacts(tmp_path)
    report = verify(packet, evidence_args)
    assert report["status"] == "TABLETOP_SIGNED_REVIEW_AUDIT_AND_RETENTION_LINKS_MATCHED"
    assert report["review_signature_status"] == "PINNED_REVIEWER_SIGNATURE_VERIFIED"
    assert report["access_audit_verification"]["status"] == "REVIEW_REQUEST_AND_RESOURCE_LINK_MATCHED"
    assert report["runtime_retention_verification"]["replay_copy_bytes_match"] is True
    assert report["institutional_acceptance"] is False


def test_production_review_api_audit_export_reaches_custody_verifier(
    tmp_path, client, monkeypatch
):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

    private_key = Ed25519PrivateKey.from_private_bytes(bytes.fromhex("78" * 32))
    public_key = private_key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    monkeypatch.setenv("COMPUTECREDIT_MODE", "production")
    monkeypatch.setenv("IDENTITY_ASSERTION_ISSUER", "https://identity.example.test")
    monkeypatch.setenv("COMPUTECREDIT_WORKSPACE_ID", "institution-001")
    monkeypatch.setenv("IDENTITY_ASSERTION_PUBLIC_KEYS", json.dumps({"test-gateway": public_key.hex()}))
    monkeypatch.delenv("CUSTODIANS", raising=False)
    # The shared app may already have cached its test-mode ASGI middleware stack.
    monkeypatch.setattr(client.app, "middleware_stack", None)

    packet, evidence_args, audit_path = custody_artifacts(tmp_path)
    record_sha256 = packet["replay_record"]["sha256"]
    record_bytes = Path(next(
        value.partition("=")[2]
        for value in evidence_args
        if value.partition("=")[0] == record_sha256
    )).read_bytes()
    record = json.loads(record_bytes)
    review_sha256 = packet["review_attestation"]["sha256"]
    now = int(time.time())
    reviewer = "reviewer-1"
    workspace_claim = {
        "iss": "https://identity.example.test",
        "aud": "computecredit-workspace",
        "sub": reviewer,
        "workspace_id": "institution-001",
        "role": "officer",
        "amr": ["pwd", "mfa"],
        "iat": now,
        "exp": now + 240,
        "jti": "workspace-review-assertion-0001",
        "resource_grants": [],
    }
    custodian_claim = {
        "iss": "https://identity.example.test",
        "workspace_id": "institution-001",
        "aud": "computecredit-custodian",
        "sub": reviewer,
        "jti": "custodian-review-assertion-0001",
        "iat": now,
        "exp": now + 120,
        "roles": ["custodian"],
        "amr": ["pwd", "mfa"],
    }
    from apps.api.security.kms_escrow import (
        _verified_custodian_claims,
        verified_workspace_identity,
    )
    workspace_token = _signed_assertion(private_key, workspace_claim)
    custodian_token = _signed_assertion(private_key, custodian_claim)
    assert verified_workspace_identity(workspace_token)[0] == reviewer
    assert _verified_custodian_claims(custodian_token)[0] == reviewer
    post = client.post(
        "/api/v1/recovery/tabletop-replay-reviews",
        headers={
            "X-Workspace-Assertion": workspace_token,
            "X-Custodian-Assertion": custodian_token,
        },
        json={
            "replay_record_sha256": record["record_sha256"],
            "replay_report_sha256": record["replay_report_sha256"],
            "review_attestation_sha256": review_sha256,
            "reviewer_trust_bundle_sha256": packet["reviewer_trust_bundle"]["sha256"],
            "operator_reference": "operator-1",
            "reviewer_reference": reviewer,
            "decision": "confirmed",
            "rationale": "Signed synthetic tabletop record was reviewed.",
        },
    )
    assert post.status_code == 201, post.text
    claim = post.json()
    assert claim["access_request_id"]
    assert "review_attestation" in claim
    claim_path = tmp_path / "api-registration-claim.json"
    claim_path.write_text(json.dumps(claim, sort_keys=True, indent=2) + "\n")
    old_claim_sha = packet["api_registration_claim"]["sha256"]
    claim_sha = hashlib.sha256(claim_path.read_bytes()).hexdigest()
    packet["api_registration_claim"]["sha256"] = claim_sha
    evidence_args = [item for item in evidence_args if item.partition("=")[0] != old_claim_sha]
    evidence_args.append(f"{claim_sha}={claim_path}")

    export = client.get(
        "/api/v1/security/access-audit",
        headers={
            "X-Workspace-Assertion": _signed_assertion(
                private_key,
                {
                    **workspace_claim,
                    "role": "admin",
                    "jti": "workspace-audit-assertion-0002",
                },
            )
        },
    )
    assert export.status_code == 200, export.text
    key_export = client.get(
        "/api/v1/attestations/public-keys",
        headers={"X-Workspace-Assertion": _signed_assertion(
            private_key,
            {**workspace_claim, "role": "admin", "jti": "workspace-key-assertion-0003"},
        )},
    )
    assert key_export.status_code == 200, key_export.text
    from packages.reviewer.signing_trust import create_bundle
    api_trust_path = tmp_path / "api-signing-trust.json"
    api_trust_path.write_text(json.dumps(create_bundle(key_export.json()), sort_keys=True, indent=2) + "\n")
    old_trust_sha = packet["api_signer_trust_bundle"]["sha256"]
    api_trust_sha = hashlib.sha256(api_trust_path.read_bytes()).hexdigest()
    packet["api_signer_trust_bundle"]["sha256"] = api_trust_sha
    evidence_args = [item for item in evidence_args if item.partition("=")[0] != old_trust_sha]
    evidence_args.append(f"{api_trust_sha}={api_trust_path}")
    packet["access_request_id"] = claim["access_request_id"]
    audit_value = export.json()
    request_event = next(
        item for item in audit_value["records"]
        if item["request_id"] == claim["access_request_id"]
    )
    audit_path.write_text(json.dumps(audit_value, sort_keys=True, indent=2) + "\n")
    old_digest = packet["access_audit_export"]["sha256"]
    new_digest = hashlib.sha256(audit_path.read_bytes()).hexdigest()
    packet["access_audit_export"]["sha256"] = new_digest
    evidence_args = [item for item in evidence_args if item.partition("=")[0] != old_digest]
    evidence_args.append(f"{new_digest}={audit_path}")

    assert request_event["resource"] == "/api/v1/recovery/tabletop-replay-reviews"
    assert request_event["decision"] == "ALLOW"
    assert request_event["outcome_decision"] == "ALLOW"
    assert request_event["response_status"] == 201

    report = verify(packet, evidence_args)
    assert report["access_audit_verification"]["request_id"] == claim["access_request_id"]
    assert report["status"] == "TABLETOP_SIGNED_REVIEW_AUDIT_AND_RETENTION_LINKS_MATCHED"
    assert report["api_registration_signature_status"].startswith("CRYPTOGRAPHICALLY_VALID")


def test_tabletop_custody_rejects_audit_that_points_at_another_record(tmp_path):
    packet, evidence_args, audit_path = custody_artifacts(tmp_path)
    audit = json.loads(audit_path.read_text())
    audit["records"][0]["resource_links"][0]["resource_id"] = "f" * 64
    audit_path.write_text(json.dumps(audit, sort_keys=True, indent=2) + "\n")
    old_digest = packet["access_audit_export"]["sha256"]
    new_digest = hashlib.sha256(audit_path.read_bytes()).hexdigest()
    packet["access_audit_export"]["sha256"] = new_digest
    evidence_args = [item for item in evidence_args if item.partition("=")[0] != old_digest]
    evidence_args.append(f"{new_digest}={audit_path}")
    with pytest.raises(ValueError, match="resource link"):
        verify(packet, evidence_args)


def test_tabletop_custody_rejects_institutional_label_on_synthetic_manifests(tmp_path):
    packet, evidence_args, _ = custody_artifacts(tmp_path)
    packet["evidence_classification"] = "PARTNER_AUTHORIZED"
    with pytest.raises(ValueError, match="classification differs"):
        verify(packet, evidence_args)


def test_published_custody_schema_matches_model():
    schema = json.loads(Path("contracts/recovery-tabletop-custody.schema.json").read_text())
    for key, value in TabletopReplayCustody.model_json_schema().items():
        if key != "title":
            assert schema[key] == value
