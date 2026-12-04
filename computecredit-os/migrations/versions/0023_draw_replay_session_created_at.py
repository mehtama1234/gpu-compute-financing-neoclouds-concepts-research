"""Add the immutable creation timestamp required by replay session records."""

from alembic import op
import sqlalchemy as sa


revision = "0023"
down_revision = "0022"


def upgrade():
    op.add_column(
        "draw_replay_sessions",
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    # The original session timestamp is the event's canonical creation time.
    op.execute(
        sa.text(
            "UPDATE draw_replay_sessions SET created_at = started_at"
        )
    )


def downgrade():
    op.drop_column("draw_replay_sessions", "created_at")
