import os

import pytest

from tools.postgres_restore_rehearsal import (
    run_rehearsal,
    validate_rehearsal_database_url,
)


def test_postgres_restore_rehearsal_refuses_production_mode(monkeypatch):
    monkeypatch.setenv("COMPUTECREDIT_MODE", "production")
    with pytest.raises(ValueError, match="production"):
        run_rehearsal("postgresql+asyncpg://postgres:postgres@localhost:5432/cc_test")


@pytest.mark.parametrize(
    "bad_url,match",
    [
        ("", "required"),
        ("sqlite+aiosqlite:///./computecredit_test.db", "postgresql"),
        ("postgresql+asyncpg://postgres:postgres@db.example.com:5432/cc_test", "localhost"),
        ("postgresql+asyncpg://postgres:postgres@10.0.0.5:5432/cc_test", "localhost"),
        ("postgresql+asyncpg://postgres:postgres@localhost:5432/computecredit", "_test"),
        ("postgresql://postgres:postgres@127.0.0.1:5432/prod_db", "_test"),
    ],
)
def test_postgres_restore_rehearsal_rejects_non_local_or_non_test_urls(
    monkeypatch, bad_url, match
):
    monkeypatch.delenv("COMPUTECREDIT_MODE", raising=False)
    with pytest.raises(ValueError, match=match):
        validate_rehearsal_database_url(bad_url)


@pytest.mark.parametrize(
    "good_url",
    [
        "postgresql://postgres:postgres@localhost:5432/computecredit_test",
        "postgresql+asyncpg://postgres:postgres@127.0.0.1:5432/computecredit_test",
    ],
)
def test_postgres_restore_rehearsal_accepts_local_test_urls(monkeypatch, good_url):
    monkeypatch.delenv("COMPUTECREDIT_MODE", raising=False)
    parsed = validate_rehearsal_database_url(good_url)
    assert parsed.database == "computecredit_test"


def test_live_postgres_pg_dump_pg_restore_rehearsal():
    database_url = os.environ.get("TEST_DATABASE_URL", "")
    if not database_url.startswith("postgresql"):
        pytest.skip("Live PostgreSQL restore rehearsal requires TEST_DATABASE_URL pointing to PostgreSQL")

    report = run_rehearsal(database_url)
    assert report["status"] == "SYNTHETIC_POSTGRES_RESTORE_REHEARSED"
    assert report["institutional_acceptance"] is False
    assert report["production_rpo_rto"] == "UNMEASURED_SYNTHETIC_DRILL"
    assert report["checks"]["fresh_migration_to_head"] == "PASS"
    assert report["checks"]["pg_dump_custom_format"] == "PASS"
    assert report["checks"]["pg_restore_to_disposable_db"] == "PASS"
    assert report["checks"]["row_counts_and_workspace_binding_match"] == "PASS"
    assert report["checks"]["restored_facility_files_immutability_trigger"] == "PASS"
    assert report["restored_table_counts"] == {
        "workspace_database_binding": 1,
        "deals": 1,
        "facility_files": 1,
    }
