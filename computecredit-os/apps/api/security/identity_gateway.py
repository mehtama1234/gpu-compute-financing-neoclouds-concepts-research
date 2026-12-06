"""Reference issuer for API workspace assertions.

This module signs assertions only. An upstream identity adapter must first
authenticate the person, enforce institutional MFA and session policy, and map
approved identity groups to the exact workspace role and resource grants.
"""

import asyncio
import base64
from dataclasses import dataclass
from hashlib import sha256
import json
import os
import re
import secrets
import time

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from .kms_escrow import WORKSPACE_AUDIENCE, WORKSPACE_ROLES, _workspace_resource_grants

KMS_KEY_SPEC = "ECC_NIST_EDWARDS25519"
KMS_SIGNING_ALGORITHM = "ED25519_SHA_512"
_KMS_KEY_ARN = re.compile(
    r"^arn:[a-z0-9-]+:kms:[a-z0-9-]+:\d{12}:key/[0-9a-f-]{36}$"
)


@dataclass(frozen=True)
class VerifiedPrincipal:
    """Identity facts returned by an upstream authenticated-session adapter."""

    subject: str
    workspace_id: str
    role: str
    amr: tuple[str, ...]
    resource_grants: tuple[dict, ...] = ()
    identity_policy_sha256: str | None = None
    identity_groups_sha256: str | None = None
    oidc_signing_key_id: str | None = None
    oidc_id_token_sha256: str | None = None


class KmsEd25519JwtSigner:
    """Sign JWT inputs with one immutable AWS KMS Ed25519 key."""

    def __init__(self, key_arn: str, kms_client):
        if not isinstance(key_arn, str) or not _KMS_KEY_ARN.fullmatch(key_arn):
            raise ValueError("Identity gateway KMS key must be an immutable key ARN")
        self.key_arn = key_arn
        self._kms = kms_client
        try:
            result = kms_client.get_public_key(KeyId=key_arn)
            if (
                result.get("KeyId") != key_arn
                or result.get("KeySpec") != KMS_KEY_SPEC
                or result.get("KeyUsage") != "SIGN_VERIFY"
                or KMS_SIGNING_ALGORITHM not in result.get("SigningAlgorithms", [])
            ):
                raise ValueError("KMS key is not configured for Ed25519 signing")
            public_key = serialization.load_der_public_key(result["PublicKey"])
            if not isinstance(public_key, Ed25519PublicKey):
                raise ValueError("KMS public key is not Ed25519")
            self.public_key_hex = public_key.public_bytes(
                serialization.Encoding.Raw,
                serialization.PublicFormat.Raw,
            ).hex()
        except Exception:
            raise RuntimeError("Could not load identity gateway KMS signing key") from None
        self.key_id = sha256(bytes.fromhex(self.public_key_hex)).hexdigest()[:16]

    @classmethod
    def from_environment(cls, kms_client=None):
        key_arn = os.getenv("IDENTITY_GATEWAY_KMS_KEY_ARN", "").strip()
        if kms_client is None:
            import boto3

            if not _KMS_KEY_ARN.fullmatch(key_arn):
                raise RuntimeError(
                    "IDENTITY_GATEWAY_KMS_KEY_ARN must be an immutable KMS key ARN"
                )
            kms_client = boto3.client("kms", region_name=key_arn.split(":")[3])
        return cls(key_arn, kms_client)

    async def sign(self, message: bytes) -> bytes:
        try:
            result = await asyncio.to_thread(
                self._kms.sign,
                KeyId=self.key_arn,
                Message=message,
                MessageType="RAW",
                SigningAlgorithm=KMS_SIGNING_ALGORITHM,
            )
            signature = result.get("Signature")
            if not isinstance(signature, bytes) or len(signature) != 64:
                raise ValueError("KMS returned an invalid Ed25519 signature")
            return signature
        except Exception:
            raise RuntimeError("Identity gateway KMS signing failed") from None


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


