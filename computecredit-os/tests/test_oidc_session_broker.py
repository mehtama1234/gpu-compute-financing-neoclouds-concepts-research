import asyncio
import base64
from hashlib import sha256
import json
import re
import time
from urllib.parse import parse_qs, urlsplit

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from apps.api.security.identity_gateway import (
    KMS_KEY_SPEC,
    KMS_SIGNING_ALGORITHM,
    KmsEd25519JwtSigner,
)
from apps.api.security.kms_escrow import (
    verified_workspace_identity_context,
    verified_workspace_identity_provenance,
)
from apps.api.security.oidc_gateway import OidcWorkspaceGateway
from apps.api.security.oidc_identity import OidcTokenError
from apps.api.security.oidc_session_broker import OidcPkceSessionBroker

ISSUER = "https://idp.example.test"
AUTHZ_ENDPOINT = "https://idp.example.test/oauth2/authorize"
REDIRECT_URI = "https://app.computecredit.test/auth/callback"
ALT_REDIRECT_URI = "https://app.computecredit.test/auth/callback-alt"
CLIENT_ID = "computecredit-client"
WORKSPACE_ID = "institution-001"


class KmsDouble:
    def __init__(self):
        self.key_id = (
            "arn:aws:kms:us-east-1:123456789012:key/00000000-0000-4000-8000-000000000001"
        )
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


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _new_idp_key(kid: str):
    private_key = Ed25519PrivateKey.generate()
    public_bytes = private_key.public_key().public_bytes(
        serialization.Encoding.Raw,
        serialization.PublicFormat.Raw,
    )
    jwk = {
        "kty": "OKP",
        "crv": "Ed25519",
        "x": _b64url(public_bytes),
        "kid": kid,
        "use": "sig",
        "alg": "EdDSA",
    }
    return private_key, jwk


def _sign_id_token(
    private_key: Ed25519PrivateKey,
    *,
    kid: str,
    nonce: str,
    now: int,
    overrides: dict | None = None,
) -> str:
    claims = {
        "iss": ISSUER,
        "sub": "opaque-subject-123",
        "aud": CLIENT_ID,
        "nonce": nonce,
        "groups": ["computecredit-credit-officer"],
        "amr": ["pwd", "mfa"],
        "iat": now,
        "exp": now + 300,
    }
    if overrides:
        claims.update(overrides)
    header_seg = _b64url(
        json.dumps({"alg": "EdDSA", "kid": kid, "typ": "JWT"}, sort_keys=True, separators=(",", ":")).encode()
    )
    claims_seg = _b64url(
        json.dumps(claims, sort_keys=True, separators=(",", ":")).encode()
    )
    signing_input = f"{header_seg}.{claims_seg}".encode("ascii")
    sig_seg = _b64url(private_key.sign(signing_input))
    return f"{header_seg}.{claims_seg}.{sig_seg}"


