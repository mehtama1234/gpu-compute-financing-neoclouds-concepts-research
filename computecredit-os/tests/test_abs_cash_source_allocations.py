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
    / "0036_abs_cash_source_allocations.py"
)


def _migration_module():
    spec = importlib.util.spec_from_file_location("abs_cash_source_allocations", MIGRATION)
    migration = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(migration)
    return migration


def _legacy_schema(connection):
    metadata = sa.MetaData()
    deals = sa.Table("deals", metadata, sa.Column("id", sa.String(36), primary_key=True))
    pools = sa.Table("abs_pools", metadata, sa.Column("id", sa.String(36), primary_key=True))
    remittances = sa.Table(
        "abs_remittances",
        metadata,
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("pool_id", sa.String(36), nullable=False),
        sa.Column("period_index", sa.Integer(), nullable=False),
        sa.Column("data", sa.JSON(), nullable=False),
    )
    metadata.create_all(connection)
    return deals, pools, remittances


def test_migration_backfills_unique_receipt_allocations_and_makes_them_immutable():
    migration = _migration_module()
    engine = sa.create_engine("sqlite://")
    with engine.begin() as connection:
        deals, pools, remittances = _legacy_schema(connection)
        connection.execute(deals.insert(), [{"id": "deal-1"}])
        connection.execute(pools.insert(), [{"id": "pool-1"}])
        connection.execute(
            remittances.insert(),
            [
                {
                    "id": "remit-1",
                    "pool_id": "pool-1",
                    "period_index": 1,
                    "data": {
                        "cash_sources": [
                            {
                                "deal_id": "deal-1",
                                "source_type": "servicing_repay",
                                "reference": "receipt-1",
                                "amount_cents": 12_500,
                            }
                        ]
                    },
                }
            ],
        )
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()

        allocations = sa.Table(
            "abs_cash_source_allocations", sa.MetaData(), autoload_with=connection
        )
        row = connection.execute(sa.select(allocations)).mappings().one()
        assert row["deal_id"] == "deal-1"
        assert row["source_type"] == "servicing_repay"
        assert row["reference"] == "receipt-1"
        assert row["pool_id"] == "pool-1"
        assert row["remittance_id"] == "remit-1"
        assert row["amount_cents"] == 12_500
        with pytest.raises(sa.exc.IntegrityError):
            connection.execute(
                allocations.insert().values(
                    id="allocation-duplicate",
                    deal_id="deal-1",
                    source_type="servicing_repay",
                    reference="receipt-1",
                    pool_id="pool-1",
                    remittance_id="remit-1",
                    amount_cents=12_500,
                )
            )
        with pytest.raises(sa.exc.IntegrityError):
            connection.execute(
                allocations.update()
                .where(allocations.c.id == row["id"])
                .values(amount_cents=1)
            )
    engine.dispose()


def test_migration_refuses_preexisting_cross_pool_duplicate_receipts():
    migration = _migration_module()
    engine = sa.create_engine("sqlite://")
    with engine.begin() as connection:
        deals, pools, remittances = _legacy_schema(connection)
        connection.execute(deals.insert(), [{"id": "deal-1"}])
        connection.execute(pools.insert(), [{"id": "pool-1"}, {"id": "pool-2"}])
        source = {
            "deal_id": "deal-1",
            "source_type": "servicing_repay",
            "reference": "receipt-duplicated",
            "amount_cents": 12_500,
        }
        connection.execute(
            remittances.insert(),
            [
                {"id": "remit-1", "pool_id": "pool-1", "period_index": 1, "data": {"cash_sources": [source]}},
                {"id": "remit-2", "pool_id": "pool-2", "period_index": 1, "data": {"cash_sources": [source]}},
            ],
        )
        with Operations.context(MigrationContext.configure(connection)):
            with pytest.raises(RuntimeError, match="resolve the duplicate allocations"):
                migration.upgrade()
        assert "abs_cash_source_allocations" not in sa.inspect(connection).get_table_names()
    engine.dispose()
