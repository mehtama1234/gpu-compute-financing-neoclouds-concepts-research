"""Record immutable ABS distribution plans and independently reviewed receipts."""

from alembic import op
import sqlalchemy as sa


revision = "0037"
down_revision = "0036"


def upgrade():
    op.create_table(
        "abs_distribution_plans",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.Column("pool_id", sa.String(36), sa.ForeignKey("abs_pools.id"), nullable=False),
        sa.Column(
            "remittance_id",
            sa.String(36),
            sa.ForeignKey("abs_remittances.id"),
            nullable=False,
        ),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column(
            "supersedes_plan_id",
            sa.String(36),
            sa.ForeignKey("abs_distribution_plans.id"),
            nullable=True,
        ),
        sa.CheckConstraint("revision > 0", name="ck_abs_distribution_plan_revision"),
        sa.UniqueConstraint(
            "pool_id",
            "remittance_id",
            "revision",
            name="uq_abs_distribution_plan_revision",
        ),
    )
    op.create_index(
        "ix_abs_distribution_plans_pool_id", "abs_distribution_plans", ["pool_id"]
    )
    op.create_index(
        "ix_abs_distribution_plans_remittance_id",
        "abs_distribution_plans",
        ["remittance_id"],
    )
    op.create_table(
        "abs_distribution_receipt_reviews",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.Column(
            "plan_id",
            sa.String(36),
            sa.ForeignKey("abs_distribution_plans.id"),
            nullable=False,
        ),
        sa.Column("payment_reference", sa.String(160), nullable=False),
        sa.Column("receipt_reference", sa.String(160), nullable=False),
        sa.Column("source_identity", sa.String(160), nullable=False),
        sa.Column("amount_cents", sa.BigInteger(), nullable=False),
        sa.Column("evidence_sha256", sa.String(64), nullable=False),
        sa.CheckConstraint(
            "amount_cents > 0", name="ck_abs_distribution_receipt_amount"
        ),
        sa.UniqueConstraint(
            "plan_id",
            "payment_reference",
            name="uq_abs_distribution_payment_review",
        ),
        sa.UniqueConstraint(
            "source_identity",
            "receipt_reference",
            name="uq_abs_distribution_receipt_source",
        ),
    )
    op.create_index(
        "ix_abs_distribution_receipt_reviews_plan_id",
        "abs_distribution_receipt_reviews",
        ["plan_id"],
    )
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for table in (
            "abs_distribution_plans",
            "abs_distribution_receipt_reviews",
        ):
            op.execute(
                f"CREATE TRIGGER immutable BEFORE UPDATE OR DELETE ON {table} "
                "FOR EACH ROW EXECUTE FUNCTION reject_mutation()"
            )
    else:
        for table in (
            "abs_distribution_plans",
            "abs_distribution_receipt_reviews",
        ):
            for action in ("UPDATE", "DELETE"):
                trigger_name = f"immutable_{table}_{action}"
                op.execute(
                    f"CREATE TRIGGER {trigger_name} BEFORE {action} ON {table} "
                    f"BEGIN SELECT RAISE(ABORT,'immutable {table}'); END"
                )


def downgrade():
    op.drop_table("abs_distribution_receipt_reviews")
    op.drop_table("abs_distribution_plans")
