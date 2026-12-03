"""Append-only servicing postings against frozen draw authorizations."""

from alembic import op
import sqlalchemy as sa

revision = "0005"
down_revision = "0004"


def upgrade():
    op.create_table(
        "servicing_events",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("deal_id", sa.String(36), sa.ForeignKey("deals.id"), nullable=False),
        sa.Column(
            "review_id",
            sa.String(36),
            sa.ForeignKey("draw_authorizations.id"),
            nullable=False,
        ),
        sa.Column("reference", sa.String(160), nullable=False),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.UniqueConstraint("deal_id", "reference", name="uq_servicing_reference"),
    )
    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            "CREATE TRIGGER immutable BEFORE UPDATE OR DELETE ON servicing_events FOR EACH ROW EXECUTE FUNCTION reject_mutation()"
        )
    else:
        for action in ("UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER immutable_servicing_{action} BEFORE {action} ON servicing_events BEGIN SELECT RAISE(ABORT,'immutable servicing event'); END"
            )


def downgrade():
    op.drop_table("servicing_events")
