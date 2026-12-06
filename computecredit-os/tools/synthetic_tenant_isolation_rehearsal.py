#!/usr/bin/env python3
"""Rehearse dedicated-workspace database binding and request isolation.

The default uses temporary SQLite databases; an explicit local test PostgreSQL
URL adds disposable PostgreSQL databases. Both use synthetic Ed25519
assertions, synthetic facility rows, and each workspace's audit database. Production
mode and non-test database targets are rejected. A pass validates repository
mechanics only.
"""

import argparse
import asyncio
import base64
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import secrets
import tempfile
import time

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import FastAPI
import httpx
from sqlalchemy import event, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import apps.api.db as db_module
from apps.api.db import (
    Approval,
    Asset,
    Base,
    Deal,
    Document,
    DrawReview,
    FacilityStatement,
    Case,
    Event,
    RecoveryDisposition,
    StatementDisposition,
    WorkspaceAssertionRevocation,
)
from apps.api.deals import router as deals_router
from apps.api.draws import router as draws_router
from apps.api.reconciliation import router as reconciliation_router
from apps.api.recovery import router as recovery_router
from apps.api.security import access as access_module
from apps.api.security.access import WorkspaceAccess
from apps.api.security.workspace import bind_database_to_workspace
from tools.revoke_workspace_assertion import (
    APPROVER_BUNDLE_FORMAT,
    approval_statement,
    prepare_record,
    record as record_workspace_revocation,
)


ISSUER = "https://synthetic.identity.example.test"
KEY_ID = "synthetic-gateway-key"
WORKSPACES = {
    "alpha": "synthetic-workspace-alpha",
    "beta": "synthetic-workspace-beta",
}
DEALS = {"alpha": "synthetic-deal-alpha", "beta": "synthetic-deal-beta"}
PEER_DEALS = {
    "alpha": "synthetic-deal-alpha-ungranted",
    "beta": "synthetic-deal-beta-ungranted",
}
RECOVERY_CASES = {
    "alpha": "synthetic-recovery-alpha",
    "beta": "synthetic-recovery-beta",
}
PEER_RECOVERY_CASES = {
    "alpha": "synthetic-recovery-alpha-hidden",
    "beta": "synthetic-recovery-beta-hidden",
}


