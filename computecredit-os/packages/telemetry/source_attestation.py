"""Pinned source signatures for telemetry observations.

These signatures bind bytes to a configured source key. They do not establish
that the key's source identity is truthful or approved by an institution.
"""

from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
import re

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from packages.reviewer.strict_json import loads as strict_json_loads

TRUST_FORMAT = "computecredit-telemetry-source-trust/1"
STATEMENT_FORMAT = "computecredit-telemetry-observation/2"
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_KEY_ID = re.compile(r"^[0-9a-f]{16}$")
_SIGNATURE = re.compile(r"^[0-9a-f]{128}$")
_READING_FIELDS = {
    "utilization",
    "runway",
    "dscr",
    "ltv",
    "limit",
    "arrears",
    "serial_drift",
    "deferral",
}


def _canonical(value: dict) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


def observation_statement(observation: object) -> dict:
    """Normalize a source claim to the exact canonical statement it signs."""
    if hasattr(observation, "model_dump"):
        observation = observation.model_dump(mode="json", exclude_unset=True)
    if not isinstance(observation, dict):
        raise ValueError("telemetry observation must be an object")
    required = _READING_FIELDS | {
        "source_reference",
        "observed_at",
        "facility_reference",
        "source_observation_id",
    }
    if set(observation) != required:
        raise ValueError("telemetry observation fields are incomplete or unknown")
    source = observation["source_reference"]
    if (
        not isinstance(source, str)
        or not source.strip()
        or len(source) > 200
        or source != source.strip()
        or any(ord(char) < 32 or ord(char) == 127 for char in source)
    ):
        raise ValueError("telemetry source reference is invalid")
    facility = observation["facility_reference"]
    if (
        not isinstance(facility, str)
        or not facility.strip()
        or len(facility) > 200
        or facility != facility.strip()
        or any(ord(char) < 32 or ord(char) == 127 for char in facility)
    ):
        raise ValueError("telemetry facility reference is invalid")
    observation_id = observation["source_observation_id"]
    if (
        not isinstance(observation_id, str)
        or not observation_id.strip()
        or len(observation_id) > 160
        or observation_id != observation_id.strip()
        or any(ord(char) < 32 or ord(char) == 127 for char in observation_id)
    ):
        raise ValueError("telemetry source observation ID is invalid")
    timestamp = observation["observed_at"]
    try:
        parsed = datetime.fromisoformat(str(timestamp).replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("telemetry observation time is invalid") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("telemetry observation time requires an offset")
    normalized_at = (
        parsed.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    )
    numbers = {"utilization", "runway", "dscr", "ltv", "limit"}
    for field in numbers:
        value = observation[field]
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not isfinite(value)
        ):
            raise ValueError("telemetry observation contains an invalid numeric value")
    for field in _READING_FIELDS - numbers:
        if not isinstance(observation[field], bool):
            raise ValueError("telemetry observation contains an invalid flag")
    if not 0 <= observation["utilization"] <= 100 or observation["limit"] <= 0:
        raise ValueError("telemetry observation value is out of range")
    if any(observation[field] < 0 for field in ("runway", "dscr", "ltv")):
        raise ValueError("telemetry observation value is out of range")
    normalized_reading = {
        field: (float(observation[field]) if field in numbers else observation[field])
        for field in sorted(_READING_FIELDS)
    }
    return {
        "format": STATEMENT_FORMAT,
        "source_reference": source,
        "facility_reference": facility,
        "source_observation_id": observation_id,
        "observed_at": normalized_at,
        "reading": normalized_reading,
    }


def canonical_observation_bytes(observation: object) -> bytes:
    return _canonical(observation_statement(observation))


