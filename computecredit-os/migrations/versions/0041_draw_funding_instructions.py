"""Store immutable lender funding instruction evidence."""

from alembic import op
import sqlalchemy as sa

revision = "0041"
down_revision = "0040"


def upgrade():
    op.create_table(
        "draw_funding_instructions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.Column("deal_id", sa.String(36), sa.ForeignKey("deals.id"), nullable=False),
        sa.Column("review_id", sa.String(36), sa.ForeignKey("draw_authorizations.id"), nullable=False),
        sa.Column("instruction_reference", sa.String(160), nullable=False),
        sa.UniqueConstraint("deal_id", "review_id", "instruction_reference", name="uq_draw_funding_instruction_ref"),
    )
    for column in ("deal_id", "review_id"):
        op.create_index(f"ix_draw_funding_instructions_{column}", "draw_funding_instructions", [column])
    if op.get_bind().dialect.name == "postgresql":
        op.execute("CREATE TRIGGER immutable BEFORE UPDATE OR DELETE ON draw_funding_instructions FOR EACH ROW EXECUTE FUNCTION reject_mutation()")
    else:
        for action in ("UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER immutable_draw_funding_instructions_{action.lower()} "
                f"BEFORE {action} ON draw_funding_instructions BEGIN "
                "SELECT RAISE(ABORT,'immutable draw funding instruction'); END"
            )


def downgrade():
    op.drop_table("draw_funding_instructions")
