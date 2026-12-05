#!/usr/bin/env python3
"""Run the application's read-only PostgreSQL runtime-role guard.

The probe connects only to the explicitly supplied application database URL.
It executes the same catalog privilege check used by application startup and
never prints the URL, database name, host, or credentials. A successful result
is a dated repository diagnostic, not an institution's acceptance.
"""

import argparse
import asyncio
from datetime import datetime, timezone
import json
import os
from pathlib import Path

from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from apps.api.security.workspace import validate_production_database_role
from tools.production_preflight import read_env_file


def _report(status: str, detail: str, *, checked_at: str | None = None) -> dict:
    return {
        "format": "computecredit-production-database-role-probe/1",
        "evidence_classification": "OPERATOR_RUN_REPOSITORY_DIAGNOSTIC",
        "status": status,
        "detail": detail,
        "checked_at_utc": checked_at or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "scope": "READ_ONLY_POSTGRESQL_CATALOG_PRIVILEGE_CHECK; DOES_NOT_PROVE_DEPLOYMENT_IDENTITY_OR_INSTITUTIONAL_ACCEPTANCE",
        "institutional_acceptance": False,
    }


async def probe(database_url: str) -> dict:
    try:
        url = make_url(database_url)
        if url.get_backend_name() != "postgresql":
            return _report("BLOCKED", "runtime database URL must target PostgreSQL")
    except Exception:
        return _report("BLOCKED", "runtime database URL is invalid")

    engine = create_async_engine(database_url, pool_pre_ping=True)
    try:
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        await validate_production_database_role(session_factory=sessions)
        return _report("PASS", "application startup privilege guard passed for the connected runtime role")
    except RuntimeError as exc:
        if str(exc).startswith("Production application database must use PostgreSQL"):
            return _report("BLOCKED", "connected database is not PostgreSQL")
        if str(exc).startswith("Production application database role is privileged"):
            return _report("FAIL", "runtime role violates the application's required privilege baseline")
        return _report("UNAVAILABLE", "database privilege check could not be completed")
    except Exception:
        # SQLAlchemy and driver exceptions can include the full connection URL.
        return _report("UNAVAILABLE", "database privilege check could not connect or complete")
    finally:
        await engine.dispose()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, help="simple KEY=VALUE file; values are never printed")
    args = parser.parse_args(argv)
    try:
        env = dict(os.environ)
        if args.env_file:
            env.update(read_env_file(args.env_file))
    except (OSError, UnicodeDecodeError, ValueError):
        report = _report("BLOCKED", "environment file could not be read")
    else:
        database_url = env.get("APPLICATION_DATABASE_URL", "").strip()
        if not database_url:
            report = _report("BLOCKED", "APPLICATION_DATABASE_URL is required")
        else:
            report = asyncio.run(probe(database_url))
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
