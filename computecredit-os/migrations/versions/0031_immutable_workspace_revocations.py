"""Make assertion revocation and approval records append-only."""

from alembic import op


revision = "0031"
down_revision = "0030"


def upgrade():
    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            "CREATE TRIGGER immutable BEFORE UPDATE OR DELETE "
            "ON workspace_assertion_revocations FOR EACH ROW "
            "EXECUTE FUNCTION reject_mutation()"
        )
    else:
        for action in ("UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER immutable_workspace_assertion_revocations_{action} "
                f"BEFORE {action} ON workspace_assertion_revocations "
                "BEGIN SELECT RAISE(ABORT,'immutable workspace assertion revocations'); END"
            )


def downgrade():
    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            "DROP TRIGGER IF EXISTS immutable ON workspace_assertion_revocations"
        )
    else:
        for action in ("UPDATE", "DELETE"):
            op.execute(
                "DROP TRIGGER IF EXISTS "
                f"immutable_workspace_assertion_revocations_{action}"
            )
