"""Immutable recovery proceeds and their facility-capacity impact."""

from alembic import op
import sqlalchemy as sa

revision = "0008"
down_revision = "0007"


def upgrade():
    op.create_table(
        "recovery_dispositions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("deal_id", sa.String(36), sa.ForeignKey("deals.id"), nullable=False),
        sa.Column(
            "case_id",
            sa.String(36),
            sa.ForeignKey("recovery_cases.id"),
            nullable=False,
            unique=True,
        ),
        sa.Column("reference", sa.String(160), nullable=False),
        sa.Column("data", sa.JSON(), nullable=False),
    )
    op.create_index(
        "ix_recovery_dispositions_deal_id", "recovery_dispositions", ["deal_id"]
    )
    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            "CREATE TRIGGER immutable BEFORE UPDATE OR DELETE ON recovery_dispositions FOR EACH ROW EXECUTE FUNCTION reject_mutation()"
        )
    else:
        for action in ("UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER immutable_recovery_dispositions_{action} BEFORE {action} ON recovery_dispositions BEGIN SELECT RAISE(ABORT,'immutable recovery disposition'); END"
            )


def downgrade():
    op.drop_table("recovery_dispositions")