def validate_trust_bundle(bundle: object) -> dict:
    if (
        not isinstance(bundle, dict)
        or set(bundle) != {"format", "keys"}
        or bundle.get("format") != TRUST_FORMAT
    ):
        raise ValueError("invalid telemetry source trust bundle")
    keys = bundle["keys"]
    if not isinstance(keys, list) or not keys or len(keys) > 100:
        raise ValueError("invalid telemetry source trust bundle")
    seen = set()
    has_active = False
    for entry in keys:
        if not isinstance(entry, dict) or set(entry) != {
            "key_id",
            "source_reference",
            "public_key_hex",
            "status",
        }:
            raise ValueError("invalid telemetry source trust bundle")
        key_id = entry["key_id"]
        source = entry["source_reference"]
        public_hex = entry["public_key_hex"]
        status = entry["status"]
        if (
            not isinstance(key_id, str)
            or not _KEY_ID.fullmatch(key_id)
            or key_id in seen
            or not isinstance(source, str)
            or not source.strip()
            or source != source.strip()
            or len(source) > 200
            or any(ord(char) < 32 or ord(char) == 127 for char in source)
            or not isinstance(public_hex, str)
            or not re.fullmatch(r"[0-9a-f]{64}", public_hex)
            or status not in {"active", "retired", "revoked"}
        ):
            raise ValueError("invalid telemetry source trust bundle")
        public_key = bytes.fromhex(public_hex)
        if sha256(public_key).hexdigest()[:16] != key_id:
            raise ValueError("invalid telemetry source trust bundle")
        seen.add(key_id)
        has_active = has_active or status == "active"
    if not has_active:
        raise ValueError("telemetry source trust bundle has no active key")
    return bundle


def load_pinned_trust_bundle(path: Path, expected_sha256: str) -> tuple[dict, str]:
    raw = path.read_bytes()
    if (
        len(raw) > 1024 * 1024
        or not isinstance(expected_sha256, str)
        or not _SHA256.fullmatch(expected_sha256)
    ):
        raise ValueError("invalid telemetry source trust bundle pin")
    actual = sha256(raw).hexdigest()
    if actual != expected_sha256:
        raise ValueError("telemetry source trust bundle pin mismatch")
    bundle = validate_trust_bundle(strict_json_loads(raw.decode("utf-8")))
    return bundle, actual


def verify_source_attestation(
    observation: object,
    attestation: object,
    trust_bundle: object,
    *,
    expected_bundle_sha256: str,
    allow_retired: bool = False,
) -> dict[str, str]:
    bundle = validate_trust_bundle(trust_bundle)
    if not _SHA256.fullmatch(expected_bundle_sha256 or ""):
        raise ValueError("invalid telemetry source trust bundle digest")
    if not isinstance(attestation, dict) or set(attestation) != {"key_id", "signature"}:
        raise ValueError("telemetry source attestation is malformed")
    key_id, signature = attestation.get("key_id"), attestation.get("signature")
    if (
        not isinstance(key_id, str)
        or not _KEY_ID.fullmatch(key_id)
        or not isinstance(signature, str)
        or not _SIGNATURE.fullmatch(signature)
    ):
        raise ValueError("telemetry source attestation is malformed")
    statement = observation_statement(observation)
    matches = [entry for entry in bundle["keys"] if entry["key_id"] == key_id]
    permitted_statuses = {"active", "retired"} if allow_retired else {"active"}
    if (
        len(matches) != 1
        or matches[0]["status"] not in permitted_statuses
        or matches[0]["source_reference"] != statement["source_reference"]
    ):
        raise ValueError("telemetry source key is not trusted for this source")
    message = _canonical(statement)
    try:
        Ed25519PublicKey.from_public_bytes(
            bytes.fromhex(matches[0]["public_key_hex"])
        ).verify(bytes.fromhex(signature), message)
    except (InvalidSignature, ValueError) as exc:
        raise ValueError("telemetry source signature is invalid") from exc
    return {
        "source_reference": statement["source_reference"],
        "key_id": key_id,
        "key_status": matches[0]["status"],
        "trust_bundle_sha256": expected_bundle_sha256,
        "statement_sha256": sha256(message).hexdigest(),
    }
