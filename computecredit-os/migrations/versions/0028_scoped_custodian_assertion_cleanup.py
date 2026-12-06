"""Move expired assertion cleanup behind a fixed security-definer operation."""

from alembic import op


revision = "0028"
down_revision = "0027"


def upgrade():
    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            """
            CREATE FUNCTION public.expire_custodian_assertion_uses()
            RETURNS void
            LANGUAGE plpgsql
            SECURITY DEFINER
            SET search_path = pg_catalog, public
            AS $cc$
            BEGIN
                DELETE FROM public.custodian_assertion_uses
                WHERE expires_at <= pg_catalog.clock_timestamp();
            END;
            $cc$
            """
        )
        op.execute(
            "REVOKE ALL ON FUNCTION public.expire_custodian_assertion_uses() FROM PUBLIC"
        )


def downgrade():
    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            "DROP FUNCTION IF EXISTS public.expire_custodian_assertion_uses()"
        )
