import asyncio
import base64
from hashlib import sha256
import json
import re
import time

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from apps.api.security.identity_gateway import (
    KMS_KEY_SPEC,
    KMS_SIGNING_ALGORITHM,
    KmsEd25519JwtSigner,
    VerifiedPrincipal,
    issue_workspace_assertion,
)
from apps.api.security.kms_escrow import (
    verified_workspace_identity_context,
    verified_workspace_identity_provenance,
)
from apps.api.security.oidc_gateway import OidcWorkspaceGateway


class KmsDouble:
    def __init__(self):
        self.key_id = "arn:aws:kms:us-east-1:123456789012:key/00000000-0000-4000-8000-000000000001"
        self.private_key = Ed25519PrivateKey.from_private_bytes(bytes([73]) * 32)

    def get_public_key(self, *, KeyId):
        assert KeyId == self.key_id
        return {
            "KeyId": self.key_id,
            "KeySpec": KMS_KEY_SPEC,
            "KeyUsage": "SIGN_VERIFY",
            "SigningAlgorithms": [KMS_SIGNING_ALGORITHM],
            "PublicKey": self.private_key.public_key().public_bytes(
                serialization.Encoding.DER,
                serialization.PublicFormat.SubjectPublicKeyInfo,
            ),
        }

    def sign(self, *, KeyId, Message, MessageType, SigningAlgorithm):
        assert KeyId == self.key_id
        assert MessageType == "RAW"
        assert SigningAlgorithm == KMS_SIGNING_ALGORITHM
        return {"Signature": self.private_key.sign(Message)}


def _principal(**overrides):
    values = {
        "subject": "opaque-subject-123",
        "workspace_id": "institution-001",
        "role": "analyst",
        "amr": ("pwd", "mfa"),
        "resource_grants": (
            {
                "resource_type": "deal",
                "resource_id": "facility-123",
                "actions": ["read_deal"],
            },
        ),
    }
    values.update(overrides)
    return VerifiedPrincipal(**values)


def test_reference_gateway_assertion_verifies_at_api_boundary(monkeypatch):
    kms = KmsDouble()
    signer = KmsEd25519JwtSigner(kms.key_id, kms)
    monkeypatch.setenv("COMPUTECREDIT_MODE", "production")
    monkeypatch.setenv("IDENTITY_ASSERTION_ISSUER", "https://identity.example.test")
    monkeypatch.setenv("COMPUTECREDIT_WORKSPACE_ID", "institution-001")
    monkeypatch.setenv(
        "IDENTITY_ASSERTION_PUBLIC_KEYS",
        json.dumps({signer.key_id: signer.public_key_hex}),
    )

    token = asyncio.run(
        issue_workspace_assertion(
            _principal(),
            issuer="https://identity.example.test",
            expected_workspace_id="institution-001",
            signer=signer,
        )
    )
    subject, role, grants, jti = verified_workspace_identity_context(token)

    assert subject == "opaque-subject-123"
    assert role == "analyst"
    assert grants == frozenset({("deal", "facility-123", "read_deal")})
    assert len(jti) >= 16


@pytest.mark.parametrize(
    ("overrides", "lifetime", "message"),
    [
        ({"amr": ("pwd",)}, 120, "incomplete or invalid"),
        ({"role": "root"}, 120, "incomplete or invalid"),
        ({"workspace_id": "institution-002"}, 120, "incomplete or invalid"),
        (
            {
                "resource_grants": (
                    {
                        "resource_type": "deal",
                        "resource_id": "*",
                        "actions": ["read_deal"],
                    },
                )
            },
            120,
            "Invalid workspace resource grant",
        ),
        ({}, 301, "incomplete or invalid"),
    ],
)
def test_reference_gateway_rejects_unverified_or_overbroad_context(
    overrides, lifetime, message
):
    kms = KmsDouble()
    signer = KmsEd25519JwtSigner(kms.key_id, kms)
    with pytest.raises(ValueError, match=message):
        asyncio.run(
            issue_workspace_assertion(
                _principal(**overrides),
                issuer="https://identity.example.test",
                expected_workspace_id="institution-001",
                signer=signer,
                lifetime_seconds=lifetime,
            )
        )


