import importlib.util
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations


MIGRATION = (
    Path(__file__).parents[1]
    / "migrations"
    / "versions"
    / "0035_abs_pool_membership_index.py"
)


def test_migration_backfills_memberships_and_makes_index_append_only():
    spec = importlib.util.spec_from_file_location("abs_pool_membership_migration", MIGRATION)
    migration = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(migration)

    engine = sa.create_engine("sqlite://")
    metadata = sa.MetaData()
    deals = sa.Table(
        "deals",
        metadata,
        sa.Column("id", sa.String(36), primary_key=True),
    )
    pools = sa.Table(
        "abs_pools",
        metadata,
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("data", sa.JSON(), nullable=False),
    )
    metadata.create_all(engine)
    with engine.begin() as connection:
        connection.execute(deals.insert(), [{"id": f"deal-{i}"} for i in range(1, 4)])
        connection.execute(
            pools.insert(),
            [
                {
                    "id": "pool-members",
                    "data": {
                        "members": [
                            {"deal_id": "deal-1"},
                            {"deal_id": "deal-2"},
                        ]
                    },
                },
                {"id": "pool-legacy", "data": {"deal_ids": ["deal-3"]}},
            ],
        )
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()

        memberships = sa.Table(
            "abs_pool_memberships",
            sa.MetaData(),
            autoload_with=connection,
        )
        assert set(
            connection.execute(
                sa.select(memberships.c.pool_id, memberships.c.deal_id)
            ).all()
        ) == {
            ("pool-members", "deal-1"),
            ("pool-members", "deal-2"),
            ("pool-legacy", "deal-3"),
        }
        with pytest.raises(sa.exc.IntegrityError):
            connection.execute(
                memberships.update()
                .where(memberships.c.pool_id == "pool-members")
                .values(deal_id="deal-3")
            )
    engine.dispose()
