import hashlib

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from packages.servicing.receipt_attestation import (
    ATTESTATION_FORMAT,
    TRUST_FORMAT,
    canonical_json,
    load_pinned_trust_bundle,
    verify_attestation,
)


def signed_fixture():
    private = Ed25519PrivateKey.from_private_bytes(bytes(range(32)))
    public = private.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    key_id = hashlib.sha256(public).hexdigest()[:16]
    statement = {
        "format": ATTESTATION_FORMAT,
        "evidence_classification": "SYNTHETIC_SCENARIO",
        "facility_reference": "facility-1",
        "posting_reference": "repay-1",
        "receipt_reference": "receipt-1",
        "source_system": "SYNTHETIC-BANK",
        "source_authority": "SYNTHETIC-FIXTURE",
        "amount_cents": 500,
        "currency": "USD",
        "settled_at": "2026-12-05T12:00:00Z",
        "evidence_sha256": hashlib.sha256(b"receipt").hexdigest(),
    }
    value = {
        **statement,
        "attestation": {
            "key_id": key_id,
            "signer_reference": "synthetic-signer",
            "signature": private.sign(canonical_json(statement)).hex(),
        },
    }
    bundle = {
        "format": TRUST_FORMAT,
        "keys": [{
            "key_id": key_id,
            "signer_reference": "synthetic-signer",
            "source_system": "SYNTHETIC-BANK",
            "public_key_hex": public.hex(),
            "status": "active",
        }],
    }
    return value, bundle, hashlib.sha256(canonical_json(bundle)).hexdigest(), statement


def test_source_receipt_signature_verifies_only_with_separately_pinned_trust(tmp_path):
    value, bundle, digest, statement = signed_fixture()
    result = verify_attestation(value, bundle, expected_bundle_sha256=digest, expected=statement)
    assert result["status"].startswith("SYNTHETIC_SOURCE_SIGNATURE_VERIFIED")
    with pytest.raises(ValueError, match="binding differs"):
        verify_attestation(value, bundle, expected_bundle_sha256=digest, expected={**statement, "amount_cents": 501})
    with pytest.raises(ValueError, match="signature is invalid"):
        tampered = {**value, "amount_cents": 501}
        verify_attestation(tampered, bundle, expected_bundle_sha256=digest, expected={**statement, "amount_cents": 501})
    trust_file = tmp_path / "trust.json"
    trust_file.write_bytes(canonical_json(bundle))
    with pytest.raises(ValueError, match="pin mismatch"):
        load_pinned_trust_bundle(trust_file, "0" * 64)


def test_receipt_trust_bundle_requires_active_source_scoped_key():
    value, bundle, digest, statement = signed_fixture()
    revoked = {**bundle, "keys": [{**bundle["keys"][0], "status": "revoked"}]}
    revoked_digest = hashlib.sha256(canonical_json(revoked)).hexdigest()
    with pytest.raises(ValueError, match="no active key"):
        verify_attestation(value, revoked, expected_bundle_sha256=revoked_digest, expected=statement)
