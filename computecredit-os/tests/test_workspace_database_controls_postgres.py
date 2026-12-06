import asyncio
import os
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.engine import make_url

from apps.api.security.workspace import (
    APPEND_ONLY_RUNTIME_TABLES,
    READ_ONLY_RUNTIME_TABLES,
    validate_production_database_role,
)
from tools.production_database_role_probe import probe as probe_database_role


@pytest.mark.parametrize(
    "capability",
    [
        None,
        "superuser",
        "bypassrls",
        "createdb",
        "createrole",
        "replication",
        "database_create",
        "schema_create",
        "owns_table",
        "unclassified_table",
        "missing_table_dml",
        "missing_append_only_table_privilege",
        "mutable_append_only_table",
        "mutable_immutable_business_table",
        "missing_read_only_table_privilege",
        "mutable_read_only_table",
        "mutable_workspace_assertion_revocations",
        "missing_cleanup_function_privilege",
        "direct_cleanup_table_delete",
        "unneeded_table_privilege",
        "missing_sequence_privilege",
        "unapproved_security_definer_execute",
    ],
    ids=[
        "least-privilege",
        "superuser",
        "bypassrls",
        "createdb",
        "createrole",
        "replication",
        "database-create",
        "schema-create",
        "owns-table",
        "unclassified-table",
        "missing-table-dml",
        "missing-append-only-table-privilege",
        "mutable-append-only-table",
        "mutable-immutable-business-table",
        "missing-read-only-table-privilege",
        "mutable-read-only-table",
        "mutable-workspace-assertion-revocations",
        "missing-cleanup-function-privilege",
        "direct-cleanup-table-delete",
        "unneeded-table-privilege",
        "missing-sequence-privilege",
        "unapproved-security-definer-execute",
    ],
)
def test_postgresql_role_guard_uses_effective_runtime_privileges(capability):
    database_url = os.environ.get("TEST_DATABASE_URL", "")
    if not database_url.startswith("postgresql"):
        pytest.skip("Live role check requires the PostgreSQL CI test database")

    role_name = "cc_guard_" + uuid.uuid4().hex[:16]
    table_name = "cc_guard_" + uuid.uuid4().hex[:16]
    password = "cc" + uuid.uuid4().hex

    async def exercise():
        admin_engine = create_async_engine(database_url)
        role_created = False
        role_engine = None
        database_name = None
        schema_name = None
        created_version_table = False
        created_function = False
        try:
            async with admin_engine.begin() as connection:
                database_name = await connection.scalar(
                    text("SELECT current_database()")
                )
                schema_name = await connection.scalar(
                    text("SELECT current_schema()")
                )
                alembic_version = await connection.scalar(
                    text("SELECT to_regclass(:relation)"),
                    {"relation": f'{schema_name}.alembic_version'},
                )
                if alembic_version is None:
                    await connection.execute(
                        text(
                            f'CREATE TABLE "{schema_name}"."alembic_version" '
                            '(version_num VARCHAR(32) PRIMARY KEY)'
                        )
                    )
                    created_version_table = True
                await connection.execute(
                    text(f'CREATE ROLE "{role_name}" LOGIN PASSWORD \'{password}\'')
                )
                role_created = True
                await connection.execute(
                    text(
                        f'GRANT CONNECT ON DATABASE "{database_name}" TO "{role_name}"'
                    )
                )
                await connection.execute(
                    text(f'GRANT USAGE ON SCHEMA "{schema_name}" TO "{role_name}"')
                )
                await connection.execute(
                    text(
                        f'GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES '
                        f'IN SCHEMA "{schema_name}" TO "{role_name}"'
                    )
                )
                immutable_tables = ", ".join(
                    f'"{schema_name}"."{name}"'
                    for name in APPEND_ONLY_RUNTIME_TABLES
                )
                read_only_tables = ", ".join(
                    f'"{schema_name}"."{name}"'
                    for name in READ_ONLY_RUNTIME_TABLES
                )
                await connection.execute(
                    text(
                        f'REVOKE UPDATE, DELETE ON {immutable_tables} '
                        f'FROM "{role_name}"'
                    )
                )
                await connection.execute(
                    text(
                        f'REVOKE INSERT, UPDATE, DELETE ON '
                        f'{read_only_tables} '
                        f'FROM "{role_name}"'
                    )
                )
                await connection.execute(
                    text(
                        f'GRANT EXECUTE ON FUNCTION '
                        f'"{schema_name}".expire_custodian_assertion_uses() '
                        f'TO "{role_name}"'
                    )
                )
                await connection.execute(
                    text(
                        f'GRANT USAGE, SELECT, UPDATE ON ALL SEQUENCES '
                        f'IN SCHEMA "{schema_name}" TO "{role_name}"'
                    )
                )
                if capability == "missing_table_dml":
                    await connection.execute(
                        text(
                            f'REVOKE DELETE ON ALL TABLES '
                            f'IN SCHEMA "{schema_name}" FROM "{role_name}"'
                        )
                    )
                elif capability == "missing_append_only_table_privilege":
                    await connection.execute(
                        text(
                            f'REVOKE INSERT ON "{schema_name}"."workspace_access_attempts" '
                            f'FROM "{role_name}"'
                        )
                    )
                elif capability == "mutable_append_only_table":
                    await connection.execute(
                        text(
                            f'GRANT UPDATE ON "{schema_name}"."workspace_access_attempts" '
                            f'TO "{role_name}"'
                        )
                    )
                elif capability == "mutable_immutable_business_table":
                    await connection.execute(
                        text(
                            f'GRANT DELETE ON "{schema_name}"."draw_reviews" '
                            f'TO "{role_name}"'
                        )
                    )
                elif capability == "missing_cleanup_function_privilege":
                    await connection.execute(
                        text(
                            f'REVOKE EXECUTE ON FUNCTION '
                            f'"{schema_name}".expire_custodian_assertion_uses() '
                            f'FROM "{role_name}"'
                        )
                    )
                elif capability == "direct_cleanup_table_delete":
                    await connection.execute(
                        text(
                            f'GRANT DELETE ON '
                            f'"{schema_name}"."custodian_assertion_uses" '
                            f'TO "{role_name}"'
                        )
                    )
                elif capability in {
                    "missing_read_only_table_privilege",
                    "mutable_read_only_table",
                    "mutable_workspace_assertion_revocations",
                }:
                    if capability == "missing_read_only_table_privilege":
                        await connection.execute(
                            text(
                                f'REVOKE SELECT ON "{schema_name}"."alembic_version" '
                                f'FROM "{role_name}"'
                            )
                        )
                    elif capability == "mutable_workspace_assertion_revocations":
                        await connection.execute(
                            text(
                                f'GRANT INSERT ON "{schema_name}".'
                                f'"workspace_assertion_revocations" '
                                f'TO "{role_name}"'
                            )
                        )
                    else:
                        await connection.execute(
                            text(
                                f'GRANT INSERT ON "{schema_name}"."alembic_version" '
                                f'TO "{role_name}"'
                            )
                        )
                elif capability == "unneeded_table_privilege":
                    await connection.execute(
                        text(
                            f'GRANT TRUNCATE ON ALL TABLES '
                            f'IN SCHEMA "{schema_name}" TO "{role_name}"'
                        )
                    )
                elif capability == "missing_sequence_privilege":
                    await connection.execute(
                        text(
                            f'REVOKE UPDATE ON ALL SEQUENCES '
                            f'IN SCHEMA "{schema_name}" FROM "{role_name}"'
                        )
                    )
                if capability == "superuser":
                    await connection.execute(
                        text(f'ALTER ROLE "{role_name}" SUPERUSER')
                    )
                elif capability == "bypassrls":
                    await connection.execute(
                        text(f'ALTER ROLE "{role_name}" BYPASSRLS')
                    )
                elif capability == "createdb":
                    await connection.execute(
                        text(f'ALTER ROLE "{role_name}" CREATEDB')
                    )
                elif capability == "createrole":
                    await connection.execute(
                        text(f'ALTER ROLE "{role_name}" CREATEROLE')
                    )
                elif capability == "replication":
                    await connection.execute(
                        text(f'ALTER ROLE "{role_name}" REPLICATION')
                    )
                elif capability == "database_create":
                    await connection.execute(
                        text(
                            f'GRANT CREATE ON DATABASE "{database_name}" TO "{role_name}"'
                        )
                    )
                elif capability == "schema_create":
                    await connection.execute(
                        text(
                            f'GRANT CREATE ON SCHEMA "{schema_name}" TO "{role_name}"'
                        )
                    )
                elif capability == "owns_table":
                    await connection.execute(
                        text(
                            f'GRANT CREATE ON SCHEMA "{schema_name}" TO "{role_name}"'
                        )
                    )
                    await connection.execute(
                        text(f'CREATE TABLE "{table_name}" (id integer)')
                    )
                    await connection.execute(
                        text(f'ALTER TABLE "{table_name}" OWNER TO "{role_name}"')
                    )
                    await connection.execute(
                        text(
                            f'REVOKE CREATE ON SCHEMA "{schema_name}" FROM "{role_name}"'
                        )
                    )
                elif capability == "unclassified_table":
                    await connection.execute(
                        text(f'CREATE TABLE "{table_name}" (id integer)')
                    )
                    await connection.execute(
                        text(
                            f'GRANT SELECT, INSERT, UPDATE, DELETE ON '
                            f'"{table_name}" TO "{role_name}"'
                        )
                    )
                elif capability == "unapproved_security_definer_execute":
                    await connection.execute(
                        text(
                            f'CREATE FUNCTION "{schema_name}"."{table_name}"() '
                            "RETURNS integer LANGUAGE SQL SECURITY DEFINER "
                            "AS 'SELECT 1'"
                        )
                    )
                    created_function = True

            role_url = make_url(database_url).set(
                username=role_name,
                password=password,
            )
            role_engine = create_async_engine(role_url)
            session_factory = async_sessionmaker(role_engine, expire_on_commit=False)
            if capability is None:
                assert (
                    await validate_production_database_role(
                        session_factory=session_factory
                    )
                    is None
                )
                async with session_factory() as session:
                    transaction = await session.begin()
                    expired_jti = "cleanup_expired_" + uuid.uuid4().hex
                    active_jti = "cleanup_active_" + uuid.uuid4().hex
                    await session.execute(
                        text(
                            "INSERT INTO custodian_assertion_uses "
                            "(jti, subject, expires_at) VALUES "
                            "(:expired, 'synthetic-test', :expired_at), "
                            "(:active, 'synthetic-test', :active_at)"
                        ),
                        {
                            "expired": expired_jti,
                            "active": active_jti,
                            "expired_at": datetime.now(timezone.utc) - timedelta(days=1),
                            "active_at": datetime.now(timezone.utc) + timedelta(days=1),
                        },
                    )
                    await session.execute(
                        text("SELECT public.expire_custodian_assertion_uses()")
                    )
                    expired_exists = await session.scalar(
                        text(
                            "SELECT EXISTS(SELECT 1 FROM custodian_assertion_uses "
                            "WHERE jti = :jti)"
                        ),
                        {"jti": expired_jti},
                    )
                    active_exists = await session.scalar(
                        text(
                            "SELECT EXISTS(SELECT 1 FROM custodian_assertion_uses "
                            "WHERE jti = :jti)"
                        ),
                        {"jti": active_jti},
                    )
                    await transaction.rollback()
                    assert not expired_exists
                    assert active_exists
                probe_report = await probe_database_role(
                    role_url.render_as_string(hide_password=False)
                )
                assert probe_report["status"] == "PASS", probe_report
            else:
                with pytest.raises(RuntimeError, match="database role is privileged"):
                    await validate_production_database_role(
                        session_factory=session_factory
                    )
                probe_report = await probe_database_role(
                    role_url.render_as_string(hide_password=False)
                )
                assert probe_report["status"] == "FAIL", probe_report
        finally:
            if role_engine is not None:
                await role_engine.dispose()
            if role_created:
                async with admin_engine.begin() as connection:
                    if created_function and schema_name:
                        await connection.execute(
                            text(
                                f'DROP FUNCTION IF EXISTS "{schema_name}"."{table_name}"()'
                            )
                        )
                    if capability in {"owns_table", "unclassified_table"} and table_name:
                        await connection.execute(
                            text(f'DROP TABLE IF EXISTS "{table_name}"')
                        )
                    if database_name:
                        await connection.execute(
                            text(
                                f'REVOKE CONNECT ON DATABASE "{database_name}" FROM "{role_name}"'
                            )
                        )
                        await connection.execute(
                            text(
                                f'REVOKE CREATE ON DATABASE "{database_name}" FROM "{role_name}"'
                            )
                        )
                    if schema_name:
                        await connection.execute(
                            text(
                                f'REVOKE ALL PRIVILEGES ON ALL TABLES '
                                f'IN SCHEMA "{schema_name}" FROM "{role_name}"'
                            )
                        )
                        await connection.execute(
                            text(
                                f'REVOKE ALL PRIVILEGES ON ALL SEQUENCES '
                                f'IN SCHEMA "{schema_name}" FROM "{role_name}"'
                            )
                        )
                        await connection.execute(
                            text(
                                f'REVOKE ALL PRIVILEGES ON ALL FUNCTIONS '
                                f'IN SCHEMA "{schema_name}" FROM "{role_name}"'
                            )
                        )
                        await connection.execute(
                            text(
                                f'REVOKE USAGE, CREATE ON SCHEMA "{schema_name}" FROM "{role_name}"'
                            )
                        )
                    await connection.execute(text(f'DROP ROLE "{role_name}"'))
                    if created_version_table and schema_name:
                        await connection.execute(
                            text(f'DROP TABLE "{schema_name}"."alembic_version"')
                        )
            await admin_engine.dispose()

    asyncio.run(exercise())
