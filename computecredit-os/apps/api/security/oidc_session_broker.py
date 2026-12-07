"""OIDC PKCE + nonce-bound login/callback session broker with pinned JWKS rotation.

This module manages one-time PKCE/state/nonce login transactions and pinned
offline JWKS rotation around ``OidcWorkspaceGateway``. It performs no network
fetches and does not establish institutional IdP approval or human authority.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
import hashlib
import hmac
import json
import re
import secrets
import time
from urllib.parse import urlencode, urlsplit

from .oidc_gateway import OidcWorkspaceGateway

_SHA256_HEX = re.compile(r"^[0-9a-f]{64}$")
_PKCE_VERIFIER = re.compile(r"^[A-Za-z0-9._~-]{43,128}$")
_MIN_LOGIN_TTL_SECONDS = 60
_MAX_LOGIN_TTL_SECONDS = 900
_MAX_PENDING_LOGINS_CAP = 100_000


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _valid_https_url(value: str, *, allow_query: bool = False) -> bool:
    if (
        not isinstance(value, str)
        or not value
        or value != value.strip()
        or len(value) > 2048
    ):
        return False
    try:
        parsed = urlsplit(value)
    except ValueError:
        return False
    return (
        parsed.scheme == "https"
        and bool(parsed.hostname)
        and parsed.username is None
        and parsed.password is None
        and not parsed.fragment
        and (allow_query or not parsed.query)
    )


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _s256_challenge(code_verifier: str) -> str:
    return _b64url(hashlib.sha256(code_verifier.encode("ascii")).digest())


def _state_digest(state: str) -> str:
    return hashlib.sha256(state.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class _PendingOidcLogin:
    code_challenge: str
    nonce: str
    redirect_uri: str
    expires_at: int


class OidcPkceSessionBroker:
    """Manage PKCE + nonce-bound OIDC login state and pinned JWKS rotation."""

    def __init__(
        self,
        gateway: OidcWorkspaceGateway,
        authorization_endpoint: str,
        allowed_redirect_uris: frozenset[str],
        login_ttl_seconds: int = 300,
        max_pending_logins: int = 1024,
    ) -> None:
        if not isinstance(gateway, OidcWorkspaceGateway):
            raise ValueError("An OidcWorkspaceGateway instance is required")
        if not _valid_https_url(authorization_endpoint, allow_query=False):
            raise ValueError("OIDC authorization_endpoint must be a valid https:// URL")
        if (
            not isinstance(allowed_redirect_uris, frozenset)
            or not allowed_redirect_uris
            or any(
                not _valid_https_url(uri, allow_query=False)
                for uri in allowed_redirect_uris
            )
        ):
            raise ValueError(
                "allowed_redirect_uris must be a non-empty frozenset of https:// URLs"
            )
        if (
            not _is_int(login_ttl_seconds)
            or not _MIN_LOGIN_TTL_SECONDS <= login_ttl_seconds <= _MAX_LOGIN_TTL_SECONDS
        ):
            raise ValueError("login_ttl_seconds must be between 60 and 900")
        if (
            not _is_int(max_pending_logins)
            or not 1 <= max_pending_logins <= _MAX_PENDING_LOGINS_CAP
        ):
            raise ValueError("max_pending_logins must be a positive integer")

        self._gateway = gateway
        self._authorization_endpoint = authorization_endpoint
        self._allowed_redirect_uris = allowed_redirect_uris
        self._login_ttl_seconds = login_ttl_seconds
        self._max_pending_logins = max_pending_logins
        self._pending_logins: dict[str, _PendingOidcLogin] = {}

    @property
    def gateway(self) -> OidcWorkspaceGateway:
        return self._gateway

    @property
    def authorization_endpoint(self) -> str:
        return self._authorization_endpoint

    @property
    def allowed_redirect_uris(self) -> frozenset[str]:
        return self._allowed_redirect_uris

    @property
    def login_ttl_seconds(self) -> int:
        return self._login_ttl_seconds

    @property
    def max_pending_logins(self) -> int:
        return self._max_pending_logins

    @property
    def pending_login_count(self) -> int:
        return len(self._pending_logins)

    def _purge_expired(self, current_now: int) -> None:
        expired_keys = [
            key
            for key, pending in self._pending_logins.items()
            if current_now > pending.expires_at
        ]
        for key in expired_keys:
            del self._pending_logins[key]

    def begin_login(self, redirect_uri: str, *, now: int | None = None) -> dict:
        """Start a one-time PKCE + nonce-bound OIDC authorization flow."""
        if now is not None and not _is_int(now):
            raise ValueError("Invalid timestamp")
        if not isinstance(redirect_uri, str) or redirect_uri not in self._allowed_redirect_uris:
            raise ValueError("Redirect URI is not allowed")

        current_now = int(time.time()) if now is None else now
        self._purge_expired(current_now)
        if len(self._pending_logins) >= self._max_pending_logins:
            raise ValueError("Too many pending OIDC logins")

        state = secrets.token_urlsafe(32)
        nonce = secrets.token_urlsafe(32)
        code_verifier = secrets.token_urlsafe(48)
        code_challenge = _s256_challenge(code_verifier)
        expires_at = current_now + self._login_ttl_seconds

        self._pending_logins[_state_digest(state)] = _PendingOidcLogin(
            code_challenge=code_challenge,
            nonce=nonce,
            redirect_uri=redirect_uri,
            expires_at=expires_at,
        )

        query = urlencode(
            {
                "response_type": "code",
                "client_id": self._gateway.client_id,
                "redirect_uri": redirect_uri,
                "scope": "openid",
                "state": state,
                "nonce": nonce,
                "code_challenge": code_challenge,
                "code_challenge_method": "S256",
            }
        )
        authorization_url = f"{self._authorization_endpoint}?{query}"
        return {
            "authorization_url": authorization_url,
            "state": state,
            "code_verifier": code_verifier,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
            "nonce": nonce,
            "expires_at": expires_at,
        }

    async def complete_login(
        self,
        *,
        state: str,
        code_verifier: str,
        redirect_uri: str,
        id_token: str,
        now: int | None = None,
    ) -> dict:
        """Consume one-time state, verify PKCE + ID token, and issue workspace assertion."""
        if now is not None and not _is_int(now):
            raise ValueError("Invalid timestamp")
        if not isinstance(state, str) or not state:
            raise ValueError("Unknown or already consumed OIDC login state")

        pending = self._pending_logins.pop(_state_digest(state), None)
        if pending is None:
            raise ValueError("Unknown or already consumed OIDC login state")

        current_now = int(time.time()) if now is None else now
        if current_now > pending.expires_at:
            raise ValueError("OIDC login state has expired")

        if not isinstance(redirect_uri, str) or not hmac.compare_digest(
            redirect_uri, pending.redirect_uri
        ):
            raise ValueError("OIDC redirect_uri mismatch")

        if not isinstance(code_verifier, str) or not _PKCE_VERIFIER.fullmatch(code_verifier):
            raise ValueError("PKCE code_verifier mismatch")

        derived_challenge = _s256_challenge(code_verifier)
        if not hmac.compare_digest(derived_challenge, pending.code_challenge):
            raise ValueError("PKCE code_verifier mismatch")

        assertion = await self._gateway.issue(
            id_token,
            nonce=pending.nonce,
            now=current_now,
        )
        return {
            "assertion": assertion,
            "workspace_id": self._gateway.workspace_id,
            "identity_policy_sha256": self._gateway.identity_policy_sha256,
            "institutional_acceptance": False,
            "scope": (
                "PKCE state/nonce binding, offline OIDC ID-token verification, "
                "and KMS workspace assertion signing verify the configured "
                "cryptographic login contract only; they do not establish "
                "institutional IdP approval, group-mapping governance, or "
                "human credit authority."
            ),
        }

    def rotate_jwks(self, new_jwks: dict, *, expected_sha256: str) -> dict:
        """Verify an exact SHA-256 pin for new_jwks and atomically swap the gateway."""
        if not isinstance(new_jwks, dict):
            raise ValueError("JWKS payload must be a JSON object")
        if not isinstance(expected_sha256, str) or not _SHA256_HEX.fullmatch(expected_sha256):
            raise ValueError("expected_sha256 must be a lowercase 64-character hex digest")

        try:
            canonical_bytes = json.dumps(
                new_jwks,
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            ).encode("utf-8")
        except (TypeError, ValueError):
            raise ValueError("JWKS payload must be valid JSON") from None

        actual_sha256 = hashlib.sha256(canonical_bytes).hexdigest()
        if not hmac.compare_digest(actual_sha256, expected_sha256):
            raise ValueError("JWKS SHA-256 pin mismatch")

        reconstructed_grants = {
            group: tuple(
                {
                    "resource_type": resource_type,
                    "resource_id": resource_id,
                    "actions": list(actions),
                }
                for resource_type, resource_id, actions in grants
            )
            for group, grants in self._gateway.group_resource_grants.items()
        }
        rotated_gateway = OidcWorkspaceGateway(
            issuer=self._gateway.issuer,
            client_id=self._gateway.client_id,
            workspace_id=self._gateway.workspace_id,
            jwks=new_jwks,
            group_role_map=dict(self._gateway.group_role_map),
            group_resource_grants=reconstructed_grants,
            signer=self._gateway.signer,
            groups_claim=self._gateway.groups_claim,
            required_mfa_methods=self._gateway.required_mfa_methods,
        )
        self._gateway = rotated_gateway
        return {
            "jwks_sha256": expected_sha256,
            "key_count": len(new_jwks["keys"]),
            "identity_policy_sha256": self._gateway.identity_policy_sha256,
        }