def test_reference_issuer_rejects_partial_oidc_provenance():
    kms = KmsDouble()
    signer = KmsEd25519JwtSigner(kms.key_id, kms)
    with pytest.raises(ValueError, match="incomplete or invalid"):
        asyncio.run(
            issue_workspace_assertion(
                _principal(identity_policy_sha256="a" * 64),
                issuer="https://identity.example.test",
                expected_workspace_id="institution-001",
                signer=signer,
            )
        )


def test_oidc_to_kms_assertion_to_api_identity_end_to_end(monkeypatch):
    idp_private_key = Ed25519PrivateKey.generate()
    idp_public_key = idp_private_key.public_key().public_bytes(
        serialization.Encoding.Raw,
        serialization.PublicFormat.Raw,
    )
    jwk = {
        "kty": "OKP",
        "crv": "Ed25519",
        "x": base64.urlsafe_b64encode(idp_public_key).rstrip(b"=").decode("ascii"),
        "kid": "institution-idp-key",
        "use": "sig",
        "alg": "EdDSA",
    }
    now = int(time.time())
    claims = {
        "iss": "https://idp.example.test",
        "sub": "opaque-subject-123",
        "aud": "computecredit-client",
        "nonce": "nonce-from-login-start",
        "groups": ["computecredit-credit-officer"],
        "amr": ["pwd", "mfa"],
        "iat": now,
        "exp": now + 300,
    }

    def encode(value):
        return base64.urlsafe_b64encode(
            json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
        ).rstrip(b"=").decode("ascii")

    header = encode({"alg": "EdDSA", "kid": jwk["kid"], "typ": "JWT"})
    payload = encode(claims)
    signing_input = f"{header}.{payload}".encode("ascii")
    signature = base64.urlsafe_b64encode(idp_private_key.sign(signing_input)).rstrip(b"=").decode("ascii")
    idp_token = f"{header}.{payload}.{signature}"

    kms = KmsDouble()
    signer = KmsEd25519JwtSigner(kms.key_id, kms)
    gateway = OidcWorkspaceGateway(
        issuer="https://idp.example.test",
        client_id="computecredit-client",
        workspace_id="institution-001",
        jwks={"keys": [jwk]},
        group_role_map={"computecredit-credit-officer": "credit_officer"},
        group_resource_grants={
            "computecredit-credit-officer": (
                {
                    "resource_type": "deal",
                    "resource_id": "facility-123",
                    "actions": ["read_deal"],
                },
            )
        },
        signer=signer,
    )

    monkeypatch.setenv("COMPUTECREDIT_MODE", "production")
    monkeypatch.setenv("IDENTITY_ASSERTION_ISSUER", "https://idp.example.test")
    monkeypatch.setenv("COMPUTECREDIT_WORKSPACE_ID", "institution-001")
    monkeypatch.setenv(
        "IDENTITY_ASSERTION_PUBLIC_KEYS",
        json.dumps({signer.key_id: signer.public_key_hex}),
    )
    assertion = asyncio.run(
        gateway.issue(idp_token, nonce="nonce-from-login-start", now=now)
    )
    (
        subject,
        role,
        grants,
        _,
        mapping_policy_sha256,
        identity_groups_sha256,
        oidc_signing_key_id,
        oidc_id_token_sha256,
    ) = verified_workspace_identity_provenance(assertion)
    assert subject == "opaque-subject-123"
    assert role == "credit_officer"
    assert grants == frozenset({("deal", "facility-123", "read_deal")})
    assert mapping_policy_sha256 == gateway.identity_policy_sha256
    assert re.fullmatch(r"[0-9a-f]{64}", identity_groups_sha256)
    assert oidc_signing_key_id == "institution-idp-key"
    assert oidc_id_token_sha256 == sha256(idp_token.encode("ascii")).hexdigest()
