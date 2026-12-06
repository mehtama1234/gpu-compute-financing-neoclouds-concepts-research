"""Verify signed, facility-scoped servicing authorization attestations."""

from __future__ import annotations

from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path
import re

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from packages.reviewer.strict_json import loads as strict_json_loads

TRUST_FORMAT = "computecredit-servicing-authorization-trust/1"
ATTESTATION_FORMAT = "computecredit-servicing-authorization-attestation/1"
SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
KEY_ID_PATTERN = re.compile(r"^[0-9a-f]{16}$")


def _canonical_json(value: dict) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


def _as_object(value):
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json", exclude_unset=True)
    return value


def validate_trust_bundle(bundle: object) -> dict:
    if (
        not isinstance(bundle, dict)
        or set(bundle) != {"format", "keys"}
        or bundle.get("format") != TRUST_FORMAT
    ):
        raise ValueError("invalid servicing authorization trust bundle")
    keys = bundle.get("keys")
    if not isinstance(keys, list) or not keys or len(keys) > 100:
        raise ValueError("invalid servicing authorization trust bundle")
    seen: set[str] = set()
    active_key = False
    for entry in keys:
        if not isinstance(entry, dict) or set(entry) != {
            "key_id",
            "signer_reference",
            "source_system",
            "public_key_hex",
            "status",
        }:
            raise ValueError("invalid servicing authorization trust bundle")
        key_id = entry["key_id"]
        signer = entry["signer_reference"]
        source = entry["source_system"]
        public_hex = entry["public_key_hex"]
        status = entry["status"]
        if (
            not isinstance(key_id, str)
            or not KEY_ID_PATTERN.fullmatch(key_id)
            or key_id in seen
            or not isinstance(signer, str)
            or not signer.strip()
            or len(signer) > 160
            or not isinstance(source, str)
            or not source.strip()
            or len(source) > 160
            or not isinstance(public_hex, str)
            or not re.fullmatch(r"[0-9a-f]{64}", public_hex)
            or status not in {"active", "retired", "revoked"}
        ):
            raise ValueError("invalid servicing authorization trust bundle")
        public_key = bytes.fromhex(public_hex)
        if hashlib.sha256(public_key).hexdigest()[:16] != key_id:
            raise ValueError("invalid servicing authorization trust bundle")
        seen.add(key_id)
        active_key = active_key or status == "active"
    if not active_key:
        raise ValueError("invalid servicing authorization trust bundle")
    return bundle


def load_pinned_trust_bundle(path: Path, expected_sha256: str) -> dict:
    raw = path.read_bytes()
    if len(raw) > 1024 * 1024 or not SHA256_PATTERN.fullmatch(expected_sha256 or ""):
        raise ValueError("invalid servicing authorization trust bundle pin")
    if hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise ValueError("servicing authorization trust bundle pin mismatch")
    return validate_trust_bundle(strict_json_loads(raw.decode("utf-8")))


