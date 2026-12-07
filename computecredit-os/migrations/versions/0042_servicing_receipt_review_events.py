"""Append-only disputes and amendments for servicing receipt reviews."""

from alembic import op
import sqlalchemy as sa

revision = "0042"
down_revision = "0041"


def upgrade():
    op.create_table(
        "servicing_receipt_review_events",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.Column("deal_id", sa.String(36), sa.ForeignKey("deals.id"), nullable=False),
        sa.Column("posting_reference", sa.String(160), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("event_sha256", sa.String(64), nullable=False),
        sa.UniqueConstraint(
            "deal_id", "posting_reference", "sequence",
            name="uq_servicing_receipt_review_event_sequence",
        ),
        sa.UniqueConstraint(
            "deal_id", "event_sha256", name="uq_servicing_receipt_review_event_hash"
        ),
    )
    for column in ("deal_id", "posting_reference"):
        op.create_index(
            f"ix_servicing_receipt_review_events_{column}",
            "servicing_receipt_review_events", [column],
        )
    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            "CREATE TRIGGER immutable BEFORE UPDATE OR DELETE ON servicing_receipt_review_events "
            "FOR EACH ROW EXECUTE FUNCTION reject_mutation()"
        )
    else:
        for action in ("UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER immutable_servicing_receipt_review_events_{action.lower()} "
                f"BEFORE {action} ON servicing_receipt_review_events BEGIN "
                "SELECT RAISE(ABORT,'immutable servicing receipt review event'); END"
            )


def downgrade():
    op.drop_table("servicing_receipt_review_events")
