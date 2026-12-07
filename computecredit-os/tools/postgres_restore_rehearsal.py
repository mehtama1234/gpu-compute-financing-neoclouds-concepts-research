"""Rehearse a disposable local PostgreSQL 16 pg_dump/pg_restore cycle in isolation.

This command creates two randomly named disposable databases on a local PostgreSQL
instance whose configured test database name ends in ``_test``. It refuses to run in
production mode or against any remote or non-``_test`` database URL.
"""

from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import uuid

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import create_async_engine

ROOT = Path(__file__).resolve().parents[1]
WORKSPACE_ID = "SYNTHETIC-POSTGRES-RESTORE-DRILL-WORKSPACE"
DEAL_ID = "synthetic-pg-restore-deal"
FACILITY_FILE_ID = "synthetic-pg-restore-file"
ALLOWED_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1"})
ALLOWED_SCHEMES = frozenset({"postgresql", "postgresql+asyncpg"})
TABLES = ("workspace_database_binding", "deals", "facility_files")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _run(command: list[str], *, env: dict[str, str]) -> subprocess.CompletedProcess:
    return subprocess.run(
        command,
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
        check=True,
    )


def validate_rehearsal_database_url(base_url: str) -> URL:
    """Validate that base_url targets a local PostgreSQL *_test database."""
    if os.getenv("COMPUTECREDIT_MODE", "").strip().lower() == "production":
        raise ValueError(
            "Refusing to run synthetic PostgreSQL restore rehearsal when COMPUTECREDIT_MODE=production"
        )
    if not isinstance(base_url, str) or not base_url.strip():
        raise ValueError("A local PostgreSQL *_test database URL is required")
    try:
        parsed = make_url(base_url.strip())
    except Exception as exc:
        raise ValueError(f"Invalid PostgreSQL database URL: {exc}") from exc
    if parsed.drivername not in ALLOWED_SCHEMES:
        raise ValueError(
            "PostgreSQL restore rehearsal requires a postgresql:// or postgresql+asyncpg:// URL"
        )
    host = (parsed.host or "").strip().lower()
    if host not in ALLOWED_LOCAL_HOSTS:
        raise ValueError(
            "PostgreSQL restore rehearsal is restricted to localhost or 127.0.0.1"
        )
    database = (parsed.database or "").strip()
    if not database or not database.endswith("_test"):
        raise ValueError(
            "PostgreSQL restore rehearsal requires a base database name ending in '_test'"
        )
    return parsed


def _async_url(parsed: URL, database: str) -> URL:
    return parsed.set(drivername="postgresql+asyncpg", database=database)


def _pg_cli_args_and_env(
    parsed: URL, database: str, base_env: dict[str, str]
) -> tuple[list[str], dict[str, str]]:
    env = base_env.copy()
    args = ["-h", parsed.host or "localhost"]
    if parsed.port is not None:
        args.extend(["-p", str(parsed.port)])
    if parsed.username:
        args.extend(["-U", parsed.username])
    if parsed.password is not None:
        env["PGPASSWORD"] = parsed.password
    args.extend(["-d", database])
    return args, env


async def _create_database(admin_url: URL, db_name: str) -> None:
    engine = create_async_engine(admin_url, isolation_level="AUTOCOMMIT")
    try:
        async with engine.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{db_name}"'))
    finally:
        await engine.dispose()


async def _drop_database(admin_url: URL, db_name: str) -> None:
    engine = create_async_engine(admin_url, isolation_level="AUTOCOMMIT")
    try:
        async with engine.connect() as conn:
            await conn.execute(
                text(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname = :db_name AND pid <> pg_backend_pid()"
                ),
                {"db_name": db_name},
            )
            await conn.execute(text(f'DROP DATABASE IF EXISTS "{db_name}"'))
    finally:
        await engine.dispose()


