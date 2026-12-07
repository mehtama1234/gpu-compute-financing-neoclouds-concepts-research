"""Trust-pinned signatures for structured oracle data-rights claims.

A verified signature proves key control over a claim, not that the signer had
legal authority or that the referenced instrument has the claimed meaning.
"""

from __future__ import annotations

from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import re

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from packages.reviewer.strict_json import loads as strict_json_loads

TRUST_FORMAT = "computecredit-oracle-permission-trust/1"
STATEMENT_FORMAT = "computecredit-oracle-permission-attestation/1"
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_KEY_ID = re.compile(r"^[0-9a-f]{16}$")
_SIGNATURE = re.compile(r"^[0-9a-f]{128}$")
_REQUIRED_USES = {"retain", "anonymize", "index", "credit_decision"}


def _canonical(value: dict) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def permission_statement(permission: object) -> dict:
    """Return canonical claim fields signed by a permission grantor key."""
    if hasattr(permission, "model_dump"):
        permission = permission.model_dump(mode="json", exclude_unset=True)
    if not isinstance(permission, dict):
        raise ValueError("oracle permission claim must be an object")
    fields = {
        "grantor",
        "permission_reference",
        "permission_sha256",
        "covers_evidence_sha256",
        "allowed_uses",
        "effective_on",
        "expires_on",
    }
    if not fields <= set(permission):
        raise ValueError("oracle permission claim is incomplete")
    uses = permission["allowed_uses"]
    if (
        not isinstance(uses, list)
        or any(not isinstance(item, str) for item in uses)
        or len(set(uses)) != len(uses)
        or not _REQUIRED_USES.issubset(uses)
        or not set(uses).issubset(_REQUIRED_USES)
    ):
        raise ValueError("oracle permission claim has invalid allowed uses")
    for field in ("permission_sha256", "covers_evidence_sha256"):
        if not isinstance(permission[field], str) or not _SHA256.fullmatch(permission[field]):
            raise ValueError("oracle permission claim has an invalid digest")
    limits = {"grantor": 128, "permission_reference": 500}
    for field, maximum in limits.items():
        value = permission[field]
        if (
            not isinstance(value, str)
            or not value.strip()
            or len(value) > maximum
            or value != value.strip()
            or any(ord(char) < 32 or ord(char) == 127 for char in value)
        ):
            raise ValueError("oracle permission claim has an invalid reference")
    parsed_dates = []
    for field in ("effective_on", "expires_on"):
        if not isinstance(permission[field], str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", permission[field]):
            raise ValueError("oracle permission claim has an invalid date")
        try:
            parsed_dates.append(date.fromisoformat(permission[field]))
        except ValueError as exc:
            raise ValueError("oracle permission claim has an invalid date") from exc
    if parsed_dates[0] > parsed_dates[1]:
        raise ValueError("oracle permission claim period is reversed")
    return {
        "format": STATEMENT_FORMAT,
        "grantor": permission["grantor"],
        "permission_reference": permission["permission_reference"],
        "permission_sha256": permission["permission_sha256"],
        "covers_evidence_sha256": permission["covers_evidence_sha256"],
        "allowed_uses": sorted(uses),
        "effective_on": permission["effective_on"],
        "expires_on": permission["expires_on"],
    }


def canonical_permission_bytes(permission: object) -> bytes:
    return _canonical(permission_statement(permission))


def validate_trust_bundle(bundle: object) -> dict:
    if not isinstance(bundle, dict) or set(bundle) != {"format", "keys"} or bundle.get("format") != TRUST_FORMAT:
        raise ValueError("invalid oracle permission trust bundle")
    keys = bundle["keys"]
    if not isinstance(keys, list) or not keys or len(keys) > 100:
        raise ValueError("invalid oracle permission trust bundle")
    seen = set()
    has_active = False
    for item in keys:
        if not isinstance(item, dict) or set(item) != {
            "key_id", "grantor_reference", "public_key_hex", "status"
        }:
            raise ValueError("invalid oracle permission trust bundle")
        key_id = item["key_id"]
        grantor = item["grantor_reference"]
        public_hex = item["public_key_hex"]
        status = item["status"]
        if (
            not isinstance(key_id, str) or not _KEY_ID.fullmatch(key_id) or key_id in seen
            or not isinstance(grantor, str) or not grantor.strip() or len(grantor) > 128
            or grantor != grantor.strip()
            or any(ord(char) < 32 or ord(char) == 127 for char in grantor)
            or not isinstance(public_hex, str) or not re.fullmatch(r"[0-9a-f]{64}", public_hex)
            or status not in {"active", "retired", "revoked"}
        ):
            raise ValueError("invalid oracle permission trust bundle")
        if sha256(bytes.fromhex(public_hex)).hexdigest()[:16] != key_id:
            raise ValueError("invalid oracle permission trust bundle")
        seen.add(key_id)
        has_active = has_active or status == "active"
    if not has_active:
        raise ValueError("oracle permission trust bundle has no active key")
    return bundle


def load_pinned_trust_bundle(path: Path, expected_sha256: str) -> tuple[dict, str]:
    raw = path.read_bytes()
    if len(raw) > 1024 * 1024 or not isinstance(expected_sha256, str) or not _SHA256.fullmatch(expected_sha256):
        raise ValueError("invalid oracle permission trust bundle pin")
    actual = sha256(raw).hexdigest()
    if actual != expected_sha256:
        raise ValueError("oracle permission trust bundle pin mismatch")
    bundle = validate_trust_bundle(strict_json_loads(raw.decode("utf-8")))
    return bundle, actual


def verify_permission_attestation(
    permission: object, trust_bundle: object, *, expected_bundle_sha256: str
) -> dict[str, str]:
    bundle = validate_trust_bundle(trust_bundle)
    if not isinstance(expected_bundle_sha256, str) or not _SHA256.fullmatch(expected_bundle_sha256):
        raise ValueError("invalid oracle permission trust bundle pin")
    if hasattr(permission, "model_dump"):
        permission = permission.model_dump(mode="json", exclude_unset=True)
    if not isinstance(permission, dict):
        raise ValueError("oracle permission claim must be an object")
    attestation = permission.get("attestation")
    if not isinstance(attestation, dict) or set(attestation) != {
        "key_id", "signer_reference", "signature"
    }:
        raise ValueError("oracle permission claim lacks a signature attestation")
    key_id, signer, signature = (
        attestation.get("key_id"), attestation.get("signer_reference"), attestation.get("signature")
    )
    if (
        not isinstance(key_id, str) or not _KEY_ID.fullmatch(key_id)
        or not isinstance(signer, str) or not signer.strip()
        or not isinstance(signature, str) or not _SIGNATURE.fullmatch(signature)
    ):
        raise ValueError("oracle permission signature attestation is malformed")
    matches = [item for item in bundle["keys"] if item["key_id"] == key_id]
    if (
        len(matches) != 1 or matches[0]["status"] not in {"active", "retired"}
        or matches[0]["grantor_reference"] != permission.get("grantor")
        or signer != permission.get("grantor")
    ):
        raise ValueError("oracle permission signer is not trusted for this grantor")
    message = canonical_permission_bytes(permission)
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(matches[0]["public_key_hex"])).verify(
            bytes.fromhex(signature), message
        )
    except (InvalidSignature, ValueError) as exc:
        raise ValueError("oracle permission signature is invalid") from exc
    return {
        "signer_reference": signer,
        "key_id": key_id,
        "trust_bundle_sha256": expected_bundle_sha256,
        "statement_sha256": sha256(message).hexdigest(),
    }
