"""Record append-only independent draw replay submissions."""

from alembic import op
import sqlalchemy as sa

revision = "0020"
down_revision = "0019"


def upgrade():
    op.create_table(
        "draw_replay_reviews",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("deal_id", sa.String(36), sa.ForeignKey("deals.id"), nullable=False),
        sa.Column("review_id", sa.String(36), sa.ForeignKey("draw_reviews.id"), nullable=False),
        sa.Column("reviewer", sa.String(128), nullable=False),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("review_id", "reviewer", name="uq_draw_replay_reviewer"),
    )
    op.create_index("ix_draw_replay_reviews_deal_id", "draw_replay_reviews", ["deal_id"])
    op.create_index("ix_draw_replay_reviews_review_id", "draw_replay_reviews", ["review_id"])
    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            "CREATE TRIGGER immutable BEFORE UPDATE OR DELETE ON draw_replay_reviews FOR EACH ROW EXECUTE FUNCTION reject_mutation()"
        )
    else:
        for action in ("UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER immutable_draw_replay_reviews_{action} BEFORE {action} ON draw_replay_reviews BEGIN SELECT RAISE(ABORT,'immutable draw replay reviews'); END"
            )


def downgrade():
    if op.get_bind().dialect.name == "sqlite":
        op.execute("DROP TRIGGER IF EXISTS immutable_draw_replay_reviews_UPDATE")
        op.execute("DROP TRIGGER IF EXISTS immutable_draw_replay_reviews_DELETE")
    else:
        op.execute("DROP TRIGGER IF EXISTS immutable ON draw_replay_reviews")
    op.drop_index("ix_draw_replay_reviews_review_id", table_name="draw_replay_reviews")
    op.drop_index("ix_draw_replay_reviews_deal_id", table_name="draw_replay_reviews")
    op.drop_table("draw_replay_reviews")
