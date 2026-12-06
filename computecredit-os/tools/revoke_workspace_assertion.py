"""Record a workspace assertion revocation with a verified approval.

Input is one JSON object on stdin. Raw assertion IDs are never included in
output or logs; only their SHA-256 digest is stored and reported.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from packages.reviewer.strict_json import loads as strict_json_loads

APPROVER_BUNDLE_FORMAT = "computecredit-workspace-revocation-approvers/1"
APPROVAL_FORMAT = "computecredit-workspace-assertion-revocation-approval/1"


def _canonical_json(value: dict[str, object]) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


def approval_statement(
    *,
    jti_sha256: str,
    workspace_id: str,
    expires_at: datetime,
    revoked_by: str,
    evidence_ref: str,
    approved_by: str,
    approver_key_id: str,
) -> dict[str, object]:
    """Return the canonical field set signed by an institutional approver."""
    return {
        "format": APPROVAL_FORMAT,
        "jti_sha256": jti_sha256,
        "workspace_id": workspace_id.strip(),
        "expires_at": expires_at.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
        "revoked_by": revoked_by.strip(),
        "evidence_ref": evidence_ref,
        "approved_by": approved_by.strip(),
        "approver_key_id": approver_key_id,
    }


def validate_approver_bundle(bundle: object) -> dict[str, object]:
    if (
        not isinstance(bundle, dict)
        or set(bundle) != {"format", "keys"}
        or bundle.get("format") != APPROVER_BUNDLE_FORMAT
    ):
        raise ValueError("invalid revocation approver trust bundle")
    keys = bundle.get("keys")
    if not isinstance(keys, list) or not keys or len(keys) > 100:
        raise ValueError("invalid revocation approver trust bundle")
    seen: set[str] = set()
    active = False
    for entry in keys:
        if not isinstance(entry, dict) or set(entry) != {
            "key_id", "approver_reference", "public_key_hex", "status"
        }:
            raise ValueError("invalid revocation approver trust bundle")
        key_id, reference, public_hex, status = (
            entry.get(k)
            for k in ("key_id", "approver_reference", "public_key_hex", "status")
        )
        if not isinstance(reference, str) or not reference.strip() or len(reference) > 128:
            raise ValueError("invalid revocation approver trust bundle")
        if not isinstance(public_hex, str) or not re.fullmatch(r"[0-9a-f]{64}", public_hex):
            raise ValueError("invalid revocation approver trust bundle")
        public_bytes = bytes.fromhex(public_hex)
        expected_id = hashlib.sha256(public_bytes).hexdigest()[:16]
        if key_id != expected_id or key_id in seen or status not in {"active", "retired", "revoked"}:
            raise ValueError("invalid revocation approver trust bundle")
        seen.add(key_id)
        active = active or status == "active"
    if not active:
        raise ValueError("invalid revocation approver trust bundle")
    return bundle


def load_pinned_approver_bundle(path: Path, expected_sha256: str) -> dict[str, object]:
    raw = path.read_bytes()
    if len(raw) > 1024 * 1024 or not re.fullmatch(r"[0-9a-f]{64}", expected_sha256 or ""):
        raise ValueError("invalid revocation approver trust bundle pin")
    if hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise ValueError("revocation approver trust bundle pin mismatch")
    return validate_approver_bundle(strict_json_loads(raw.decode("utf-8")))


def prepare_record(
    payload: object,
    *,
    approver_bundle: dict[str, object],
    approver_bundle_sha256: str,
) -> dict[str, object]:
    approver_bundle = validate_approver_bundle(approver_bundle)
    required = {
        "jti", "workspace_id", "expires_at", "revoked_by", "evidence_ref",
        "approved_by", "approver_key_id", "approval_signature",
    }
    if not isinstance(payload, dict) or set(payload) != required:
        raise ValueError("invalid revocation record")
    jti = payload.get("jti")
    workspace_id = payload.get("workspace_id")
    expires_at = payload.get("expires_at")
    revoked_by = payload.get("revoked_by")
    evidence_ref = payload.get("evidence_ref")
    approved_by = payload.get("approved_by")
    approver_key_id = payload.get("approver_key_id")
    approval_signature = payload.get("approval_signature")
    if not isinstance(jti, str) or not 16 <= len(jti) <= 128:
        raise ValueError("invalid revocation record")
    if not isinstance(workspace_id, str) or not workspace_id.strip() or len(workspace_id) > 128:
        raise ValueError("invalid revocation record")
    if not isinstance(revoked_by, str) or not revoked_by.strip() or len(revoked_by) > 128:
        raise ValueError("invalid revocation record")
    if not isinstance(approved_by, str) or not approved_by.strip() or len(approved_by) > 128:
        raise ValueError("invalid revocation record")
    if approved_by.strip() == revoked_by.strip():
        raise ValueError("revocation approver and operator must be distinct")
    if not isinstance(evidence_ref, str) or not re.fullmatch(r"[A-Za-z0-9._:/-]{1,256}", evidence_ref):
        raise ValueError("invalid revocation record")
    if not isinstance(expires_at, str):
        raise ValueError("invalid revocation record")
    try:
        expiry = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("invalid revocation record") from exc
    if expiry.tzinfo is None or expiry <= datetime.now(timezone.utc):
        raise ValueError("invalid revocation record")
    jti_sha256 = hashlib.sha256(jti.encode("utf-8")).hexdigest()
    if not isinstance(approver_key_id, str) or not re.fullmatch(r"[0-9a-f]{16}", approver_key_id):
        raise ValueError("invalid revocation record")
    if not isinstance(approval_signature, str) or not re.fullmatch(r"[0-9a-f]{128}", approval_signature):
        raise ValueError("invalid revocation record")
    if not re.fullmatch(r"[0-9a-f]{64}", approver_bundle_sha256 or ""):
        raise ValueError("invalid revocation record")
    matching = [entry for entry in approver_bundle["keys"] if entry["key_id"] == approver_key_id]
    if (
        len(matching) != 1
        or matching[0]["status"] != "active"
        or matching[0]["approver_reference"] != approved_by.strip()
    ):
        raise ValueError("invalid revocation record")
    normalized_expiry = expiry.astimezone(timezone.utc)
    signed = approval_statement(
        jti_sha256=jti_sha256,
        workspace_id=workspace_id,
        expires_at=normalized_expiry,
        revoked_by=revoked_by,
        evidence_ref=evidence_ref,
        approved_by=approved_by,
        approver_key_id=approver_key_id,
    )
    try:
        Ed25519PublicKey.from_public_bytes(
            bytes.fromhex(matching[0]["public_key_hex"])
        ).verify(
            bytes.fromhex(approval_signature), _canonical_json(signed)
        )
    except (InvalidSignature, ValueError) as exc:
        raise ValueError("invalid revocation approval signature") from exc
    return {
        **signed,
        "expires_at": normalized_expiry,
        "approval_signature": bytes.fromhex(approval_signature),
        "approver_bundle_sha256": approver_bundle_sha256,
    }


async def record(payload: dict[str, object], database_url: str) -> dict[str, object]:
    engine = create_async_engine(database_url, pool_pre_ping=True)
    try:
        async with engine.begin() as connection:
            inserted = await connection.execute(
                text(
                    "INSERT INTO workspace_assertion_revocations "
                    "(jti_sha256, workspace_id, expires_at, revoked_at, revoked_by, evidence_ref, "
                    "approved_by, approver_key_id, approval_signature, approver_bundle_sha256) "
                    "VALUES (:jti_sha256, :workspace_id, :expires_at, CURRENT_TIMESTAMP, :revoked_by, :evidence_ref, "
                    ":approved_by, :approver_key_id, :approval_signature, :approver_bundle_sha256) "
                    "ON CONFLICT (jti_sha256) DO NOTHING RETURNING jti_sha256"
                ),
                payload,
            )
            outcome = "recorded" if inserted.scalar_one_or_none() else "already_recorded"
            existing = await connection.execute(
                text(
                    "SELECT workspace_id, expires_at, approved_by, approver_key_id, "
                    "approval_signature, approver_bundle_sha256 FROM workspace_assertion_revocations "
                    "WHERE jti_sha256 = :jti_sha256"
                ),
                {"jti_sha256": payload["jti_sha256"]},
            )
            row = existing.mappings().one()
            expiry = row["expires_at"]
            requested_expiry = payload["expires_at"]
            if expiry.tzinfo is None:
                expiry = expiry.replace(tzinfo=timezone.utc)
            if (
                row["workspace_id"] != payload["workspace_id"]
                or expiry != requested_expiry
                or row["approved_by"] != payload["approved_by"]
                or row["approver_key_id"] != payload["approver_key_id"]
                or row["approval_signature"] != payload["approval_signature"]
                or row["approver_bundle_sha256"] != payload["approver_bundle_sha256"]
            ):
                raise ValueError("revocation record conflicts with an existing assertion")
        return {"status": outcome, "jti_sha256": payload["jti_sha256"]}
    finally:
        await engine.dispose()


async def main() -> int:
    try:
        bundle_path = Path(os.environ.get("WORKSPACE_REVOCATION_APPROVER_BUNDLE", ""))
        bundle_pin = os.environ.get("WORKSPACE_REVOCATION_APPROVER_BUNDLE_SHA256", "")
        approver_bundle = load_pinned_approver_bundle(bundle_path, bundle_pin)
        record_data = prepare_record(
            strict_json_loads(sys.stdin.read()),
            approver_bundle=approver_bundle,
            approver_bundle_sha256=bundle_pin,
        )
        database_url = os.environ.get("WORKSPACE_REVOCATION_DATABASE_URL", "").strip()
        if not database_url.startswith("postgresql+asyncpg://"):
            raise ValueError("WORKSPACE_REVOCATION_DATABASE_URL must use PostgreSQL asyncpg")
        result = await record(record_data, database_url)
        print(json.dumps(result, sort_keys=True))
        return 0
    except Exception:
        print(json.dumps({"status": "rejected", "reason": "invalid or unavailable revocation record"}))
        return 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
