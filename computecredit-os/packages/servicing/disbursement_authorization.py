"""Source-scoped signatures for lender disbursement statement snapshots.

The trust bundle must be pinned through a channel independent of the manifest.
An embedded public key or unpinned bundle is never treated as source authority.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path
import re

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from packages.reviewer.strict_json import loads as strict_json_loads

TRUST_FORMAT = "computecredit-disbursement-authorization-trust/1"
MANIFEST_FORMAT = "computecredit-disbursement-authorization/1"
SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
KEY_ID_PATTERN = re.compile(r"^[0-9a-f]{16}$")


def canonical_json(value: dict) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def validate_trust_bundle(bundle: object) -> dict:
    if not isinstance(bundle, dict) or set(bundle) != {"format", "keys"} or bundle.get("format") != TRUST_FORMAT:
        raise ValueError("invalid disbursement authorization trust bundle")
    keys = bundle.get("keys")
    if not isinstance(keys, list) or not keys or len(keys) > 100:
        raise ValueError("invalid disbursement authorization trust bundle")
    seen = set()
    active = False
    for item in keys:
        if not isinstance(item, dict) or set(item) != {
            "key_id", "signer_reference", "source_system", "public_key_hex", "status"
        }:
            raise ValueError("invalid disbursement authorization trust bundle")
        key_id, signer, source, public_hex, status = (item.get(key) for key in (
            "key_id", "signer_reference", "source_system", "public_key_hex", "status"
        ))
        if (
            not isinstance(key_id, str) or not KEY_ID_PATTERN.fullmatch(key_id) or key_id in seen
            or not isinstance(signer, str) or not signer.strip() or len(signer) > 160
            or not isinstance(source, str) or not source.strip() or len(source) > 160
            or not isinstance(public_hex, str) or not re.fullmatch(r"[0-9a-f]{64}", public_hex)
            or status not in {"active", "retired", "revoked"}
            or hashlib.sha256(bytes.fromhex(public_hex)).hexdigest()[:16] != key_id
        ):
            raise ValueError("invalid disbursement authorization trust bundle")
        seen.add(key_id)
        active = active or status == "active"
    if not active:
        raise ValueError("disbursement authorization trust bundle has no active key")
    return bundle


def load_pinned_trust_bundle(path: Path, expected_sha256: str) -> dict:
    raw = path.read_bytes()
    if len(raw) > 1024 * 1024 or not SHA256_PATTERN.fullmatch(expected_sha256 or ""):
        raise ValueError("invalid disbursement authorization trust bundle pin")
    if hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise ValueError("disbursement authorization trust bundle pin mismatch")
    return validate_trust_bundle(strict_json_loads(raw.decode("utf-8")))


def authorization_statement(manifest: object) -> dict:
    if not isinstance(manifest, dict) or manifest.get("format") != MANIFEST_FORMAT:
        raise ValueError("invalid disbursement authorization manifest")
    required = {
        "format", "evidence_classification", "facility_reference", "source_system",
        "source_snapshot_sha256", "snapshot_at", "statement_reference",
        "statement_csv_sha256", "authorization_reference", "authorization_sha256",
        "authorization_claims", "authorization_attestation",
    }
    if set(manifest) != required:
        raise ValueError("invalid disbursement authorization manifest fields")
    claims = manifest.get("authorization_claims")
    claim_fields = {
        "authorization_reference", "grantor_reference", "recipient_reference",
        "facility_reference", "source_system", "effective_on", "valid_until", "permitted_uses",
    }
    if not isinstance(claims, dict) or set(claims) != claim_fields:
        raise ValueError("invalid disbursement authorization claims")
    if manifest.get("evidence_classification") not in {"PARTNER_AUTHORIZED", "INSTITUTION_AUTHORIZED"}:
        raise ValueError("disbursement authorization evidence classification is not authorized")
    for field in ("facility_reference", "source_system", "statement_reference", "authorization_reference"):
        if not isinstance(manifest.get(field), str) or not manifest[field].strip() or len(manifest[field]) > 200:
            raise ValueError(f"invalid disbursement authorization {field}")
    for field in ("source_snapshot_sha256", "statement_csv_sha256", "authorization_sha256"):
        if not isinstance(manifest.get(field), str) or not SHA256_PATTERN.fullmatch(manifest[field]):
            raise ValueError(f"invalid disbursement authorization {field}")
    if manifest["source_snapshot_sha256"] != manifest["statement_csv_sha256"]:
        raise ValueError("disbursement source snapshot and statement digests differ")
    if claims.get("authorization_reference") != manifest["authorization_reference"]:
        raise ValueError("disbursement authorization reference binding differs")
    for field in ("facility_reference", "source_system"):
        if claims.get(field) != manifest[field]:
            raise ValueError(f"disbursement authorization {field} binding differs")
    permitted = claims.get("permitted_uses")
    if not isinstance(permitted, list) or not all(isinstance(item, str) for item in permitted):
        raise ValueError("invalid disbursement authorization permitted uses")
    if "draw_disbursement_reconciliation" not in permitted:
        raise ValueError("authorization does not permit draw disbursement reconciliation")
    try:
        snapshot = datetime.fromisoformat(str(manifest["snapshot_at"]).replace("Z", "+00:00"))
        if snapshot.tzinfo is None or snapshot.utcoffset() is None:
            raise ValueError("snapshot timestamp requires an offset")
        effective_on = date.fromisoformat(str(claims["effective_on"]))
        valid_until = date.fromisoformat(str(claims["valid_until"]))
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("invalid disbursement authorization dates") from exc
    if valid_until < effective_on:
        raise ValueError("invalid authorization term")
    if not effective_on <= snapshot.date() <= valid_until:
        raise ValueError("snapshot is outside the authorized term")
    for field in ("grantor_reference", "recipient_reference"):
        if not isinstance(claims.get(field), str) or not claims[field].strip() or len(claims[field]) > 200:
            raise ValueError("invalid disbursement authorization party")
    attestation = manifest.get("authorization_attestation")
    if not isinstance(attestation, dict) or set(attestation) != {"key_id", "signer_reference", "signature"}:
        raise ValueError("invalid disbursement authorization attestation")
    if (
        not isinstance(attestation["key_id"], str) or not KEY_ID_PATTERN.fullmatch(attestation["key_id"])
        or not isinstance(attestation["signer_reference"], str) or not attestation["signer_reference"].strip()
        or not isinstance(attestation["signature"], str) or not re.fullmatch(r"[0-9a-f]{128}", attestation["signature"])
    ):
        raise ValueError("invalid disbursement authorization attestation")
    return {
        **{key: manifest[key] for key in required if key not in {"authorization_attestation"}},
        "snapshot_at": snapshot.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
        "authorization_claims": {
            **claims,
            "effective_on": effective_on.isoformat(),
            "valid_until": valid_until.isoformat(),
            "permitted_uses": sorted(permitted),
        },
    }


def verify_attestation(
    manifest: object,
    trust_bundle: object,
    *,
    expected_bundle_sha256: str,
    facility_reference: str,
    source_system: str,
    statement_reference: str,
    statement_csv_sha256: str,
) -> dict[str, str]:
    bundle = validate_trust_bundle(trust_bundle)
    if not SHA256_PATTERN.fullmatch(expected_bundle_sha256 or ""):
        raise ValueError("invalid disbursement authorization trust bundle pin")
    statement = authorization_statement(manifest)
    bindings = {
        "facility_reference": facility_reference,
        "source_system": source_system,
        "statement_reference": statement_reference,
        "statement_csv_sha256": statement_csv_sha256,
        "source_snapshot_sha256": statement_csv_sha256,
    }
    if any(statement.get(key) != value for key, value in bindings.items()):
        raise ValueError("disbursement authorization statement binding differs")
    attestation = manifest["authorization_attestation"]
    matches = [item for item in bundle["keys"] if item["key_id"] == attestation["key_id"]]
    if (
        len(matches) != 1 or matches[0]["status"] != "active"
        or matches[0]["signer_reference"] != attestation["signer_reference"]
        or matches[0]["source_system"] != statement["source_system"]
    ):
        raise ValueError("disbursement signer is not trusted for this source")
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(matches[0]["public_key_hex"])).verify(
            bytes.fromhex(attestation["signature"]), canonical_json(statement)
        )
    except (InvalidSignature, ValueError) as exc:
        raise ValueError("disbursement authorization signature is invalid") from exc
    return {
        "signer_reference": attestation["signer_reference"],
        "key_id": attestation["key_id"],
        "trust_bundle_sha256": expected_bundle_sha256,
        "statement_sha256": hashlib.sha256(canonical_json(statement)).hexdigest(),
        "status": "AUTHORIZATION_SIGNATURE_VERIFIED; SOURCE_AUTHORITY_AND_SETTLEMENT_UNVERIFIED",
    }
