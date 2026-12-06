"""Link access requests to business records transactionally."""

from alembic import op
import sqlalchemy as sa

revision = "0019"
down_revision = "0018"


def upgrade():
    op.create_table(
        "workspace_access_resource_links",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "request_id",
            sa.String(36),
            sa.ForeignKey("workspace_access_attempts.request_id"),
            nullable=False,
        ),
        sa.Column("workspace_id", sa.String(128), nullable=False),
        sa.Column("principal", sa.String(128), nullable=False),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("resource_type", sa.String(64), nullable=False),
        sa.Column("resource_id", sa.String(256), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "request_id",
            "action",
            "resource_type",
            "resource_id",
            name="uq_workspace_access_resource_link",
        ),
    )
    op.create_index(
        "ix_workspace_access_resource_links_resource",
        "workspace_access_resource_links",
        ["resource_type", "resource_id"],
    )
    op.create_index(
        "ix_workspace_access_resource_links_workspace_time",
        "workspace_access_resource_links",
        ["workspace_id", "occurred_at"],
    )
    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            "CREATE TRIGGER immutable BEFORE UPDATE OR DELETE ON workspace_access_resource_links FOR EACH ROW EXECUTE FUNCTION reject_mutation()"
        )
    else:
        for action in ("UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER immutable_workspace_access_resource_links_{action} BEFORE {action} ON workspace_access_resource_links BEGIN SELECT RAISE(ABORT,'immutable workspace access resource links'); END"
            )


def downgrade():
    op.drop_index(
        "ix_workspace_access_resource_links_workspace_time",
        table_name="workspace_access_resource_links",
    )
    op.drop_index(
        "ix_workspace_access_resource_links_resource",
        table_name="workspace_access_resource_links",
    )
    op.drop_table("workspace_access_resource_links")
