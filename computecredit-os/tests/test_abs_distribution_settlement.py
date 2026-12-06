import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest
import sqlalchemy as sa
from apps.api.facility import identity
from alembic.migration import MigrationContext
from alembic.operations import Operations


MIGRATION = (
    Path(__file__).parents[1]
    / "migrations"
    / "versions"
    / "0037_abs_distribution_settlement.py"
)
STATEMENT_MIGRATION = (
    Path(__file__).parents[1]
    / "migrations"
    / "versions"
    / "0038_abs_distribution_statements.py"
)


def test_test_actor_override_never_applies_in_production(monkeypatch):
    request = SimpleNamespace(
        headers={"X-Test-Actor": "synthetic-reviewer"},
        state=SimpleNamespace(actor="gateway-officer"),
    )
    monkeypatch.setenv("COMPUTECREDIT_TESTING", "1")
    monkeypatch.setenv("COMPUTECREDIT_MODE", "development")
    assert identity(request) == "synthetic-reviewer"
    monkeypatch.setenv("COMPUTECREDIT_MODE", "production")
    assert identity(request) == "gateway-officer"


def _migration_module():
    spec = importlib.util.spec_from_file_location("abs_distribution_settlement", MIGRATION)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


def _statement_migration_module():
    spec = importlib.util.spec_from_file_location("abs_distribution_statements", STATEMENT_MIGRATION)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


def test_distribution_tables_enforce_unique_plans_receipts_and_immutability():
    engine = sa.create_engine("sqlite://")
    with engine.begin() as connection:
        metadata = sa.MetaData()
        pools = sa.Table(
            "abs_pools", metadata, sa.Column("id", sa.String(36), primary_key=True)
        )
        remittances = sa.Table(
            "abs_remittances",
            metadata,
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("pool_id", sa.String(36), nullable=False),
        )
        metadata.create_all(connection)
        connection.execute(pools.insert(), {"id": "pool-1"})
        connection.execute(
            remittances.insert(), {"id": "remit-1", "pool_id": "pool-1"}
        )
        with Operations.context(MigrationContext.configure(connection)):
            _migration_module().upgrade()
            _statement_migration_module().upgrade()

        plans = sa.Table(
            "abs_distribution_plans", sa.MetaData(), autoload_with=connection
        )
        reviews = sa.Table(
            "abs_distribution_receipt_reviews", sa.MetaData(), autoload_with=connection
        )
        statements = sa.Table(
            "abs_distribution_statements", sa.MetaData(), autoload_with=connection
        )
        connection.execute(
            plans.insert(),
            {
                "id": "plan-1",
                "data": {"plan_reference": "synthetic-plan"},
                "pool_id": "pool-1",
                "remittance_id": "remit-1",
                "revision": 1,
                "supersedes_plan_id": None,
            },
        )
        statement = {
            "id": "statement-1",
            "data": {"statement_reference": "synthetic-statement"},
            "pool_id": "pool-1",
            "remittance_id": "remit-1",
            "plan_id": "plan-1",
            "statement_reference": "synthetic-statement",
        }
        connection.execute(statements.insert(), statement)
        with pytest.raises(sa.exc.IntegrityError):
            connection.execute(statements.insert(), {**statement, "id": "statement-2"})
        with pytest.raises(sa.exc.IntegrityError):
            connection.execute(statements.update().where(statements.c.id == "statement-1").values(data={"tampered": True}))
        with pytest.raises(sa.exc.IntegrityError):
            connection.execute(statements.delete().where(statements.c.id == "statement-1"))
        with pytest.raises(sa.exc.IntegrityError):
            connection.execute(
                plans.insert(),
                {
                    "id": "plan-2",
                    "data": {},
                    "pool_id": "pool-1",
                    "remittance_id": "remit-1",
                    "revision": 1,
                    "supersedes_plan_id": None,
                },
            )
        with pytest.raises(sa.exc.IntegrityError):
            connection.execute(
                plans.update().where(plans.c.id == "plan-1").values(data={"edited": True})
            )

        receipt = {
            "id": "review-1",
            "data": {"status": "REVIEWER_ATTESTATION_RECORDED"},
            "plan_id": "plan-1",
            "payment_reference": "payment-1",
            "receipt_reference": "receipt-1",
            "source_identity": "SYNTHETIC-BANK",
            "amount_cents": 100,
            "evidence_sha256": "a" * 64,
        }
        connection.execute(reviews.insert(), receipt)
        with pytest.raises(sa.exc.IntegrityError):
            connection.execute(
                reviews.insert(),
                {
                    **receipt,
                    "id": "review-2",
                    "payment_reference": "payment-2",
                },
            )
        with pytest.raises(sa.exc.IntegrityError):
            connection.execute(
                reviews.update()
                .where(reviews.c.id == "review-1")
                .values(amount_cents=99)
            )
    engine.dispose()
