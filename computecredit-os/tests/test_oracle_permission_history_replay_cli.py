from datetime import date
from hashlib import sha256
import json

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from packages.oracle.permission import TRUST_FORMAT, canonical_permission_bytes
from packages.oracle.permission_revocation import (
    FORMAT as REVOCATION_FORMAT,
    canonical_revocation_bytes,
)
from packages.reviewer.verify_oracle_witness import main


def test_cli_archives_explicit_permission_evaluation_date_and_exact_claim_inputs(
    tmp_path, monkeypatch, capsys
):
    import packages.reviewer.verify_oracle_witness as replay

    private = Ed25519PrivateKey.from_private_bytes(bytes([0x61]) * 32)
    public = private.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    key_id = sha256(public).hexdigest()[:16]
    trust = {"format": TRUST_FORMAT, "keys": [{
        "key_id": key_id,
        "grantor_reference": "synthetic-grantor",
        "public_key_hex": public.hex(),
        "status": "active",
    }]}
    trust_bytes = json.dumps(trust, sort_keys=True, separators=(",", ":")).encode()
    trust_path = tmp_path / "permission-trust.json"
    trust_path.write_bytes(trust_bytes)
    trust_digest = sha256(trust_bytes).hexdigest()

    permission_bytes = b"synthetic permission instrument; not external authority"
    permission_digest = sha256(permission_bytes).hexdigest()
    permission_path = tmp_path / "permission.bin"
    permission_path.write_bytes(permission_bytes)
    permission = {
        "grantor": "synthetic-grantor",
        "permission_reference": "synthetic-permission-001",
        "permission_sha256": permission_digest,
        "covers_evidence_sha256": "b" * 64,
        "allowed_uses": ["retain", "anonymize", "index", "credit_decision"],
        "effective_on": "2026-01-01",
        "expires_on": "2027-01-01",
    }
    permission["attestation"] = {
        "key_id": key_id,
        "signer_reference": "synthetic-grantor",
        "signature": private.sign(canonical_permission_bytes(permission)).hex(),
    }
    witness = {
        "format": "computecredit-recovery-witness/2",
        "family": "resale_ltv",
        "sku": "H100",
        "day": "2026-12-06",
        "tick_sha256": "c" * 64,
        "reconciliation": {"observations": [{
            "id": "observation-1",
            "sale_day": "2026-12-05",
            "synthetic": False,
            "data": {"input": {"permission_evidence": permission}},
        }]},
    }
    revocation = {
        "format": REVOCATION_FORMAT,
        "grantor": "synthetic-grantor",
        "permission_sha256": permission_digest,
        "revocation_reference": "synthetic-withdrawal-001",
        "revoked_uses": ["index", "credit_decision"],
        "effective_on": "2026-12-01",
        "reported_signed_on": "2026-11-30",
    }
    revocation["attestation"] = {
        "key_id": key_id,
        "signer_reference": "synthetic-grantor",
        "signature": private.sign(canonical_revocation_bytes(revocation)).hex(),
    }
    revocation_bytes = json.dumps(revocation, sort_keys=True).encode()
    revocation_digest = sha256(revocation_bytes).hexdigest()
    revocation_path = tmp_path / "withdrawal.json"
    revocation_path.write_bytes(revocation_bytes)

    bundle_path = tmp_path / "index-bundle.json"
    bundle_path.write_text("{}", encoding="utf-8")
    witness_path = tmp_path / "witness.json"
    witness_path.write_text(json.dumps(witness), encoding="utf-8")
    trusted_keys_path = tmp_path / "trusted-keys.json"
    trusted_keys_path.write_text(json.dumps({"keys": [{"public_key_hex": public.hex()}]}))
    monkeypatch.setattr(replay, "verify_recovery_witness", lambda *args, **kwargs: {
        "recovery_witness_verified": True,
        "permission_artifact_checks": [],
    })
    replay_record_path = tmp_path / "replay-record.json"
    exit_code = main([
        str(bundle_path), str(witness_path),
        "--trusted-keys", str(trusted_keys_path),
        "--permission-trust-bundle", str(trust_path),
        "--permission-trust-bundle-sha256", trust_digest,
        "--permission-history",
        "--permission-evaluated-on", "2026-12-07",
        "--permission-record", f"{permission_digest}={permission_path}",
        "--permission-revocation", f"{revocation_digest}={revocation_path}",
        "--report-output", str(replay_record_path),
        "--operator-reference", "synthetic-operator",
    ])
    assert exit_code == 0
    report = json.loads(capsys.readouterr().out)
    history = report["permission_history_replay"]
    assert history["evaluation_date"] == "2026-12-07"
    assert history["permission_claims"][0]["permission_state"] == "ACTIVE_PERMISSION_CLAIM"
    assert history["permission_claims"][0]["effective_withdrawn_uses"] == ["credit_decision", "index"]
    assert history["withdrawal_coverage"] == "SUPPLIED_CLAIMS_REPLAYED; COMPLETENESS_NOT_ESTABLISHED"
    replay_record = json.loads(replay_record_path.read_text(encoding="utf-8"))
    assert replay_record["permission_evaluation_date"] == "2026-12-07"
    assert {item["role"] for item in replay_record["input_artifacts"]} >= {
        "witness", "permission_trust_bundle", "permission_record", "permission_revocation",
    }
