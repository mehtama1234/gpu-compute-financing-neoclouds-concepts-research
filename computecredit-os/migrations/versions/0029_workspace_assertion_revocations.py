"""Persist hashed workspace assertion revocations for online enforcement."""

from alembic import op
import sqlalchemy as sa


revision = "0029"
down_revision = "0028"


def upgrade():
    op.create_table(
        "workspace_assertion_revocations",
        sa.Column("jti_sha256", sa.String(64), primary_key=True),
        sa.Column("workspace_id", sa.String(128), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_by", sa.String(128), nullable=False),
        sa.Column("evidence_ref", sa.String(256), nullable=False),
    )
    op.create_index(
        "ix_workspace_assertion_revocations_workspace_id",
        "workspace_assertion_revocations",
        ["workspace_id"],
    )
    op.create_index(
        "ix_workspace_assertion_revocations_expires_at",
        "workspace_assertion_revocations",
        ["expires_at"],
    )


def downgrade():
    op.drop_index(
        "ix_workspace_assertion_revocations_expires_at",
        table_name="workspace_assertion_revocations",
    )
    op.drop_index(
        "ix_workspace_assertion_revocations_workspace_id",
        table_name="workspace_assertion_revocations",
    )
    op.drop_table("workspace_assertion_revocations")
