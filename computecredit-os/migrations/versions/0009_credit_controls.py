"""Immutable collateral re-marks (with RVI claims) and telemetry draw-gate snapshots."""

from alembic import op
import sqlalchemy as sa

revision = "0009"
down_revision = "0008"


def _create_immutable(table_name: str):
    op.create_table(
        table_name,
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("deal_id", sa.String(36), sa.ForeignKey("deals.id"), nullable=False),
        sa.Column("reference", sa.String(160), nullable=False),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.UniqueConstraint("deal_id", "reference", name=f"uq_{table_name}_ref"),
    )
    op.create_index(f"ix_{table_name}_deal_id", table_name, ["deal_id"])
    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            f"CREATE TRIGGER immutable BEFORE UPDATE OR DELETE ON {table_name} FOR EACH ROW EXECUTE FUNCTION reject_mutation()"
        )
    else:
        for action in ("UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER immutable_{table_name}_{action} BEFORE {action} ON {table_name} BEGIN SELECT RAISE(ABORT,'immutable {table_name}'); END"
            )


def upgrade():
    _create_immutable("collateral_remarks")
    _create_immutable("draw_gate_snapshots")


def downgrade():
    op.drop_table("draw_gate_snapshots")
    op.drop_table("collateral_remarks")
