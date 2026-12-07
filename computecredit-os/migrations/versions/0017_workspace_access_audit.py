"""Append-only production workspace access decision events."""

from alembic import op
import sqlalchemy as sa

revision = "0017"
down_revision = "0016"


def upgrade():
    op.create_table(
        "workspace_access_audit",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("request_id", sa.String(36), nullable=False, unique=True),
        sa.Column("principal", sa.String(128), nullable=True),
        sa.Column("workspace_id", sa.String(128), nullable=True),
        sa.Column("method", sa.String(16), nullable=False),
        sa.Column("resource", sa.String(256), nullable=False),
        sa.Column("decision", sa.String(16), nullable=False),
        sa.Column("response_status", sa.Integer(), nullable=True),
        sa.Column("socket_close_code", sa.Integer(), nullable=True),
        sa.Column("policy_version", sa.String(32), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_workspace_access_audit_workspace_time",
        "workspace_access_audit",
        ["workspace_id", "occurred_at"],
    )
    op.create_index(
        "ix_workspace_access_audit_principal_time",
        "workspace_access_audit",
        ["principal", "occurred_at"],
    )
    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            "CREATE TRIGGER immutable BEFORE UPDATE OR DELETE ON workspace_access_audit FOR EACH ROW EXECUTE FUNCTION reject_mutation()"
        )
    else:
        for action in ("UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER immutable_workspace_access_audit_{action} BEFORE {action} ON workspace_access_audit BEGIN SELECT RAISE(ABORT,'immutable workspace access audit'); END"
            )


def downgrade():
    op.drop_index(
        "ix_workspace_access_audit_principal_time",
        table_name="workspace_access_audit",
    )
    op.drop_index(
        "ix_workspace_access_audit_workspace_time",
        table_name="workspace_access_audit",
    )
    op.drop_table("workspace_access_audit")
