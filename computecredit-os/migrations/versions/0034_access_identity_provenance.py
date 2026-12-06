"""Bind access-audit records to identity policy and authorization claims."""

from alembic import op
import sqlalchemy as sa


revision = "0034"
down_revision = "0033"


_COLUMNS = (
    ("role", sa.String(length=32)),
    ("identity_policy_sha256", sa.String(length=64)),
    ("identity_groups_sha256", sa.String(length=64)),
    ("resource_grants_sha256", sa.String(length=64)),
    ("assertion_jti_sha256", sa.String(length=64)),
    ("oidc_signing_key_id", sa.String(length=256)),
    ("oidc_id_token_sha256", sa.String(length=64)),
)


def upgrade():
    for table in ("workspace_access_attempts", "workspace_access_audit"):
        for name, column_type in _COLUMNS:
            op.add_column(table, sa.Column(name, column_type, nullable=True))


def downgrade():
    for table in ("workspace_access_audit", "workspace_access_attempts"):
        for name, _column_type in reversed(_COLUMNS):
            op.drop_column(table, name)
