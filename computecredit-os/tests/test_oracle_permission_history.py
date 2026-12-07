from datetime import date
from hashlib import sha256
import json

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from packages.oracle.permission import TRUST_FORMAT, canonical_permission_bytes
from packages.oracle.permission_history import replay_permission_history
from packages.oracle.permission_revocation import (
    FORMAT as REVOCATION_FORMAT,
    canonical_revocation_bytes,
)


def _key(seed: int, grantor: str):
    private = Ed25519PrivateKey.from_private_bytes(bytes([seed]) * 32)
    public = private.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    return private, {
        "key_id": sha256(public).hexdigest()[:16],
        "grantor_reference": grantor,
        "public_key_hex": public.hex(),
        "status": "active",
    }


def _permission(private, key_id, grantor, digest, effective_on, expires_on, evidence_digest):
    claim = {
        "grantor": grantor,
        "permission_reference": f"permission-{digest[:8]}",
        "permission_sha256": digest,
        "covers_evidence_sha256": evidence_digest,
        "allowed_uses": ["retain", "anonymize", "index", "credit_decision"],
        "effective_on": effective_on,
        "expires_on": expires_on,
    }
    claim["attestation"] = {
        "key_id": key_id,
        "signer_reference": grantor,
        "signature": private.sign(canonical_permission_bytes(claim)).hex(),
    }
    return claim


def _revocation(private, key_id, grantor, digest, effective_on):
    claim = {
        "format": REVOCATION_FORMAT,
        "grantor": grantor,
        "permission_sha256": digest,
        "revocation_reference": f"withdrawal-{grantor}-{digest[:6]}",
        "revoked_uses": ["credit_decision", "index"],
        "effective_on": effective_on,
        "reported_signed_on": "2026-01-01",
    }
    claim["attestation"] = {
        "key_id": key_id,
        "signer_reference": grantor,
        "signature": private.sign(canonical_revocation_bytes(claim)).hex(),
    }
    return claim


def test_permission_history_replays_expiry_effective_withdrawal_and_mismatch():
    grantor_a_key, grantor_a = _key(0x31, "grantor-a")
    grantor_b_key, grantor_b = _key(0x32, "grantor-b")
    trust = {"format": TRUST_FORMAT, "keys": [grantor_a, grantor_b]}
    trust_digest = sha256(json.dumps(trust, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    active = _permission(grantor_a_key, grantor_a["key_id"], "grantor-a", "a" * 64,
                         "2025-01-01", "2027-01-01", "1" * 64)
    expired = _permission(grantor_a_key, grantor_a["key_id"], "grantor-a", "b" * 64,
                          "2024-01-01", "2025-12-31", "2" * 64)
    future = _permission(grantor_a_key, grantor_a["key_id"], "grantor-a", "c" * 64,
                         "2027-01-01", "2028-01-01", "3" * 64)
    witness = {
        "format": "computecredit-recovery-witness/2",
        "day": "2026-12-01",
        "family": "resale_ltv",
        "sku": "H100",
        "tick_sha256": "4" * 64,
        "reconciliation": {"observations": [
            {"id": "obs-active", "sale_day": "2026-11-29", "synthetic": False,
             "data": {"input": {"permission_evidence": active}}},
            {"id": "obs-expired", "sale_day": "2025-12-30", "synthetic": False,
             "data": {"input": {"permission_evidence": expired}}},
            {"id": "obs-future", "sale_day": "2026-11-29", "synthetic": False,
             "data": {"input": {"permission_evidence": future}}},
            {"id": "obs-synthetic", "sale_day": "2026-11-29", "synthetic": True,
             "data": {"input": {}}},
        ]},
    }
    effective_claim = _revocation(grantor_a_key, grantor_a["key_id"], "grantor-a", "a" * 64, "2026-01-01")
    mismatch_claim = _revocation(grantor_b_key, grantor_b["key_id"], "grantor-b", "a" * 64, "2026-01-01")
    report = replay_permission_history(
        witness, trust, trust_digest,
        [
            {"sha256": "5" * 64, "claim": effective_claim},
            {"sha256": "6" * 64, "claim": mismatch_claim},
        ],
        date(2026, 12, 1),
    )
    by_id = {item["observation_id"]: item for item in report["permission_claims"]}
    assert by_id["obs-active"]["permission_state"] == "ACTIVE_PERMISSION_CLAIM"
    assert by_id["obs-active"]["effective_withdrawn_uses"] == ["credit_decision", "index"]
    assert by_id["obs-active"]["sealed_print_link"]["tick_sha256"] == "4" * 64
    assert by_id["obs-expired"]["permission_state"] == "EXPIRED_PERMISSION_CLAIM"
    assert by_id["obs-future"]["permission_state"] == "FUTURE_PERMISSION_CLAIM"
    assert by_id["obs-synthetic"]["permission_state"] == "NOT_APPLICABLE_SYNTHETIC"
    assert report["withdrawal_claims"][1]["current_state"] == "GRANTOR_MISMATCHED_WITH_PERMISSION"
    assert report["withdrawal_coverage"] == "SUPPLIED_CLAIMS_REPLAYED; COMPLETENESS_NOT_ESTABLISHED"
    assert report["historical_witness_bytes_rewritten"] is False


def test_permission_history_rejects_tampered_permission_or_withdrawal():
    key, trusted = _key(0x42, "grantor")
    trust = {"format": TRUST_FORMAT, "keys": [trusted]}
    trust_digest = sha256(json.dumps(trust, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    permission = _permission(key, trusted["key_id"], "grantor", "a" * 64,
                             "2025-01-01", "2027-01-01", "b" * 64)
    witness = {
        "format": "computecredit-recovery-witness/2",
        "day": "2026-12-01", "family": "resale_ltv", "sku": "H100",
        "tick_sha256": "c" * 64,
        "reconciliation": {"observations": [{
            "id": "obs-1", "sale_day": "2026-11-29", "synthetic": False,
            "data": {"input": {"permission_evidence": permission}},
        }]},
    }
    changed_permission = json.loads(json.dumps(permission))
    changed_permission["permission_reference"] = "tampered"
    witness["reconciliation"]["observations"][0]["data"]["input"]["permission_evidence"] = changed_permission
    with pytest.raises(ValueError, match="signature is invalid"):
        replay_permission_history(witness, trust, trust_digest, [], date(2026, 12, 1))
    witness["reconciliation"]["observations"][0]["data"]["input"]["permission_evidence"] = permission
    withdrawal = _revocation(key, trusted["key_id"], "grantor", "a" * 64, "2026-01-01")
    withdrawal["revoked_uses"] = ["retain"]
    with pytest.raises(ValueError, match="signature is invalid"):
        replay_permission_history(
            witness, trust, trust_digest,
            [{"sha256": "d" * 64, "claim": withdrawal}], date(2026, 12, 1),
        )
