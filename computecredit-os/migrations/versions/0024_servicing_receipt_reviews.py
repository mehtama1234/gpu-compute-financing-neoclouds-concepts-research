"""Add immutable, separate servicing receipt review records."""

from alembic import op
import sqlalchemy as sa


revision = "0024"
down_revision = "0023"


def upgrade():
    op.create_table(
        "servicing_receipt_reviews",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("deal_id", sa.String(36), sa.ForeignKey("deals.id"), nullable=False),
        sa.Column("posting_reference", sa.String(160), nullable=False),
        sa.Column("receipt_reference", sa.String(160), nullable=False),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.UniqueConstraint(
            "deal_id", "posting_reference", name="uq_servicing_receipt_posting"
        ),
        sa.UniqueConstraint(
            "deal_id", "receipt_reference", name="uq_servicing_receipt_reference"
        ),
    )
    op.create_index(
        "ix_servicing_receipt_reviews_deal_id",
        "servicing_receipt_reviews",
        ["deal_id"],
    )
    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            "CREATE TRIGGER immutable BEFORE UPDATE OR DELETE ON servicing_receipt_reviews FOR EACH ROW EXECUTE FUNCTION reject_mutation()"
        )
    else:
        for action in ("UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER immutable_servicing_receipt_reviews_{action} BEFORE {action} ON servicing_receipt_reviews BEGIN SELECT RAISE(ABORT,'immutable servicing receipt review'); END"
            )


def downgrade():
    op.drop_index(
        "ix_servicing_receipt_reviews_deal_id",
        table_name="servicing_receipt_reviews",
    )
    op.drop_table("servicing_receipt_reviews")
