"""Record a distinct officer's immutable replay review of disbursement evidence."""

from alembic import op
import sqlalchemy as sa


revision = "0040"
down_revision = "0039"


def upgrade():
    op.create_table(
        "draw_disbursement_replay_reviews",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.Column("deal_id", sa.String(36), sa.ForeignKey("deals.id"), nullable=False),
        sa.Column("review_id", sa.String(36), sa.ForeignKey("draw_authorizations.id"), nullable=False),
        sa.Column("statement_id", sa.String(36), sa.ForeignKey("draw_disbursement_statements.id"), nullable=False),
        sa.Column("reviewer", sa.String(128), nullable=False),
        sa.UniqueConstraint(
            "statement_id", name="uq_draw_disbursement_replay_review_statement"
        ),
    )
    for column in ("deal_id", "review_id", "statement_id"):
        op.create_index(
            f"ix_draw_disbursement_replay_reviews_{column}",
            "draw_disbursement_replay_reviews",
            [column],
        )
    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            "CREATE TRIGGER immutable BEFORE UPDATE OR DELETE ON draw_disbursement_replay_reviews "
            "FOR EACH ROW EXECUTE FUNCTION reject_mutation()"
        )
    else:
        for action in ("UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER immutable_draw_disbursement_replay_reviews_{action.lower()} "
                f"BEFORE {action} ON draw_disbursement_replay_reviews BEGIN "
                "SELECT RAISE(ABORT,'immutable draw disbursement replay review'); END"
            )


def downgrade():
    op.drop_table("draw_disbursement_replay_reviews")