def _synthetic_revocation_approval(*, jti, workspace_id, expires_at):
    private_key = Ed25519PrivateKey.from_private_bytes(bytes(range(32, 64)))
    public_key = private_key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    key_id = hashlib.sha256(public_key).hexdigest()[:16]
    bundle = {
        "format": APPROVER_BUNDLE_FORMAT,
        "keys": [{
            "key_id": key_id,
            "approver_reference": "synthetic:identity-owner",
            "public_key_hex": public_key.hex(),
            "status": "active",
        }],
    }
    bundle_sha256 = hashlib.sha256(
        json.dumps(bundle, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    expiry = expires_at.astimezone(timezone.utc)
    signed = approval_statement(
        jti_sha256=hashlib.sha256(jti.encode()).hexdigest(),
        workspace_id=workspace_id,
        expires_at=expiry,
        revoked_by="synthetic:operator",
        evidence_ref="synthetic:revocation-review",
        approved_by="synthetic:identity-owner",
        approver_key_id=key_id,
    )
    signature = private_key.sign(
        json.dumps(signed, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    ).hex()
    payload = {
        "jti": jti,
        "workspace_id": workspace_id,
        "expires_at": expiry.isoformat(),
        "revoked_by": "synthetic:operator",
        "evidence_ref": "synthetic:revocation-review",
        "approved_by": "synthetic:identity-owner",
        "approver_key_id": key_id,
        "approval_signature": signature,
    }
    return payload, bundle, bundle_sha256


def _b64url(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


def _claims_from_assertion(assertion: str) -> dict[str, object]:
    claims_segment = assertion.split(".")[1]
    return json.loads(
        base64.urlsafe_b64decode(
            claims_segment + "=" * (-len(claims_segment) % 4)
        )
    )


def _assertion(
    private_key: Ed25519PrivateKey,
    *,
    workspace_id: str,
    deal_id: str,
    allow_recovery_open: bool = False,
    recovery_case_id: str | None = None,
) -> str:
    now = int(time.time())
    header = {"alg": "EdDSA", "typ": "JWT", "kid": KEY_ID}
    resource_grants = [
        {
            "resource_type": "deal",
            "resource_id": deal_id,
            "actions": [
                "read_deal",
                "read_red_flags",
                "read_draws",
                "read_statements",
                "import_statement",
                "dispose_statement",
            ],
        }
    ]
    case_id = next(
        (RECOVERY_CASES[label] for label in WORKSPACES if DEALS[label] == deal_id),
        None,
    )
    if allow_recovery_open:
        resource_grants[0]["actions"].append("open_recovery")
    if case_id is not None:
        resource_grants.append(
            {
                "resource_type": "recovery_case",
                "resource_id": case_id,
                "actions": ["read"],
            }
        )
    if recovery_case_id is not None and recovery_case_id != case_id:
        resource_grants.append(
            {
                "resource_type": "recovery_case",
                "resource_id": recovery_case_id,
                "actions": ["read"],
            }
        )
    claims = {
        "iss": ISSUER,
        "aud": "computecredit-workspace",
        "sub": f"operator-{deal_id}",
        "workspace_id": workspace_id,
        "role": "officer",
        "amr": ["pwd", "mfa"],
        "iat": now,
        "exp": now + 240,
        "jti": secrets.token_urlsafe(24),
        "resource_grants": resource_grants,
    }
    header_segment = _b64url(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    claims_segment = _b64url(json.dumps(claims, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header_segment}.{claims_segment}"
    signature = private_key.sign(signing_input.encode("ascii"))
    return f"{signing_input}.{_b64url(signature)}"


def _synthetic_draw_review(label: str) -> DrawReview:
    today = datetime.now(timezone.utc).date().isoformat()
    return DrawReview(
        id=f"synthetic-draw-{label}",
        deal_id=DEALS[label],
        created_at=datetime.now(timezone.utc),
        data={
            "reference": f"synthetic-request-{label}",
            "as_of": today,
            "policy": "synthetic-policy-1",
            "fund_cents": 12500,
            "hold_cents": 2500,
            "requested_cents": 15000,
            "prepared_by": "synthetic:draw-preparer",
            "packet_sha256": "a" * 64,
            "racks": [],
        },
    )


def _seed_synthetic_statement(session, label: str) -> None:
    statement_id = f"synthetic-statement-{label}"
    session.add(
        FacilityStatement(
            id=statement_id,
            deal_id=DEALS[label],
            reference=f"synthetic-recon-{label}",
            exception_count=1,
            data={
                "reference": f"synthetic-recon-{label}",
                "imported_at": datetime.now(timezone.utc).isoformat(),
                "lines": [
                    {
                        "reference": f"synthetic-line-{label}",
                        "rack": "synthetic-rack",
                        "action": "repay",
                        "amount_cents": 15000,
                        "status": "matched",
                    },
                    {
                        "reference": f"synthetic-exception-{label}",
                        "rack": "synthetic-rack",
                        "action": "repay",
                        "amount_cents": 1000,
                        "affected_cents": 1000,
                        "status": "unmatched",
                        "ledger": None,
                        "statement": None,
                    },
                ],
            },
        )
    )
    session.add(
        StatementDisposition(
            id=f"synthetic-disposition-{label}",
            deal_id=DEALS[label],
            statement_id=statement_id,
            data={
                "line_reference": f"synthetic-line-{label}",
                "outcome": "explained",
                "evidence": "synthetic-evidence",
            },
        )
    )


async def _seed_synthetic_recovery(session, label: str) -> None:
    for deal_id, case_id, marker in (
        (DEALS[label], RECOVERY_CASES[label], f"synthetic-case-{label}"),
        (
            PEER_DEALS[label],
            PEER_RECOVERY_CASES[label],
            f"hidden-case-{label}",
        ),
    ):
        session.add(
            Case(
                id=case_id,
                deal_id=deal_id,
                trigger="borrower_default",
                step=1,
                data={"synthetic_marker": marker},
            )
        )
        await session.flush()
        is_peer = deal_id == PEER_DEALS[label]
        session.add(
            RecoveryDisposition(
                id=f"synthetic-disposition-{label}-{'peer' if is_peer else 'own'}",
                deal_id=deal_id,
                case_id=case_id,
                reference=f"recovery-reference-{case_id}",
                data={"synthetic_marker": marker, "synthetic": True},
            )
        )
        session.add(
            Event(
                id=f"synthetic-event-{label}-{'peer' if is_peer else 'own'}",
                case_id=case_id,
                data={"action": "synthetic_recovery_opened", "marker": marker},
            )
        )
        session.add(
            Asset(
                id=f"synthetic-asset-{label}-{'peer' if is_peer else 'own'}",
                deal_id=deal_id,
                serial=f"synthetic-serial-{label}-{'peer' if is_peer else 'own'}",
                data={
                    "marker": f"synthetic-asset-{label}-{'peer' if is_peer else 'own'}"
                },
            )
        )
        if not is_peer:
            session.add_all(
                [
                    Approval(
                        id=f"synthetic-approval-{label}-one",
                        case_id=case_id,
                        actor=f"synthetic-{label}-custodian-one",
                    ),
                    Approval(
                        id=f"synthetic-approval-{label}-two",
                        case_id=case_id,
                        actor=f"synthetic-{label}-custodian-two",
                    ),
                ]
            )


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


def _postgres_database_checks(
    database_url: str, assertions: dict[str, str]
) -> dict[str, bool]:
    """Bind two disposable PostgreSQL databases and reject cross-binding.

    The supplied database is used only to create and drop randomly named test
    databases. Application tables and bindings live only in those disposable
    databases; no existing database is migrated, truncated, or modified.
    """
    url = _validate_postgres_rehearsal_url(database_url)
    database_names = {
        label: f"cc_iso_{label}_{secrets.token_hex(8)}" for label in WORKSPACES
    }

    async def run() -> dict[str, bool]:
        admin_engine = create_async_engine(url, pool_pre_ping=True)
        tenant_engines = []
        created = []
        try:
            async with admin_engine.connect() as connection:
                connection = await connection.execution_options(
                    isolation_level="AUTOCOMMIT"
                )
                for name in database_names.values():
                    await connection.execute(text(f'CREATE DATABASE "{name}"'))
                    created.append(name)

            factories = {}
            for label, workspace_id in WORKSPACES.items():
                engine = create_async_engine(
                    url.set(database=database_names[label]), pool_pre_ping=True
                )
                tenant_engines.append(engine)

                async with engine.begin() as connection:
                    await connection.run_sync(Base.metadata.create_all)

                factory = async_sessionmaker(engine, expire_on_commit=False)
                factories[label] = factory
                await bind_database_to_workspace(
                    workspace_id, session_factory=factory
                )
                async with factory.begin() as session:
                    session.add(
                        Deal(
                            id=DEALS[label],
                            name=f"Synthetic facility {label}",
                            data={"synthetic_workspace": workspace_id},
                        )
                    )
                    session.add(
                        Deal(
                            id=PEER_DEALS[label],
                            name=f"Unconditionally hidden synthetic facility {label}",
                            data={"synthetic_workspace": workspace_id},
                        )
                    )
                    await session.flush()
                    session.add(
                        Document(
                            id=f"synthetic-document-{label}",
                            deal_id=DEALS[label],
                            data={"marker": f"synthetic-red-flag-{label}"},
                            digest=hashlib.sha256(label.encode()).hexdigest(),
                            kind="synthetic-red-flag",
                        )
                    )
                    session.add(_synthetic_draw_review(label))
                    _seed_synthetic_statement(session, label)
                    await _seed_synthetic_recovery(session, label)
                    session.add(
                        Document(
                            id=f"synthetic-document-peer-{label}",
                            deal_id=PEER_DEALS[label],
                            data={"marker": f"hidden-red-flag-{label}"},
                            digest=hashlib.sha256(f"peer-{label}".encode()).hexdigest(),
                            kind="synthetic-red-flag",
                        )
                    )

            checks = {}
            for owner, other in (("alpha", "beta"), ("beta", "alpha")):
                try:
                    await bind_database_to_workspace(
                        WORKSPACES[other], session_factory=factories[owner]
                    )
                    checks[f"{owner}_postgres_database_rejects_{other}_binding"] = False
                except RuntimeError as exc:
                    checks[f"{owner}_postgres_database_rejects_{other}_binding"] = (
                        "different workspace" in str(exc)
                    )

            for label, workspace_id in WORKSPACES.items():
                accepted, dispatched, database_read, facility = await _request_check_async(
                    configured_workspace=workspace_id,
                    assertion=assertions[label],
                    deal_id=DEALS[label],
                    expected_status=200,
                    session_factory=factories[label],
                )
                checks[f"{label}_postgres_reads_own_database_record"] = (
                    accepted
                    and dispatched
                    and database_read
                    and facility == f"Synthetic facility {label}"
                )
                accepted, dispatched, database_read, visible_ids = await _request_check_async(
                    configured_workspace=workspace_id,
                    assertion=assertions[label],
                    deal_id="",
                    expected_status=200,
                    collection=True,
                    session_factory=factories[label],
                )
                checks[f"{label}_postgres_collection_filters_to_exact_grant"] = (
                    accepted
                    and dispatched
                    and database_read
                    and visible_ids == DEALS[label]
                )
                accepted, dispatched, database_read, markers = await _request_check_async(
                    configured_workspace=workspace_id,
                    assertion=assertions[label],
                    deal_id=DEALS[label],
                    expected_status=200,
                    red_flags=True,
                    session_factory=factories[label],
                )
                checks[f"{label}_postgres_red_flags_include_only_granted_facility"] = (
                    accepted
                    and dispatched
                    and database_read
                    and markers == f"synthetic-red-flag-{label}"
                )
                accepted, dispatched, database_read, draw_result = await _request_check_async(
                    configured_workspace=workspace_id,
                    assertion=assertions[label],
                    deal_id=DEALS[label],
                    expected_status=200,
                    draws=True,
                    session_factory=factories[label],
                )
                checks[f"{label}_postgres_draw_history_scoped_and_outcome_redacted"] = (
                    accepted
                    and dispatched
                    and database_read
                    and draw_result == f"synthetic-draw-{label}|outcome-redacted"
                )
                accepted, dispatched, database_read, reconciliation = await _request_check_async(
                    configured_workspace=workspace_id,
                    assertion=assertions[label],
                    deal_id=DEALS[label],
                    expected_status=200,
                    statements=True,
                    session_factory=factories[label],
                )
                checks[f"{label}_postgres_statement_reconciliation_scoped"] = (
                    accepted
                    and dispatched
                    and database_read
                    and reconciliation == f"synthetic-recon-{label}|explained"
                )
                accepted, dispatched, database_read, disposition = await _request_check_async(
                    configured_workspace=workspace_id,
                    assertion=assertions[label],
                    deal_id=DEALS[label],
                    expected_status=200,
                    statement_disposition=True,
                    session_factory=factories[label],
                )
                checks[f"{label}_postgres_statement_escalation_requires_recovery_grant_and_hands_off_case"] = (
                    accepted
                    and dispatched
                    and database_read
                    and disposition == f"synthetic-exception-{label}|escalated|recovery-handoff"
                )
                accepted, dispatched, database_read, recovery_result = await _request_check_async(
                    configured_workspace=workspace_id,
                    assertion=assertions[label],
                    deal_id=RECOVERY_CASES[label],
                    expected_status=200,
                    recovery=True,
                    session_factory=factories[label],
                )
                checks[f"{label}_postgres_recovery_case_and_disposition_scoped"] = (
                    accepted
                    and dispatched
                    and database_read
                    and recovery_result
                    == f"{RECOVERY_CASES[label]}|synthetic-case-{label}|synthetic-case-{label}|synthetic-serial-{label}-own|synthetic-{label}-custodian-one,synthetic-{label}-custodian-two"
                )

            revoked_assertion = _assertion(
                Ed25519PrivateKey.from_private_bytes(bytes(range(32))),
                workspace_id=WORKSPACES["alpha"],
                deal_id=DEALS["alpha"],
            )
            revoked_claims = _claims_from_assertion(revoked_assertion)
            approval_payload, approver_bundle, approver_bundle_sha256 = _synthetic_revocation_approval(
                jti=revoked_claims["jti"],
                workspace_id=WORKSPACES["alpha"],
                expires_at=datetime.fromtimestamp(revoked_claims["exp"], timezone.utc),
            )
            revocation_input = prepare_record(
                approval_payload,
                approver_bundle=approver_bundle,
                approver_bundle_sha256=approver_bundle_sha256,
            )
            writer_url = url.set(database=database_names["alpha"]).render_as_string(
                hide_password=False
            )
            first_record = await record_workspace_revocation(
                revocation_input, writer_url
            )
            repeat_record = await record_workspace_revocation(
                revocation_input, writer_url
            )
            checks["postgres_operator_revocation_is_idempotent"] = (
                first_record["status"] == "recorded"
                and repeat_record["status"] == "already_recorded"
                and first_record["jti_sha256"] == repeat_record["jti_sha256"]
            )
            accepted, dispatched, database_read, _facility = await _request_check_async(
                configured_workspace=WORKSPACES["alpha"],
                assertion=revoked_assertion,
                deal_id=DEALS["alpha"],
                expected_status=401,
                session_factory=factories["alpha"],
            )
            checks["alpha_postgres_revoked_assertion_denied_before_handler"] = (
                accepted and not dispatched and not database_read
            )

            for owner, other in (("alpha", "beta"), ("beta", "alpha")):
                accepted, dispatched, database_read, _facility = await _request_check_async(
                    configured_workspace=WORKSPACES[owner],
                    assertion=assertions[other],
                    deal_id=DEALS[other],
                    expected_status=401,
                    session_factory=factories[owner],
                )
                checks[f"{owner}_postgres_rejects_{other}_before_database_read"] = (
                    accepted and not dispatched and not database_read
                )
                accepted, dispatched, database_read, _facility = await _request_check_async(
                    configured_workspace=WORKSPACES[owner],
                    assertion=assertions[owner],
                    deal_id=PEER_DEALS[owner],
                    expected_status=403,
                    session_factory=factories[owner],
                )
                checks[
                    f"{owner}_postgres_rejects_ungranted_resource_before_database_read"
                ] = accepted and not dispatched and not database_read
                accepted, dispatched, database_read, _markers = await _request_check_async(
                    configured_workspace=WORKSPACES[owner],
                    assertion=assertions[owner],
                    deal_id=PEER_DEALS[owner],
                    expected_status=403,
                    red_flags=True,
                    session_factory=factories[owner],
                )
                checks[
                    f"{owner}_postgres_rejects_ungranted_red_flags_before_database_read"
                ] = accepted and not dispatched and not database_read
                accepted, dispatched, database_read, _draw_result = await _request_check_async(
                    configured_workspace=WORKSPACES[owner],
                    assertion=assertions[owner],
                    deal_id=PEER_DEALS[owner],
                    expected_status=403,
                    draws=True,
                    session_factory=factories[owner],
                )
                checks[
                    f"{owner}_postgres_rejects_ungranted_draw_history_before_database_read"
                ] = accepted and not dispatched and not database_read
                accepted, dispatched, database_read, _reconciliation = await _request_check_async(
                    configured_workspace=WORKSPACES[owner],
                    assertion=assertions[owner],
                    deal_id=PEER_DEALS[owner],
                    expected_status=403,
                    statements=True,
                    session_factory=factories[owner],
                )
                checks[
                    f"{owner}_postgres_rejects_ungranted_statement_history_before_database_read"
                ] = accepted and not dispatched and not database_read
                accepted, dispatched, database_read, _disposition = await _request_check_async(
                    configured_workspace=WORKSPACES[owner],
                    assertion=assertions[owner],
                    deal_id=PEER_DEALS[owner],
                    expected_status=403,
                    statement_disposition=True,
                    session_factory=factories[owner],
                )
                checks[
                    f"{owner}_postgres_rejects_ungranted_statement_disposition_before_database_read"
                ] = accepted and not dispatched and not database_read
                accepted, dispatched, database_read, _recovery_result = await _request_check_async(
                    configured_workspace=WORKSPACES[owner],
                    assertion=assertions[owner],
                    deal_id=PEER_RECOVERY_CASES[owner],
                    expected_status=403,
                    recovery=True,
                    session_factory=factories[owner],
                )
                checks[
                    f"{owner}_postgres_rejects_ungranted_recovery_case_before_database_read"
                ] = accepted and not dispatched and not database_read
            return checks
        finally:
            for engine in tenant_engines:
                await engine.dispose()
            if created:
                async with admin_engine.connect() as connection:
                    connection = await connection.execution_options(
                        isolation_level="AUTOCOMMIT"
                    )
                    for name in created:
                        await connection.execute(
                            text(
                                "SELECT pg_terminate_backend(pid) "
                                "FROM pg_stat_activity "
                                "WHERE datname = :name AND pid <> pg_backend_pid()"
                            ),
                            {"name": name},
                        )
                        await connection.execute(text(f'DROP DATABASE IF EXISTS "{name}"'))
            await admin_engine.dispose()

    return asyncio.run(run())


def _validate_postgres_rehearsal_url(database_url: str):
    if os.getenv("COMPUTECREDIT_MODE", "").strip().lower() == "production":
        raise ValueError("PostgreSQL rehearsal is disabled in production mode")
    url = make_url(database_url)
    if url.get_backend_name() != "postgresql":
        raise ValueError("PostgreSQL isolation rehearsal requires a PostgreSQL URL")
    if url.host not in {"localhost", "127.0.0.1", "::1", "postgres"}:
        raise ValueError("PostgreSQL rehearsal only accepts a local test server")
    if not (url.database or "").endswith("_test"):
        raise ValueError("PostgreSQL rehearsal requires a database name ending in _test")
    return url


def _request_check(
    *,
    configured_workspace: str,
    assertion: str,
    deal_id: str,
    expected_status: int,
    collection: bool = False,
    red_flags: bool = False,
    draws: bool = False,
    statements: bool = False,
    statement_disposition: bool = False,
    recovery: bool = False,
    revoked: bool = False,
    session_factory=None,
) -> tuple[bool, bool, bool, str | None]:
    if session_factory is not None:
        raise ValueError("Use _request_check_async with an existing session factory")
    temporary = tempfile.TemporaryDirectory(
        prefix="computecredit-workspace-request-"
    )
    engine = create_async_engine(
        f"sqlite+aiosqlite:///{Path(temporary.name) / 'workspace.sqlite'}"
    )
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async def initialize():
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        await bind_database_to_workspace(
            configured_workspace, session_factory=session_factory
        )
        workspace = next(
            label
            for label, workspace_id in WORKSPACES.items()
            if workspace_id == configured_workspace
        )
        async with session_factory.begin() as session:
            session.add(
                Deal(
                    id=DEALS[workspace],
                    name=f"Synthetic facility {workspace}",
                    data={"synthetic_workspace": configured_workspace},
                )
            )
            session.add(
                Deal(
                    id=PEER_DEALS[workspace],
                    name=f"Unconditionally hidden synthetic facility {workspace}",
                    data={"synthetic_workspace": configured_workspace},
                )
            )
            await session.flush()
            session.add(
                Document(
                    id=f"synthetic-document-{workspace}",
                    deal_id=DEALS[workspace],
                    data={"marker": f"synthetic-red-flag-{workspace}"},
                    digest=hashlib.sha256(workspace.encode()).hexdigest(),
                    kind="synthetic-red-flag",
                )
            )
            session.add(_synthetic_draw_review(workspace))
            _seed_synthetic_statement(session, workspace)
            await _seed_synthetic_recovery(session, workspace)
            session.add(
                Document(
                    id=f"synthetic-document-peer-{workspace}",
                    deal_id=PEER_DEALS[workspace],
                    data={"marker": f"hidden-red-flag-{workspace}"},
                    digest=hashlib.sha256(f"peer-{workspace}".encode()).hexdigest(),
                    kind="synthetic-red-flag",
                )
            )
            if revoked:
                claims = _claims_from_assertion(assertion)
                approval_payload, approver_bundle, approver_bundle_sha256 = _synthetic_revocation_approval(
                    jti=claims["jti"],
                    workspace_id=configured_workspace,
                    expires_at=datetime.fromtimestamp(claims["exp"], timezone.utc),
                )
                approved = prepare_record(
                    approval_payload,
                    approver_bundle=approver_bundle,
                    approver_bundle_sha256=approver_bundle_sha256,
                )
                session.add(
                    WorkspaceAssertionRevocation(
                        jti_sha256=approved["jti_sha256"],
                        workspace_id=configured_workspace,
                        expires_at=datetime.fromtimestamp(claims["exp"], timezone.utc),
                        revoked_by=approved["revoked_by"],
                        evidence_ref=approved["evidence_ref"],
                        approved_by=approved["approved_by"],
                        approver_key_id=approved["approver_key_id"],
                        approval_signature=approved["approval_signature"],
                        approver_bundle_sha256=approved["approver_bundle_sha256"],
                    )
                )

    asyncio.run(initialize())
    try:
        return asyncio.run(
            _request_check_async(
                configured_workspace=configured_workspace,
                assertion=assertion,
                deal_id=deal_id,
                expected_status=expected_status,
                collection=collection,
                red_flags=red_flags,
                draws=draws,
                statements=statements,
                statement_disposition=statement_disposition,
                recovery=recovery,
                session_factory=session_factory,
            )
        )
    finally:
        asyncio.run(engine.dispose())
        temporary.cleanup()


async def _request_check_async(
    *,
    configured_workspace: str,
    assertion: str,
    deal_id: str,
    expected_status: int,
    session_factory,
    collection: bool = False,
    red_flags: bool = False,
    draws: bool = False,
    statements: bool = False,
    statement_disposition: bool = False,
    recovery: bool = False,
) -> tuple[bool, bool, bool, str | None]:
    database_reads = []
    app = FastAPI()
    app.add_middleware(WorkspaceAccess)
    app.include_router(deals_router, prefix="/api/v1")
    app.include_router(draws_router, prefix="/api/v1")
    app.include_router(reconciliation_router, prefix="/api/v1")
    app.include_router(recovery_router, prefix="/api/v1")

    database_engine = session_factory.kw["bind"]

    def record_business_table_read(
        _conn, _cursor, statement, _parameters, _context, _many
    ):
        normalized = " ".join(statement.lower().split())
        if normalized.startswith("select ") and (
            " from deals " in f" {normalized} "
            or " from documents " in f" {normalized} "
            or " from draw_reviews " in f" {normalized} "
            or " from facility_statements " in f" {normalized} "
            or " from statement_dispositions " in f" {normalized} "
            or " from recovery_cases " in f" {normalized} "
            or " from gpu_assets " in f" {normalized} "
            or " from escrow_approvals " in f" {normalized} "
            or " from recovery_dispositions " in f" {normalized} "
            or " from recovery_audit " in f" {normalized} "
        ):
            database_reads.append(statement)

    event.listen(
        database_engine.sync_engine,
        "before_cursor_execute",
        record_business_table_read,
    )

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
    original_database_session = db_module.Session
    # Use the selected workspace database for the production db dependency,
    # revocation lookup, and durable access journal. These are disposable
    # synthetic databases.
    access_module.Session = session_factory
    db_module.Session = session_factory
    try:
        with _environment(values):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as client:
                workspace = next(
                    label
                    for label, workspace_id in WORKSPACES.items()
                    if workspace_id == configured_workspace
                )
                path = (
                    "/api/v1/deals"
                    if collection
                    else f"/api/v1/deals/{deal_id}/red-flags"
                    if red_flags
                    else f"/api/v1/deals/{deal_id}/draws"
                    if draws
                    else f"/api/v1/deals/{deal_id}/statements/synthetic-statement-{workspace}/disposition"
                    if statement_disposition
                    else f"/api/v1/deals/{deal_id}/statements"
                    if statements
                    else f"/api/v1/recovery/{deal_id}"
                    if recovery
                    else f"/api/v1/deals/{deal_id}"
                )
                headers = {"X-Workspace-Assertion": assertion}
                if statement_disposition:
                    round_trip = False
                    statement_day = datetime.now(timezone.utc).date().isoformat()
                    line_reference = f"synthetic-exception-{workspace}"
                    statement_reference = f"synthetic-import-{workspace}"
                    csv_text = (
                        "reference,rack,action,amount_cents\n"
                        f"{line_reference},synthetic-rack,repay,1000\n"
                    )
                    snapshot_at = datetime.now(timezone.utc).isoformat()
                    source_row = f"synthetic-servicing-row-{workspace}".encode()
                    source_row_sha256 = hashlib.sha256(source_row).hexdigest()
                    csv_sha256 = hashlib.sha256(csv_text.encode()).hexdigest()
                    manifest = {
                        "format": "computecredit-servicing-conversion/1",
                        "evidence_classification": "SYNTHETIC_SCENARIO",
                        "scenario_label": "SYNTHETIC_TENANT_ISOLATION_REHEARSAL",
                        "authorization_reference": None,
                        "authorization_sha256": None,
                        "facility_reference": deal_id,
                        "source_system": "synthetic-test-fixture",
                        "source_snapshot_sha256": hashlib.sha256(
                            f"synthetic-servicing-snapshot-{workspace}".encode()
                        ).hexdigest(),
                        "snapshot_at": snapshot_at,
                        "statement_reference": statement_reference,
                        "period_start": statement_day,
                        "period_end": statement_day,
                        "included_source_statuses": ["synthetic"],
                        "included_records": [
                            {
                                "source_record_reference": f"synthetic-row-{workspace}",
                                "source_record_sha256": source_row_sha256,
                                "transaction_reference": line_reference,
                                "rack_reference": "synthetic-rack",
                                "action": "repay",
                                "amount_cents": 1000,
                                "currency": "USD",
                                "effective_at": snapshot_at,
                                "received_at": snapshot_at,
                                "source_status": "synthetic",
                                "receipt_status": "NOT_PROVIDED",
                                "receipt_evidence": None,
                            }
                        ],
                        "excluded_records": [],
                        "statement_csv_sha256": csv_sha256,
                        "limitations": [
                            "Synthetic repository rehearsal; no partner feed or cash settlement"
                        ],
                    }
                    import_response = await client.post(
                        f"/api/v1/deals/{deal_id}/statements",
                        json={
                            "reference": statement_reference,
                            "period_start": statement_day,
                            "period_end": statement_day,
                            "csv_text": csv_text,
                            "conversion_manifest": manifest,
                        },
                        headers={
                            **headers,
                            "Idempotency-Key": f"synthetic-servicing-import-{workspace}",
                        },
                    )
                    if import_response.status_code == 201:
                        statement_id = import_response.json()["id"]
                        disposition_path = (
                            f"/api/v1/deals/{deal_id}/statements/{statement_id}/disposition"
                        )
                        escalation_body = {
                            "line_reference": line_reference,
                            "outcome": "escalated",
                            "trigger": "borrower_default",
                            "evidence": "synthetic-disposition-evidence",
                            "rationale": "synthetic-disposition-rationale",
                        }
                        denied_escalation = await client.post(
                            disposition_path,
                            json=escalation_body,
                            headers={
                                **headers,
                                "Idempotency-Key": f"synthetic-escalation-denied-{workspace}",
                            },
                        )
                        statement_after_denial = await client.get(
                            f"/api/v1/deals/{deal_id}/statements", headers=headers
                        )
                        denied_lines = next(
                            (
                                item["lines"]
                                for item in statement_after_denial.json()
                                if item["id"] == statement_id
                            ),
                            [],
                        )
                        denied_line = next(
                            (line for line in denied_lines if line["reference"] == line_reference),
                            {},
                        )
                        async with session_factory() as verification_session:
                            seeded_cases = set(
                                await verification_session.scalars(
                                    select(Case.id).where(Case.deal_id == deal_id)
                                )
                            )
                        denied_without_side_effect = (
                            denied_escalation.status_code == 403
                            and denied_line.get("disposition") is None
                            and seeded_cases == {RECOVERY_CASES[workspace]}
                        )
                        if denied_without_side_effect:
                            disposition_assertion = _assertion(
                                Ed25519PrivateKey.from_private_bytes(bytes(range(32))),
                                workspace_id=configured_workspace,
                                deal_id=deal_id,
                                allow_recovery_open=True,
                            )
                            disposition_headers = {
                                "X-Workspace-Assertion": disposition_assertion
                            }
                            response = await client.post(
                                disposition_path,
                                json=escalation_body,
                                headers={
                                    **disposition_headers,
                                    "Idempotency-Key": f"synthetic-escalation-approved-{workspace}",
                                },
                            )
                        else:
                            response = denied_escalation
                            disposition_assertion = assertion
                    else:
                        response = import_response
                        denied_without_side_effect = False
                        disposition_assertion = assertion
                    if response.status_code == expected_status == 200:
                        saved = response.json()
                        statements_response = await client.get(
                            f"/api/v1/deals/{deal_id}/statements",
                            headers={"X-Workspace-Assertion": disposition_assertion},
                        )
                        lines = next(
                            (
                                item["lines"]
                                for item in statements_response.json()
                                if item["id"] == statement_id
                            ),
                            [],
                        )
                        saved_line = next(
                            (
                                line
                                for line in lines
                                if line["reference"] == saved["line_reference"]
                            ),
                            {},
                        )
                        imported_statement = next(
                            (
                                item
                                for item in statements_response.json()
                                if item["id"] == statement_id
                            ),
                            {},
                        )
                        case_id = saved.get("case_id")
                        case_assertion = _assertion(
                            Ed25519PrivateKey.from_private_bytes(bytes(range(32))),
                            workspace_id=configured_workspace,
                            deal_id=deal_id,
                            allow_recovery_open=True,
                            recovery_case_id=case_id,
                        )
                        case_response = await client.get(
                            f"/api/v1/recovery/{case_id}",
                            headers={"X-Workspace-Assertion": case_assertion},
                        )
                        case_detail = (
                            case_response.json()
                            if case_response.status_code == 200
                            else {}
                        )
                        round_trip = (
                            denied_without_side_effect
                            and saved.get("outcome") == "escalated"
                            and saved_line.get("disposition", {}).get("outcome")
                            == "escalated"
                            and saved_line.get("disposition", {}).get("evidence_status")
                            == "OFFICER_REPORTED_UNVERIFIED"
                            and imported_statement.get("source_status")
                            == "CONVERSION_MANIFEST_BOUND_UNVERIFIED"
                            and imported_statement.get("conversion_manifest", {}).get(
                                "evidence_classification"
                            )
                            == "SYNTHETIC_SCENARIO"
                            and case_detail.get("case_id") == case_id
                            and case_detail.get("trigger") == "borrower_default"
                            and case_detail.get("statement_exception", {}).get("reference")
                            == line_reference
                        )
                else:
                    response = await client.get(path, headers=headers)
    finally:
        access_module.Session = original_session
        db_module.Session = original_database_session
        event.remove(
            database_engine.sync_engine,
            "before_cursor_execute",
            record_business_table_read,
        )
    if response.status_code != 200:
        returned_facility = None
    elif statement_disposition:
        value = response.json()
        returned_facility = (
            f"{value['line_reference']}|{value['outcome']}|recovery-handoff"
            if round_trip
            else "statement-disposition-not-reconciled"
        )
    elif collection:
        returned_facility = ",".join(
            sorted(item["id"] for item in response.json())
        )
    elif red_flags:
        returned_facility = ",".join(
            sorted(item.get("marker", "") for item in response.json())
        )
    elif draws:
        rows = response.json()
        returned_facility = (
            f"{rows[0]['id']}|outcome-redacted"
            if rows and "fund_cents" not in rows[0]
            else "outcome-exposed-or-missing"
        )
    elif statements:
        rows = response.json()
        returned_facility = (
            f"{rows[0]['reference']}|{rows[0]['lines'][0]['disposition']['outcome']}"
            if rows and rows[0].get("lines") and rows[0]["lines"][0].get("disposition")
            else "statement-or-disposition-missing"
        )
    elif recovery:
        case = response.json()
        returned_facility = (
            f"{case['case_id']}|{case['synthetic_marker']}|"
            f"{case['disposition']['synthetic_marker']}|"
            f"{case['serials'][0]['serial']}|{','.join(case['approvals'])}"
            if case.get("disposition") and case.get("serials")
            else "recovery-disposition-missing"
        )
    else:
        returned_facility = response.json().get("name")
    return (
        response.status_code == expected_status
        and (not statement_disposition or expected_status != 200 or round_trip),
        (
            all(
                f" from {table} "
                in " "
                + " ".join(
                    " ".join(statement.lower().split()) for statement in database_reads
                )
                + " "
                for table in (
                    "recovery_cases",
                    "recovery_dispositions",
                    "gpu_assets",
                    "escrow_approvals",
                    "recovery_audit",
                )
            )
            if recovery
            else bool(database_reads)
        ),
        bool(database_reads),
        returned_facility,
    )


def rehearse(postgres_url: str | None = None) -> dict:
    private_key = Ed25519PrivateKey.from_private_bytes(bytes(range(32)))
    assertions = {
        label: _assertion(
            private_key, workspace_id=workspace_id, deal_id=DEALS[label]
        )
        for label, workspace_id in WORKSPACES.items()
    }
    request_checks = {}
    for label, workspace_id in WORKSPACES.items():
        accepted, dispatched, database_read, facility = _request_check(
            configured_workspace=workspace_id,
            assertion=assertions[label],
            deal_id=DEALS[label],
            expected_status=200,
        )
        request_checks[f"{label}_matching_assertion_and_exact_grant_reads_own_record"] = (
            accepted
            and dispatched
            and database_read
            and facility == f"Synthetic facility {label}"
        )
        accepted, dispatched, database_read, visible_ids = _request_check(
            configured_workspace=workspace_id,
            assertion=assertions[label],
            deal_id="",
            expected_status=200,
            collection=True,
        )
        request_checks[f"{label}_collection_filters_to_exact_grant"] = (
            accepted
            and dispatched
            and database_read
            and visible_ids == DEALS[label]
        )
        accepted, dispatched, database_read, markers = _request_check(
            configured_workspace=workspace_id,
            assertion=assertions[label],
            deal_id=DEALS[label],
            expected_status=200,
            red_flags=True,
        )
        request_checks[f"{label}_red_flags_include_only_granted_facility"] = (
            accepted
            and dispatched
            and database_read
            and markers == f"synthetic-red-flag-{label}"
        )
        accepted, dispatched, database_read, draw_result = _request_check(
            configured_workspace=workspace_id,
            assertion=assertions[label],
            deal_id=DEALS[label],
            expected_status=200,
            draws=True,
        )
        request_checks[f"{label}_draw_history_scoped_and_outcome_redacted"] = (
            accepted
            and dispatched
            and database_read
            and draw_result == f"synthetic-draw-{label}|outcome-redacted"
        )
        accepted, dispatched, database_read, reconciliation = _request_check(
            configured_workspace=workspace_id,
            assertion=assertions[label],
            deal_id=DEALS[label],
            expected_status=200,
            statements=True,
        )
        request_checks[f"{label}_statement_reconciliation_scoped"] = (
            accepted
            and dispatched
            and database_read
            and reconciliation == f"synthetic-recon-{label}|explained"
        )
        accepted, dispatched, database_read, disposition = _request_check(
            configured_workspace=workspace_id,
            assertion=assertions[label],
            deal_id=DEALS[label],
            expected_status=200,
            statement_disposition=True,
        )
        request_checks[f"{label}_statement_escalation_requires_recovery_grant_and_hands_off_case"] = (
            accepted
            and dispatched
            and database_read
            and disposition == f"synthetic-exception-{label}|escalated|recovery-handoff"
        )
        accepted, dispatched, database_read, recovery_result = _request_check(
            configured_workspace=workspace_id,
            assertion=assertions[label],
            deal_id=RECOVERY_CASES[label],
            expected_status=200,
            recovery=True,
        )
        request_checks[f"{label}_recovery_case_and_disposition_scoped"] = (
            accepted
            and dispatched
            and database_read
            and recovery_result
            == f"{RECOVERY_CASES[label]}|synthetic-case-{label}|synthetic-case-{label}|synthetic-serial-{label}-own|synthetic-{label}-custodian-one,synthetic-{label}-custodian-two"
        )

    for owner, other in (("alpha", "beta"), ("beta", "alpha")):
        accepted, dispatched, database_read, _facility = _request_check(
            configured_workspace=WORKSPACES[owner],
            assertion=assertions[other],
            deal_id=DEALS[other],
            expected_status=401,
        )
        request_checks[f"{owner}_rejects_{other}_assertion_before_database_read"] = (
            accepted and not dispatched and not database_read
        )

    accepted, dispatched, database_read, _facility = _request_check(
        configured_workspace=WORKSPACES["alpha"],
        assertion=assertions["alpha"],
        deal_id=PEER_DEALS["alpha"],
        expected_status=403,
    )
    request_checks["alpha_rejects_ungranted_same_workspace_resource_before_database_read"] = (
        accepted and not dispatched and not database_read
    )
    accepted, dispatched, database_read, _markers = _request_check(
        configured_workspace=WORKSPACES["alpha"],
        assertion=assertions["alpha"],
        deal_id=PEER_DEALS["alpha"],
        expected_status=403,
        red_flags=True,
    )
    request_checks["alpha_rejects_ungranted_red_flags_before_database_read"] = (
        accepted and not dispatched and not database_read
    )
    accepted, dispatched, database_read, _draw_result = _request_check(
        configured_workspace=WORKSPACES["alpha"],
        assertion=assertions["alpha"],
        deal_id=PEER_DEALS["alpha"],
        expected_status=403,
        draws=True,
    )
    request_checks["alpha_rejects_ungranted_draw_history_before_database_read"] = (
        accepted and not dispatched and not database_read
    )
    accepted, dispatched, database_read, _reconciliation = _request_check(
        configured_workspace=WORKSPACES["alpha"],
        assertion=assertions["alpha"],
        deal_id=PEER_DEALS["alpha"],
        expected_status=403,
        statements=True,
    )
    request_checks["alpha_rejects_ungranted_statement_history_before_database_read"] = (
        accepted and not dispatched and not database_read
    )
    accepted, dispatched, database_read, _disposition = _request_check(
        configured_workspace=WORKSPACES["alpha"],
        assertion=assertions["alpha"],
        deal_id=PEER_DEALS["alpha"],
        expected_status=403,
        statement_disposition=True,
    )
    request_checks["alpha_rejects_ungranted_statement_disposition_before_database_read"] = (
        accepted and not dispatched and not database_read
    )
    accepted, dispatched, database_read, _recovery_result = _request_check(
        configured_workspace=WORKSPACES["alpha"],
        assertion=assertions["alpha"],
        deal_id=PEER_RECOVERY_CASES["alpha"],
        expected_status=403,
        recovery=True,
    )
    request_checks["alpha_rejects_ungranted_recovery_case_before_database_read"] = (
        accepted and not dispatched and not database_read
    )

    accepted, dispatched, database_read, _facility = _request_check(
        configured_workspace=WORKSPACES["alpha"],
        assertion=assertions["alpha"],
        deal_id=DEALS["alpha"],
        expected_status=401,
        revoked=True,
    )
    request_checks["alpha_revoked_assertion_rejected_before_handler"] = (
        accepted and not dispatched and not database_read
    )

    with tempfile.TemporaryDirectory(prefix="computecredit-tenant-isolation-") as temporary:
        database_checks = _database_checks(Path(temporary))
    if postgres_url:
        database_checks.update(_postgres_database_checks(postgres_url, assertions))

    checks = {**database_checks, **request_checks}
    return {
        "format": "computecredit-synthetic-tenant-isolation-rehearsal/9",
        "evidence_classification": "SYNTHETIC_SCENARIO",
        "checked_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "status": "SYNTHETIC_REHEARSAL_PASSED" if all(checks.values()) else "SYNTHETIC_REHEARSAL_FAILED",
        "checks": checks,
        "check_count": len(checks),
        "institutional_acceptance": False,
        "scope": "TEMPORARY_SQLITE_DATABASE_BINDING_AND_REAL_DEAL_DETAIL_COLLECTION_RELATED_RED_FLAGS_DRAW_HISTORY_STATEMENT_RECONCILIATION_AND_RECOVERY_CASE_HANDLERS_WITH_SYNTHETIC_DATA_AND_ASSERTION_REVOCATION; OPTIONAL_DISPOSABLE_POSTGRESQL_DATABASE_BINDING_AND_ALL_SIX_REAL_READ_HANDLERS_AND_SYNTHETIC_STATEMENT_IMPORT_DISPOSITION_AND_RECOVERY_HANDOFF; COLLECTION_EXCLUDES_UNGRANTED_PEER_DRAW_OUTCOMES_REDACTED_FOR_NON_PREPARER_RECONCILIATION_BINDS_SYNTHETIC_DISPOSITION_RECOVERY_CASE_BINDS_PARENT_FACILITY_AND_DISPOSITION_AND_OPEN_RECOVERY_SECOND_GRANT_DENIAL_WITHOUT_RECOVERY_CASE_OR_DISPOSITION_WRITE_AND_CASE_DETAIL_HANDOFF_AND_RESOURCE_DENIALS_CHECKED_BEFORE_PROTECTED_TABLE_READ; NO_REAL_GATEWAY_OPERATOR_APPROVAL_OR_AUDIT_SINK_TESTED",
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--postgres-url",
        help="optional PostgreSQL URL with permission to create and drop temporary databases",
    )
    args = parser.parse_args(argv)
    report = rehearse(args.postgres_url)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["status"] == "SYNTHETIC_REHEARSAL_PASSED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