async def _seed_source_database(src_url: URL) -> None:
    engine = create_async_engine(src_url)
    try:
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO workspace_database_binding (id, workspace_id, bound_at) "
                    "VALUES (1, :workspace_id, :bound_at)"
                ),
                {
                    "workspace_id": WORKSPACE_ID,
                    "bound_at": datetime.now(timezone.utc),
                },
            )
            await conn.execute(
                text(
                    "INSERT INTO deals (id, name, data) "
                    "VALUES (:id, :name, CAST(:data AS json))"
                ),
                {
                    "id": DEAL_ID,
                    "name": "Synthetic PostgreSQL restore rehearsal",
                    "data": json.dumps({"synthetic": True}),
                },
            )
            await conn.execute(
                text(
                    "INSERT INTO facility_files (id, deal_id, data) "
                    "VALUES (:id, :deal_id, CAST(:data AS json))"
                ),
                {
                    "id": FACILITY_FILE_ID,
                    "deal_id": DEAL_ID,
                    "data": json.dumps({"synthetic": True, "immutable": True}),
                },
            )
    finally:
        await engine.dispose()


async def _database_facts(db_url: URL) -> dict:
    engine = create_async_engine(db_url)
    try:
        async with engine.connect() as conn:
            revision = await conn.scalar(
                text("SELECT version_num FROM alembic_version")
            )
            binding = await conn.scalar(
                text("SELECT workspace_id FROM workspace_database_binding WHERE id = 1")
            )
            table_counts = {}
            for table in TABLES:
                table_counts[table] = int(
                    await conn.scalar(text(f'SELECT COUNT(*) FROM "{table}"'))
                )
    finally:
        await engine.dispose()

    if revision is None or binding is None:
        raise ValueError(
            "Database is missing its alembic_version revision or workspace_database_binding row"
        )
    if binding != WORKSPACE_ID:
        raise ValueError("Workspace binding differs from the synthetic drill workspace")
    return {
        "migration_revision": revision,
        "workspace_binding": binding,
        "table_counts": table_counts,
    }


async def _verify_facility_files_immutability_trigger(dst_url: URL) -> None:
    engine = create_async_engine(dst_url)
    try:
        async with engine.begin() as conn:
            try:
                await conn.execute(
                    text(
                        "UPDATE facility_files SET data = CAST(:data AS json) "
                        "WHERE id = :id"
                    ),
                    {
                        "id": FACILITY_FILE_ID,
                        "data": json.dumps({"synthetic": True, "mutated": True}),
                    },
                )
            except DBAPIError:
                return
        raise ValueError(
            "Restored facility_files row accepted UPDATE; BEFORE UPDATE immutability trigger was not enforced"
        )
    finally:
        await engine.dispose()


