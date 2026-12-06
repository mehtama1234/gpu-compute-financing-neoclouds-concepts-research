"""Persist verified approval evidence for assertion revocations."""

from alembic import op
import sqlalchemy as sa


revision = "0030"
down_revision = "0029"


def upgrade():
    op.add_column(
        "workspace_assertion_revocations",
        sa.Column("approved_by", sa.String(128), nullable=True),
    )
    op.add_column(
        "workspace_assertion_revocations",
        sa.Column("approver_key_id", sa.String(16), nullable=True),
    )
    op.add_column(
        "workspace_assertion_revocations",
        sa.Column("approval_signature", sa.LargeBinary(64), nullable=True),
    )
    op.add_column(
        "workspace_assertion_revocations",
        sa.Column("approver_bundle_sha256", sa.String(64), nullable=True),
    )
    # Existing records are retained for audit but cannot be retroactively
    # represented as signature-verified. New writer inserts require all fields.


def downgrade():
    op.drop_column("workspace_assertion_revocations", "approver_bundle_sha256")
    op.drop_column("workspace_assertion_revocations", "approval_signature")
    op.drop_column("workspace_assertion_revocations", "approver_key_id")
    op.drop_column("workspace_assertion_revocations", "approved_by")
