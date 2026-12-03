"""Ed25519 cryptographic attestation & offline non-repudiation for sealed facility and ABS packages."""

from functools import lru_cache
from hashlib import sha256
import os

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    PublicFormat,
)
from fastapi import APIRouter

router = APIRouter(prefix="/attestations")


@lru_cache(maxsize=1)
def _signing_key() -> Ed25519PrivateKey:
    raw_hex = os.getenv("ATTESTATION_PRIVATE_KEY_HEX", "").strip()
    if raw_hex:
        return Ed25519PrivateKey.from_private_bytes(bytes.fromhex(raw_hex))
    return Ed25519PrivateKey.generate()


def public_key_info() -> dict:
    pub_bytes = _signing_key().public_key().public_bytes(
        encoding=Encoding.Raw, format=PublicFormat.Raw
    )
    pub_hex = pub_bytes.hex()
    return dict(
        algorithm="Ed25519",
        key_id=sha256(pub_bytes).hexdigest()[:16],
        public_key_hex=pub_hex,
    )


def sign_digest(digest_hex: str, role: str) -> dict:
    key = _signing_key()
    info = public_key_info()
    message = f"{role}:{digest_hex}".encode("utf-8")
    sig = key.sign(message)
    return dict(
        **info,
        signer_role=role,
        signed_digest=digest_hex,
        signature_hex=sig.hex(),
    )


def verify_attestation(
    digest_hex: str,
    attestation: dict,
    trusted_pubkeys: set[str] | None = None,
) -> dict:
    if attestation.get("algorithm") != "Ed25519":
        raise ValueError("Unsupported attestation algorithm")
    if attestation.get("signed_digest") != digest_hex:
        raise ValueError("Attestation digest mismatch")
    pub_hex = attestation.get("public_key_hex", "")
    if trusted_pubkeys is not None and pub_hex not in trusted_pubkeys:
        raise ValueError("Attestation public key is not in trusted key set")
    pub_bytes = bytes.fromhex(pub_hex)
    if sha256(pub_bytes).hexdigest()[:16] != attestation.get("key_id"):
        raise ValueError("Attestation key_id does not match public key")
    role = attestation.get("signer_role", "")
    message = f"{role}:{digest_hex}".encode("utf-8")
    try:
        Ed25519PublicKey.from_public_bytes(pub_bytes).verify(
            bytes.fromhex(attestation["signature_hex"]), message
        )
    except (InvalidSignature, ValueError, KeyError) as exc:
        raise ValueError("Invalid Ed25519 attestation signature") from exc
    return dict(
        verified=True,
        key_id=attestation["key_id"],
        signer_role=role,
        public_key_hex=pub_hex,
    )


@router.get("/public-keys")
def list_public_keys():
    return {"keys": [public_key_info()]}
