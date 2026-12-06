import base64
import json

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, padding, rsa

from apps.api.security.oidc_identity import OidcTokenError, verify_oidc_id_token


def _b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _signing_material(algorithm):
    if algorithm == "RS256":
        private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        public = private.public_key().public_numbers()
        jwk = {
            "kty": "RSA",
            "n": _b64(public.n.to_bytes((public.n.bit_length() + 7) // 8, "big")),
            "e": _b64(public.e.to_bytes((public.e.bit_length() + 7) // 8, "big")),
        }
    elif algorithm == "ES256":
        private = ec.generate_private_key(ec.SECP256R1())
        public = private.public_key().public_numbers()
        jwk = {
            "kty": "EC",
            "crv": "P-256",
            "x": _b64(public.x.to_bytes(32, "big")),
            "y": _b64(public.y.to_bytes(32, "big")),
        }
    else:
        private = ed25519.Ed25519PrivateKey.generate()
        raw = private.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw
        )
        jwk = {"kty": "OKP", "crv": "Ed25519", "x": _b64(raw)}
    jwk.update(kid="institution-key-1", use="sig", alg=algorithm)
    return private, jwk


def _token(private, algorithm, claims=None, *, header=None):
    body = {
        "iss": "https://id.example.test",
        "sub": "stable-person-123",
        "aud": "computecredit-client",
        "nonce": "login-nonce-1",
        "groups": ["staff"],
        "iat": 1000,
        "exp": 1600,
        "amr": ["pwd", "mfa"],
    }
    body.update(claims or {})
    protected = {"alg": algorithm, "kid": "institution-key-1", "typ": "JWT"}
    protected.update(header or {})
    head = _b64(json.dumps(protected, separators=(",", ":")).encode())
    payload = _b64(json.dumps(body, separators=(",", ":")).encode())
    message = f"{head}.{payload}".encode("ascii")
    if algorithm == "RS256":
        signature = private.sign(message, padding.PKCS1v15(), hashes.SHA256())
    elif algorithm == "ES256":
        from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

        der = private.sign(message, ec.ECDSA(hashes.SHA256()))
        r, s = decode_dss_signature(der)
        signature = r.to_bytes(32, "big") + s.to_bytes(32, "big")
    else:
        signature = private.sign(message)
    return f"{head}.{payload}.{_b64(signature)}"


@pytest.mark.parametrize("algorithm", ["RS256", "ES256", "EdDSA"])
def test_oidc_id_token_verifies_supported_signature_and_claim_contract(algorithm):
    private, jwk = _signing_material(algorithm)
    identity = verify_oidc_id_token(
        _token(private, algorithm, {"acr": "urn:institution:mfa"}),
        jwks={"keys": [jwk]},
        issuer="https://id.example.test",
        client_id="computecredit-client",
        nonce="login-nonce-1",
        now=1200,
    )
    assert identity.issuer == "https://id.example.test"
    assert identity.subject == "stable-person-123"
    assert identity.authentication_methods == ("mfa", "pwd")
    assert identity.authentication_context == "urn:institution:mfa"
    assert identity.signing_key_id == "institution-key-1"
    assert len(identity.id_token_sha256) == 64


@pytest.mark.parametrize(
    "claims",
    [
        {"iss": "https://attacker.example"},
        {"aud": "another-client"},
        {"nonce": "another-login"},
        {"amr": ["pwd"]},
        {"exp": 999},
        {"iat": 10000},
        {"exp": 5000},
        {"nbf": 1300},
        {"sub": " padded "},
        {"aud": ["computecredit-client", "another-client"]},
    ],
)
def test_oidc_id_token_rejects_wrong_or_weak_claims(claims):
    private, jwk = _signing_material("EdDSA")
    token = _token(private, "EdDSA", claims)
    with pytest.raises(OidcTokenError):
        verify_oidc_id_token(
            token,
            jwks={"keys": [jwk]},
            issuer="https://id.example.test",
            client_id="computecredit-client",
            nonce="login-nonce-1",
            now=1200,
        )


def test_oidc_id_token_requires_authorized_party_for_multiple_audiences():
    private, jwk = _signing_material("EdDSA")
    token = _token(private, "EdDSA", {"aud": ["computecredit-client", "other"]})
    with pytest.raises(OidcTokenError):
        verify_oidc_id_token(
            token, jwks={"keys": [jwk]}, issuer="https://id.example.test",
            client_id="computecredit-client", nonce="login-nonce-1", now=1200,
        )


def test_oidc_id_token_rejects_signature_header_and_key_ambiguity():
    private, jwk = _signing_material("EdDSA")
    valid = _token(private, "EdDSA")
    head, payload, signature = valid.split(".")
    tampered = f"{head}.{payload}.{_b64(bytes([0]) * 64)}"
    with pytest.raises(OidcTokenError):
        verify_oidc_id_token(
            tampered, jwks={"keys": [jwk]}, issuer="https://id.example.test",
            client_id="computecredit-client", nonce="login-nonce-1", now=1200,
        )
    with pytest.raises(OidcTokenError):
        verify_oidc_id_token(
            _token(private, "EdDSA", header={"crit": ["exp"]}),
            jwks={"keys": [jwk]}, issuer="https://id.example.test",
            client_id="computecredit-client", nonce="login-nonce-1", now=1200,
        )
    with pytest.raises(OidcTokenError):
        verify_oidc_id_token(
            valid, jwks={"keys": [jwk, dict(jwk)]}, issuer="https://id.example.test",
            client_id="computecredit-client", nonce="login-nonce-1", now=1200,
        )

    with pytest.raises(OidcTokenError):
        verify_oidc_id_token(
            _token(private, "EdDSA", header={"alg": "HS256"}),
            jwks={"keys": [jwk]}, issuer="https://id.example.test",
            client_id="computecredit-client", nonce="login-nonce-1", now=1200,
        )


def test_oidc_id_token_rejects_duplicate_claims_and_private_jwks_material():
    private, jwk = _signing_material("EdDSA")
    header = _b64(b'{"alg":"EdDSA","kid":"institution-key-1","typ":"JWT"}')
    payload = _b64(
        b'{"iss":"https://id.example.test","sub":"stable-person-123",'
        b'"sub":"different-person","aud":"computecredit-client",'
        b'"nonce":"login-nonce-1","iat":1000,"exp":1600,"amr":["mfa"]}'
    )
    signing_input = f"{header}.{payload}".encode("ascii")
    token = f"{header}.{payload}.{_b64(private.sign(signing_input))}"
    with pytest.raises(OidcTokenError):
        verify_oidc_id_token(
            token, jwks={"keys": [jwk]}, issuer="https://id.example.test",
            client_id="computecredit-client", nonce="login-nonce-1", now=1200,
        )
    with pytest.raises(OidcTokenError):
        verify_oidc_id_token(
            _token(private, "EdDSA"), jwks={"keys": [{**jwk, "d": "private"}]},
            issuer="https://id.example.test", client_id="computecredit-client",
            nonce="login-nonce-1", now=1200,
        )


def test_oidc_id_token_rejects_invalid_verifier_policy():
    private, jwk = _signing_material("EdDSA")
    for issuer in ("http://id.example.test", "https://", "https://id.example.test/path?x=1"):
        with pytest.raises(OidcTokenError):
            verify_oidc_id_token(
                _token(private, "EdDSA"), jwks={"keys": [jwk]},
                issuer=issuer, client_id="computecredit-client",
                nonce="login-nonce-1", now=1200,
            )
