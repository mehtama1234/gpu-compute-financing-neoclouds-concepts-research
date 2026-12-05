"""Measure server-timed independent draw replay sessions."""

from alembic import op
import sqlalchemy as sa

revision = "0021"
down_revision = "0020"


def upgrade():
    op.create_table(
        "draw_replay_sessions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("deal_id", sa.String(36), sa.ForeignKey("deals.id"), nullable=False),
        sa.Column("review_id", sa.String(36), sa.ForeignKey("draw_reviews.id"), nullable=False),
        sa.Column("reviewer", sa.String(128), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.UniqueConstraint("review_id", "reviewer", name="uq_draw_replay_session_reviewer"),
    )
    op.create_index("ix_draw_replay_sessions_deal_id", "draw_replay_sessions", ["deal_id"])
    op.create_index("ix_draw_replay_sessions_review_id", "draw_replay_sessions", ["review_id"])
    op.add_column("draw_replay_reviews", sa.Column("session_id", sa.String(36), nullable=True))
    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            "CREATE TRIGGER immutable BEFORE UPDATE OR DELETE ON draw_replay_sessions FOR EACH ROW EXECUTE FUNCTION reject_mutation()"
        )
    else:
        for action in ("UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER immutable_draw_replay_sessions_{action} BEFORE {action} ON draw_replay_sessions BEGIN SELECT RAISE(ABORT,'immutable draw replay sessions'); END"
            )


def downgrade():
    if op.get_bind().dialect.name == "sqlite":
        op.execute("DROP TRIGGER IF EXISTS immutable_draw_replay_sessions_UPDATE")
        op.execute("DROP TRIGGER IF EXISTS immutable_draw_replay_sessions_DELETE")
    else:
        op.execute("DROP TRIGGER IF EXISTS immutable ON draw_replay_sessions")
    op.drop_column("draw_replay_reviews", "session_id")
    op.drop_index("ix_draw_replay_sessions_review_id", table_name="draw_replay_sessions")
    op.drop_index("ix_draw_replay_sessions_deal_id", table_name="draw_replay_sessions")
    op.drop_table("draw_replay_sessions")
