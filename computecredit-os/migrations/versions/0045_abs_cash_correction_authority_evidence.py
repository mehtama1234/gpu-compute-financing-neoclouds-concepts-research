"""Retain the distinct transaction-authority document cited by correction review."""

from alembic import op
import sqlalchemy as sa


revision = "0045"
down_revision = "0044"


def upgrade():
    op.create_table(
        "abs_cash_correction_authority_evidence",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.Column("correction_id", sa.String(36), sa.ForeignKey("abs_cash_corrections.id"), nullable=False),
        sa.Column("pool_id", sa.String(36), sa.ForeignKey("abs_pools.id"), nullable=False),
        sa.Column("evidence_sha256", sa.String(64), nullable=False),
        sa.Column("evidence_classification", sa.String(32), nullable=False),
        sa.Column("media_type", sa.String(160), nullable=False),
        sa.Column("label", sa.String(160), nullable=False),
        sa.Column("content_bytes", sa.LargeBinary(), nullable=False),
        sa.Column("uploaded_by", sa.String(160), nullable=False),
        sa.UniqueConstraint("correction_id", name="uq_abs_cash_correction_authority_evidence"),
        sa.CheckConstraint("length(evidence_sha256) = 64", name="ck_abs_cash_correction_authority_evidence_sha256"),
        sa.CheckConstraint("length(content_bytes) > 0", name="ck_abs_cash_correction_authority_evidence_bytes"),
    )
    op.create_index("ix_abs_cash_correction_authority_evidence_correction_id", "abs_cash_correction_authority_evidence", ["correction_id"])
    op.create_index("ix_abs_cash_correction_authority_evidence_pool_id", "abs_cash_correction_authority_evidence", ["pool_id"])
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(
            "CREATE TRIGGER immutable BEFORE UPDATE OR DELETE ON abs_cash_correction_authority_evidence "
            "FOR EACH ROW EXECUTE FUNCTION reject_mutation()"
        )
    else:
        for action in ("UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER immutable_abs_cash_correction_authority_evidence_{action.lower()} "
                f"BEFORE {action} ON abs_cash_correction_authority_evidence BEGIN "
                "SELECT RAISE(ABORT,'immutable abs_cash_correction_authority_evidence'); END"
            )


def downgrade():
    op.drop_table("abs_cash_correction_authority_evidence")
