import asyncio
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from apps.api.db import Base, Deal, WorkspaceDatabaseBinding
from apps.api.main import app  # noqa: F401 - imports every ORM model
from apps.api.security.workspace import (
    APPEND_ONLY_RUNTIME_TABLES,
    MUTABLE_RUNTIME_TABLES,
    READ_ONLY_RUNTIME_TABLES,
    bind_database_to_workspace,
    validate_production_database_role,
)
from tools.synthetic_tenant_isolation_rehearsal import (
    _validate_postgres_rehearsal_url,
    rehearse,
)


def test_production_role_catalog_classifies_every_application_table():
    classified = (
        set(MUTABLE_RUNTIME_TABLES)
        | set(APPEND_ONLY_RUNTIME_TABLES)
        | set(READ_ONLY_RUNTIME_TABLES)
    )
    assert set(Base.metadata.tables) <= classified
    assert "abs_cash_source_allocations" in APPEND_ONLY_RUNTIME_TABLES
    assert "abs_distribution_plans" in APPEND_ONLY_RUNTIME_TABLES
    assert "abs_distribution_receipt_reviews" in APPEND_ONLY_RUNTIME_TABLES
    assert "abs_distribution_statements" in APPEND_ONLY_RUNTIME_TABLES


def _sqlite_session_factory(path: Path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{path}")

    async def initialize():
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)

    asyncio.run(initialize())
    return async_sessionmaker(engine, expire_on_commit=False), engine


def test_workspace_database_binding_is_immutable_and_repeatable(tmp_path):
    sessions, engine = _sqlite_session_factory(tmp_path / "workspace.sqlite")

    async def bind_and_read():
        await bind_database_to_workspace("institution-alpha", session_factory=sessions)
        await bind_database_to_workspace("institution-alpha", session_factory=sessions)
        async with sessions() as session:
            binding = await session.get(WorkspaceDatabaseBinding, 1)
            assert binding.workspace_id == "institution-alpha"

    asyncio.run(bind_and_read())
    with pytest.raises(RuntimeError, match="different workspace"):
        asyncio.run(
            bind_database_to_workspace("institution-beta", session_factory=sessions)
        )
    asyncio.run(engine.dispose())


def test_workspace_database_binding_refuses_preexisting_application_records(tmp_path):
    sessions, engine = _sqlite_session_factory(tmp_path / "populated.sqlite")

    async def insert_existing_record():
        async with sessions.begin() as session:
            session.add(Deal(id="existing-deal", name="Existing record", data={}))

    asyncio.run(insert_existing_record())
    with pytest.raises(RuntimeError, match="already contains application records"):
        asyncio.run(
            bind_database_to_workspace("institution-alpha", session_factory=sessions)
        )
    asyncio.run(engine.dispose())


@pytest.mark.parametrize("workspace_id", ["", "   ", "x" * 129])
def test_workspace_database_binding_rejects_missing_or_oversized_workspace(
    tmp_path, workspace_id
):
    sessions, engine = _sqlite_session_factory(
        tmp_path / f"invalid-{len(workspace_id)}.sqlite"
    )
    with pytest.raises(RuntimeError, match="valid COMPUTECREDIT_WORKSPACE_ID"):
        asyncio.run(
            bind_database_to_workspace(workspace_id, session_factory=sessions)
        )
    asyncio.run(engine.dispose())


def test_postgres_isolation_rehearsal_requires_local_test_database(monkeypatch):
    url = _validate_postgres_rehearsal_url(
        "postgresql+asyncpg://tester:secret@localhost:5432/credit_test"
    )
    assert url.database == "credit_test"

    with pytest.raises(ValueError, match="local test server"):
        _validate_postgres_rehearsal_url(
            "postgresql+asyncpg://tester:secret@db.example.com:5432/credit_test"
        )
    with pytest.raises(ValueError, match="name ending in _test"):
        _validate_postgres_rehearsal_url(
            "postgresql+asyncpg://tester:secret@localhost:5432/credit"
        )

    monkeypatch.setenv("COMPUTECREDIT_MODE", "production")
    with pytest.raises(ValueError, match="disabled in production mode"):
        _validate_postgres_rehearsal_url(
            "postgresql+asyncpg://tester:secret@localhost:5432/credit_test"
        )


