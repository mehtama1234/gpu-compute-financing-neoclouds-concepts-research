"""Record independently reviewed ABS cash corrections and immutable applications."""

from alembic import op
import sqlalchemy as sa


revision = "0043"
down_revision = "0042"


def _immutable(table):
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(
            f"CREATE TRIGGER immutable BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION reject_mutation()"
        )
    else:
        for action in ("UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER immutable_{table}_{action.lower()} "
                f"BEFORE {action} ON {table} BEGIN "
                f"SELECT RAISE(ABORT,'immutable {table}'); END"
            )


def upgrade():
    op.create_table(
        "abs_cash_corrections",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.Column("pool_id", sa.String(36), sa.ForeignKey("abs_pools.id"), nullable=False),
        sa.Column("source_remittance_id", sa.String(36), sa.ForeignKey("abs_remittances.id"), nullable=False),
        sa.Column("deal_id", sa.String(36), sa.ForeignKey("deals.id"), nullable=False),
        sa.Column("source_type", sa.String(32), nullable=False),
        sa.Column("source_reference", sa.String(512), nullable=False),
        sa.Column("amount_cents", sa.BigInteger(), nullable=False),
        sa.UniqueConstraint(
            "pool_id", "deal_id", "source_type", "source_reference",
            name="uq_abs_cash_correction_source",
        ),
        sa.CheckConstraint("amount_cents > 0", name="ck_abs_cash_correction_amount"),
    )
    op.create_index("ix_abs_cash_corrections_pool_id", "abs_cash_corrections", ["pool_id"])
    op.create_index(
        "ix_abs_cash_corrections_source_remittance_id",
        "abs_cash_corrections", ["source_remittance_id"],
    )
    op.create_table(
        "abs_cash_correction_reviews",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.Column("correction_id", sa.String(36), sa.ForeignKey("abs_cash_corrections.id"), nullable=False),
        sa.Column("reviewer", sa.String(160), nullable=False),
        sa.UniqueConstraint("correction_id", name="uq_abs_cash_correction_review"),
    )
    op.create_index(
        "ix_abs_cash_correction_reviews_correction_id",
        "abs_cash_correction_reviews", ["correction_id"],
    )
    op.create_table(
        "abs_cash_correction_applications",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.Column("correction_id", sa.String(36), sa.ForeignKey("abs_cash_corrections.id"), nullable=False),
        sa.Column("pool_id", sa.String(36), sa.ForeignKey("abs_pools.id"), nullable=False),
        sa.Column("remittance_id", sa.String(36), sa.ForeignKey("abs_remittances.id"), nullable=False),
        sa.Column("amount_cents", sa.BigInteger(), nullable=False),
        sa.UniqueConstraint(
            "correction_id", "remittance_id",
            name="uq_abs_cash_correction_application_period",
        ),
        sa.CheckConstraint("amount_cents > 0", name="ck_abs_cash_correction_application_amount"),
    )
    op.create_index(
        "ix_abs_cash_correction_applications_pool_id",
        "abs_cash_correction_applications", ["pool_id"],
    )
    op.create_index("ix_abs_cash_correction_applications_correction_id", "abs_cash_correction_applications", ["correction_id"])
    op.create_index("ix_abs_cash_correction_applications_remittance_id", "abs_cash_correction_applications", ["remittance_id"])
    for table in (
        "abs_cash_corrections",
        "abs_cash_correction_reviews",
        "abs_cash_correction_applications",
    ):
        _immutable(table)


def downgrade():
    op.drop_table("abs_cash_correction_applications")
    op.drop_table("abs_cash_correction_reviews")
    op.drop_table("abs_cash_corrections")
