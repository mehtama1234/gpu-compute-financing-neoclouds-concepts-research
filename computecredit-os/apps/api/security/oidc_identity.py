"""Offline OIDC ID-token verification for an institution-owned identity adapter.

The caller supplies a JWKS obtained through its approved OIDC discovery and
rotation process. This verifier deliberately performs no network fetches and
does not map groups to application roles or resource grants.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
from hashlib import sha256
import json
import re
import time
from urllib.parse import urlsplit

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, padding, rsa
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature


class OidcTokenError(ValueError):
    """The ID token or the operator-supplied verification policy is invalid."""


def _valid_issuer(issuer: str) -> bool:
    try:
        parsed = urlsplit(issuer)
        return (
            parsed.scheme == "https"
            and bool(parsed.hostname)
            and parsed.username is None
            and parsed.password is None
            and not parsed.query
            and not parsed.fragment
        )
    except ValueError:
        return False


@dataclass(frozen=True)
class OidcIdentity:
    issuer: str
    subject: str
    authentication_methods: tuple[str, ...]
    authentication_context: str | None
    groups: tuple[str, ...]
    signing_key_id: str
    id_token_sha256: str


def _decode_segment(value: str) -> bytes:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", value):
        raise OidcTokenError("Malformed OIDC token")
    try:
        raw = value.encode("ascii")
        return base64.b64decode(
            raw + b"=" * (-len(raw) % 4), altchars=b"-_", validate=True
        )
    except (UnicodeEncodeError, ValueError):
        raise OidcTokenError("Malformed OIDC token") from None


def _json_object(segment: str) -> dict:
    def object_without_duplicates(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate JSON member")
            result[key] = value
        return result

    try:
        value = json.loads(
            _decode_segment(segment).decode("utf-8"),
            object_pairs_hook=object_without_duplicates,
            parse_constant=lambda _value: (_ for _ in ()).throw(ValueError()),
        )
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError):
        raise OidcTokenError("Malformed OIDC token") from None
    if not isinstance(value, dict):
        raise OidcTokenError("Malformed OIDC token")
    return value


def _integer(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _public_key(jwk: dict, algorithm: str):
    if (
        not isinstance(jwk, dict)
        or jwk.get("use", "sig") != "sig"
        or {"d", "p", "q", "dp", "dq", "qi", "k"}.intersection(jwk)
    ):
        raise OidcTokenError("Invalid OIDC signing key")
    key_ops = jwk.get("key_ops")
    if key_ops is not None and (
        not isinstance(key_ops, list)
        or not key_ops
        or any(operation != "verify" for operation in key_ops)
    ):
        raise OidcTokenError("Invalid OIDC signing key")
    try:
        if algorithm == "RS256" and jwk.get("kty") == "RSA":
            if jwk.get("alg", algorithm) != algorithm:
                raise OidcTokenError("Invalid OIDC signing key")
            modulus = int.from_bytes(_decode_segment(jwk["n"]), "big")
            exponent = int.from_bytes(_decode_segment(jwk["e"]), "big")
            if modulus.bit_length() < 2048 or exponent < 3 or exponent % 2 == 0:
                raise OidcTokenError("Invalid OIDC signing key")
            return rsa.RSAPublicNumbers(exponent, modulus).public_key()
        if algorithm == "ES256" and jwk.get("kty") == "EC":
            if jwk.get("crv") != "P-256" or jwk.get("alg", algorithm) != algorithm:
                raise OidcTokenError("Invalid OIDC signing key")
            x, y = (_decode_segment(jwk[name]) for name in ("x", "y"))
            if len(x) != 32 or len(y) != 32:
                raise OidcTokenError("Invalid OIDC signing key")
            return ec.EllipticCurvePublicNumbers(
                int.from_bytes(x, "big"), int.from_bytes(y, "big"), ec.SECP256R1()
            ).public_key()
        if algorithm == "EdDSA" and jwk.get("kty") == "OKP":
            if jwk.get("crv") != "Ed25519" or jwk.get("alg", algorithm) != algorithm:
                raise OidcTokenError("Invalid OIDC signing key")
            raw = _decode_segment(jwk["x"])
            if len(raw) != 32:
                raise OidcTokenError("Invalid OIDC signing key")
            return ed25519.Ed25519PublicKey.from_public_bytes(raw)
    except (KeyError, TypeError, ValueError):
        raise OidcTokenError("Invalid OIDC signing key") from None
    raise OidcTokenError("Unsupported OIDC signing key")


def _verify_signature(key, algorithm: str, message: bytes, signature: bytes):
    try:
        if algorithm == "RS256" and isinstance(key, rsa.RSAPublicKey):
            key.verify(signature, message, padding.PKCS1v15(), hashes.SHA256())
        elif algorithm == "ES256" and isinstance(key, ec.EllipticCurvePublicKey):
            if len(signature) != 64:
                raise InvalidSignature
            der = encode_dss_signature(
                int.from_bytes(signature[:32], "big"),
                int.from_bytes(signature[32:], "big"),
            )
            key.verify(der, message, ec.ECDSA(hashes.SHA256()))
        elif algorithm == "EdDSA" and isinstance(key, ed25519.Ed25519PublicKey):
            key.verify(signature, message)
        else:
            raise InvalidSignature
    except (InvalidSignature, ValueError):
        raise OidcTokenError("OIDC ID-token signature is invalid") from None


def verify_oidc_id_token(
    token: str,
    *,
    jwks: dict,
    issuer: str,
    client_id: str,
    nonce: str,
    groups_claim: str = "groups",
    required_mfa_methods: frozenset[str] = frozenset({"mfa"}),
    now: int | None = None,
    clock_skew_seconds: int = 60,
    max_lifetime_seconds: int = 3600,
) -> OidcIdentity:
    """Verify an ID token using an operator-supplied, already trusted JWKS.

    The calling identity adapter must obtain the JWKS from an institution's
    approved issuer configuration, bind the nonce to the initiating login,
    and perform its explicit group-to-role/resource-grant mapping afterward.
    """
    if (
        not isinstance(issuer, str)
        or not _valid_issuer(issuer)
        or issuer != issuer.strip()
        or len(issuer) > 2048
        or not isinstance(client_id, str)
        or not client_id.strip()
        or client_id != client_id.strip()
        or not isinstance(nonce, str)
        or not nonce
        or len(nonce) > 512
        or not isinstance(groups_claim, str)
        or not groups_claim
        or len(groups_claim) > 256
        or not isinstance(required_mfa_methods, frozenset)
        or not required_mfa_methods
        or any(not isinstance(item, str) or not item for item in required_mfa_methods)
        or not isinstance(clock_skew_seconds, int)
        or isinstance(clock_skew_seconds, bool)
        or not 0 <= clock_skew_seconds <= 300
        or not isinstance(max_lifetime_seconds, int)
        or isinstance(max_lifetime_seconds, bool)
        or not 1 <= max_lifetime_seconds <= 86400
        or not isinstance(jwks, dict)
        or not isinstance(jwks.get("keys"), list)
        or len(jwks["keys"]) > 100
        or (now is not None and not _integer(now))
    ):
        raise OidcTokenError("Invalid OIDC verification policy")
    if not isinstance(token, str) or len(token) > 16384:
        raise OidcTokenError("Malformed OIDC token")
    try:
        header_segment, claims_segment, signature_segment = token.split(".")
        header = _json_object(header_segment)
        claims = _json_object(claims_segment)
        if set(header) - {"alg", "kid", "typ"}:
            raise OidcTokenError("Unsupported OIDC token header")
        algorithm = header.get("alg")
        key_id = header.get("kid")
        if (
            algorithm not in {"RS256", "ES256", "EdDSA"}
            or not isinstance(key_id, str)
            or not key_id
            or len(key_id) > 256
            or header.get("typ", "JWT") != "JWT"
        ):
            raise OidcTokenError("Unsupported OIDC token header")
        matches = [
            jwk for jwk in jwks["keys"]
            if isinstance(jwk, dict) and jwk.get("kid") == key_id
        ]
        if len(matches) != 1:
            raise OidcTokenError("OIDC signing key is unknown or ambiguous")
        key = _public_key(matches[0], algorithm)
        _verify_signature(
            key,
            algorithm,
            f"{header_segment}.{claims_segment}".encode("ascii"),
            _decode_segment(signature_segment),
        )
    except (UnicodeEncodeError, ValueError):
        raise OidcTokenError("Malformed OIDC token") from None

    current_time = int(time.time()) if now is None else now
    issued_at = claims.get("iat")
    expires_at = claims.get("exp")
    not_before = claims.get("nbf")
    audience = claims.get("aud")
    audiences = [audience] if isinstance(audience, str) else audience
    auth_methods = claims.get("amr")
    groups = claims.get(groups_claim)
    subject = claims.get("sub")
    if (
        claims.get("iss") != issuer
        or not isinstance(subject, str)
        or not subject.strip()
        or subject != subject.strip()
        or len(subject) > 128
        or not isinstance(audiences, list)
        or client_id not in audiences
        or any(not isinstance(item, str) for item in audiences)
        or len(set(audiences)) != len(audiences)
        or ("azp" in claims and claims.get("azp") != client_id)
        or (len(audiences) > 1 and claims.get("azp") != client_id)
        or claims.get("nonce") != nonce
        or not _integer(issued_at)
        or not _integer(expires_at)
        or issued_at > current_time + clock_skew_seconds
        or expires_at <= current_time - clock_skew_seconds
        or expires_at <= issued_at
        or expires_at - issued_at > max_lifetime_seconds
        or (not_before is not None and (
            not _integer(not_before) or not_before > current_time + clock_skew_seconds
        ))
        or not isinstance(auth_methods, list)
        or any(not isinstance(item, str) or not item for item in auth_methods)
        or not required_mfa_methods.intersection(auth_methods)
        or not isinstance(groups, list)
        or not groups
        or len(groups) > 1000
        or any(
            not isinstance(group, str)
            or not group
            or group != group.strip()
            or len(group) > 256
            for group in groups
        )
        or len(set(groups)) != len(groups)
    ):
        raise OidcTokenError("OIDC ID-token claims do not meet policy")
    auth_context = claims.get("acr")
    if auth_context is not None and (not isinstance(auth_context, str) or len(auth_context) > 512):
        raise OidcTokenError("OIDC ID-token claims do not meet policy")
    return OidcIdentity(
        issuer=issuer,
        subject=subject,
        authentication_methods=tuple(sorted(set(auth_methods))),
        authentication_context=auth_context,
        groups=tuple(sorted(groups)),
        signing_key_id=key_id,
        id_token_sha256=sha256(token.encode("ascii")).hexdigest(),
    )
