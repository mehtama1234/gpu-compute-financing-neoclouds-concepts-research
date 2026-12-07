"""Track one-use custodian assertion IDs until expiration."""

from alembic import op
import sqlalchemy as sa

revision = "0015"
down_revision = "0014"


def upgrade():
    op.create_table(
        "custodian_assertion_uses",
        sa.Column("jti", sa.String(128), primary_key=True),
        sa.Column("subject", sa.String(128), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_custodian_assertion_uses_expires_at",
        "custodian_assertion_uses",
        ["expires_at"],
    )


def downgrade():
    op.drop_index(
        "ix_custodian_assertion_uses_expires_at",
        table_name="custodian_assertion_uses",
    )
    op.drop_table("custodian_assertion_uses")
