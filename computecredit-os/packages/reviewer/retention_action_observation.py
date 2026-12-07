"""Verify an institution-signed observation of a provider custody statement.

A valid signature binds a pinned institutional key to the observation bytes.
It does not establish key-to-person assignment, institutional authority,
trusted time, storage truth, or legal effect.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import re

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from packages.reviewer.strict_json import loads as strict_json_loads

TRUST_FORMAT = "computecredit-institution-custody-observation-trust/1"
STATEMENT_FORMAT = "computecredit-institution-custody-observation/1"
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
        raise ValueError("invalid institution custody observation trust bundle")
    keys = value.get("keys")
    if not isinstance(keys, list) or not keys or len(keys) > 100:
        raise ValueError("invalid institution custody observation trust bundle")
    seen: set[str] = set()
    has_active = False
    for item in keys:
        fields = {"key_id", "signer_reference", "institution_reference", "public_key_hex", "status"}
        if not isinstance(item, dict) or set(item) != fields:
            raise ValueError("invalid institution custody observation trust key")
        key_id, signer, institution, public_hex, status = (item[k] for k in (
            "key_id", "signer_reference", "institution_reference", "public_key_hex", "status"
        ))
        if (
            not isinstance(key_id, str) or not KEY_ID.fullmatch(key_id) or key_id in seen
            or not isinstance(signer, str) or not REF.fullmatch(signer)
            or not isinstance(institution, str) or not REF.fullmatch(institution)
            or not isinstance(public_hex, str) or not HEX_64.fullmatch(public_hex)
            or hashlib.sha256(bytes.fromhex(public_hex)).hexdigest()[:16] != key_id
            or status not in {"active", "retired", "revoked"}
        ):
            raise ValueError("invalid institution custody observation trust key")
        seen.add(key_id)
        has_active |= status == "active"
    if not has_active:
        raise ValueError("institution custody observation trust bundle has no active key")
    return value


def parse_statement(value: object) -> tuple[dict, dict]:
    fields = {
        "format", "evidence_classification", "outcome", "action", "institution_ref",
        "deployment_ref", "inventory_ref", "artifact_sha256", "copy_disposition_sha256",
        "provider_ref", "provider_action_ref", "provider_attestation_file_sha256",
        "provider_statement_sha256", "observer_ref", "observation_ref", "observed_at",
        "observation_evidence_sha256",
    }
    if not isinstance(value, dict) or set(value) != fields | {"attestation"}:
        raise ValueError("invalid institution custody observation fields")
    if value.get("format") != STATEMENT_FORMAT:
        raise ValueError("unsupported institution custody observation format")
    if value.get("evidence_classification") not in {"SYNTHETIC_SCENARIO", "PARTNER_AUTHORIZED", "INSTITUTION_AUTHORIZED"}:
        raise ValueError("invalid institution custody observation evidence classification")
    if value.get("outcome") not in {"confirmed", "not_confirmed", "inconclusive"}:
        raise ValueError("invalid institution custody observation outcome")
    if value.get("action") not in {"copy_custody", "legal_hold_custody", "delete", "minimize"}:
        raise ValueError("invalid institution custody observation action")
    for name in (
        "institution_ref", "deployment_ref", "inventory_ref", "provider_ref",
        "provider_action_ref", "observer_ref", "observation_ref",
    ):
        item = value.get(name)
        if not isinstance(item, str) or not REF.fullmatch(item):
            raise ValueError(f"invalid institution custody observation {name}")
    for name in (
        "artifact_sha256", "copy_disposition_sha256", "provider_attestation_file_sha256",
        "provider_statement_sha256", "observation_evidence_sha256",
    ):
        if not isinstance(value.get(name), str) or not HEX_64.fullmatch(value[name]):
            raise ValueError(f"invalid institution custody observation {name}")
    try:
        observed_at = datetime.fromisoformat(str(value["observed_at"]).replace("Z", "+00:00"))
    except (TypeError, ValueError) as exc:
        raise ValueError("invalid institution custody observation observed_at") from exc
    if observed_at.tzinfo is None or observed_at.utcoffset() is None:
        raise ValueError("institution custody observation observed_at requires a timezone")
    attestation = value.get("attestation")
    if not isinstance(attestation, dict) or set(attestation) != {"key_id", "signer_reference", "signature"}:
        raise ValueError("invalid institution custody observation signature fields")
    if (
        not isinstance(attestation.get("key_id"), str) or not KEY_ID.fullmatch(attestation["key_id"])
        or not isinstance(attestation.get("signer_reference"), str) or not REF.fullmatch(attestation["signer_reference"])
        or not isinstance(attestation.get("signature"), str) or not re.fullmatch(r"[0-9a-f]{128}", attestation["signature"])
    ):
        raise ValueError("invalid institution custody observation signature fields")
    return {key: value[key] for key in fields}, attestation


def verify_observation(
    observation_value: object,
    trust_bundle_raw: bytes,
    *,
    expected: dict,
    expected_trust_bundle_sha256: str,
    provider_observed_at: str,
    observation_evidence_raw: bytes | None = None,
) -> dict:
    if (
        not isinstance(trust_bundle_raw, bytes)
        or len(trust_bundle_raw) > MAX_BYTES
        or not isinstance(expected_trust_bundle_sha256, str)
        or not HEX_64.fullmatch(expected_trust_bundle_sha256)
        or hashlib.sha256(trust_bundle_raw).hexdigest() != expected_trust_bundle_sha256
    ):
        raise ValueError("institution observation trust bundle digest pin is required")
    bundle = validate_trust_bundle(strict_json_loads(trust_bundle_raw.decode("utf-8")))
    body, attestation = parse_statement(observation_value)
    for name, wanted in expected.items():
        if body.get(name) != wanted:
            raise ValueError(f"institution observation {name} differs from the provider statement or reviewed copy")
    try:
        observed_at = datetime.fromisoformat(body["observed_at"].replace("Z", "+00:00")).astimezone(timezone.utc)
        provider_observed = datetime.fromisoformat(provider_observed_at.replace("Z", "+00:00")).astimezone(timezone.utc)
    except (TypeError, ValueError) as exc:
        raise ValueError("invalid custody observation chronology") from exc
    if observed_at < provider_observed:
        raise ValueError("institution observation predates the provider's declared observation")
    if observation_evidence_raw is not None:
        if not isinstance(observation_evidence_raw, bytes) or len(observation_evidence_raw) > MAX_BYTES:
            raise ValueError("institution observation evidence exceeds size limit")
        if hashlib.sha256(observation_evidence_raw).hexdigest() != body["observation_evidence_sha256"]:
            raise ValueError("institution observation evidence bytes differ from the signed digest")

    matches = [item for item in bundle["keys"] if item["key_id"] == attestation["key_id"]]
    if len(matches) != 1:
        raise ValueError("institution observation signing key is not in pinned trust bundle")
    key = matches[0]
    if (
        key["status"] != "active"
        or key["signer_reference"] != attestation["signer_reference"]
        or key["institution_reference"] != body["institution_ref"]
    ):
        raise ValueError("institution observation signing key is not active for this institution")
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(key["public_key_hex"])).verify(
            bytes.fromhex(attestation["signature"]), canonical_json(body)
        )
    except (InvalidSignature, ValueError) as exc:
        raise ValueError("institution observation signature is invalid") from exc
    classification = body["evidence_classification"]
    status = {
        "confirmed": "INSTITUTION_SIGNED_OBSERVATION_CONFIRMED",
        "not_confirmed": "INSTITUTION_SIGNED_OBSERVATION_NOT_CONFIRMED",
        "inconclusive": "INSTITUTION_SIGNED_OBSERVATION_INCONCLUSIVE",
    }[body["outcome"]]
    return {
        "status": ("SYNTHETIC_" if classification == "SYNTHETIC_SCENARIO" else "") + status,
        "evidence_classification": classification,
        "outcome": body["outcome"],
        "action": body["action"],
        "institution_ref": body["institution_ref"],
        "observer_ref": body["observer_ref"],
        "signer_reference": attestation["signer_reference"],
        "signing_key_id": attestation["key_id"],
        "signing_key_status": key["status"],
        "trust_bundle_sha256": expected_trust_bundle_sha256,
        "observation_sha256": digest(body),
        "observation_evidence_sha256": body["observation_evidence_sha256"],
        "observation_evidence_status": (
            "BYTES_MATCHED_TO_SIGNED_DIGEST" if observation_evidence_raw is not None
            else "SIGNED_DIGEST_RECORDED_BYTES_NOT_SUPPLIED"
        ),
        "observed_at_asserted": body["observed_at"],
        "scope": "PINNED_INSTITUTION_KEY_SIGNATURE_AND_PROVIDER_STATEMENT_BINDING_VERIFIED; KEY_TO_PERSON_ASSIGNMENT_INSTITUTIONAL_AUTHORITY_TRUSTED_TIME_STORAGE_TRUTH_AND_LEGAL_EFFECT_NOT_ESTABLISHED",
    }


def load_observation(raw: bytes):
    if not isinstance(raw, bytes):
        raise ValueError("institution observation must be supplied as bytes")
    if len(raw) > MAX_BYTES:
        raise ValueError("institution observation exceeds size limit")
    return strict_json_loads(raw.decode("utf-8"))
