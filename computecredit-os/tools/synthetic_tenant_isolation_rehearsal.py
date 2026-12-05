#!/usr/bin/env python3
"""Rehearse dedicated-workspace database binding and request isolation locally.

This command uses temporary SQLite databases, synthetic Ed25519 assertions,
and a memory-only audit sink. It never accepts production configuration or
copies application records. A pass validates repository mechanics only.
"""

import argparse
import asyncio
import base64
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import secrets
import tempfile
import time

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from apps.api.db import Base
from apps.api.security import access as access_module
from apps.api.security.access import WorkspaceAccess
from apps.api.security.workspace import bind_database_to_workspace


ISSUER = "https://synthetic.identity.example.test"
KEY_ID = "synthetic-gateway-key"
WORKSPACES = {
    "alpha": "synthetic-workspace-alpha",
    "beta": "synthetic-workspace-beta",
}
DEALS = {"alpha": "synthetic-deal-alpha", "beta": "synthetic-deal-beta"}


def _b64url(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


def _assertion(private_key: Ed25519PrivateKey, *, workspace_id: str, deal_id: str) -> str:
    now = int(time.time())
    header = {"alg": "EdDSA", "typ": "JWT", "kid": KEY_ID}
    claims = {
        "iss": ISSUER,
        "aud": "computecredit-workspace",
        "sub": f"operator-{deal_id}",
        "workspace_id": workspace_id,
        "role": "reader",
        "amr": ["pwd", "mfa"],
        "iat": now,
        "exp": now + 240,
        "jti": secrets.token_urlsafe(24),
        "resource_grants": [
            {"resource_type": "deal", "resource_id": deal_id, "actions": ["read_deal"]}
        ],
    }
    header_segment = _b64url(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    claims_segment = _b64url(json.dumps(claims, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header_segment}.{claims_segment}"
    signature = private_key.sign(signing_input.encode("ascii"))
    return f"{signing_input}.{_b64url(signature)}"


@contextmanager
def _environment(values: dict[str, str]):
    previous = {key: os.environ.get(key) for key in values}
    os.environ.update(values)
    try:
        yield
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


class _DiscardAuditSession:
    """Keep this rehearsal's audit sink in memory and outside application DBs."""

    @classmethod
    def begin(cls):
        return cls()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return False

    def add(self, _event):
        pass


def _database_checks(directory: Path) -> dict[str, bool]:
    sessions = {}
    engines = []
    try:
        for label, workspace_id in WORKSPACES.items():
            path = directory / f"{label}.sqlite"
            engine = create_async_engine(f"sqlite+aiosqlite:///{path}")
            engines.append(engine)
            async def initialize(target=engine):
                async with target.begin() as connection:
                    await connection.run_sync(Base.metadata.create_all)

            asyncio.run(initialize())
            factory = async_sessionmaker(engine, expire_on_commit=False)
            sessions[label] = factory
            asyncio.run(bind_database_to_workspace(workspace_id, session_factory=factory))

        checks = {}
        for owner, other in (("alpha", "beta"), ("beta", "alpha")):
            try:
                asyncio.run(
                    bind_database_to_workspace(
                        WORKSPACES[other], session_factory=sessions[owner]
                    )
                )
                checks[f"{owner}_database_rejects_{other}_binding"] = False
            except RuntimeError as exc:
                checks[f"{owner}_database_rejects_{other}_binding"] = (
                    "different workspace" in str(exc)
                )
        return checks
    finally:
        for engine in engines:
            asyncio.run(engine.dispose())


def _request_check(
    *, configured_workspace: str, assertion: str, deal_id: str, expected_status: int
) -> tuple[bool, bool]:
    dispatched = []
    app = FastAPI()
    app.add_middleware(WorkspaceAccess)

    @app.get("/api/v1/deals/{deal_id}")
    async def read_deal(deal_id: str):
        dispatched.append(deal_id)
        return {"deal_id": deal_id}

    identity_key = Ed25519PrivateKey.from_private_bytes(bytes(range(32)))
    public_key = identity_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    values = {
        "COMPUTECREDIT_MODE": "production",
        "COMPUTECREDIT_WORKSPACE_ID": configured_workspace,
        "CUSTODIANS": "{}",
        "IDENTITY_ASSERTION_ISSUER": ISSUER,
        "IDENTITY_ASSERTION_PUBLIC_KEYS": json.dumps({KEY_ID: public_key.hex()}),
    }
    original_session = access_module.Session
    access_module.Session = _DiscardAuditSession
    try:
        with _environment(values), TestClient(app) as client:
            response = client.get(
                f"/api/v1/deals/{deal_id}",
                headers={"X-Workspace-Assertion": assertion},
            )
    finally:
        access_module.Session = original_session
    return response.status_code == expected_status, bool(dispatched)


def rehearse() -> dict:
    private_key = Ed25519PrivateKey.from_private_bytes(bytes(range(32)))
    assertions = {
        label: _assertion(
            private_key, workspace_id=workspace_id, deal_id=DEALS[label]
        )
        for label, workspace_id in WORKSPACES.items()
    }
    request_checks = {}
    for label, workspace_id in WORKSPACES.items():
        accepted, dispatched = _request_check(
            configured_workspace=workspace_id,
            assertion=assertions[label],
            deal_id=DEALS[label],
            expected_status=200,
        )
        request_checks[f"{label}_matching_assertion_and_exact_grant"] = accepted and dispatched

    for owner, other in (("alpha", "beta"), ("beta", "alpha")):
        accepted, dispatched = _request_check(
            configured_workspace=WORKSPACES[owner],
            assertion=assertions[other],
            deal_id=DEALS[other],
            expected_status=401,
        )
        request_checks[f"{owner}_rejects_{other}_assertion_before_handler"] = accepted and not dispatched

    accepted, dispatched = _request_check(
        configured_workspace=WORKSPACES["alpha"],
        assertion=assertions["alpha"],
        deal_id=DEALS["beta"],
        expected_status=403,
    )
    request_checks["alpha_rejects_ungranted_same_workspace_resource_before_handler"] = (
        accepted and not dispatched
    )

    with tempfile.TemporaryDirectory(prefix="computecredit-tenant-isolation-") as temporary:
        database_checks = _database_checks(Path(temporary))

    checks = {**database_checks, **request_checks}
    return {
        "format": "computecredit-synthetic-tenant-isolation-rehearsal/1",
        "evidence_classification": "SYNTHETIC_SCENARIO",
        "checked_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "status": "SYNTHETIC_REHEARSAL_PASSED" if all(checks.values()) else "SYNTHETIC_REHEARSAL_FAILED",
        "checks": checks,
        "check_count": len(checks),
        "institutional_acceptance": False,
        "scope": "TEMPORARY_SQLITE_DATABASE_BINDING_AND_IN_PROCESS_SIGNED_REQUEST_GATES_ONLY; NO_REAL_GATEWAY_NETWORK_DEPLOYMENT_OR_AUDIT_SINK_TESTED",
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args(argv)
    report = rehearse()
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["status"] == "SYNTHETIC_REHEARSAL_PASSED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