async def issue_workspace_assertion(
    principal: VerifiedPrincipal,
    *,
    issuer: str,
    expected_workspace_id: str,
    signer: KmsEd25519JwtSigner,
    lifetime_seconds: int = 120,
) -> str:
    """Issue the exact short-lived JWT contract consumed by the API verifier.

    ``principal`` must come from a verified upstream session and an approved
    workspace/role/grant mapping. This function does not authenticate an IdP
    token or establish that the mapping is authorized by an institution.
    """
    if not isinstance(principal, VerifiedPrincipal):
        raise ValueError("A verified principal context is required")
    if (
        not isinstance(issuer, str)
        or not issuer.strip()
        or issuer != issuer.strip()
        or len(issuer) > 512
        or not isinstance(expected_workspace_id, str)
        or not expected_workspace_id.strip()
        or expected_workspace_id != expected_workspace_id.strip()
        or len(expected_workspace_id) > 128
        or not isinstance(principal.subject, str)
        or not principal.subject.strip()
        or principal.subject != principal.subject.strip()
        or len(principal.subject) > 128
        or not isinstance(principal.workspace_id, str)
        or not principal.workspace_id.strip()
        or principal.workspace_id != principal.workspace_id.strip()
        or len(principal.workspace_id) > 128
        or principal.workspace_id != expected_workspace_id
        or not isinstance(principal.role, str)
        or principal.role not in WORKSPACE_ROLES
        or not isinstance(principal.amr, tuple)
        or len(principal.amr) > 20
        or any(not isinstance(item, str) or not item for item in principal.amr)
        or len(set(principal.amr)) != len(principal.amr)
        or "mfa" not in principal.amr
        or not isinstance(principal.resource_grants, tuple)
        or len(principal.resource_grants) > 1000
        or any(not isinstance(item, dict) for item in principal.resource_grants)
        or any(
            value is not None
            and (not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value))
            for value in (
                principal.identity_policy_sha256,
                principal.identity_groups_sha256,
                principal.oidc_id_token_sha256,
            )
        )
        or (
            any(
                value is not None
                for value in (
                    principal.identity_policy_sha256,
                    principal.identity_groups_sha256,
                    principal.oidc_signing_key_id,
                    principal.oidc_id_token_sha256,
                )
            )
            and any(
                value is None
                for value in (
                    principal.identity_policy_sha256,
                    principal.identity_groups_sha256,
                    principal.oidc_signing_key_id,
                    principal.oidc_id_token_sha256,
                )
            )
        )
        or (
            principal.oidc_signing_key_id is not None
            and (
                not isinstance(principal.oidc_signing_key_id, str)
                or not principal.oidc_signing_key_id
                or len(principal.oidc_signing_key_id) > 256
            )
        )
        or not isinstance(lifetime_seconds, int)
        or isinstance(lifetime_seconds, bool)
        or not 1 <= lifetime_seconds <= 300
    ):
        raise ValueError("Verified principal context is incomplete or invalid")

    grants = [dict(item) for item in principal.resource_grants]
    _workspace_resource_grants(grants)
    grants.sort(
        key=lambda item: (
            item["resource_type"],
            item["resource_id"],
            tuple(sorted(item["actions"])),
        )
    )
    for grant in grants:
        grant["actions"] = sorted(grant["actions"])

    now = int(time.time())
    key_id = getattr(signer, "key_id", None)
    sign = getattr(signer, "sign", None)
    if not isinstance(key_id, str) or not key_id.strip() or len(key_id) > 128 or not callable(sign):
        raise ValueError("Identity assertion signing key is invalid")
    header = {"alg": "EdDSA", "typ": "JWT", "kid": key_id}
    claims = {
        "iss": issuer,
        "workspace_id": principal.workspace_id,
        "aud": WORKSPACE_AUDIENCE,
        "sub": principal.subject,
        "jti": secrets.token_urlsafe(32),
        "iat": now,
        "nbf": now,
        "exp": now + lifetime_seconds,
        "role": principal.role,
        "amr": list(principal.amr),
        "resource_grants": grants,
    }
    if principal.identity_policy_sha256 is not None:
        claims["identity_policy_sha256"] = principal.identity_policy_sha256
    if principal.identity_groups_sha256 is not None:
        claims["identity_groups_sha256"] = principal.identity_groups_sha256
    if principal.oidc_signing_key_id is not None:
        claims["oidc_signing_key_id"] = principal.oidc_signing_key_id
    if principal.oidc_id_token_sha256 is not None:
        claims["oidc_id_token_sha256"] = principal.oidc_id_token_sha256
    header_segment = _b64url(
        json.dumps(header, sort_keys=True, separators=(",", ":")).encode("utf-8")
    )
    claims_segment = _b64url(
        json.dumps(claims, sort_keys=True, separators=(",", ":")).encode("utf-8")
    )
    signing_input = f"{header_segment}.{claims_segment}".encode("ascii")
    signature = await sign(signing_input)
    if not isinstance(signature, bytes) or len(signature) != 64:
        raise RuntimeError("Identity assertion signer returned an invalid signature")
    return f"{header_segment}.{claims_segment}.{_b64url(signature)}"