def authorization_statement(manifest: object) -> dict:
    manifest = _as_object(manifest)
    if not isinstance(manifest, dict):
        raise ValueError("invalid servicing authorization manifest")
    claims = _as_object(manifest.get("authorization_claims"))
    if not isinstance(claims, dict):
        raise ValueError("invalid servicing authorization claims")
    required = {
        "authorization_reference",
        "authorization_sha256",
        "facility_reference",
        "source_system",
        "source_snapshot_sha256",
        "snapshot_at",
        "statement_reference",
        "period_start",
        "period_end",
        "statement_csv_sha256",
        "authorization_claims",
    }
    if not required <= set(manifest):
        raise ValueError("incomplete servicing authorization manifest")
    uses = claims.get("permitted_uses")
    if not isinstance(uses, list):
        raise ValueError("invalid servicing authorization uses")
    try:
        snapshot = datetime.fromisoformat(
            str(manifest["snapshot_at"]).replace("Z", "+00:00")
        )
        if snapshot.tzinfo is None or snapshot.utcoffset() is None:
            raise ValueError("servicing snapshot timestamp requires an offset")
        effective_on = date.fromisoformat(str(claims["effective_on"]))
        valid_until = date.fromisoformat(str(claims["valid_until"]))
        period_start = date.fromisoformat(str(manifest["period_start"]))
        period_end = date.fromisoformat(str(manifest["period_end"]))
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("invalid servicing authorization dates") from exc
    hashes = (
        manifest["authorization_sha256"],
        manifest["source_snapshot_sha256"],
        manifest["statement_csv_sha256"],
    )
    if any(not isinstance(value, str) or not SHA256_PATTERN.fullmatch(value) for value in hashes):
        raise ValueError("invalid servicing authorization digest")
    claim_fields = {
        "authorization_reference",
        "grantor_reference",
        "recipient_reference",
        "facility_reference",
        "source_system",
        "effective_on",
        "valid_until",
        "permitted_uses",
    }
    if set(claims) != claim_fields:
        raise ValueError("invalid servicing authorization claim fields")
    return {
        "format": ATTESTATION_FORMAT,
        "authorization_reference": manifest["authorization_reference"],
        "authorization_sha256": manifest["authorization_sha256"],
        "facility_reference": manifest["facility_reference"],
        "source_system": manifest["source_system"],
        "source_snapshot_sha256": manifest["source_snapshot_sha256"],
        "snapshot_at": snapshot.astimezone(timezone.utc).isoformat().replace(
            "+00:00", "Z"
        ),
        "statement_reference": manifest["statement_reference"],
        "period_start": period_start.isoformat(),
        "period_end": period_end.isoformat(),
        "statement_csv_sha256": manifest["statement_csv_sha256"],
        "authorization_claims": {
            **claims,
            "effective_on": effective_on.isoformat(),
            "valid_until": valid_until.isoformat(),
            "permitted_uses": sorted(uses),
        },
    }


def canonical_authorization_bytes(manifest: object) -> bytes:
    """Return the exact UTF-8 message bytes a partner signer must attest."""
    return _canonical_json(authorization_statement(manifest))


def verify_attestation(
    manifest: object, trust_bundle: object, *, expected_bundle_sha256: str
) -> dict[str, str]:
    bundle = validate_trust_bundle(trust_bundle)
    if not SHA256_PATTERN.fullmatch(expected_bundle_sha256 or ""):
        raise ValueError("invalid servicing authorization trust bundle pin")
    manifest = _as_object(manifest)
    if not isinstance(manifest, dict):
        raise ValueError("invalid servicing authorization manifest")
    attestation = manifest.get("authorization_attestation")
    if not isinstance(attestation, dict) or set(attestation) != {
        "key_id",
        "signer_reference",
        "signature",
    }:
        raise ValueError("invalid servicing authorization attestation")
    key_id = attestation.get("key_id")
    signer = attestation.get("signer_reference")
    signature_hex = attestation.get("signature")
    if (
        not isinstance(key_id, str)
        or not KEY_ID_PATTERN.fullmatch(key_id)
        or not isinstance(signer, str)
        or not signer.strip()
        or not isinstance(signature_hex, str)
        or not re.fullmatch(r"[0-9a-f]{128}", signature_hex)
    ):
        raise ValueError("invalid servicing authorization attestation")
    matches = [entry for entry in bundle["keys"] if entry["key_id"] == key_id]
    if (
        len(matches) != 1
        or matches[0]["status"] != "active"
        or matches[0]["signer_reference"] != signer
        or matches[0]["source_system"] != manifest.get("source_system")
    ):
        raise ValueError("servicing authorization signer is not trusted for this source")
    try:
        Ed25519PublicKey.from_public_bytes(
            bytes.fromhex(matches[0]["public_key_hex"])
        ).verify(bytes.fromhex(signature_hex), canonical_authorization_bytes(manifest))
    except (InvalidSignature, ValueError) as exc:
        raise ValueError("servicing authorization signature is invalid") from exc
    return {
        "signer_reference": signer,
        "key_id": key_id,
        "trust_bundle_sha256": expected_bundle_sha256,
        "statement_sha256": hashlib.sha256(canonical_authorization_bytes(manifest)).hexdigest(),
    }
