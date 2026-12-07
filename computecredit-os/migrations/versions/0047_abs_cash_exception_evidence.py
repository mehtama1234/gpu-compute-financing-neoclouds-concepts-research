"""Retain and independently review evidence for sealed cash exceptions."""

from alembic import op
import sqlalchemy as sa


revision = "0047"
down_revision = "0046"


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
        "abs_cash_exception_evidence",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.Column("snapshot_id", sa.String(36), sa.ForeignKey("abs_investor_package_snapshots.id"), nullable=False),
        sa.Column("pool_id", sa.String(36), sa.ForeignKey("abs_pools.id"), nullable=False),
        sa.Column("exception_sha256", sa.String(64), nullable=False),
        sa.Column("evidence_sha256", sa.String(64), nullable=False),
        sa.Column("evidence_classification", sa.String(32), nullable=False),
        sa.Column("media_type", sa.String(160), nullable=False),
        sa.Column("label", sa.String(160), nullable=False),
        sa.Column("content_bytes", sa.LargeBinary(), nullable=False),
        sa.Column("uploaded_by", sa.String(160), nullable=False),
        sa.UniqueConstraint("snapshot_id", "exception_sha256", "evidence_sha256", name="uq_abs_cash_exception_evidence"),
        sa.CheckConstraint("length(exception_sha256) = 64", name="ck_abs_cash_exception_evidence_exception_sha256"),
        sa.CheckConstraint("length(evidence_sha256) = 64", name="ck_abs_cash_exception_evidence_sha256"),
        sa.CheckConstraint("length(content_bytes) > 0", name="ck_abs_cash_exception_evidence_bytes"),
    )
    op.create_index("ix_abs_cash_exception_evidence_snapshot_id", "abs_cash_exception_evidence", ["snapshot_id"])
    op.create_index("ix_abs_cash_exception_evidence_pool_id", "abs_cash_exception_evidence", ["pool_id"])
    op.create_table(
        "abs_cash_exception_evidence_reviews",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.Column("evidence_id", sa.String(36), sa.ForeignKey("abs_cash_exception_evidence.id"), nullable=False),
        sa.Column("snapshot_id", sa.String(36), sa.ForeignKey("abs_investor_package_snapshots.id"), nullable=False),
        sa.Column("exception_sha256", sa.String(64), nullable=False),
        sa.Column("reviewer", sa.String(160), nullable=False),
        sa.UniqueConstraint("evidence_id", name="uq_abs_cash_exception_evidence_review"),
        sa.CheckConstraint("length(exception_sha256) = 64", name="ck_abs_cash_exception_evidence_review_exception_sha256"),
    )
    op.create_index("ix_abs_cash_exception_evidence_reviews_evidence_id", "abs_cash_exception_evidence_reviews", ["evidence_id"])
    for table in ("abs_cash_exception_evidence", "abs_cash_exception_evidence_reviews"):
        _immutable(table)


def downgrade():
    op.drop_table("abs_cash_exception_evidence_reviews")
    op.drop_table("abs_cash_exception_evidence")
