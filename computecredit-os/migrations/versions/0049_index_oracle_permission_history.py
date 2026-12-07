"""Index exact permission digests for scoped history reads."""

from alembic import op
import sqlalchemy as sa


revision = "0049"
down_revision = "0048"


def upgrade():
    op.add_column(
        "recovery_sale_observations",
        sa.Column("permission_sha256", sa.String(64), nullable=True),
    )
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS immutable ON recovery_sale_observations")
    elif bind.dialect.name == "sqlite":
        for action in ("UPDATE", "DELETE"):
            op.execute(
                f"DROP TRIGGER IF EXISTS immutable_recovery_sale_observations_{action}"
            )
    if bind.dialect.name == "postgresql":
        op.execute(sa.text(
            "UPDATE recovery_sale_observations "
            "SET permission_sha256 = data #>> '{input,permission_evidence,permission_sha256}' "
            "WHERE data #>> '{input,permission_evidence,permission_sha256}' "
            "~ '^[0-9a-f]{64}$'"
        ))
    elif bind.dialect.name == "sqlite":
        op.execute(sa.text(
            "UPDATE recovery_sale_observations "
            "SET permission_sha256 = json_extract(data, "
            "'$.input.permission_evidence.permission_sha256') "
            "WHERE json_valid(data) "
            "AND json_extract(data, '$.input.permission_evidence.permission_sha256') "
            "NOT GLOB '*[^0-9a-f]*' "
            "AND length(json_extract(data, "
            "'$.input.permission_evidence.permission_sha256')) = 64"
        ))
    if bind.dialect.name == "postgresql":
        op.execute(
            "CREATE TRIGGER immutable BEFORE UPDATE OR DELETE ON recovery_sale_observations "
            "FOR EACH ROW EXECUTE FUNCTION reject_mutation()"
        )
    elif bind.dialect.name == "sqlite":
        for action in ("UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER immutable_recovery_sale_observations_{action} "
                f"BEFORE {action} ON recovery_sale_observations "
                "BEGIN SELECT RAISE(ABORT,'immutable recovery sale observation'); END"
            )
    op.create_index(
        "ix_recovery_sale_observations_permission_sha256",
        "recovery_sale_observations", ["permission_sha256"],
    )


def downgrade():
    op.drop_index(
        "ix_recovery_sale_observations_permission_sha256",
        table_name="recovery_sale_observations",
    )
    op.drop_column("recovery_sale_observations", "permission_sha256")
