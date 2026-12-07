"""Reserve client idempotency keys before dispatching writes."""

from alembic import op
import sqlalchemy as sa


revision = "0026"
down_revision = "0025"


def upgrade():
    op.create_table(
        "workspace_access_idempotency",
        sa.Column("key_digest", sa.String(64), primary_key=True),
        sa.Column(
            "request_id",
            sa.String(36),
            sa.ForeignKey("workspace_access_attempts.request_id"),
            nullable=False,
            unique=True,
        ),
        sa.Column("principal", sa.String(128), nullable=False),
        sa.Column("workspace_id", sa.String(128), nullable=False),
        sa.Column("method", sa.String(16), nullable=False),
        sa.Column("resource", sa.String(256), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_workspace_access_idempotency_workspace_time",
        "workspace_access_idempotency",
        ["workspace_id", "occurred_at"],
    )
    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            "CREATE TRIGGER immutable BEFORE UPDATE OR DELETE ON workspace_access_idempotency FOR EACH ROW EXECUTE FUNCTION reject_mutation()"
        )
    else:
        for action in ("UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER immutable_workspace_access_idempotency_{action} BEFORE {action} ON workspace_access_idempotency BEGIN SELECT RAISE(ABORT,'immutable workspace access idempotency'); END"
            )


def downgrade():
    op.drop_index(
        "ix_workspace_access_idempotency_workspace_time",
        table_name="workspace_access_idempotency",
    )
    op.drop_table("workspace_access_idempotency")
