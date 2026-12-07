"""Scope upstream telemetry event uniqueness to its facility."""

from alembic import op


revision = "0033"
down_revision = "0032"


def upgrade():
    op.drop_index(
        "uq_cluster_telemetry_source_observation_id",
        table_name="cluster_telemetry",
    )
    op.create_index(
        "uq_cluster_telemetry_deal_source_observation_id",
        "cluster_telemetry",
        ["deal_id", "source_observation_id"],
        unique=True,
    )


def downgrade():
    op.drop_index(
        "uq_cluster_telemetry_deal_source_observation_id",
        table_name="cluster_telemetry",
    )
    op.create_index(
        "uq_cluster_telemetry_source_observation_id",
        "cluster_telemetry",
        ["source_observation_id"],
        unique=True,
    )
