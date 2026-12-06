"""Protect the append-only co-signature ledger against corrections in place."""

from alembic import op


revision = "0027"
down_revision = "0026"


def upgrade():
    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            "CREATE TRIGGER immutable BEFORE UPDATE OR DELETE "
            "ON attestation_cosignatures FOR EACH ROW "
            "EXECUTE FUNCTION reject_mutation()"
        )
    else:
        for action in ("UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER immutable_attestation_cosignatures_{action} "
                f"BEFORE {action} ON attestation_cosignatures "
                "BEGIN SELECT RAISE(ABORT,'immutable attestation cosignatures'); END"
            )


def downgrade():
    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            "DROP TRIGGER IF EXISTS immutable ON attestation_cosignatures"
        )
    else:
        for action in ("UPDATE", "DELETE"):
            op.execute(
                f"DROP TRIGGER IF EXISTS "
                f"immutable_attestation_cosignatures_{action}"
            )
