"""Reconcile declared lender payment allocations against authorized draw bookings."""

from alembic import op
import sqlalchemy as sa


revision = "0039"
down_revision = "0038"


def upgrade():
    op.create_table(
        "draw_disbursement_statements",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.Column("deal_id", sa.String(36), sa.ForeignKey("deals.id"), nullable=False),
        sa.Column("review_id", sa.String(36), sa.ForeignKey("draw_authorizations.id"), nullable=False),
        sa.Column("statement_reference", sa.String(160), nullable=False),
        sa.UniqueConstraint(
            "deal_id", "review_id", "statement_reference",
            name="uq_draw_disbursement_statement_reference",
        ),
    )
    for column in ("deal_id", "review_id"):
        op.create_index(
            f"ix_draw_disbursement_statements_{column}",
            "draw_disbursement_statements",
            [column],
        )
    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            "CREATE TRIGGER immutable BEFORE UPDATE OR DELETE ON draw_disbursement_statements "
            "FOR EACH ROW EXECUTE FUNCTION reject_mutation()"
        )
    else:
        for action in ("UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER immutable_draw_disbursement_statements_{action.lower()} "
                f"BEFORE {action} ON draw_disbursement_statements BEGIN "
                "SELECT RAISE(ABORT,'immutable draw disbursement statement'); END"
            )


def downgrade():
    op.drop_table("draw_disbursement_statements")
