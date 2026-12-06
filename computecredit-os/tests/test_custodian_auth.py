import base64
import json
import time

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from fastapi import HTTPException
from starlette.requests import Request

from apps.api.security.kms_escrow import (
    CUSTODIAN_AUDIENCE,
    custodian,
    validate_custodian_auth_config,
    verified_workspace_identity_context,
)


def _segment(value):
    return base64.urlsafe_b64encode(
        json.dumps(value, separators=(",", ":")).encode()
    ).rstrip(b"=").decode()


def _assertion_json(private_key, payload_json, key_id="gateway-2026"):
    header = _segment({"alg": "EdDSA", "typ": "JWT", "kid": key_id})
    payload = base64.urlsafe_b64encode(payload_json.encode()).rstrip(b"=").decode()
    signing_input = f"{header}.{payload}".encode("ascii")
    signature = base64.urlsafe_b64encode(private_key.sign(signing_input)).rstrip(b"=").decode()
    return f"{header}.{payload}.{signature}"


def _assertion(private_key, claims, key_id="gateway-2026"):
    payload_json = json.dumps(claims, separators=(",", ":"))
    return _assertion_json(private_key, payload_json, key_id=key_id)


def _tamper_signature(token):
    header, payload, signature = token.split(".")
    raw = bytearray(base64.urlsafe_b64decode(signature + "=" * (-len(signature) % 4)))
    raw[0] ^= 1
    changed = base64.urlsafe_b64encode(raw).rstrip(b"=").decode()
    return f"{header}.{payload}.{changed}"


async def _call_custodian(assertion="", authorization="", workspace_actor="person-123"):
    request = Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/api/v1/recovery/case/advance-step",
            "headers": [],
            "state": {"actor": workspace_actor},
        }
    )
    return await custodian(
        request=request,
        authorization=authorization,
        x_custodian_assertion=assertion,
    )


def _configure(monkeypatch):
    private_key = Ed25519PrivateKey.from_private_bytes(bytes(range(32)))
    public_key = private_key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    monkeypatch.setenv("COMPUTECREDIT_MODE", "production")
    monkeypatch.delenv("CUSTODIANS", raising=False)
    monkeypatch.setenv("IDENTITY_ASSERTION_ISSUER", "https://identity.example.test")
    monkeypatch.setenv("COMPUTECREDIT_WORKSPACE_ID", "institution-001")
    monkeypatch.setenv(
        "IDENTITY_ASSERTION_PUBLIC_KEYS",
        json.dumps({"gateway-2026": public_key.hex()}),
    )
    validate_custodian_auth_config()
    now = int(time.time())
    claims = {
        "iss": "https://identity.example.test",
        "workspace_id": "institution-001",
        "aud": CUSTODIAN_AUDIENCE,
        "sub": "person-123",
        "jti": "one-time-assertion-12345",
        "iat": now,
        "exp": now + 120,
        "roles": ["custodian"],
        "amr": ["pwd", "mfa"],
    }
    return private_key, claims


def test_production_custodian_uses_mfa_signed_subject(monkeypatch, client):
    private_key, claims = _configure(monkeypatch)
    token = _assertion(private_key, claims)
    authorize = lambda assertion: client.portal.call(
        _call_custodian, assertion, "Bearer static-token"
    )
    assert authorize(token) == "person-123"
    mismatched = _assertion(
        private_key,
        {**claims, "sub": "different-person", "jti": "another-assertion-123456"},
    )
    with pytest.raises(HTTPException) as identity_mismatch:
        client.portal.call(_call_custodian, mismatched, "", "person-123")
    assert identity_mismatch.value.status_code == 403
    assert identity_mismatch.value.detail == (
        "Workspace and custodian assertions must identify the same principal"
    )
    with pytest.raises(HTTPException) as replay:
        authorize(token)
    assert replay.value.detail == "Custodian assertion has already been used"
    with pytest.raises(HTTPException) as exc:
        client.portal.call(_call_custodian)
    assert exc.value.status_code == 401
    with pytest.raises(HTTPException) as exc:
        client.portal.call(_call_custodian, _tamper_signature(token))
    assert exc.value.status_code == 401