def _jwks_sha256(jwks: dict) -> str:
    return sha256(
        json.dumps(jwks, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def _make_broker(
    *,
    jwk: dict | None = None,
    login_ttl_seconds: int = 300,
    max_pending_logins: int = 1024,
):
    if jwk is None:
        idp_private_key, jwk = _new_idp_key("institution-idp-key-v1")
    else:
        idp_private_key = None
    kms = KmsDouble()
    signer = KmsEd25519JwtSigner(kms.key_id, kms)
    gateway = OidcWorkspaceGateway(
        issuer=ISSUER,
        client_id=CLIENT_ID,
        workspace_id=WORKSPACE_ID,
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
    broker = OidcPkceSessionBroker(
        gateway=gateway,
        authorization_endpoint=AUTHZ_ENDPOINT,
        allowed_redirect_uris=frozenset({REDIRECT_URI, ALT_REDIRECT_URI}),
        login_ttl_seconds=login_ttl_seconds,
        max_pending_logins=max_pending_logins,
    )
    return broker, signer, idp_private_key


def _configure_api_verifier(monkeypatch, signer: KmsEd25519JwtSigner):
    monkeypatch.setenv("COMPUTECREDIT_MODE", "production")
    monkeypatch.setenv("IDENTITY_ASSERTION_ISSUER", ISSUER)
    monkeypatch.setenv("COMPUTECREDIT_WORKSPACE_ID", WORKSPACE_ID)
    monkeypatch.setenv(
        "IDENTITY_ASSERTION_PUBLIC_KEYS",
        json.dumps({signer.key_id: signer.public_key_hex}),
    )


def test_pkce_nonce_login_end_to_end_verifies_at_production_api_boundary(monkeypatch):
    broker, signer, idp_private_key = _make_broker()
    _configure_api_verifier(monkeypatch, signer)

    now = int(time.time())
    login = broker.begin_login(REDIRECT_URI, now=now)

    assert login["code_challenge_method"] == "S256"
    assert login["expires_at"] == now + 300
    assert broker.pending_login_count == 1
    expected_challenge = _b64url(sha256(login["code_verifier"].encode("ascii")).digest())
    assert login["code_challenge"] == expected_challenge

    parsed = urlsplit(login["authorization_url"])
    assert f"{parsed.scheme}://{parsed.netloc}{parsed.path}" == AUTHZ_ENDPOINT
    params = parse_qs(parsed.query)
    assert params == {
        "response_type": ["code"],
        "client_id": [CLIENT_ID],
        "redirect_uri": [REDIRECT_URI],
        "scope": ["openid"],
        "state": [login["state"]],
        "nonce": [login["nonce"]],
        "code_challenge": [login["code_challenge"]],
        "code_challenge_method": ["S256"],
    }

    id_token = _sign_id_token(
        idp_private_key,
        kid="institution-idp-key-v1",
        nonce=login["nonce"],
        now=now,
    )
    result = asyncio.run(
        broker.complete_login(
            state=login["state"],
            code_verifier=login["code_verifier"],
            redirect_uri=REDIRECT_URI,
            id_token=id_token,
            now=now + 5,
        )
    )

    assert broker.pending_login_count == 0
    assert result["workspace_id"] == WORKSPACE_ID
    assert result["identity_policy_sha256"] == broker.gateway.identity_policy_sha256
    assert result["institutional_acceptance"] is False
    assert "do not establish institutional IdP approval" in result["scope"]

    subject, role, grants, jti = verified_workspace_identity_context(result["assertion"])
    assert subject == "opaque-subject-123"
    assert role == "credit_officer"
    assert grants == frozenset({("deal", "facility-123", "read_deal")})
    assert len(jti) >= 16

    (
        prov_subject,
        prov_role,
        prov_grants,
        _,
        mapping_policy_sha256,
        identity_groups_sha256,
        oidc_signing_key_id,
        oidc_id_token_sha256,
    ) = verified_workspace_identity_provenance(result["assertion"])
    assert prov_subject == "opaque-subject-123"
    assert prov_role == "credit_officer"
    assert prov_grants == frozenset({("deal", "facility-123", "read_deal")})
    assert mapping_policy_sha256 == broker.gateway.identity_policy_sha256
    assert re.fullmatch(r"[0-9a-f]{64}", identity_groups_sha256)
    assert oidc_signing_key_id == "institution-idp-key-v1"
    assert oidc_id_token_sha256 == sha256(id_token.encode("ascii")).hexdigest()


def test_complete_login_rejects_pkce_code_verifier_mismatch():
    broker, _, idp_private_key = _make_broker()
    now = int(time.time())
    login = broker.begin_login(REDIRECT_URI, now=now)
    id_token = _sign_id_token(
        idp_private_key,
        kid="institution-idp-key-v1",
        nonce=login["nonce"],
        now=now,
    )
    wrong_verifier = "A" * 64
    with pytest.raises(ValueError, match="PKCE code_verifier mismatch"):
        asyncio.run(
            broker.complete_login(
                state=login["state"],
                code_verifier=wrong_verifier,
                redirect_uri=REDIRECT_URI,
                id_token=id_token,
                now=now,
            )
        )
    # State must have been consumed unconditionally even on failure.
    assert broker.pending_login_count == 0


def test_login_rejects_disallowed_and_mismatched_redirect_uri():
    broker, _, idp_private_key = _make_broker()
    now = int(time.time())

    with pytest.raises(ValueError, match="Redirect URI is not allowed"):
        broker.begin_login("https://evil.example.test/callback", now=now)

    login = broker.begin_login(REDIRECT_URI, now=now)
    id_token = _sign_id_token(
        idp_private_key,
        kid="institution-idp-key-v1",
        nonce=login["nonce"],
        now=now,
    )
    with pytest.raises(ValueError, match="redirect_uri mismatch"):
        asyncio.run(
            broker.complete_login(
                state=login["state"],
                code_verifier=login["code_verifier"],
                redirect_uri=ALT_REDIRECT_URI,
                id_token=id_token,
                now=now,
            )
        )


def test_complete_login_rejects_nonce_mismatch():
    broker, _, idp_private_key = _make_broker()
    now = int(time.time())
    login = broker.begin_login(REDIRECT_URI, now=now)
    id_token = _sign_id_token(
        idp_private_key,
        kid="institution-idp-key-v1",
        nonce="different-nonce-value",
        now=now,
    )
    with pytest.raises(OidcTokenError):
        asyncio.run(
            broker.complete_login(
                state=login["state"],
                code_verifier=login["code_verifier"],
                redirect_uri=REDIRECT_URI,
                id_token=id_token,
                now=now,
            )
        )


def test_complete_login_rejects_one_time_state_replay():
    broker, _, idp_private_key = _make_broker()
    now = int(time.time())
    login = broker.begin_login(REDIRECT_URI, now=now)
    id_token = _sign_id_token(
        idp_private_key,
        kid="institution-idp-key-v1",
        nonce=login["nonce"],
        now=now,
    )
    first = asyncio.run(
        broker.complete_login(
            state=login["state"],
            code_verifier=login["code_verifier"],
            redirect_uri=REDIRECT_URI,
            id_token=id_token,
            now=now,
        )
    )
    assert first["assertion"]

    with pytest.raises(ValueError, match="Unknown or already consumed OIDC login state"):
        asyncio.run(
            broker.complete_login(
                state=login["state"],
                code_verifier=login["code_verifier"],
                redirect_uri=REDIRECT_URI,
                id_token=id_token,
                now=now,
            )
        )


def test_complete_login_rejects_expired_state():
    broker, _, idp_private_key = _make_broker(login_ttl_seconds=60)
    now = int(time.time())
    login = broker.begin_login(REDIRECT_URI, now=now)
    id_token = _sign_id_token(
        idp_private_key,
        kid="institution-idp-key-v1",
        nonce=login["nonce"],
        now=now + 61,
    )
    with pytest.raises(ValueError, match="expired"):
        asyncio.run(
            broker.complete_login(
                state=login["state"],
                code_verifier=login["code_verifier"],
                redirect_uri=REDIRECT_URI,
                id_token=id_token,
                now=now + 61,
            )
        )


def test_complete_login_rejects_missing_mfa():
    broker, _, idp_private_key = _make_broker()
    now = int(time.time())
    login = broker.begin_login(REDIRECT_URI, now=now)
    id_token = _sign_id_token(
        idp_private_key,
        kid="institution-idp-key-v1",
        nonce=login["nonce"],
        now=now,
        overrides={"amr": ["pwd"]},
    )
    with pytest.raises(OidcTokenError):
        asyncio.run(
            broker.complete_login(
                state=login["state"],
                code_verifier=login["code_verifier"],
                redirect_uri=REDIRECT_URI,
                id_token=id_token,
                now=now,
            )
        )


def test_rotate_jwks_rejects_bad_pin_and_allows_valid_key_rotation(monkeypatch):
    broker, signer, old_private_key = _make_broker()
    _configure_api_verifier(monkeypatch, signer)

    new_private_key, new_jwk = _new_idp_key("institution-idp-key-v2")
    new_jwks = {"keys": [new_jwk]}
    valid_pin = _jwks_sha256(new_jwks)

    # Bad SHA-256 pin must fail closed and preserve the existing gateway.
    with pytest.raises(ValueError, match="SHA-256 pin mismatch"):
        broker.rotate_jwks(new_jwks, expected_sha256="0" * 64)

    # Invalid JWKS structure (empty keys) must fail closed even with matching pin.
    empty_jwks = {"keys": []}
    with pytest.raises(ValueError, match="Invalid OIDC workspace mapping policy"):
        broker.rotate_jwks(empty_jwks, expected_sha256=_jwks_sha256(empty_jwks))

    # Valid pinned rotation succeeds and preserves identity_policy_sha256.
    previous_policy_sha = broker.gateway.identity_policy_sha256
    rotation = broker.rotate_jwks(new_jwks, expected_sha256=valid_pin)
    assert rotation == {
        "jwks_sha256": valid_pin,
        "key_count": 1,
        "identity_policy_sha256": previous_policy_sha,
    }

    now = int(time.time())

    # Old IdP key is no longer accepted after rotation.
    login_old = broker.begin_login(REDIRECT_URI, now=now)
    old_token = _sign_id_token(
        old_private_key,
        kid="institution-idp-key-v1",
        nonce=login_old["nonce"],
        now=now,
    )
    with pytest.raises(OidcTokenError):
        asyncio.run(
            broker.complete_login(
                state=login_old["state"],
                code_verifier=login_old["code_verifier"],
                redirect_uri=REDIRECT_URI,
                id_token=old_token,
                now=now,
            )
        )

    # Newly rotated IdP key authenticates cleanly end-to-end.
    login_new = broker.begin_login(REDIRECT_URI, now=now)
    new_token = _sign_id_token(
        new_private_key,
        kid="institution-idp-key-v2",
        nonce=login_new["nonce"],
        now=now,
    )
    result = asyncio.run(
        broker.complete_login(
            state=login_new["state"],
            code_verifier=login_new["code_verifier"],
            redirect_uri=REDIRECT_URI,
            id_token=new_token,
            now=now,
        )
    )
    (
        subject,
        role,
        grants,
        _,
        mapping_policy_sha256,
        _,
        oidc_signing_key_id,
        _,
    ) = verified_workspace_identity_provenance(result["assertion"])
    assert subject == "opaque-subject-123"
    assert role == "credit_officer"
    assert grants == frozenset({("deal", "facility-123", "read_deal")})
    assert mapping_policy_sha256 == previous_policy_sha
    assert oidc_signing_key_id == "institution-idp-key-v2"


def test_broker_enforces_max_pending_logins_and_purges_expired():
    broker, _, _ = _make_broker(login_ttl_seconds=60, max_pending_logins=2)
    broker.begin_login(REDIRECT_URI, now=1000)
    broker.begin_login(REDIRECT_URI, now=1010)
    with pytest.raises(ValueError, match="Too many pending OIDC logins"):
        broker.begin_login(REDIRECT_URI, now=1020)

    # Once the first login expires (1000 + 60 = 1060), purging frees a slot.
    next_login = broker.begin_login(REDIRECT_URI, now=1061)
    assert next_login["expires_at"] == 1121
    assert broker.pending_login_count == 2


def test_broker_constructor_validates_policy_boundaries():
    _, jwk = _new_idp_key("kid-1")
    kms = KmsDouble()
    signer = KmsEd25519JwtSigner(kms.key_id, kms)
    gateway = OidcWorkspaceGateway(
        issuer=ISSUER,
        client_id=CLIENT_ID,
        workspace_id=WORKSPACE_ID,
        jwks={"keys": [jwk]},
        group_role_map={"computecredit-credit-officer": "credit_officer"},
        group_resource_grants={},
        signer=signer,
    )
    with pytest.raises(ValueError, match="https://"):
        OidcPkceSessionBroker(
            gateway=gateway,
            authorization_endpoint="http://idp.example.test/authorize",
            allowed_redirect_uris=frozenset({REDIRECT_URI}),
        )
    with pytest.raises(ValueError, match="allowed_redirect_uris"):
        OidcPkceSessionBroker(
            gateway=gateway,
            authorization_endpoint=AUTHZ_ENDPOINT,
            allowed_redirect_uris=frozenset(),
        )
    with pytest.raises(ValueError, match="allowed_redirect_uris"):
        OidcPkceSessionBroker(
            gateway=gateway,
            authorization_endpoint=AUTHZ_ENDPOINT,
            allowed_redirect_uris=frozenset({"http://app.computecredit.test/callback"}),
        )
    with pytest.raises(ValueError, match="login_ttl_seconds"):
        OidcPkceSessionBroker(
            gateway=gateway,
            authorization_endpoint=AUTHZ_ENDPOINT,
            allowed_redirect_uris=frozenset({REDIRECT_URI}),
            login_ttl_seconds=59,
        )
    with pytest.raises(ValueError, match="login_ttl_seconds"):
        OidcPkceSessionBroker(
            gateway=gateway,
            authorization_endpoint=AUTHZ_ENDPOINT,
            allowed_redirect_uris=frozenset({REDIRECT_URI}),
            login_ttl_seconds=901,
        )
