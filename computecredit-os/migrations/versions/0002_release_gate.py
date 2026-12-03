"""Add atomic one-time release marker to databases created before the gate."""

from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"


def upgrade():
    if "released" not in {
        c["name"] for c in sa.inspect(op.get_bind()).get_columns("recovery_cases")
    }:
        op.add_column(
            "recovery_cases",
            sa.Column(
                "released", sa.Boolean(), server_default=sa.false(), nullable=False
            ),
        )


def downgrade():
    op.drop_column("recovery_cases", "released")
