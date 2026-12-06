"""Bind signed telemetry to a unique upstream observation ID."""

from alembic import op
import sqlalchemy as sa


revision = "0032"
down_revision = "0031"


def upgrade():
    op.add_column(
        "cluster_telemetry",
        sa.Column("source_observation_id", sa.String(length=160), nullable=True),
    )
    op.create_index(
        "uq_cluster_telemetry_source_observation_id",
        "cluster_telemetry",
        ["source_observation_id"],
        unique=True,
    )


def downgrade():
    op.drop_index(
        "uq_cluster_telemetry_source_observation_id",
        table_name="cluster_telemetry",
    )
    op.drop_column("cluster_telemetry", "source_observation_id")