def test_workspace_assertion_rejects_wildcard_resource_grant(monkeypatch):
    private_key, claims = _configure(monkeypatch)
    claims["resource_grants"] = [
        {
            "resource_type": "deal",
            "resource_id": "*",
            "actions": ["read_deal"],
        }
    ]
    with pytest.raises(HTTPException) as rejected:
        verified_workspace_identity_context(_assertion(private_key, claims))
    assert rejected.value.status_code == 401


@pytest.mark.parametrize(
    ("claim", "value", "status"),
    [
        ("roles", ["reader"], 403),
        ("amr", ["pwd"], 403),
        ("exp", int(time.time()) - 1, 401),
        ("nbf", int(time.time()) + 120, 401),
        ("aud", "other-service", 401),
        ("workspace_id", "institution-002", 401),
    ],
)
def test_production_custodian_rejects_invalid_assertions(monkeypatch, client, claim, value, status):
    private_key, claims = _configure(monkeypatch)
    claims[claim] = value
    with pytest.raises(HTTPException) as exc:
        client.portal.call(_call_custodian, _assertion(private_key, claims))
    assert exc.value.status_code == status


def test_production_custodian_rejects_not_before_after_expiration(monkeypatch, client):
    private_key, claims = _configure(monkeypatch)
    now = int(time.time())
    claims["nbf"] = now + 20
    claims["exp"] = now + 10
    assertion = _assertion(private_key, claims)

    with pytest.raises(HTTPException) as exc:
        client.portal.call(_call_custodian, assertion)

    assert exc.value.status_code == 401


def test_production_custodian_rejects_duplicate_claim_keys(monkeypatch, client):
    private_key, claims = _configure(monkeypatch)
    payload = json.dumps(claims, separators=(",", ":"))
    payload = payload.replace('"sub":"person-123"', '"sub":"person-123","sub":"attacker"')
    assertion = _assertion_json(private_key, payload)

    with pytest.raises(HTTPException) as exc:
        client.portal.call(_call_custodian, assertion)

    assert exc.value.status_code == 401


def test_production_custodian_rejects_static_credentials(monkeypatch):
    monkeypatch.setenv("COMPUTECREDIT_MODE", "production")
    monkeypatch.setenv("CUSTODIANS", '{"reviewer":"long-lived-token"}')
    monkeypatch.setenv("IDENTITY_ASSERTION_ISSUER", "https://identity.example.test")
    monkeypatch.setenv("COMPUTECREDIT_WORKSPACE_ID", "institution-001")
    monkeypatch.setenv("IDENTITY_ASSERTION_PUBLIC_KEYS", '{"gateway-2026":"' + "00" * 32 + '"}')
    with pytest.raises(RuntimeError, match="Static CUSTODIANS credentials are disabled"):
        validate_custodian_auth_config()


def test_production_custodian_requires_gateway_configuration(monkeypatch):
    monkeypatch.setenv("COMPUTECREDIT_MODE", "production")
    monkeypatch.delenv("CUSTODIANS", raising=False)
    monkeypatch.delenv("IDENTITY_ASSERTION_ISSUER", raising=False)
    monkeypatch.delenv("IDENTITY_ASSERTION_PUBLIC_KEYS", raising=False)
    with pytest.raises(RuntimeError, match="IDENTITY_ASSERTION_ISSUER is required"):
        validate_custodian_auth_config()


def test_production_custodian_requires_workspace_id(monkeypatch):
    _configure(monkeypatch)
    monkeypatch.delenv("COMPUTECREDIT_WORKSPACE_ID", raising=False)
    with pytest.raises(RuntimeError, match="COMPUTECREDIT_WORKSPACE_ID is required"):
        validate_custodian_auth_config()
