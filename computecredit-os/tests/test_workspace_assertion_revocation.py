import hashlib
import json
from datetime import datetime, timedelta, timezone

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import pytest

from tools.revoke_workspace_assertion import (
    APPROVER_BUNDLE_FORMAT,
    approval_statement,
    load_pinned_approver_bundle,
    prepare_record,
)


@pytest.fixture
def approval():
    private = Ed25519PrivateKey.from_private_bytes(bytes(range(32)))
    public = private.public_key().public_bytes_raw()
    key_id = hashlib.sha256(public).hexdigest()[:16]
    bundle = {
        "format": APPROVER_BUNDLE_FORMAT,
        "keys": [{
            "key_id": key_id,
            "approver_reference": "identity-owner-ref-1",
            "public_key_hex": public.hex(),
            "status": "active",
        }],
    }
    pin = "a" * 64

    def make_payload(**overrides):
        expiry = (datetime.now(timezone.utc) + timedelta(minutes=3)).replace(microsecond=0)
        payload = {
            "jti": "gateway-issued-assertion-123456",
            "workspace_id": "institution-a",
            "expires_at": expiry.isoformat(),
            "revoked_by": "operator-ref-7",
            "evidence_ref": "ticket:SEC-1234",
            "approved_by": "identity-owner-ref-1",
            "approver_key_id": key_id,
        }
        payload.update(overrides)
        jti_sha256 = hashlib.sha256(payload["jti"].encode()).hexdigest()
        expiry_norm = datetime.fromisoformat(payload["expires_at"].replace("Z", "+00:00")).astimezone(timezone.utc)
        signed = approval_statement(
            jti_sha256=jti_sha256,
            workspace_id=payload["workspace_id"],
            expires_at=expiry_norm,
            revoked_by=payload["revoked_by"],
            evidence_ref=payload["evidence_ref"],
            approved_by=payload["approved_by"],
            approver_key_id=payload["approver_key_id"],
        )
        signed_bytes = json.dumps(signed, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
        payload["approval_signature"] = private.sign(signed_bytes).hex()
        return payload

    return bundle, pin, make_payload


def _prepare(payload, bundle, pin):
    return prepare_record(
        payload,
        approver_bundle=bundle,
        approver_bundle_sha256=pin,
    )


def test_revocation_stores_only_digest_and_verified_approval(approval):
    bundle, pin, make_payload = approval
    record = _prepare(make_payload(), bundle, pin)
    assert record["jti_sha256"] == hashlib.sha256(
        "gateway-issued-assertion-123456".encode()
    ).hexdigest()
    assert "jti" not in record
    assert "gateway-issued-assertion-123456" not in repr(record)
    assert record["approved_by"] == "identity-owner-ref-1"
    assert record["approver_key_id"] == bundle["keys"][0]["key_id"]
    assert record["approval_signature"]
    assert record["approver_bundle_sha256"] == pin


@pytest.mark.parametrize(
    "changes",
    [
        {"jti": "short"},
        {"workspace_id": "institution-b"},
        {"revoked_by": "different-operator"},
        {"evidence_ref": "ticket:OTHER"},
        {"approved_by": "someone-else"},
        {"approval_signature": "0" * 128},
        {"approver_key_id": "0" * 16},
        {"unexpected": "ignored"},
    ],
)
def test_revocation_rejects_invalid_or_tampered_approval(changes, approval):
    bundle, pin, make_payload = approval
    payload = make_payload()
    payload.update(changes)
    with pytest.raises(ValueError):
        _prepare(payload, bundle, pin)


def test_revocation_rejects_incomplete_or_expired_records(approval):
    bundle, pin, make_payload = approval
    for field, value in (
        ("approved_by", ""),
        ("evidence_ref", "ticket with spaces"),
        ("expires_at", datetime.now(timezone.utc).isoformat()),
    ):
        with pytest.raises(ValueError):
            _prepare(make_payload(**{field: value}), bundle, pin)


def test_revocation_rejects_naive_expiration(approval):
    bundle, pin, make_payload = approval
    with pytest.raises(ValueError, match="invalid revocation record"):
        _prepare(make_payload(expires_at="2027-01-01T00:00:00"), bundle, pin)


def test_revocation_rejects_revoked_approver_key(approval):
    bundle, pin, make_payload = approval
    bundle["keys"][0]["status"] = "revoked"
    with pytest.raises(ValueError, match="invalid revocation approver trust bundle"):
        _prepare(make_payload(), bundle, pin)


def test_revocation_rejects_self_approval_by_operator(approval):
    bundle, pin, make_payload = approval
    bundle["keys"][0]["approver_reference"] = "operator-ref-7"
    with pytest.raises(ValueError, match="approver and operator must be distinct"):
        _prepare(make_payload(approved_by="operator-ref-7"), bundle, pin)


def test_pinned_approver_bundle_checks_exact_bytes_and_schema(tmp_path, approval):
    bundle, _, _ = approval
    raw = (json.dumps(bundle, sort_keys=True) + "\n").encode()
    path = tmp_path / "approvers.json"
    path.write_bytes(raw)
    pin = hashlib.sha256(raw).hexdigest()
    assert load_pinned_approver_bundle(path, pin) == bundle
    with pytest.raises(ValueError, match="pin mismatch"):
        load_pinned_approver_bundle(path, "0" * 64)
