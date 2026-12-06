from copy import deepcopy
from hashlib import sha256
import json

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from packages.oracle.permission import (
    TRUST_FORMAT,
    canonical_permission_bytes,
    load_pinned_trust_bundle,
    verify_permission_attestation,
)


def signed_permission():
    private = Ed25519PrivateKey.from_private_bytes(bytes.fromhex("11" * 32))
    public = private.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    key_id = sha256(public).hexdigest()[:16]
    bundle = {
        "format": TRUST_FORMAT,
        "keys": [{
            "key_id": key_id,
            "grantor_reference": "grantor:synthetic-01",
            "public_key_hex": public.hex(),
            "status": "active",
        }],
    }
    encoded = json.dumps(bundle, sort_keys=True, separators=(",", ":")).encode()
    digest = sha256(encoded).hexdigest()
    permission = {
        "grantor": "grantor:synthetic-01",
        "permission_reference": "permission:synthetic-01",
        "permission_sha256": "a" * 64,
        "covers_evidence_sha256": "b" * 64,
        "allowed_uses": ["retain", "anonymize", "index", "credit_decision"],
        "effective_on": "2026-01-01",
        "expires_on": "2027-01-01",
    }
    permission["attestation"] = {
        "key_id": key_id,
        "signer_reference": permission["grantor"],
        "signature": private.sign(canonical_permission_bytes(permission)).hex(),
    }
    return permission, bundle, digest


def test_permission_attestation_verifies_canonical_scope_against_trust_pin():
    permission, bundle, digest = signed_permission()
    result = verify_permission_attestation(
        permission, bundle, expected_bundle_sha256=digest
    )
    assert result["signer_reference"] == "grantor:synthetic-01"
    assert result["trust_bundle_sha256"] == digest
    assert len(result["statement_sha256"]) == 64


def test_permission_attestation_rejects_mutated_scope_or_wrong_grantor():
    permission, bundle, digest = signed_permission()
    mutated = deepcopy(permission)
    mutated["allowed_uses"].remove("anonymize")
    with pytest.raises(ValueError, match="invalid allowed uses"):
        verify_permission_attestation(mutated, bundle, expected_bundle_sha256=digest)
    mutated = deepcopy(permission)
    mutated["permission_reference"] = "permission:other"
    with pytest.raises(ValueError, match="signature is invalid"):
        verify_permission_attestation(mutated, bundle, expected_bundle_sha256=digest)
    mutated = deepcopy(permission)
    mutated["grantor"] = "grantor:other"
    with pytest.raises(ValueError, match="not trusted for this grantor"):
        verify_permission_attestation(mutated, bundle, expected_bundle_sha256=digest)


def test_permission_attestation_rejects_revoked_key_and_trust_pin_mismatch(tmp_path):
    permission, bundle, digest = signed_permission()
    revoked = deepcopy(bundle)
    revoked["keys"][0]["status"] = "revoked"
    # A bundle containing only revoked keys is invalid at the trust boundary.
    with pytest.raises(ValueError, match="no active key"):
        verify_permission_attestation(permission, revoked, expected_bundle_sha256=digest)
    path = tmp_path / "trust.json"
    path.write_bytes(json.dumps(bundle, sort_keys=True, separators=(",", ":")).encode())
    with pytest.raises(ValueError, match="pin mismatch"):
        load_pinned_trust_bundle(path, "0" * 64)
