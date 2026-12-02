"""Immutable facility statements, dispositions and review files."""

from alembic import op
import sqlalchemy as sa

revision = "0006"
down_revision = "0005"


def upgrade():
    for table in ("facility_statements", "statement_dispositions", "facility_files"):
        columns = [
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column(
                "deal_id", sa.String(36), sa.ForeignKey("deals.id"), nullable=False
            ),
            sa.Column("data", sa.JSON(), nullable=False),
        ]
        if table == "facility_statements":
            columns += [
                sa.Column("exception_count", sa.Integer(), nullable=False),
                sa.Column("reference", sa.String(160), nullable=False),
                sa.UniqueConstraint("deal_id", "reference"),
            ]
        if table == "statement_dispositions":
            columns += [
                sa.Column("case_id", sa.String(36), sa.ForeignKey("recovery_cases.id")),
                sa.Column(
                    "statement_id",
                    sa.String(36),
                    sa.ForeignKey("facility_statements.id"),
                    nullable=False,
                ),
            ]
        op.create_table(table, *columns)
        op.create_index("ix_" + table + "_deal_id", table, ["deal_id"])
        if op.get_bind().dialect.name == "postgresql":
            op.execute(
                f"CREATE TRIGGER immutable BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION reject_mutation()"
            )
        else:
            for action in ("UPDATE", "DELETE"):
                op.execute(
                    f"CREATE TRIGGER immutable_{table}_{action} BEFORE {action} ON {table} BEGIN SELECT RAISE(ABORT,'immutable review record'); END"
                )


def downgrade():
    for table in ("facility_files", "statement_dispositions", "facility_statements"):
        op.drop_table(table)
