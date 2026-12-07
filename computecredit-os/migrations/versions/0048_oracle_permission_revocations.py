"""Store immutable, signed oracle permission withdrawal claims."""

from alembic import op
import sqlalchemy as sa


revision = "0048"
down_revision = "0047"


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
        "oracle_permission_revocations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.Column("grantor", sa.String(128), nullable=False),
        sa.Column("permission_sha256", sa.String(64), nullable=False),
        sa.Column("revocation_reference", sa.String(500), nullable=False),
        sa.Column("effective_on", sa.Date(), nullable=False),
        sa.Column("reported_signed_on", sa.Date(), nullable=False),
        sa.Column("revoked_uses", sa.JSON(), nullable=False),
        sa.UniqueConstraint(
            "permission_sha256", "revocation_reference",
            name="uq_oracle_permission_revocation_reference",
        ),
        sa.CheckConstraint(
            "length(permission_sha256) = 64",
            name="ck_oracle_permission_revocation_digest",
        ),
    )
    op.create_index(
        "ix_oracle_permission_revocations_permission_sha256",
        "oracle_permission_revocations", ["permission_sha256"],
    )
    _immutable("oracle_permission_revocations")


def downgrade():
    op.drop_table("oracle_permission_revocations")
