"""Immutable source extracts and point-in-time rack recommendations."""

from alembic import op
import sqlalchemy as sa

revision = "0003"
down_revision = "0002"


def upgrade():
    postgres = op.get_bind().dialect.name == "postgresql"
    for name in ("draw_evidence", "draw_reviews"):
        scope = (
            [
                sa.Column("rack", sa.String(100), nullable=False),
                sa.Column("order_ref", sa.String(100), nullable=False),
                sa.Column("available_on", sa.Date(), nullable=False),
            ]
            if name == "draw_evidence"
            else []
        )
        op.create_table(
            name,
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column(
                "deal_id", sa.String(36), sa.ForeignKey("deals.id"), nullable=False
            ),
            sa.Column("data", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            *scope,
        )
        op.create_index("ix_" + name + "_deal_id", name, ["deal_id"])
        if scope:
            op.create_index(
                "ix_draw_evidence_scope",
                name,
                ["deal_id", "rack", "order_ref", "available_on"],
            )
        if postgres:
            op.execute(
                f"CREATE TRIGGER immutable BEFORE UPDATE OR DELETE ON {name} FOR EACH ROW EXECUTE FUNCTION reject_mutation()"
            )
        else:
            for action in ("UPDATE", "DELETE"):
                op.execute(
                    f"CREATE TRIGGER immutable_{name}_{action} BEFORE {action} ON {name} BEGIN SELECT RAISE(ABORT,'immutable draw record'); END"
                )


def downgrade():
    for name in ("draw_reviews", "draw_evidence"):
        op.drop_table(name)