def run_rehearsal(base_url: str | None = None) -> dict:
    """Run an isolated PostgreSQL 16 pg_dump/pg_restore rehearsal using two disposable DBs."""
    if os.getenv("COMPUTECREDIT_MODE", "").strip().lower() == "production":
        raise ValueError(
            "Refusing to run synthetic PostgreSQL restore rehearsal when COMPUTECREDIT_MODE=production"
        )
    effective_url = (
        base_url if base_url is not None else os.environ.get("TEST_DATABASE_URL", "")
    )
    parsed = validate_rehearsal_database_url(effective_url)

    pg_dump_bin = shutil.which("pg_dump")
    pg_restore_bin = shutil.which("pg_restore")
    if not pg_dump_bin or not pg_restore_bin:
        raise RuntimeError(
            "pg_dump and pg_restore binaries must be installed on PATH for PostgreSQL restore rehearsal"
        )

    config = Config(str(ROOT / "alembic.ini"))
    expected_revision = ScriptDirectory.from_config(config).get_current_head()

    suffix = uuid.uuid4().hex[:12]
    src_db = f"cc_restore_src_{suffix}_test"
    dst_db = f"cc_restore_dst_{suffix}_test"
    admin_url = _async_url(parsed, parsed.database)
    src_url = _async_url(parsed, src_db)
    dst_url = _async_url(parsed, dst_db)
    env = os.environ.copy()

    src_created = False
    dst_created = False
    try:
        asyncio.run(_create_database(admin_url, src_db))
        src_created = True
        asyncio.run(_create_database(admin_url, dst_db))
        dst_created = True

        migration_env = {
            **env,
            "DATABASE_URL": src_url.render_as_string(hide_password=False),
        }
        _run(
            [
                sys.executable,
                "-m",
                "alembic",
                "-c",
                str(ROOT / "alembic.ini"),
                "upgrade",
                "head",
            ],
            env=migration_env,
        )
        asyncio.run(_seed_source_database(src_url))
        src_facts = asyncio.run(_database_facts(src_url))

        with tempfile.TemporaryDirectory(
            prefix="computecredit-pg-restore-"
        ) as temp_dir:
            dump_path = Path(temp_dir) / "synthetic_source.dump"
            dump_args, dump_env = _pg_cli_args_and_env(parsed, src_db, env)
            _run(
                [
                    pg_dump_bin,
                    "--format=custom",
                    "--no-owner",
                    "--no-privileges",
                    "--file",
                    str(dump_path),
                    *dump_args,
                ],
                env=dump_env,
            )
            dump_bytes = dump_path.stat().st_size
            dump_sha256 = _sha256(dump_path)

            restore_args, restore_env = _pg_cli_args_and_env(parsed, dst_db, env)
            restore_proc = subprocess.run(
                [
                    pg_restore_bin,
                    "--no-owner",
                    "--no-privileges",
                    "--no-comments",
                    *restore_args,
                    str(dump_path),
                ],
                cwd=ROOT,
                env=restore_env,
                capture_output=True,
                text=True,
                timeout=120,
                check=False,
            )
            if restore_proc.returncode != 0:
                stderr_lines = [
                    line.strip()
                    for line in (restore_proc.stderr or "").splitlines()
                    if line.strip()
                ]
                error_lines = [
                    line
                    for line in stderr_lines
                    if "error:" in line.lower()
                    and 'unrecognized configuration parameter "transaction_timeout"'
                    not in line.lower()
                    and "errors ignored on restore" not in line.lower()
                ]
                if error_lines or not stderr_lines:
                    raise RuntimeError(
                        f"pg_restore failed (exit {restore_proc.returncode}): "
                        + " | ".join(stderr_lines[-10:])
                    )

        dst_facts = asyncio.run(_database_facts(dst_url))
        if dst_facts != src_facts:
            raise ValueError(
                "Restored PostgreSQL database facts differ from the synthetic source database"
            )
        if dst_facts["migration_revision"] != expected_revision:
            raise ValueError(
                "Restored PostgreSQL migration revision differs from repository head"
            )
        asyncio.run(_verify_facility_files_immutability_trigger(dst_url))

        return {
            "format": "computecredit-postgres-restore-rehearsal/1",
            "status": "SYNTHETIC_POSTGRES_RESTORE_REHEARSED",
            "checks": {
                "fresh_migration_to_head": "PASS",
                "pg_dump_custom_format": "PASS",
                "pg_restore_to_disposable_db": "PASS",
                "row_counts_and_workspace_binding_match": "PASS",
                "restored_facility_files_immutability_trigger": "PASS",
            },
            "migration_revision": dst_facts["migration_revision"],
            "workspace_binding": dst_facts["workspace_binding"],
            "restored_table_counts": dst_facts["table_counts"],
            "dump_bytes": dump_bytes,
            "dump_sha256": dump_sha256,
            "evidence_status": "SYNTHETIC_ONLY",
            "production_rpo_rto": "UNMEASURED_SYNTHETIC_DRILL",
            "institutional_acceptance": False,
            "scope": (
                "DISPOSABLE_LOCAL_SYNTHETIC_POSTGRESQL_REHEARSAL_ONLY; "
                "NOT_PRODUCTION_BACKUP_COVERAGE_RPO_RTO_OR_INSTITUTIONAL_ACCEPTANCE"
            ),
        }
    finally:
        if dst_created:
            asyncio.run(_drop_database(admin_url, dst_db))
        if src_created:
            asyncio.run(_drop_database(admin_url, src_db))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--database-url",
        default=None,
        help="local PostgreSQL *_test URL (defaults to TEST_DATABASE_URL)",
    )
    args = parser.parse_args(argv)
    report = run_rehearsal(args.database_url)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
