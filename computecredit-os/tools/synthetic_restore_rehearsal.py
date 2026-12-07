"""Rehearse a synthetic SQLite and evidence-store backup/restore in isolation.

This command creates its own temporary database and storage directory. It never
accepts a production database URL or copies application data from the workspace.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

from alembic.config import Config
from alembic.script import ScriptDirectory


ROOT = Path(__file__).resolve().parents[1]
WORKSPACE_ID = "SYNTHETIC-RESTORE-DRILL-WORKSPACE"
BACKUP_FILES = (
    Path("synthetic-lifecycle-dossier-stage0-v7.zip"),
    Path("synthetic-lifecycle-dossier-stage0-v7-replay-trust.sha256"),
    Path("synthetic-stage0-disbursement-trust.json"),
    Path("synthetic-stage0-disbursement-trust.sha256"),
    Path("synthetic-stage0-receipt-trust.json"),
    Path("synthetic-stage0-receipt-trust.sha256"),
    Path("synthetic-stage0-repayment-receipt.bin"),
    Path("synthetic-stage0-payout-statement.csv"),
    Path("synthetic-stage0-distribution-receipt.bin"),
)
TABLES = ("deals", "workspace_database_binding")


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
        timeout=120,
        check=True,
    )


def _storage_manifest(directory: Path) -> dict[str, str]:
    return {
        path.relative_to(directory).as_posix(): _sha256(path)
        for path in sorted(directory.rglob("*"))
        if path.is_file()
    }


def _verify_storage_manifest(directory: Path, expected: dict[str, str]) -> None:
    actual = _storage_manifest(directory)
    if actual.keys() != expected.keys():
        raise ValueError("Restored storage file inventory differs from its backup manifest")
    if actual != expected:
        raise ValueError("Restored storage contains a file with a different digest")


def _seed_synthetic_database(path: Path, env: dict[str, str]) -> None:
    url = f"sqlite+aiosqlite:///{path}"
    migration_env = {**env, "DATABASE_URL": url}
    _run(
        [sys.executable, "-m", "alembic", "-c", str(ROOT / "alembic.ini"), "upgrade", "head"],
        env=migration_env,
    )
    with sqlite3.connect(path) as database:
        database.execute(
            "INSERT INTO workspace_database_binding (id, workspace_id, bound_at) "
            "VALUES (1, ?, ?)",
            (WORKSPACE_ID, datetime.now(timezone.utc).isoformat()),
        )
        database.execute(
            "INSERT INTO deals (id, name, data) VALUES (?, ?, ?)",
            (
                "synthetic-restore-deal",
                "Synthetic restore rehearsal",
                json.dumps({"synthetic": True}),
            ),
        )
        database.commit()


def _database_facts(path: Path) -> dict:
    with sqlite3.connect(path) as database:
        integrity = database.execute("PRAGMA integrity_check").fetchone()[0]
        foreign_key_violations = database.execute("PRAGMA foreign_key_check").fetchall()
        revision_row = database.execute(
            "SELECT version_num FROM alembic_version"
        ).fetchone()
        binding = database.execute(
            "SELECT workspace_id FROM workspace_database_binding WHERE id = 1"
        ).fetchone()
        table_counts = {
            table: database.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
            for table in TABLES
        }
    if integrity != "ok" or foreign_key_violations:
        raise ValueError("Restored database failed SQLite integrity checks")
    if revision_row is None or binding is None:
        raise ValueError("Restored database is missing its migration or workspace binding")
    if binding[0] != WORKSPACE_ID:
        raise ValueError("Restored workspace binding differs from the drill workspace")
    return {
        "integrity": integrity,
        "foreign_key_violations": len(foreign_key_violations),
        "migration_revision": revision_row[0],
        "workspace_binding": binding[0],
        "table_counts": table_counts,
    }


def _verify_restored_binding(database_url: str, env: dict[str, str]) -> None:
    script = """
import asyncio
from apps.api.security.workspace import bind_database_to_workspace

async def main():
    await bind_database_to_workspace("SYNTHETIC-RESTORE-DRILL-WORKSPACE")
    try:
        await bind_database_to_workspace("SYNTHETIC-OTHER-WORKSPACE")
    except RuntimeError as exc:
        if "different workspace" not in str(exc):
            raise
    else:
        raise RuntimeError("restored database accepted a different workspace")

