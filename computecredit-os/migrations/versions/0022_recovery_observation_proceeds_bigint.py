"""Store supported recovery observation cents in a 64-bit column."""

from alembic import op
import sqlalchemy as sa

revision = "0022"
down_revision = "0021"


def upgrade():
    if op.get_bind().dialect.name == "sqlite":
        for action in ("UPDATE", "DELETE"):
            op.execute(
                f"DROP TRIGGER IF EXISTS immutable_recovery_sale_observations_{action}"
            )
        with op.batch_alter_table(
            "recovery_sale_observations", recreate="always"
        ) as batch_op:
            batch_op.alter_column(
                "proceeds_cents",
                existing_type=sa.Integer(),
                type_=sa.BigInteger(),
                existing_nullable=False,
            )
        for action in ("UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER immutable_recovery_sale_observations_{action} "
                f"BEFORE {action} ON recovery_sale_observations "
                "BEGIN SELECT RAISE(ABORT,'immutable recovery sale observation'); END"
            )
    else:
        op.alter_column(
            "recovery_sale_observations",
            "proceeds_cents",
            existing_type=sa.Integer(),
            type_=sa.BigInteger(),
            existing_nullable=False,
        )


def downgrade():
    too_large = op.get_bind().execute(
        sa.text(
            "SELECT COUNT(*) FROM recovery_sale_observations "
            "WHERE proceeds_cents > 2147483647"
        )
    ).scalar_one()
    if too_large:
        raise RuntimeError(
            "Cannot downgrade recovery observation proceeds: values exceed 32-bit cents"
        )
    if op.get_bind().dialect.name == "sqlite":
        for action in ("UPDATE", "DELETE"):
            op.execute(
                f"DROP TRIGGER IF EXISTS immutable_recovery_sale_observations_{action}"
            )
        with op.batch_alter_table(
            "recovery_sale_observations", recreate="always"
        ) as batch_op:
            batch_op.alter_column(
                "proceeds_cents",
                existing_type=sa.BigInteger(),
                type_=sa.Integer(),
                existing_nullable=False,
            )
        for action in ("UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER immutable_recovery_sale_observations_{action} "
                f"BEFORE {action} ON recovery_sale_observations "
                "BEGIN SELECT RAISE(ABORT,'immutable recovery sale observation'); END"
            )
    else:
        op.alter_column(
            "recovery_sale_observations",
            "proceeds_cents",
            existing_type=sa.BigInteger(),
            type_=sa.Integer(),
            existing_nullable=False,
        )