def test_synthetic_tenant_rehearsal_runs_real_deal_handler_and_denies_before_query():
    report = rehearse()

    assert report["format"] == "computecredit-synthetic-tenant-isolation-rehearsal/9"
    assert report["status"] == "SYNTHETIC_REHEARSAL_PASSED"
    assert report["institutional_acceptance"] is False
    assert "REAL_DEAL_DETAIL_COLLECTION_RELATED_RED_FLAGS_DRAW_HISTORY_STATEMENT_RECONCILIATION_AND_RECOVERY_CASE_HANDLERS" in report["scope"]
    assert report["checks"][
        "alpha_matching_assertion_and_exact_grant_reads_own_record"
    ]
    assert report["checks"]["beta_matching_assertion_and_exact_grant_reads_own_record"]
    assert report["checks"]["alpha_collection_filters_to_exact_grant"]
    assert report["checks"]["beta_collection_filters_to_exact_grant"]
    assert report["checks"]["alpha_red_flags_include_only_granted_facility"]
    assert report["checks"]["beta_red_flags_include_only_granted_facility"]
    assert report["checks"]["alpha_rejects_ungranted_red_flags_before_database_read"]
    assert report["checks"]["alpha_draw_history_scoped_and_outcome_redacted"]
    assert report["checks"]["beta_draw_history_scoped_and_outcome_redacted"]
    assert report["checks"]["alpha_rejects_ungranted_draw_history_before_database_read"]
    assert report["checks"]["alpha_statement_reconciliation_scoped"]
    assert report["checks"]["beta_statement_reconciliation_scoped"]
    assert report["checks"][
        "alpha_rejects_ungranted_statement_history_before_database_read"
    ]
    assert report["checks"]["alpha_statement_escalation_requires_recovery_grant_and_hands_off_case"]
    assert report["checks"]["beta_statement_escalation_requires_recovery_grant_and_hands_off_case"]
    assert report["checks"][
        "alpha_rejects_ungranted_statement_disposition_before_database_read"
    ]
    assert report["checks"]["alpha_recovery_case_and_disposition_scoped"]
    assert report["checks"]["beta_recovery_case_and_disposition_scoped"]
    assert report["checks"][
        "alpha_rejects_ungranted_recovery_case_before_database_read"
    ]
    assert report["checks"]["alpha_rejects_beta_assertion_before_database_read"]
    assert report["checks"]["beta_rejects_alpha_assertion_before_database_read"]
    assert report["checks"][
        "alpha_rejects_ungranted_same_workspace_resource_before_database_read"
    ]


class _Result:
    def __init__(self, privileges):
        self.privileges = privileges

    def mappings(self):
        return self

    def one(self):
        return self.privileges


class _Session:
    def __init__(self, privileges, dialect="postgresql"):
        self.privileges = privileges
        self.dialect = type("Dialect", (), {"name": dialect})()
        self.executed = False

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return False

    def get_bind(self):
        return type("Bind", (), {"dialect": self.dialect})()

    async def execute(self, _statement):
        self.executed = True
        return _Result(self.privileges)


def _session_factory(session):
    return lambda: session


def test_production_database_role_accepts_unprivileged_postgresql_role():
    session = _Session(
        {
            "is_superuser": False,
            "bypasses_row_security": False,
            "can_create_databases": False,
            "can_manage_roles": False,
            "can_replicate": False,
            "can_create_database_objects": False,
            "can_create_schema_objects": False,
            "owns_application_objects": False,
            "missing_required_table_dml": False,
            "missing_required_append_only_table_privileges": False,
            "missing_required_read_only_table_privileges": False,
            "missing_required_cleanup_function_privilege": False,
            "has_unapproved_security_definer_execution": False,
            "has_unneeded_table_privileges": False,
            "missing_required_sequence_privileges": False,
        }
    )

    assert (
        asyncio.run(
            validate_production_database_role(session_factory=_session_factory(session))
        )
        is None
    )
    assert session.executed is True


@pytest.mark.parametrize(
    "privilege",
    [
        "is_superuser",
        "bypasses_row_security",
        "can_create_databases",
        "can_manage_roles",
        "can_replicate",
        "can_create_database_objects",
        "can_create_schema_objects",
        "owns_application_objects",
        "missing_required_table_dml",
        "missing_required_append_only_table_privileges",
        "missing_required_read_only_table_privileges",
        "missing_required_cleanup_function_privilege",
        "has_unapproved_security_definer_execution",
        "has_unneeded_table_privileges",
        "missing_required_sequence_privileges",
    ],
)
def test_production_database_role_rejects_each_privileged_capability(privilege):
    privileges = {
        "is_superuser": False,
        "bypasses_row_security": False,
        "can_create_databases": False,
        "can_manage_roles": False,
        "can_replicate": False,
        "can_create_database_objects": False,
        "can_create_schema_objects": False,
        "owns_application_objects": False,
        "missing_required_table_dml": False,
        "missing_required_append_only_table_privileges": False,
        "missing_required_read_only_table_privileges": False,
        "missing_required_cleanup_function_privilege": False,
        "has_unapproved_security_definer_execution": False,
        "has_unneeded_table_privileges": False,
        "missing_required_sequence_privileges": False,
    }
    privileges[privilege] = True

    with pytest.raises(RuntimeError, match="database role is privileged"):
        asyncio.run(
            validate_production_database_role(
                session_factory=_session_factory(_Session(privileges))
            )
        )


def test_production_database_role_rejects_non_postgresql_database():
    session = _Session({}, dialect="sqlite")

    with pytest.raises(RuntimeError, match="must use PostgreSQL"):
        asyncio.run(
            validate_production_database_role(session_factory=_session_factory(session))
        )

    assert session.executed is False
