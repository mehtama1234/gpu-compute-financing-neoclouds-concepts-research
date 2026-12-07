"""Source-scoped signatures for post-collection ABS correction evidence.

This authenticates a key-to-source association only when the trust bundle is
pinned independently. It does not establish transaction-document authority or
the truth, legal effect, or settlement of the signed claim.
"""

from __future__ import annotations

from datetime import date
import hashlib
import json
import re

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

TRUST_FORMAT = "computecredit-abs-correction-authorization-trust/1"
MANIFEST_FORMAT = "computecredit-abs-correction-authorization/1"
SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
KEY_ID_PATTERN = re.compile(r"^[0-9a-f]{16}$")


def canonical_json(value: dict) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def validate_trust_bundle(bundle: object) -> dict:
    if not isinstance(bundle, dict) or set(bundle) != {"format", "keys"} or bundle.get("format") != TRUST_FORMAT:
        raise ValueError("invalid ABS correction authorization trust bundle")
    keys = bundle.get("keys")
    if not isinstance(keys, list) or not keys or len(keys) > 100:
        raise ValueError("invalid ABS correction authorization trust bundle")
    seen = set()
    has_active = False
    for item in keys:
        required = {"key_id", "signer_reference", "source_identity", "public_key_hex", "status"}
        if not isinstance(item, dict) or set(item) != required:
            raise ValueError("invalid ABS correction authorization trust bundle")
        key_id, signer, source, public_hex, status = (item[key] for key in (
            "key_id", "signer_reference", "source_identity", "public_key_hex", "status"
        ))
        if (
            not isinstance(key_id, str) or not KEY_ID_PATTERN.fullmatch(key_id) or key_id in seen
            or not isinstance(signer, str) or not signer.strip() or len(signer) > 160
            or not isinstance(source, str) or not source.strip() or len(source) > 160
            or not isinstance(public_hex, str) or not re.fullmatch(r"[0-9a-f]{64}", public_hex)
            or hashlib.sha256(bytes.fromhex(public_hex)).hexdigest()[:16] != key_id
            or status not in {"active", "retired", "revoked"}
        ):
            raise ValueError("invalid ABS correction authorization trust bundle")
        seen.add(key_id)
        has_active |= status == "active"
    if not has_active:
        raise ValueError("ABS correction authorization trust bundle has no active key")
    return bundle


def authorization_statement(manifest: object) -> dict:
    fields = {
        "format", "evidence_classification", "pool_id", "correction_id",
        "source_identity", "evidence_sha256", "authorization_reference",
        "effective_on", "valid_until", "permitted_uses", "authorization_attestation",
    }
    if not isinstance(manifest, dict) or set(manifest) != fields or manifest.get("format") != MANIFEST_FORMAT:
        raise ValueError("invalid ABS correction authorization manifest")
    if manifest.get("evidence_classification") not in {"SYNTHETIC_SCENARIO", "REPORTED_UNVERIFIED"}:
        raise ValueError("invalid ABS correction authorization evidence classification")
    for field in ("pool_id", "correction_id", "source_identity", "authorization_reference"):
        if not isinstance(manifest.get(field), str) or not manifest[field].strip() or len(manifest[field]) > 200:
            raise ValueError(f"invalid ABS correction authorization {field}")
    if not SHA256_PATTERN.fullmatch(manifest.get("evidence_sha256", "")):
        raise ValueError("invalid ABS correction evidence digest in authorization")
    permitted = manifest.get("permitted_uses")
    if not isinstance(permitted, list) or not all(isinstance(item, str) for item in permitted):
        raise ValueError("invalid ABS correction authorization permitted uses")
    if "abs_future_cash_correction" not in permitted:
        raise ValueError("authorization does not declare ABS future-cash correction use")
    try:
        effective = date.fromisoformat(str(manifest["effective_on"]))
        expires = date.fromisoformat(str(manifest["valid_until"]))
    except (TypeError, ValueError) as exc:
        raise ValueError("invalid ABS correction authorization dates") from exc
    if expires < effective:
        raise ValueError("invalid ABS correction authorization term")
    attestation = manifest.get("authorization_attestation")
    if not isinstance(attestation, dict) or set(attestation) != {"key_id", "signer_reference", "signature"}:
        raise ValueError("invalid ABS correction authorization attestation")
    if (
        not isinstance(attestation.get("key_id"), str) or not KEY_ID_PATTERN.fullmatch(attestation["key_id"])
        or not isinstance(attestation.get("signer_reference"), str) or not attestation["signer_reference"].strip()
        or not isinstance(attestation.get("signature"), str) or not re.fullmatch(r"[0-9a-f]{128}", attestation["signature"])
    ):
        raise ValueError("invalid ABS correction authorization attestation")
    return {
        key: (sorted(permitted) if key == "permitted_uses" else effective.isoformat() if key == "effective_on" else expires.isoformat() if key == "valid_until" else manifest[key])
        for key in fields - {"authorization_attestation"}
    }


def validate_manifest_binding(
    manifest: object, *, pool_id: str, correction_id: str,
    evidence_classification: str, evidence_sha256: str,
) -> dict:
    statement = authorization_statement(manifest)
    expected = {
        "pool_id": pool_id,
        "correction_id": correction_id,
        "evidence_classification": evidence_classification,
        "evidence_sha256": evidence_sha256,
    }
    if any(statement.get(key) != value for key, value in expected.items()):
        raise ValueError("ABS correction authorization manifest binding differs")
    return statement


def verify_attestation(
    manifest: object, trust_bundle: object, *, expected_bundle_sha256: str,
    pool_id: str, correction_id: str, evidence_classification: str,
    evidence_sha256: str,
) -> dict[str, str]:
    if not SHA256_PATTERN.fullmatch(expected_bundle_sha256 or ""):
        raise ValueError("invalid ABS correction authorization trust bundle pin")
    bundle = validate_trust_bundle(trust_bundle)
    statement = validate_manifest_binding(
        manifest, pool_id=pool_id, correction_id=correction_id,
        evidence_classification=evidence_classification,
        evidence_sha256=evidence_sha256,
    )
    attestation = manifest["authorization_attestation"]
    matches = [item for item in bundle["keys"] if item["key_id"] == attestation["key_id"]]
    if (
        len(matches) != 1 or matches[0]["status"] != "active"
        or matches[0]["signer_reference"] != attestation["signer_reference"]
        or matches[0]["source_identity"] != statement["source_identity"]
    ):
        raise ValueError("ABS correction signer is not trusted for this source")
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(matches[0]["public_key_hex"])).verify(
            bytes.fromhex(attestation["signature"]), canonical_json(statement)
        )
    except (InvalidSignature, ValueError) as exc:
        raise ValueError("ABS correction authorization signature is invalid") from exc
    return {
        "signer_reference": attestation["signer_reference"],
        "key_id": attestation["key_id"],
        "trust_bundle_sha256": expected_bundle_sha256,
        "statement_sha256": hashlib.sha256(canonical_json(statement)).hexdigest(),
        "status": "AUTHORIZATION_SIGNATURE_VERIFIED; TRANSACTION_AUTHORITY_AND_ACCEPTANCE_UNVERIFIED",
    }
