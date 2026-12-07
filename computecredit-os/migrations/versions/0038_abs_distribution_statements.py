"""Capture trustee statement reconciliation against immutable ABS payout plans."""

from alembic import op
import sqlalchemy as sa


revision = "0038"
down_revision = "0037"


def upgrade():
    op.create_table(
        "abs_distribution_statements",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.Column("pool_id", sa.String(36), sa.ForeignKey("abs_pools.id"), nullable=False),
        sa.Column("remittance_id", sa.String(36), sa.ForeignKey("abs_remittances.id"), nullable=False),
        sa.Column("plan_id", sa.String(36), sa.ForeignKey("abs_distribution_plans.id"), nullable=False),
        sa.Column("statement_reference", sa.String(160), nullable=False),
        sa.UniqueConstraint(
            "remittance_id", "statement_reference", name="uq_abs_distribution_statement_reference"
        ),
    )
    for column in ("pool_id", "remittance_id"):
        op.create_index(
            f"ix_abs_distribution_statements_{column}",
            "abs_distribution_statements",
            [column],
        )
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(
            "CREATE TRIGGER immutable BEFORE UPDATE OR DELETE ON abs_distribution_statements "
            "FOR EACH ROW EXECUTE FUNCTION reject_mutation()"
        )
    else:
        for action in ("UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER immutable_abs_distribution_statements_{action.lower()} "
                f"BEFORE {action} ON abs_distribution_statements BEGIN "
                "SELECT RAISE(ABORT,'immutable abs_distribution_statements'); END"
            )


def downgrade():
    op.drop_table("abs_distribution_statements")
