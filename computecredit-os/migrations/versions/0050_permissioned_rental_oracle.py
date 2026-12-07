"""Add append-only permissioned rental oracle observations and reviews."""

from alembic import op
import sqlalchemy as sa


revision = "0050"
down_revision = "0049"


def _immutable(table: str) -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(
            f"CREATE TRIGGER immutable BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION reject_mutation()"
        )
    else:
        for action in ("UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER immutable_{table}_{action.lower()} "
                f"BEFORE {action} ON {table} BEGIN "
                f"SELECT RAISE(ABORT,'immutable {table}'); END"
            )


def upgrade():
    op.create_table(
        "rental_market_observations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.Column("permission_sha256", sa.String(64), nullable=True),
        sa.Column("sku", sa.String(50), nullable=False),
        sa.Column("participant", sa.String(128), nullable=False),
        sa.Column("source_reference", sa.String(500), nullable=False),
        sa.Column("observed_on", sa.Date(), nullable=False),
        sa.Column("price", sa.Numeric(16, 6), nullable=False),
        sa.Column("volume", sa.Numeric(16, 6), nullable=False),
        sa.UniqueConstraint("sku", "source_reference", name="uq_rental_observation_source"),
        sa.CheckConstraint("price > 0", name="ck_rental_market_observation_price_positive"),
        sa.CheckConstraint("volume > 0", name="ck_rental_market_observation_volume_positive"),
    )
    op.create_index(
        "ix_rental_market_observations_permission_sha256",
        "rental_market_observations", ["permission_sha256"],
    )
    op.create_index(
        "ix_rental_market_observations_sku_observed_on",
        "rental_market_observations", ["sku", "observed_on"],
    )
    _immutable("rental_market_observations")

    op.create_table(
        "rental_market_observation_reviews",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.Column("observation_id", sa.String(36), sa.ForeignKey("rental_market_observations.id"), nullable=False),
        sa.Column("reviewer", sa.String(128), nullable=False),
        sa.Column("decision", sa.String(16), nullable=False),
        sa.Column("ts", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("observation_id", "reviewer", name="uq_rental_observation_reviewer"),
        sa.CheckConstraint("decision IN ('accept', 'reject')", name="ck_rental_observation_review_decision"),
    )
    op.create_index(
        "ix_rental_market_observation_reviews_observation_id",
        "rental_market_observation_reviews", ["observation_id"],
    )
    _immutable("rental_market_observation_reviews")


def downgrade():
    op.drop_table("rental_market_observation_reviews")
    op.drop_index("ix_rental_market_observations_sku_observed_on", table_name="rental_market_observations")
    op.drop_index("ix_rental_market_observations_permission_sha256", table_name="rental_market_observations")
    op.drop_table("rental_market_observations")
