from copy import deepcopy
from datetime import date
from hashlib import sha256
import json

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from packages.oracle.permission import TRUST_FORMAT
from packages.oracle.permission_revocation import (
    FORMAT,
    canonical_revocation_bytes,
    revocation_applies,
    verify_permission_revocation,
)


def _signed_revocation():
    private_key = Ed25519PrivateKey.from_private_bytes(bytes([0x31]) * 32)
    public = private_key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    key_id = sha256(public).hexdigest()[:16]
    trust = {
        "format": TRUST_FORMAT,
        "keys": [{
            "key_id": key_id,
            "grantor_reference": "synthetic-grantor",
            "public_key_hex": public.hex(),
            "status": "active",
        }],
    }
    secondary = Ed25519PrivateKey.from_private_bytes(bytes([0x42] * 32))
    secondary_public = secondary.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    trust["keys"].append({
        "key_id": sha256(secondary_public).hexdigest()[:16],
        "grantor_reference": "other-grantor",
        "public_key_hex": secondary_public.hex(),
        "status": "active",
    })
    trust_digest = sha256(json.dumps(trust, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    revocation = {
        "format": FORMAT,
        "grantor": "synthetic-grantor",
        "permission_sha256": "a" * 64,
        "revocation_reference": "SYNTHETIC-WITHDRAWAL-001",
        "revoked_uses": ["credit_decision", "index"],
        "effective_on": "2026-12-01",
        "reported_signed_on": "2026-11-30",
    }
    signature = private_key.sign(canonical_revocation_bytes(revocation)).hex()
    revocation["attestation"] = {
        "key_id": key_id,
        "signer_reference": "synthetic-grantor",
        "signature": signature,
    }
    return revocation, trust, trust_digest


def test_signed_permission_revocation_is_digest_and_use_scoped():
    revocation, trust, digest = _signed_revocation()
    verified = verify_permission_revocation(
        revocation, trust, expected_bundle_sha256=digest
    )
    assert verified["grantor_reference"] == "synthetic-grantor"
    assert revocation_applies(
        revocation,
        grantor="synthetic-grantor",
        permission_sha256="a" * 64,
        use="index",
        as_of=date(2026, 12, 1),
    )
    assert not revocation_applies(
        revocation,
        grantor="synthetic-grantor",
        permission_sha256="b" * 64,
        use="index",
        as_of=date(2026, 12, 1),
    )
    assert not revocation_applies(
        revocation,
        grantor="synthetic-grantor",
        permission_sha256="a" * 64,
        use="retain",
        as_of=date(2026, 12, 1),
    )
    assert not revocation_applies(
        revocation,
        grantor="synthetic-grantor",
        permission_sha256="a" * 64,
        use="index",
        as_of=date(2026, 11, 30),
    )


def test_permission_revocation_rejects_tampering_wrong_grantor_and_bad_pin():
    revocation, trust, digest = _signed_revocation()
    changed = deepcopy(revocation)
    changed["revoked_uses"] = ["retain"]
    with pytest.raises(ValueError, match="signature is invalid"):
        verify_permission_revocation(changed, trust, expected_bundle_sha256=digest)
    changed = deepcopy(revocation)
    changed["attestation"]["signer_reference"] = "other-grantor"
    with pytest.raises(ValueError, match="not trusted"):
        verify_permission_revocation(changed, trust, expected_bundle_sha256=digest)
    with pytest.raises(ValueError, match="pin"):
        verify_permission_revocation(revocation, trust, expected_bundle_sha256="invalid-pin")


def test_permission_revocation_rejects_empty_or_unknown_use_scope():
    revocation, _, _ = _signed_revocation()
    changed = deepcopy(revocation)
    changed["revoked_uses"] = []
    with pytest.raises(ValueError, match="scope"):
        canonical_revocation_bytes(changed)
    changed["revoked_uses"] = ["sell_data"]
    with pytest.raises(ValueError, match="scope"):
        canonical_revocation_bytes(changed)
