import asyncio
import json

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
from apps.api.security.kms_escrow import verified_workspace_identity_context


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
