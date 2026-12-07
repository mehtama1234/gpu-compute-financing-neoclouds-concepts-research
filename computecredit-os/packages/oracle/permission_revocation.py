"""Verify grantor-signed, scope-specific oracle permission withdrawal claims.

A valid signature proves key control over the declared withdrawal bytes. It
cannot establish the signer's legal authority or the instrument's effect.
"""

from __future__ import annotations

from datetime import date
from hashlib import sha256
import json
import re

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from packages.oracle.permission import validate_trust_bundle

FORMAT = "computecredit-oracle-permission-revocation/1"
_USES = {"retain", "anonymize", "index", "credit_decision"}
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_KEY_ID = re.compile(r"^[0-9a-f]{16}$")
_SIGNATURE = re.compile(r"^[0-9a-f]{128}$")


def _canonical(value: dict) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def revocation_statement(value: object) -> dict:
    """Validate and return the exact canonical fields covered by a signature."""
    if not isinstance(value, dict):
        raise ValueError("oracle permission revocation must be an object")
    fields = {
        "format", "grantor", "permission_sha256", "revocation_reference",
        "revoked_uses", "effective_on", "reported_signed_on",
    }
    if not fields <= set(value) or value.get("format") != FORMAT:
        raise ValueError("oracle permission revocation is incomplete or unsupported")
    for name in ("grantor", "revocation_reference"):
        text = value[name]
        limit = 128 if name == "grantor" else 500
        if (
            not isinstance(text, str) or not text.strip() or len(text) > limit
            or text != text.strip()
            or any(ord(char) < 32 or ord(char) == 127 for char in text)
        ):
            raise ValueError(f"invalid oracle permission revocation {name}")
    digest = value["permission_sha256"]
    if not isinstance(digest, str) or not _SHA256.fullmatch(digest):
        raise ValueError("invalid oracle permission digest")
    uses = value["revoked_uses"]
    if (
        not isinstance(uses, list) or not uses
        or any(not isinstance(item, str) for item in uses)
        or len(set(uses)) != len(uses) or not set(uses) <= _USES
    ):
        raise ValueError("invalid oracle permission revocation scope")
    for name in ("effective_on", "reported_signed_on"):
        raw_date = value[name]
        if not isinstance(raw_date, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw_date):
            raise ValueError(f"invalid oracle permission revocation {name}")
        try:
            date.fromisoformat(raw_date)
        except ValueError as exc:
            raise ValueError(f"invalid oracle permission revocation {name}") from exc
    return {
        "format": FORMAT,
        "grantor": value["grantor"],
        "permission_sha256": digest,
        "revocation_reference": value["revocation_reference"],
        "revoked_uses": sorted(uses),
        "effective_on": value["effective_on"],
        "reported_signed_on": value["reported_signed_on"],
    }


def canonical_revocation_bytes(value: object) -> bytes:
    return _canonical(revocation_statement(value))


def verify_permission_revocation(
    value: object, trust_bundle: object, *, expected_bundle_sha256: str
) -> dict[str, str]:
    """Check signature and grantor/key binding using a caller-pinned key bundle."""
    bundle = validate_trust_bundle(trust_bundle)
    if not isinstance(expected_bundle_sha256, str) or not _SHA256.fullmatch(expected_bundle_sha256):
        raise ValueError("invalid oracle permission trust bundle pin")
    if not isinstance(value, dict):
        raise ValueError("oracle permission revocation must be an object")
    statement = revocation_statement(value)
    attestation = value.get("attestation")
    if not isinstance(attestation, dict) or set(attestation) != {
        "key_id", "signer_reference", "signature"
    }:
        raise ValueError("oracle permission revocation lacks a signature")
    key_id, signer, signature = (
        attestation.get("key_id"), attestation.get("signer_reference"), attestation.get("signature")
    )
    if (
        not isinstance(key_id, str) or not _KEY_ID.fullmatch(key_id)
        or not isinstance(signer, str) or not signer.strip()
        or not isinstance(signature, str) or not _SIGNATURE.fullmatch(signature)
    ):
        raise ValueError("oracle permission revocation signature is malformed")
    matches = [item for item in bundle["keys"] if item["key_id"] == key_id]
    if (
        len(matches) != 1 or matches[0]["status"] not in {"active", "retired"}
        or matches[0]["grantor_reference"] != statement["grantor"]
        or signer != statement["grantor"]
    ):
        raise ValueError("oracle permission revocation signer is not trusted for this grantor")
    message = _canonical(statement)
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(matches[0]["public_key_hex"])).verify(
            bytes.fromhex(signature), message
        )
    except (InvalidSignature, ValueError) as exc:
        raise ValueError("oracle permission revocation signature is invalid") from exc
    return {
        "grantor_reference": signer,
        "key_id": key_id,
        "trust_bundle_sha256": expected_bundle_sha256,
        "statement_sha256": sha256(message).hexdigest(),
    }


def revocation_applies(
    revocation: dict, *, grantor: str, permission_sha256: str, use: str, as_of: date
) -> bool:
    """Evaluate a previously verified claim without inferring its legal effect."""
    statement = revocation_statement(revocation)
    return (
        statement["grantor"] == grantor
        and statement["permission_sha256"] == permission_sha256
        and use in statement["revoked_uses"]
        and date.fromisoformat(statement["effective_on"]) <= as_of
    )
