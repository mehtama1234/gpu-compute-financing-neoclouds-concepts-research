"""Verify a signed external custody or disposition action statement.

A valid signature binds a configured provider key to the supplied statement.
It does not establish provider identity, policy authority, trusted time, storage
truth, completeness, or institutional acceptance.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import re

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from packages.reviewer.strict_json import loads as strict_json_loads

TRUST_FORMAT = "computecredit-retention-action-trust/1"
STATEMENT_FORMAT = "computecredit-retention-action-attestation/1"
HEX_64 = re.compile(r"^[0-9a-f]{64}$")
KEY_ID = re.compile(r"^[0-9a-f]{16}$")
REF = re.compile(r"^(?:ref|synthetic):[A-Za-z0-9._:/-]{1,180}$")
MAX_BYTES = 1024 * 1024


def canonical_json(value: dict) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def digest(value: dict) -> str:
    return hashlib.sha256(canonical_json(value)).hexdigest()


def validate_trust_bundle(value: object) -> dict:
    if not isinstance(value, dict) or set(value) != {"format", "keys"} or value.get("format") != TRUST_FORMAT:
        raise ValueError("invalid retention action trust bundle")
    keys = value.get("keys")
    if not isinstance(keys, list) or not keys or len(keys) > 100:
        raise ValueError("invalid retention action trust bundle")
    seen: set[str] = set()
    has_active = False
    for item in keys:
        fields = {"key_id", "signer_reference", "provider_reference", "public_key_hex", "status"}
        if not isinstance(item, dict) or set(item) != fields:
            raise ValueError("invalid retention action trust bundle key")
        key_id, signer, provider, public_hex, status = (item[k] for k in (
            "key_id", "signer_reference", "provider_reference", "public_key_hex", "status"
        ))
        if (
            not isinstance(key_id, str) or not KEY_ID.fullmatch(key_id) or key_id in seen
            or not isinstance(signer, str) or not REF.fullmatch(signer)
            or not isinstance(provider, str) or not REF.fullmatch(provider)
            or not isinstance(public_hex, str) or not HEX_64.fullmatch(public_hex)
            or hashlib.sha256(bytes.fromhex(public_hex)).hexdigest()[:16] != key_id
            or status not in {"active", "retired", "revoked"}
        ):
            raise ValueError("invalid retention action trust bundle key")
        seen.add(key_id)
        has_active |= status == "active"
    if not has_active:
        raise ValueError("retention action trust bundle has no active key")
    return value


def parse_statement(value: object) -> tuple[dict, dict]:
    statement_fields = {
        "format", "evidence_classification", "action", "institution_ref", "deployment_ref",
        "inventory_ref", "artifact_sha256", "copy_disposition_sha256", "action_ref",
        "provider_ref", "method_ref", "actor_ref", "observer_ref", "acted_at", "observed_at",
    }
    if not isinstance(value, dict) or set(value) != statement_fields | {"attestation"}:
        raise ValueError("invalid retention action attestation fields")
    if value.get("format") != STATEMENT_FORMAT:
        raise ValueError("unsupported retention action attestation format")
    if value.get("evidence_classification") not in {"SYNTHETIC_SCENARIO", "PARTNER_AUTHORIZED", "INSTITUTION_AUTHORIZED"}:
        raise ValueError("invalid retention action evidence classification")
    if value.get("action") not in {"copy_custody", "legal_hold_custody", "delete", "minimize"}:
        raise ValueError("invalid retention action")
    for name in ("institution_ref", "deployment_ref", "inventory_ref", "action_ref", "provider_ref", "method_ref", "actor_ref", "observer_ref"):
        item = value.get(name)
        if not isinstance(item, str) or not REF.fullmatch(item):
            raise ValueError(f"invalid retention action {name}")
    for name in ("artifact_sha256", "copy_disposition_sha256"):
        if not isinstance(value.get(name), str) or not HEX_64.fullmatch(value[name]):
            raise ValueError(f"invalid retention action {name}")
    if value["actor_ref"] == value["observer_ref"]:
        raise ValueError("retention action actor and independent observer must differ")
    times = {}
    for name in ("acted_at", "observed_at"):
        try:
            item = datetime.fromisoformat(str(value[name]).replace("Z", "+00:00"))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"invalid retention action {name}") from exc
        if item.tzinfo is None or item.utcoffset() is None:
            raise ValueError(f"retention action {name} requires a timezone")
        times[name] = item.astimezone(timezone.utc)
    if times["observed_at"] < times["acted_at"]:
        raise ValueError("retention action cannot be independently observed before it occurred")
    attestation = value.get("attestation")
    if not isinstance(attestation, dict) or set(attestation) != {"key_id", "signer_reference", "signature"}:
        raise ValueError("invalid retention action signature fields")
    if (
        not isinstance(attestation.get("key_id"), str) or not KEY_ID.fullmatch(attestation["key_id"])
        or not isinstance(attestation.get("signer_reference"), str) or not REF.fullmatch(attestation["signer_reference"])
        or not isinstance(attestation.get("signature"), str) or not re.fullmatch(r"[0-9a-f]{128}", attestation["signature"])
    ):
        raise ValueError("invalid retention action signature fields")
    body = {key: value[key] for key in statement_fields}
    return body, attestation


def verify_attestation(
    statement_value: object,
    trust_bundle_raw: bytes,
    *,
    expected: dict,
    expected_trust_bundle_sha256: str,
) -> dict:
    if (
        not isinstance(trust_bundle_raw, bytes)
        or len(trust_bundle_raw) > MAX_BYTES
        or not isinstance(expected_trust_bundle_sha256, str)
        or not HEX_64.fullmatch(expected_trust_bundle_sha256)
        or hashlib.sha256(trust_bundle_raw).hexdigest() != expected_trust_bundle_sha256
    ):
        raise ValueError("retention action trust bundle digest pin is required")
    bundle = validate_trust_bundle(strict_json_loads(trust_bundle_raw.decode("utf-8")))
    body, attestation = parse_statement(statement_value)
    for name, wanted in expected.items():
        if body.get(name) != wanted:
            raise ValueError(f"retention action {name} differs from reviewed custody record")
    matches = [item for item in bundle["keys"] if item["key_id"] == attestation["key_id"]]
    if len(matches) != 1:
        raise ValueError("retention action signing key is not in pinned trust bundle")
    key = matches[0]
    if (
        key["status"] != "active"
        or key["signer_reference"] != attestation["signer_reference"]
        or key["provider_reference"] != body["provider_ref"]
    ):
        raise ValueError("retention action signing key is not active for this provider")
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(key["public_key_hex"])).verify(
            bytes.fromhex(attestation["signature"]), canonical_json(body)
        )
    except (InvalidSignature, ValueError) as exc:
        raise ValueError("retention action signature is invalid") from exc
    return {
        "status": "SYNTHETIC_PROVIDER_STATEMENT_SIGNATURE_VERIFIED" if body["evidence_classification"] == "SYNTHETIC_SCENARIO" else "PROVIDER_STATEMENT_SIGNATURE_VERIFIED",
        "evidence_classification": body["evidence_classification"],
        "action": body["action"],
        "provider_ref": body["provider_ref"],
        "signer_reference": attestation["signer_reference"],
        "signing_key_id": attestation["key_id"],
        "signing_key_status": key["status"],
        "trust_bundle_sha256": expected_trust_bundle_sha256,
        "statement_sha256": digest(body),
        "acted_at_asserted": body["acted_at"],
        "observed_at_asserted": body["observed_at"],
        "scope": "PINNED_KEY_SIGNATURE_AND_DECLARED_BINDINGS_VERIFIED; PROVIDER_IDENTITY_STORAGE_TRUTH_POLICY_AUTHORITY_TRUSTED_TIME_AND_INSTITUTIONAL_ACCEPTANCE_NOT_ESTABLISHED",
    }


def load_statement(raw: bytes):
    if not isinstance(raw, bytes):
        raise ValueError("retention action statement must be supplied as bytes")
    if len(raw) > MAX_BYTES:
        raise ValueError("retention action statement exceeds size limit")
    return strict_json_loads(raw.decode("utf-8"))
