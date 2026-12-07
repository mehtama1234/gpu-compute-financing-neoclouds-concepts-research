import importlib.util
import json
from pathlib import Path

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError


MIGRATION = (
    Path(__file__).parents[1]
    / "migrations"
    / "versions"
    / "0049_index_oracle_permission_history.py"
)


def test_permission_digest_migration_backfills_only_valid_exact_digests():
    spec = importlib.util.spec_from_file_location("permission_history_migration", MIGRATION)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    digest = "a" * 64
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        connection.execute(text(
            "CREATE TABLE recovery_sale_observations (id TEXT PRIMARY KEY, data JSON NOT NULL)"
        ))
        connection.execute(
            text("INSERT INTO recovery_sale_observations(id, data) VALUES (:id, :data)"),
            [
                {
                    "id": "with-permission",
                    "data": json.dumps({"input": {"permission_evidence": {"permission_sha256": digest}}}),
                },
                {"id": "legacy", "data": json.dumps({"input": {}})},
                {
                    "id": "bad-digest",
                    "data": json.dumps({"input": {"permission_evidence": {"permission_sha256": "A" * 64}}}),
                },
            ],
        )
        context = MigrationContext.configure(connection)
        with Operations.context(context):
            migration.upgrade()
        values = dict(connection.execute(text(
            "SELECT id, permission_sha256 FROM recovery_sale_observations"
        )).all())
        assert values == {
            "with-permission": digest,
            "legacy": None,
            "bad-digest": None,
        }
        with pytest.raises(IntegrityError, match="immutable recovery sale observation"):
            connection.execute(text(
                "UPDATE recovery_sale_observations SET data = '{}' WHERE id = 'legacy'"
            ))
