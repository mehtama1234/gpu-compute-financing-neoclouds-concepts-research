"""Source-key verification for servicing repayment receipt facts.

The separately pinned public trust bundle authenticates a key/source association.
It does not establish legal authority, permission, underlying truth, or settlement.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from packages.reviewer.strict_json import loads as strict_json_loads

TRUST_FORMAT = "computecredit-servicing-receipt-trust/1"
ATTESTATION_FORMAT = "computecredit-servicing-receipt-attestation/1"
SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
KEY_ID_PATTERN = re.compile(r"^[0-9a-f]{16}$")


def canonical_json(value: dict) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def validate_trust_bundle(bundle: object) -> dict:
    if not isinstance(bundle, dict) or set(bundle) != {"format", "keys"} or bundle.get("format") != TRUST_FORMAT:
        raise ValueError("invalid servicing receipt trust bundle")
    keys = bundle.get("keys")
    if not isinstance(keys, list) or not keys or len(keys) > 100:
        raise ValueError("invalid servicing receipt trust bundle")
    seen = set()
    active = False
    for item in keys:
        if not isinstance(item, dict) or set(item) != {"key_id", "signer_reference", "source_system", "public_key_hex", "status"}:
            raise ValueError("invalid servicing receipt trust bundle")
        key_id, signer, source, public_hex, status = (item.get(k) for k in ("key_id", "signer_reference", "source_system", "public_key_hex", "status"))
        if (
            not isinstance(key_id, str) or not KEY_ID_PATTERN.fullmatch(key_id) or key_id in seen
            or not isinstance(signer, str) or not signer.strip() or len(signer) > 160
            or not isinstance(source, str) or not source.strip() or len(source) > 160
            or not isinstance(public_hex, str) or not re.fullmatch(r"[0-9a-f]{64}", public_hex)
            or hashlib.sha256(bytes.fromhex(public_hex)).hexdigest()[:16] != key_id
            or status not in {"active", "retired", "revoked"}
        ):
            raise ValueError("invalid servicing receipt trust bundle")
        seen.add(key_id)
        active |= status == "active"
    if not active:
        raise ValueError("servicing receipt trust bundle has no active key")
    return bundle


def load_pinned_trust_bundle(path: Path, expected_sha256: str) -> dict:
    raw = path.read_bytes()
    if len(raw) > 1024 * 1024 or not SHA256_PATTERN.fullmatch(expected_sha256 or ""):
        raise ValueError("invalid servicing receipt trust bundle pin")
    if hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise ValueError("servicing receipt trust bundle pin mismatch")
    return validate_trust_bundle(strict_json_loads(raw.decode("utf-8")))


def receipt_statement(value: object) -> dict:
    fields = {
        "format", "evidence_classification", "facility_reference", "posting_reference",
        "receipt_reference", "source_system", "source_authority", "amount_cents",
        "currency", "settled_at", "evidence_sha256", "attestation",
    }
    if not isinstance(value, dict) or set(value) != fields or value.get("format") != ATTESTATION_FORMAT:
        raise ValueError("invalid servicing receipt attestation fields")
    classification = value.get("evidence_classification")
    if classification not in {"PARTNER_AUTHORIZED", "INSTITUTION_AUTHORIZED", "SYNTHETIC_SCENARIO"}:
        raise ValueError("invalid servicing receipt evidence classification")
    for field in ("facility_reference", "posting_reference", "receipt_reference", "source_system", "source_authority"):
        item = value.get(field)
        if not isinstance(item, str) or not item.strip() or len(item) > 200:
            raise ValueError(f"invalid servicing receipt {field}")
    amount = value.get("amount_cents")
    if not isinstance(amount, int) or isinstance(amount, bool) or not 0 < amount <= 9_000_000_000_000_000:
        raise ValueError("invalid servicing receipt amount")
    if value.get("currency") != "USD" or not isinstance(value.get("evidence_sha256"), str) or not SHA256_PATTERN.fullmatch(value["evidence_sha256"]):
        raise ValueError("invalid servicing receipt currency or evidence digest")
    try:
        settled_at = datetime.fromisoformat(str(value["settled_at"]).replace("Z", "+00:00"))
    except (TypeError, ValueError) as exc:
        raise ValueError("invalid servicing receipt settlement timestamp") from exc
    if settled_at.tzinfo is None or settled_at.utcoffset() is None:
        raise ValueError("servicing receipt settlement timestamp requires an offset")
    att = value.get("attestation")
    if not isinstance(att, dict) or set(att) != {"key_id", "signer_reference", "signature"}:
        raise ValueError("invalid servicing receipt signature fields")
    if (
        not isinstance(att.get("key_id"), str) or not KEY_ID_PATTERN.fullmatch(att["key_id"])
        or not isinstance(att.get("signer_reference"), str) or not att["signer_reference"].strip()
        or not isinstance(att.get("signature"), str) or not re.fullmatch(r"[0-9a-f]{128}", att["signature"])
    ):
        raise ValueError("invalid servicing receipt signature fields")
    return {
        **{key: value[key] for key in fields if key != "attestation"},
        "settled_at": settled_at.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
        "attestation": att,
    }


def verify_attestation(value: object, trust_bundle: object, *, expected_bundle_sha256: str, expected: dict) -> dict:
    bundle = validate_trust_bundle(trust_bundle)
    if not SHA256_PATTERN.fullmatch(expected_bundle_sha256 or ""):
        raise ValueError("invalid servicing receipt trust bundle pin")
    statement = receipt_statement(value)
    bindings = {key: statement.get(key) for key in expected}
    if bindings != expected:
        raise ValueError("servicing receipt attestation binding differs from posting or receipt review")
    att = statement["attestation"]
    matches = [key for key in bundle["keys"] if key["key_id"] == att["key_id"]]
    if (
        len(matches) != 1 or matches[0]["status"] != "active"
        or matches[0]["signer_reference"] != att["signer_reference"]
        or matches[0]["source_system"] != statement["source_system"]
    ):
        raise ValueError("servicing receipt signer is not trusted for this source")
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(matches[0]["public_key_hex"])).verify(
            bytes.fromhex(att["signature"]), canonical_json({k: v for k, v in statement.items() if k != "attestation"})
        )
    except (InvalidSignature, ValueError) as exc:
        raise ValueError("servicing receipt source signature is invalid") from exc
    status = (
        "SYNTHETIC_SOURCE_SIGNATURE_VERIFIED; NO EXTERNAL AUTHORITY OR SETTLEMENT ESTABLISHED"
        if statement["evidence_classification"] == "SYNTHETIC_SCENARIO"
        else "SOURCE_SIGNATURE_VERIFIED; SOURCE AUTHORITY AND CASH SETTLEMENT NOT ESTABLISHED"
    )
    return {
        "status": status,
        "source_system": statement["source_system"],
        "signer_reference": att["signer_reference"],
        "trust_bundle_sha256": expected_bundle_sha256,
        "statement_sha256": hashlib.sha256(canonical_json({k: v for k, v in statement.items() if k != "attestation"})).hexdigest(),
    }
