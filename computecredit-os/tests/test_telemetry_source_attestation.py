import hashlib
import json
from datetime import datetime, timezone

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from packages.telemetry.source_attestation import (
    TRUST_FORMAT,
    canonical_observation_bytes,
    load_pinned_trust_bundle,
    verify_source_attestation,
)


def _source_setup(source="SYNTHETIC-FEED"):
    key = Ed25519PrivateKey.from_private_bytes(b"s" * 32)
    public = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    key_id = hashlib.sha256(public).hexdigest()[:16]
    bundle = {
        "format": TRUST_FORMAT,
        "keys": [
            {
                "key_id": key_id,
                "source_reference": source,
                "public_key_hex": public.hex(),
                "status": "active",
            }
        ],
    }
    raw = (json.dumps(bundle, sort_keys=True, separators=(",", ":")) + "\n").encode()
    digest = hashlib.sha256(raw).hexdigest()
    observation = {
        "facility_reference": "FACILITY-SYNTHETIC-01",
        "source_observation_id": "obs-synthetic-0001",
        "source_reference": source,
        "observed_at": datetime(2026, 12, 6, tzinfo=timezone.utc).isoformat(),
        "utilization": 82.0,
        "runway": 18.0,
        "dscr": 1.2,
        "ltv": 70.0,
        "limit": 80.0,
        "arrears": False,
        "serial_drift": False,
        "deferral": False,
    }
    attestation = {"key_id": key_id, "signature": key.sign(canonical_observation_bytes(observation)).hex()}
    return key, bundle, raw, digest, observation, attestation


def test_source_signature_binds_full_reading_to_trusted_source(tmp_path):
    _, bundle, raw, digest, observation, attestation = _source_setup()
    path = tmp_path / "telemetry-trust.json"
    path.write_bytes(raw)
    loaded, actual = load_pinned_trust_bundle(path, digest)
    assert actual == digest
    assert loaded == bundle
    assert verify_source_attestation(
        observation,
        attestation,
        bundle,
        expected_bundle_sha256=digest,
    )["source_reference"] == observation["source_reference"]

    tampered = {**observation, "utilization": 81.0}
    with pytest.raises(ValueError, match="signature is invalid"):
        verify_source_attestation(
            tampered, attestation, bundle, expected_bundle_sha256=digest
        )
    with pytest.raises(ValueError, match="not trusted"):
        verify_source_attestation(
            {**observation, "source_reference": "OTHER-FEED"},
            attestation,
            bundle,
            expected_bundle_sha256=digest,
        )
    for field, replacement in (
        ("facility_reference", "FACILITY-SYNTHETIC-02"),
        ("source_observation_id", "obs-synthetic-0002"),
    ):
        with pytest.raises(ValueError, match="signature is invalid"):
            verify_source_attestation(
                {**observation, field: replacement},
                attestation,
                bundle,
                expected_bundle_sha256=digest,
            )
    with pytest.raises(ValueError, match="pin mismatch"):
        load_pinned_trust_bundle(path, "0" * 64)


def test_revoked_and_retired_source_keys_follow_rotation_policy():
    _, bundle, _, digest, observation, attestation = _source_setup()
    retired = json.loads(json.dumps(bundle))
    retired["keys"][0]["status"] = "retired"
    new_public = Ed25519PrivateKey.from_private_bytes(b"n" * 32).public_key().public_bytes(
        Encoding.Raw, PublicFormat.Raw
    )
    retired["keys"].append(
        {
            "key_id": hashlib.sha256(new_public).hexdigest()[:16],
            "source_reference": observation["source_reference"],
            "public_key_hex": new_public.hex(),
            "status": "active",
        }
    )
    with pytest.raises(ValueError, match="not trusted"):
        verify_source_attestation(
            observation, attestation, retired, expected_bundle_sha256=digest
        )
    assert verify_source_attestation(
        observation,
        attestation,
        retired,
        expected_bundle_sha256=digest,
        allow_retired=True,
    )["key_id"] == attestation["key_id"]
    revoked = json.loads(json.dumps(bundle))
    revoked["keys"][0]["status"] = "revoked"
    with pytest.raises(ValueError, match="trust bundle has no active key"):
        verify_source_attestation(
            observation, attestation, revoked, expected_bundle_sha256=digest
        )
