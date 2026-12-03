"""Immutable hold assignments and rack-specific opening releases."""

from alembic import op
import sqlalchemy as sa

revision = "0007"
down_revision = "0006"


def upgrade():
    for table in ("hold_plans", "opening_releases"):
        key = [sa.ForeignKey("draw_authorizations.id")] if table == "hold_plans" else []
        columns = [
            sa.Column("id", sa.String(36), *key, primary_key=True),
            sa.Column(
                "deal_id", sa.String(36), sa.ForeignKey("deals.id"), nullable=False
            ),
            sa.Column("data", sa.JSON(), nullable=False),
        ]
        if table == "opening_releases":
            columns += [
                sa.Column("rack_key", sa.String(), nullable=False),
                sa.UniqueConstraint("deal_id", "rack_key"),
            ]
        op.create_table(table, *columns)
        op.create_index("ix_" + table + "_deal_id", table, ["deal_id"])
        if op.get_bind().dialect.name == "postgresql":
            op.execute(
                f"CREATE TRIGGER immutable BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION reject_mutation()"
            )
        else:
            for action in ("UPDATE", "DELETE"):
                op.execute(
                    f"CREATE TRIGGER immutable_{table}_{action} BEFORE {action} ON {table} BEGIN SELECT RAISE(ABORT,'immutable hold record'); END"
                )


def downgrade():
    op.drop_table("opening_releases")
    op.drop_table("hold_plans")
