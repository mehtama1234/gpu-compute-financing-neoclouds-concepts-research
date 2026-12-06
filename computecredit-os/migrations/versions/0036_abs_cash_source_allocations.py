"""Globally allocate each receipt to at most one ABS remittance."""

import json
from uuid import NAMESPACE_URL, uuid5

from alembic import op
import sqlalchemy as sa


revision = "0036"
down_revision = "0035"


def _source_key(source, remittance_id):
    if not isinstance(source, dict):
        raise RuntimeError(
            f"ABS remittance {remittance_id} has a malformed cash source"
        )
    key = tuple(source.get(field) for field in ("deal_id", "source_type", "reference"))
    if any(not isinstance(value, str) or not value for value in key):
        raise RuntimeError(
            f"ABS remittance {remittance_id} has an incomplete cash source key"
        )
    amount = source.get("amount_cents")
    if type(amount) is not int or amount <= 0:
        raise RuntimeError(
            f"ABS remittance {remittance_id} has an invalid cash source amount"
        )
    return key


def _allocation_id(key):
    encoded = json.dumps(list(key), ensure_ascii=False, separators=(",", ":"))
    return str(uuid5(NAMESPACE_URL, f"abs-cash-source-allocation/{encoded}"))


def upgrade():
    bind = op.get_bind()
    remittances = sa.table(
        "abs_remittances",
        sa.column("id", sa.String(36)),
        sa.column("pool_id", sa.String(36)),
        sa.column("period_index", sa.Integer()),
        sa.column("data", sa.JSON()),
    )
    allocations = []
    owners = {}
    for remittance_id, pool_id, data in bind.execute(
        sa.select(remittances.c.id, remittances.c.pool_id, remittances.c.data).order_by(
            remittances.c.pool_id, remittances.c.period_index
        )
    ):
        if not isinstance(data, dict):
            raise RuntimeError(f"ABS remittance {remittance_id} has no data document")
        sources = data.get("cash_sources") or []
        if not isinstance(sources, list):
            raise RuntimeError(
                f"ABS remittance {remittance_id} has a malformed cash-source list"
            )
        for source in sources:
            key = _source_key(source, remittance_id)
            previous = owners.get(key)
            if previous is not None:
                raise RuntimeError(
                    "Cannot install global ABS receipt allocation: source "
                    f"{key!r} appears in remittances {previous} and {remittance_id}; "
                    "resolve the duplicate allocations before migrating"
                )
            owners[key] = remittance_id
            allocations.append(
                dict(
                    id=_allocation_id(key),
                    deal_id=key[0],
                    source_type=key[1],
                    reference=key[2],
                    pool_id=pool_id,
                    remittance_id=remittance_id,
                    amount_cents=source["amount_cents"],
                )
            )

    op.create_table(
        "abs_cash_source_allocations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("deal_id", sa.String(36), sa.ForeignKey("deals.id"), nullable=False),
        sa.Column("source_type", sa.String(32), nullable=False),
        sa.Column("reference", sa.String(512), nullable=False),
        sa.Column("pool_id", sa.String(36), sa.ForeignKey("abs_pools.id"), nullable=False),
        sa.Column(
            "remittance_id",
            sa.String(36),
            sa.ForeignKey("abs_remittances.id"),
            nullable=False,
        ),
        sa.Column("amount_cents", sa.BigInteger(), nullable=False),
        sa.CheckConstraint(
            "amount_cents > 0", name="ck_abs_cash_source_allocation_amount"
        ),
        sa.UniqueConstraint(
            "deal_id",
            "source_type",
            "reference",
            name="uq_abs_cash_source_allocation",
        ),
    )
    op.create_index(
        "ix_abs_cash_source_allocations_pool_id",
        "abs_cash_source_allocations",
        ["pool_id"],
    )
    op.create_index(
        "ix_abs_cash_source_allocations_remittance_id",
        "abs_cash_source_allocations",
        ["remittance_id"],
    )
    if allocations:
        bind.execute(
            sa.table(
                "abs_cash_source_allocations",
                sa.column("id", sa.String(36)),
                sa.column("deal_id", sa.String(36)),
                sa.column("source_type", sa.String(32)),
                sa.column("reference", sa.String(512)),
                sa.column("pool_id", sa.String(36)),
                sa.column("remittance_id", sa.String(36)),
                sa.column("amount_cents", sa.BigInteger()),
            ).insert(),
            allocations,
        )

    if bind.dialect.name == "postgresql":
        op.execute(
            "CREATE TRIGGER immutable BEFORE UPDATE OR DELETE ON abs_cash_source_allocations "
            "FOR EACH ROW EXECUTE FUNCTION reject_mutation()"
        )
    else:
        for action in ("UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER immutable_abs_cash_source_allocations_{action} "
                f"BEFORE {action} ON abs_cash_source_allocations "
                "BEGIN SELECT RAISE(ABORT,'immutable abs_cash_source_allocations'); END"
            )


def downgrade():
    op.drop_table("abs_cash_source_allocations")
