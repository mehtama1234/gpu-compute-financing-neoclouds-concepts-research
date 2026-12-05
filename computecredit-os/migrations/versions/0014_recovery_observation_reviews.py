"""Append-only independent review decisions for recovery sale observations."""

from alembic import op
import sqlalchemy as sa

revision = "0014"
down_revision = "0013"


def upgrade():
    op.create_table(
        "recovery_observation_reviews",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.Column(
            "observation_id",
            sa.String(36),
            sa.ForeignKey("recovery_sale_observations.id"),
            nullable=False,
        ),
        sa.Column("reviewer", sa.String(128), nullable=False),
        sa.Column("decision", sa.String(16), nullable=False),
        sa.Column("ts", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("observation_id", "reviewer", name="uq_recovery_observation_reviewer"),
    )
    op.create_index(
        "ix_recovery_observation_reviews_observation_id",
        "recovery_observation_reviews",
        ["observation_id"],
    )
    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            "CREATE TRIGGER immutable BEFORE UPDATE OR DELETE ON recovery_observation_reviews FOR EACH ROW EXECUTE FUNCTION reject_mutation()"
        )
    else:
        for action in ("UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER immutable_recovery_observation_reviews_{action} BEFORE {action} ON recovery_observation_reviews BEGIN SELECT RAISE(ABORT,'immutable recovery observation review'); END"
            )


def downgrade():
    op.drop_table("recovery_observation_reviews")
