"""Immutable multi-facility GPU ABS pool structures and waterfall records."""

from alembic import op
import sqlalchemy as sa

revision = "0010"
down_revision = "0009"


def upgrade():
    op.create_table(
        "abs_pools",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("reference", sa.String(160), nullable=False, unique=True),
        sa.Column("data", sa.JSON(), nullable=False),
    )
    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            "CREATE TRIGGER immutable BEFORE UPDATE OR DELETE ON abs_pools FOR EACH ROW EXECUTE FUNCTION reject_mutation()"
        )
    else:
        for action in ("UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER immutable_abs_pools_{action} BEFORE {action} ON abs_pools BEGIN SELECT RAISE(ABORT,'immutable abs_pools'); END"
            )


def downgrade():
    op.drop_table("abs_pools")