asyncio.run(main())
"""
    _run(
        [sys.executable, "-c", script],
        env={**env, "DATABASE_URL": database_url},
    )


def run_rehearsal() -> dict:
    env = os.environ.copy()
    config = Config(str(ROOT / "alembic.ini"))
    expected_revision = ScriptDirectory.from_config(config).get_current_head()
    with tempfile.TemporaryDirectory(prefix="computecredit-synthetic-restore-") as root:
        workspace = Path(root)
        source_db = workspace / "source.sqlite"
        restored_db = workspace / "restored.sqlite"
        source_storage = workspace / "source-storage"
        restored_storage = workspace / "restored-storage"
        source_storage.mkdir(mode=0o700)
        for relative in BACKUP_FILES:
            shutil.copy2(ROOT / "fixtures" / relative, source_storage / relative.name)
        storage_manifest = _storage_manifest(source_storage)
        _seed_synthetic_database(source_db, env)
        source_facts = _database_facts(source_db)
        with sqlite3.connect(source_db) as source, sqlite3.connect(restored_db) as target:
            source.backup(target)
        shutil.copytree(source_storage, restored_storage)
        facts = _database_facts(restored_db)
        if facts != source_facts:
            raise ValueError("Restored database records differ from the synthetic source")
        if facts["migration_revision"] != expected_revision:
            raise ValueError("Restored database migration head differs from repository head")
        _verify_restored_binding(
            f"sqlite+aiosqlite:///{restored_db}", env
        )
        _verify_storage_manifest(restored_storage, storage_manifest)

        trust_digest = (restored_storage / BACKUP_FILES[1].name).read_text(
            encoding="ascii"
        ).strip()
        dossier_result = _run(
            [
                sys.executable,
                "-m",
                "packages.reviewer.lifecycle_dossier",
                "verify",
                str(restored_storage / BACKUP_FILES[0].name),
                "--decision-replay-trust-bundle-sha256",
                trust_digest,
                "--disbursement-authorization-trust-bundle",
                str(restored_storage / BACKUP_FILES[2].name),
                "--disbursement-authorization-trust-bundle-sha256",
                (restored_storage / BACKUP_FILES[3].name).read_text(encoding="ascii").strip(),
                "--servicing-receipt-trust-bundle",
                str(restored_storage / BACKUP_FILES[4].name),
                "--servicing-receipt-trust-bundle-sha256",
                (restored_storage / BACKUP_FILES[5].name).read_text(encoding="ascii").strip(),
                "--facility-receipt",
                f"{hashlib.sha256((restored_storage / BACKUP_FILES[6].name).read_bytes()).hexdigest()}={restored_storage / BACKUP_FILES[6].name}",
                "--cash-receipt",
                f"{hashlib.sha256((restored_storage / BACKUP_FILES[6].name).read_bytes()).hexdigest()}={restored_storage / BACKUP_FILES[6].name}",
                "--distribution-statement",
                f"{hashlib.sha256((restored_storage / BACKUP_FILES[7].name).read_bytes()).hexdigest()}={restored_storage / BACKUP_FILES[7].name}",
                "--distribution-receipt",
                f"{hashlib.sha256((restored_storage / BACKUP_FILES[8].name).read_bytes()).hexdigest()}={restored_storage / BACKUP_FILES[8].name}",
            ],
            env={**env, "DATABASE_URL": f"sqlite+aiosqlite:///{restored_db}"},
        )
        dossier = json.loads(dossier_result.stdout)
        if (
            dossier.get("integrity_verified") is not True
            or dossier.get("evidence_status") != "SYNTHETIC_DEMONSTRATION"
        ):
            raise ValueError("Restored lifecycle dossier did not verify as synthetic")
        abs_verification = next(
            item["verification"]
            for item in dossier.get("verification", [])
            if item.get("kind") == "abs"
        )
        if abs_verification.get("distribution_statement_reconciliation", {}).get(
            "matched_statement_cents"
        ) != 40_000_000:
            raise ValueError("Restored payout statement did not reconcile to the synthetic plan")
        if abs_verification.get("distribution_receipt_artifact_bytes_status") != (
            "ALL_REQUIRED_BYTES_MATCHED_UNVERIFIED"
        ):
            raise ValueError("Restored investor payout receipt bytes did not verify")
        return {
            "format": "computecredit-synthetic-restore-rehearsal/1",
            "status": "SYNTHETIC_RESTORE_REHEARSAL_PASSED",
            "checks": {
                "fresh_migration_to_head": "PASS",
                "database_integrity_and_foreign_keys": "PASS",
                "isolated_workspace_binding_rejects_rebind": "PASS",
                "persistent_storage_manifest": "PASS",
                "offline_lifecycle_dossier_pinned_replay_statement_and_receipt": "PASS",
            },
            "migration_revision": facts["migration_revision"],
            "restored_table_counts": facts["table_counts"],
            "restored_storage_file_count": len(storage_manifest),
            "lifecycle_dossier_integrity_verified": dossier["integrity_verified"],
            "evidence_status": "SYNTHETIC_ONLY",
            "production_rpo_rto": "NOT_MEASURED",
            "institutional_acceptance": False,
            "scope": (
                "TEMPORARY_SYNTHETIC_SQLITE_AND_EVIDENCE_FILES_ONLY; "
                "NOT_PRODUCTION_BACKUP_COVERAGE_OR_RESTORE_ACCEPTANCE"
            ),
        }


def main() -> int:
    argparse.ArgumentParser(description=__doc__).parse_args()
    report = run_rehearsal()
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
