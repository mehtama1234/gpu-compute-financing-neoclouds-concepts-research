import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import pytest

from packages.servicing.disbursement_authorization import (
    MANIFEST_FORMAT,
    TRUST_FORMAT,
    authorization_statement,
    canonical_json,
    load_pinned_trust_bundle,
    verify_attestation,
)


@pytest.fixture
def authorized_statement():
    private = Ed25519PrivateKey.from_private_bytes(bytes(range(32)))
    public = private.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    key_id = hashlib.sha256(public).hexdigest()[:16]
    digest = hashlib.sha256(b"synthetic statement bytes").hexdigest()
    manifest = {
        "format": MANIFEST_FORMAT,
        "evidence_classification": "PARTNER_AUTHORIZED",
        "facility_reference": "facility-synthetic-01",
        "source_system": "bank-synthetic-01",
        "source_snapshot_sha256": digest,
        "snapshot_at": datetime(2026, 12, 1, tzinfo=timezone.utc).isoformat(),
        "statement_reference": "statement-synthetic-01",
        "statement_csv_sha256": digest,
        "authorization_reference": "authorization-synthetic-01",
        "authorization_sha256": "a" * 64,
        "authorization_claims": {
            "authorization_reference": "authorization-synthetic-01",
            "grantor_reference": "bank-entity-synthetic",
            "recipient_reference": "lender-entity-synthetic",
            "facility_reference": "facility-synthetic-01",
            "source_system": "bank-synthetic-01",
            "effective_on": "2026-11-01",
            "valid_until": "2027-01-01",
            "permitted_uses": ["draw_disbursement_reconciliation"],
        },
        "authorization_attestation": {
            "key_id": key_id,
            "signer_reference": "bank-exporter-synthetic",
            "signature": "0" * 128,
        },
    }
    manifest["authorization_attestation"]["signature"] = private.sign(
        canonical_json(authorization_statement(manifest))
    ).hex()
    bundle = {
        "format": TRUST_FORMAT,
        "keys": [{
            "key_id": key_id,
            "signer_reference": "bank-exporter-synthetic",
            "source_system": "bank-synthetic-01",
            "public_key_hex": public.hex(),
            "status": "active",
        }],
    }
    pin = hashlib.sha256(
        json.dumps(bundle, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return manifest, bundle, pin, digest


def test_source_scoped_authorization_signature_verifies_and_pins(authorized_statement):
    manifest, bundle, pin, digest = authorized_statement
    result = verify_attestation(
        manifest,
        bundle,
        expected_bundle_sha256=pin,
        facility_reference="facility-synthetic-01",
        source_system="bank-synthetic-01",
        statement_reference="statement-synthetic-01",
        statement_csv_sha256=digest,
    )
    assert result["signer_reference"] == "bank-exporter-synthetic"
    assert result["trust_bundle_sha256"] == pin
    assert result["status"] == (
        "AUTHORIZATION_SIGNATURE_VERIFIED; SOURCE_AUTHORITY_AND_SETTLEMENT_UNVERIFIED"
    )


def test_source_authorization_fails_on_scope_signature_or_revoked_key(authorized_statement):
    manifest, bundle, pin, digest = authorized_statement
    with pytest.raises(ValueError, match="binding differs"):
        verify_attestation(
            manifest,
            bundle,
            expected_bundle_sha256=pin,
            facility_reference="other-facility",
            source_system="bank-synthetic-01",
            statement_reference="statement-synthetic-01",
            statement_csv_sha256=digest,
        )
    changed = json.loads(json.dumps(manifest))
    changed["authorization_claims"]["permitted_uses"] = ["unrelated_use"]
    with pytest.raises(ValueError, match="does not permit"):
        authorization_statement(changed)
    revoked = json.loads(json.dumps(bundle))
    revoked["keys"][0]["status"] = "revoked"
    other_private = Ed25519PrivateKey.from_private_bytes(bytes(reversed(range(32))))
    other_public = other_private.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    revoked["keys"].append({
        "key_id": hashlib.sha256(other_public).hexdigest()[:16],
        "signer_reference": "other-bank-exporter",
        "source_system": "bank-synthetic-01",
        "public_key_hex": other_public.hex(),
        "status": "active",
    })
    with pytest.raises(ValueError, match="not trusted"):
        verify_attestation(
            manifest,
            revoked,
            expected_bundle_sha256=pin,
            facility_reference="facility-synthetic-01",
            source_system="bank-synthetic-01",
            statement_reference="statement-synthetic-01",
            statement_csv_sha256=digest,
        )


def test_trust_bundle_requires_exact_external_pin(authorized_statement, tmp_path):
    _, bundle, pin, _ = authorized_statement
    path = tmp_path / "trust.json"
    raw = (json.dumps(bundle, sort_keys=True, indent=2) + "\n").encode()
    path.write_bytes(raw)
    assert load_pinned_trust_bundle(path, hashlib.sha256(raw).hexdigest()) == bundle
    with pytest.raises(ValueError, match="pin mismatch"):
        load_pinned_trust_bundle(path, pin)


def test_authorization_cannot_be_used_outside_its_effective_term(authorized_statement):
    manifest, _, _, _ = authorized_statement
    outside_term = json.loads(json.dumps(manifest))
    outside_term["snapshot_at"] = "2027-02-01T00:00:00Z"
    with pytest.raises(ValueError, match="outside the authorized term"):
        authorization_statement(outside_term)


def test_published_manifest_schema_tracks_the_signed_authorization_fields(authorized_statement):
    manifest, _, _, _ = authorized_statement
    schema = json.loads(
        (Path(__file__).parents[1] / "contracts/disbursement-authorization.schema.json").read_text()
    )
    assert set(schema["required"]) == set(manifest)
    assert schema["properties"]["format"]["const"] == manifest["format"]
    claims = schema["properties"]["authorization_claims"]
    assert set(claims["required"]) == set(manifest["authorization_claims"])
    assert claims["properties"]["permitted_uses"]["contains"]["const"] == (
        "draw_disbursement_reconciliation"
    )
    trust_schema = json.loads(
        (Path(__file__).parents[1] / "contracts/disbursement-authorization-trust.schema.json").read_text()
    )
    assert trust_schema["properties"]["format"]["const"] == TRUST_FORMAT
    trust_entry = trust_schema["properties"]["keys"]["items"]
    assert set(trust_entry["required"]) == set(authorized_statement[1]["keys"][0])
