import hashlib
import json
from datetime import date, datetime, timezone

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import pytest

from packages.servicing.authorization import (
    TRUST_FORMAT,
    _canonical_json,
    authorization_statement,
    canonical_authorization_bytes,
    load_pinned_trust_bundle,
    verify_attestation,
)


@pytest.fixture
def signed_authorization():
    private = Ed25519PrivateKey.from_private_bytes(bytes(range(32)))
    public = private.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    key_id = hashlib.sha256(public).hexdigest()[:16]
    bundle = {
        "format": TRUST_FORMAT,
        "keys": [{
            "key_id": key_id,
            "signer_reference": "servicer-exporter-1",
            "source_system": "servicer-system-1",
            "public_key_hex": public.hex(),
            "status": "active",
        }],
    }
    manifest = {
        "format": "computecredit-servicing-conversion/4",
        "evidence_classification": "PARTNER_AUTHORIZED",
        "authorization_reference": "authorization-001",
        "authorization_sha256": "1" * 64,
        "facility_reference": "facility-001",
        "source_system": "servicer-system-1",
        "source_snapshot_sha256": "2" * 64,
        "snapshot_at": datetime(2026, 10, 31, 12, tzinfo=timezone.utc).isoformat(),
        "statement_reference": "statement-001",
        "period_start": date(2026, 10, 1).isoformat(),
        "period_end": date(2026, 10, 31).isoformat(),
        "statement_csv_sha256": "3" * 64,
        "authorization_claims": {
            "authorization_reference": "authorization-001",
            "grantor_reference": "servicer-legal-entity",
            "recipient_reference": "lender-legal-entity",
            "facility_reference": "facility-001",
            "source_system": "servicer-system-1",
            "effective_on": "2026-10-01",
            "valid_until": "2026-12-31",
            "permitted_uses": ["evidence_retention", "servicing_reconciliation"],
        },
    }
    signature = private.sign(_canonical_json(authorization_statement(manifest))).hex()
    manifest["authorization_attestation"] = {
        "key_id": key_id,
        "signer_reference": "servicer-exporter-1",
        "signature": signature,
    }
    bundle_pin = hashlib.sha256(
        json.dumps(bundle, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return manifest, bundle, bundle_pin


def test_servicing_authorization_signature_binds_source_scope(signed_authorization):
    manifest, bundle, pin = signed_authorization
    result = verify_attestation(
        manifest, bundle, expected_bundle_sha256=pin
    )
    assert result["signer_reference"] == "servicer-exporter-1"
    assert result["trust_bundle_sha256"] == pin
    assert len(result["statement_sha256"]) == 64
    assert canonical_authorization_bytes(manifest) == _canonical_json(
        authorization_statement(manifest)
    )

    altered = json.loads(json.dumps(manifest))
    altered["authorization_claims"]["permitted_uses"] = ["evidence_retention"]
    with pytest.raises(ValueError, match="signature is invalid"):
        verify_attestation(altered, bundle, expected_bundle_sha256=pin)


def test_servicing_authorization_requires_source_scoped_active_key(
    signed_authorization,
):
    manifest, bundle, pin = signed_authorization
    wrong_source = json.loads(json.dumps(manifest))
    wrong_source["source_system"] = "other-source"
    with pytest.raises(ValueError, match="not trusted for this source"):
        verify_attestation(wrong_source, bundle, expected_bundle_sha256=pin)

    revoked = json.loads(json.dumps(bundle))
    revoked["keys"][0]["status"] = "revoked"
    with pytest.raises(ValueError, match="invalid servicing authorization trust bundle"):
        verify_attestation(manifest, revoked, expected_bundle_sha256=pin)


def test_pinned_servicing_authorization_bundle_uses_exact_bytes(
    tmp_path, signed_authorization
):
    _, bundle, _ = signed_authorization
    raw = (json.dumps(bundle, sort_keys=True) + "\n").encode()
    path = tmp_path / "servicing-authorization-trust.json"
    path.write_bytes(raw)
    pin = hashlib.sha256(raw).hexdigest()
    assert load_pinned_trust_bundle(path, pin) == bundle
    with pytest.raises(ValueError, match="pin mismatch"):
        load_pinned_trust_bundle(path, "0" * 64)
