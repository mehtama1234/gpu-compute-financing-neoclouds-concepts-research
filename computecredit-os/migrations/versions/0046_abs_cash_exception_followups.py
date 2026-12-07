"""Anchor operator follow-ups to immutable ABS package snapshots."""

from alembic import op
import sqlalchemy as sa


revision = "0046"
down_revision = "0045"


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
        "abs_investor_package_snapshots",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.Column("pool_id", sa.String(36), sa.ForeignKey("abs_pools.id"), nullable=False),
        sa.Column("package_sha256", sa.String(64), nullable=False),
        sa.Column("recorded_by", sa.String(160), nullable=False),
        sa.UniqueConstraint("pool_id", "package_sha256", name="uq_abs_investor_package_snapshot"),
        sa.CheckConstraint("length(package_sha256) = 64", name="ck_abs_investor_package_snapshot_sha256"),
    )
    op.create_index("ix_abs_investor_package_snapshots_pool_id", "abs_investor_package_snapshots", ["pool_id"])
    op.create_table(
        "abs_cash_exception_followups",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.Column("snapshot_id", sa.String(36), sa.ForeignKey("abs_investor_package_snapshots.id"), nullable=False),
        sa.Column("pool_id", sa.String(36), sa.ForeignKey("abs_pools.id"), nullable=False),
        sa.Column("exception_sha256", sa.String(64), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("decision_reference", sa.String(200), nullable=False),
        sa.Column("previous_event_sha256", sa.String(64), nullable=True),
        sa.Column("event_sha256", sa.String(64), nullable=False),
        sa.Column("action", sa.String(40), nullable=False),
        sa.Column("reviewer", sa.String(160), nullable=False),
        sa.Column("evidence_sha256", sa.String(64), nullable=True),
        sa.UniqueConstraint("snapshot_id", "exception_sha256", "sequence", name="uq_abs_cash_exception_followup_sequence"),
        sa.UniqueConstraint("snapshot_id", "exception_sha256", "decision_reference", name="uq_abs_cash_exception_followup_reference"),
        sa.CheckConstraint("length(exception_sha256) = 64", name="ck_abs_cash_exception_followup_exception_sha256"),
        sa.CheckConstraint("length(event_sha256) = 64", name="ck_abs_cash_exception_followup_event_sha256"),
        sa.CheckConstraint("evidence_sha256 IS NULL OR length(evidence_sha256) = 64", name="ck_abs_cash_exception_followup_evidence_sha256"),
        sa.CheckConstraint("sequence > 0", name="ck_abs_cash_exception_followup_sequence"),
        sa.CheckConstraint(
            "action IN ('acknowledge', 'request_evidence', 'reconciliation_finding')",
            name="ck_abs_cash_exception_followup_action",
        ),
    )
    op.create_index("ix_abs_cash_exception_followups_snapshot_id", "abs_cash_exception_followups", ["snapshot_id"])
    op.create_index("ix_abs_cash_exception_followups_pool_id", "abs_cash_exception_followups", ["pool_id"])
    for table in ("abs_investor_package_snapshots", "abs_cash_exception_followups"):
        _immutable(table)


def downgrade():
    op.drop_table("abs_cash_exception_followups")
    op.drop_table("abs_investor_package_snapshots")
