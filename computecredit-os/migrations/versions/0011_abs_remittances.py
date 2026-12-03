"""Immutable hash-chained monthly ABS trustee remittance reports."""

from alembic import op
import sqlalchemy as sa

revision = "0011"
down_revision = "0010"


def upgrade():
    op.create_table(
        "abs_remittances",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("pool_id", sa.String(36), sa.ForeignKey("abs_pools.id"), nullable=False),
        sa.Column("period_index", sa.Integer(), nullable=False),
        sa.Column("period_ref", sa.String(64), nullable=False),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.UniqueConstraint("pool_id", "period_index", name="uq_abs_remit_idx"),
        sa.UniqueConstraint("pool_id", "period_ref", name="uq_abs_remit_ref"),
    )
    op.create_index("ix_abs_remittances_pool_id", "abs_remittances", ["pool_id"])
    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            "CREATE TRIGGER immutable BEFORE UPDATE OR DELETE ON abs_remittances FOR EACH ROW EXECUTE FUNCTION reject_mutation()"
        )
    else:
        for action in ("UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER immutable_abs_remittances_{action} BEFORE {action} ON abs_remittances BEGIN SELECT RAISE(ABORT,'immutable abs_remittances'); END"
            )


def downgrade():
    op.drop_table("abs_remittances")
