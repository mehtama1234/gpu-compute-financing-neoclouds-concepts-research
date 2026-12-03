import base64
import json
import time

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from fastapi import HTTPException

from apps.api.security.kms_escrow import (
    CUSTODIAN_AUDIENCE,
    custodian,
    validate_custodian_auth_config,
)


def _segment(value):
    return base64.urlsafe_b64encode(
        json.dumps(value, separators=(",", ":")).encode()
    ).rstrip(b"=").decode()


def _assertion(private_key, claims, key_id="gateway-2026"):
    header = _segment({"alg": "EdDSA", "typ": "JWT", "kid": key_id})
    payload = _segment(claims)
    signing_input = f"{header}.{payload}".encode("ascii")
    signature = base64.urlsafe_b64encode(private_key.sign(signing_input)).rstrip(b"=").decode()
    return f"{header}.{payload}.{signature}"


def _tamper_signature(token):
    header, payload, signature = token.split(".")
    raw = bytearray(base64.urlsafe_b64decode(signature + "=" * (-len(signature) % 4)))
    raw[0] ^= 1
    changed = base64.urlsafe_b64encode(raw).rstrip(b"=").decode()
    return f"{header}.{payload}.{changed}"


def _configure(monkeypatch):
    private_key = Ed25519PrivateKey.from_private_bytes(bytes(range(32)))
    public_key = private_key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    monkeypatch.setenv("COMPUTECREDIT_MODE", "production")
    monkeypatch.delenv("CUSTODIANS", raising=False)
    monkeypatch.setenv("CUSTODIAN_ASSERTION_ISSUER", "https://identity.example.test")
    monkeypatch.setenv(
        "CUSTODIAN_ASSERTION_PUBLIC_KEYS",
        json.dumps({"gateway-2026": public_key.hex()}),
    )
    validate_custodian_auth_config()
    now = int(time.time())
    claims = {
        "iss": "https://identity.example.test",
        "aud": CUSTODIAN_AUDIENCE,
        "sub": "person-123",
        "jti": "one-time-assertion-12345",
        "iat": now,
        "exp": now + 120,
        "roles": ["custodian"],
        "amr": ["pwd", "mfa"],
    }
    return private_key, claims


def test_production_custodian_uses_mfa_signed_subject(monkeypatch):
    private_key, claims = _configure(monkeypatch)
    token = _assertion(private_key, claims)
    assert custodian(authorization="Bearer static-token", x_custodian_assertion=token) == "person-123"
    with pytest.raises(HTTPException) as exc:
        custodian()
    assert exc.value.status_code == 401
    with pytest.raises(HTTPException) as exc:
        custodian(x_custodian_assertion=_tamper_signature(token))
    assert exc.value.status_code == 401


@pytest.mark.parametrize(
    ("claim", "value", "status"),
    [
        ("roles", ["reader"], 403),
        ("amr", ["pwd"], 403),
        ("exp", int(time.time()) - 1, 401),
        ("nbf", int(time.time()) + 120, 401),
        ("aud", "other-service", 401),
    ],
)
def test_production_custodian_rejects_invalid_assertions(monkeypatch, claim, value, status):
    private_key, claims = _configure(monkeypatch)
    claims[claim] = value
    with pytest.raises(HTTPException) as exc:
        custodian(x_custodian_assertion=_assertion(private_key, claims))
    assert exc.value.status_code == status


def test_production_custodian_rejects_static_credentials(monkeypatch):
    monkeypatch.setenv("COMPUTECREDIT_MODE", "production")
    monkeypatch.setenv("CUSTODIANS", '{"reviewer":"long-lived-token"}')
    monkeypatch.setenv("CUSTODIAN_ASSERTION_ISSUER", "https://identity.example.test")
    monkeypatch.setenv("CUSTODIAN_ASSERTION_PUBLIC_KEYS", '{"gateway-2026":"' + "00" * 32 + '"}')
    with pytest.raises(RuntimeError, match="Static CUSTODIANS credentials are disabled"):
        validate_custodian_auth_config()


def test_production_custodian_requires_gateway_configuration(monkeypatch):
    monkeypatch.setenv("COMPUTECREDIT_MODE", "production")
    monkeypatch.delenv("CUSTODIANS", raising=False)
    monkeypatch.delenv("CUSTODIAN_ASSERTION_ISSUER", raising=False)
    monkeypatch.delenv("CUSTODIAN_ASSERTION_PUBLIC_KEYS", raising=False)
    with pytest.raises(RuntimeError, match="CUSTODIAN_ASSERTION_ISSUER is required"):
        validate_custodian_auth_config()
