"""Record a workspace assertion revocation from an authorized operator feed.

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

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from packages.reviewer.strict_json import loads as strict_json_loads


def prepare_record(payload: object) -> dict[str, object]:
    required = {"jti", "workspace_id", "expires_at", "revoked_by", "evidence_ref"}
    if not isinstance(payload, dict) or set(payload) != required:
        raise ValueError("invalid revocation record")
    jti = payload.get("jti")
    workspace_id = payload.get("workspace_id")
    expires_at = payload.get("expires_at")
    revoked_by = payload.get("revoked_by")
    evidence_ref = payload.get("evidence_ref")
    if not isinstance(jti, str) or not 16 <= len(jti) <= 128:
        raise ValueError("invalid revocation record")
    if not isinstance(workspace_id, str) or not workspace_id.strip() or len(workspace_id) > 128:
        raise ValueError("invalid revocation record")
    if not isinstance(revoked_by, str) or not revoked_by.strip() or len(revoked_by) > 128:
        raise ValueError("invalid revocation record")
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
    return {
        "jti_sha256": hashlib.sha256(jti.encode("utf-8")).hexdigest(),
        "workspace_id": workspace_id.strip(),
        "expires_at": expiry.astimezone(timezone.utc),
        "revoked_by": revoked_by.strip(),
        "evidence_ref": evidence_ref,
    }


async def record(payload: dict[str, object], database_url: str) -> dict[str, object]:
    engine = create_async_engine(database_url, pool_pre_ping=True)
    try:
        async with engine.begin() as connection:
            inserted = await connection.execute(
                text(
                    "INSERT INTO workspace_assertion_revocations "
                    "(jti_sha256, workspace_id, expires_at, revoked_at, revoked_by, evidence_ref) "
                    "VALUES (:jti_sha256, :workspace_id, :expires_at, CURRENT_TIMESTAMP, :revoked_by, :evidence_ref) "
                    "ON CONFLICT (jti_sha256) DO NOTHING RETURNING jti_sha256"
                ),
                payload,
            )
            outcome = "recorded" if inserted.scalar_one_or_none() else "already_recorded"
            existing = await connection.execute(
                text(
                    "SELECT workspace_id, expires_at FROM workspace_assertion_revocations "
                    "WHERE jti_sha256 = :jti_sha256"
                ),
                {"jti_sha256": payload["jti_sha256"]},
            )
            row = existing.mappings().one()
            expiry = row["expires_at"]
            requested_expiry = payload["expires_at"]
            if expiry.tzinfo is None:
                expiry = expiry.replace(tzinfo=timezone.utc)
            if row["workspace_id"] != payload["workspace_id"] or expiry != requested_expiry:
                raise ValueError("revocation record conflicts with an existing assertion")
        return {"status": outcome, "jti_sha256": payload["jti_sha256"]}
    finally:
        await engine.dispose()


async def main() -> int:
    try:
        record_data = prepare_record(strict_json_loads(sys.stdin.read()))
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
