"""Opening facility position and immutable draw authorizations."""

from alembic import op
import sqlalchemy as sa

revision = "0004"
down_revision = "0003"


def upgrade():
    for name, parent in (
        ("facility_openings", "deals"),
        ("draw_authorizations", "draw_reviews"),
    ):
        columns = [
            sa.Column(
                "id", sa.String(36), sa.ForeignKey(parent + ".id"), primary_key=True
            ),
            sa.Column("data", sa.JSON(), nullable=False),
        ]
        if name == "draw_authorizations":
            columns.append(
                sa.Column(
                    "deal_id", sa.String(36), sa.ForeignKey("deals.id"), nullable=False
                )
            )
        op.create_table(name, *columns)
        if name == "draw_authorizations":
            op.create_index("ix_draw_authorizations_deal_id", name, ["deal_id"])
        if op.get_bind().dialect.name == "postgresql":
            op.execute(
                f"CREATE TRIGGER immutable BEFORE UPDATE OR DELETE ON {name} FOR EACH ROW EXECUTE FUNCTION reject_mutation()"
            )
        else:
            for action in ("UPDATE", "DELETE"):
                op.execute(
                    f"CREATE TRIGGER immutable_{name}_{action} BEFORE {action} ON {name} BEGIN SELECT RAISE(ABORT,'immutable facility record'); END"
                )


def downgrade():
    op.drop_table("draw_authorizations")
    op.drop_table("facility_openings")
