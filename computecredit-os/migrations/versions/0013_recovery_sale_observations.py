"""Append-only sale observations linked to recovery dispositions."""

from alembic import op
import sqlalchemy as sa

revision = "0013"
down_revision = "0012"


def upgrade():
    op.create_table(
        "recovery_sale_observations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.Column("deal_id", sa.String(36), sa.ForeignKey("deals.id"), nullable=False),
        sa.Column("disposition_id", sa.String(36), sa.ForeignKey("recovery_dispositions.id"), nullable=False),
        sa.Column("sku", sa.String(50), nullable=False),
        sa.Column("participant", sa.String(128), nullable=False),
        sa.Column("sale_day", sa.Date(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("proceeds_cents", sa.Integer(), nullable=False),
        sa.Column("synthetic", sa.Boolean(), nullable=False),
        sa.UniqueConstraint("disposition_id", "sku", name="uq_recovery_observation_disposition_sku"),
    )
    op.create_index(
        "ix_recovery_sale_observations_deal_id",
        "recovery_sale_observations",
        ["deal_id"],
    )
    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            "CREATE TRIGGER immutable BEFORE UPDATE OR DELETE ON recovery_sale_observations FOR EACH ROW EXECUTE FUNCTION reject_mutation()"
        )
    else:
        for action in ("UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER immutable_recovery_sale_observations_{action} BEFORE {action} ON recovery_sale_observations BEGIN SELECT RAISE(ABORT,'immutable recovery sale observation'); END"
            )


def downgrade():
    op.drop_table("recovery_sale_observations")
