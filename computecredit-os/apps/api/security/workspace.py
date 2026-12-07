"""Bind one production database to one institutional workspace."""

from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from ..db import Base, Session, WorkspaceDatabaseBinding

MUTABLE_RUNTIME_TABLES = (
    "deals",
    "offtake_contracts",
    "colocation_licenses",
    "bom_items",
    "insurance_policies",
    "gpu_assets",
    "documents",
    "cluster_telemetry",
    "ar_invoice_ledger",
    "recovery_cases",
    "escrow_vault",
)
APPEND_ONLY_RUNTIME_TABLES = (
    "compute_index_ticks",
    "attestation_cosignatures",
    "recovery_audit",
    "escrow_approvals",
    "draw_evidence",
    "draw_reviews",
    "draw_disbursement_statements",
    "draw_disbursement_replay_reviews",
    "draw_funding_instructions",
    "facility_openings",
    "draw_authorizations",
    "servicing_events",
    "facility_statements",
    "statement_dispositions",
    "facility_files",
    "hold_plans",
    "opening_releases",
    "recovery_dispositions",
    "collateral_remarks",
    "draw_gate_snapshots",
    "abs_pools",
    "abs_pool_memberships",
    "abs_remittances",
    "abs_cash_source_allocations",
    "abs_cash_corrections",
    "abs_cash_correction_reviews",
    "abs_cash_correction_evidence",
    "abs_cash_correction_authority_evidence",
    "abs_cash_correction_applications",
    "abs_distribution_plans",
    "abs_distribution_receipt_reviews",
    "abs_distribution_statements",
    "abs_investor_package_snapshots",
    "abs_cash_exception_followups",
    "abs_cash_exception_evidence",
    "abs_cash_exception_evidence_reviews",
    "recovery_sale_observations",
    "recovery_observation_reviews",
    "rental_market_observations",
    "rental_market_observation_reviews",
    "oracle_permission_revocations",
    "draw_replay_reviews",
    "draw_replay_sessions",
    "servicing_receipt_reviews",
    "servicing_receipt_review_events",
    "rvi_receipt_reviews",
    "workspace_database_binding",
    "workspace_access_audit",
    "workspace_access_attempts",
    "workspace_access_resource_links",
    "workspace_access_idempotency",
    "custodian_assertion_uses",
)
READ_ONLY_RUNTIME_TABLES = ("alembic_version", "workspace_assertion_revocations")
REQUIRED_CLEANUP_FUNCTION = "expire_custodian_assertion_uses"


async def bind_database_to_workspace(workspace_id: str, *, session_factory=Session) -> None:
    """Create the immutable binding once, then fail closed on workspace mismatch."""
    workspace_id = (workspace_id or "").strip()
    if not workspace_id or len(workspace_id) > 128:
        raise RuntimeError("A valid COMPUTECREDIT_WORKSPACE_ID is required")

    try:
        async with session_factory() as session:
            async with session.begin():
                binding = await session.get(WorkspaceDatabaseBinding, 1)
                if binding is None:
                    for table in Base.metadata.sorted_tables:
                        if table is WorkspaceDatabaseBinding.__table__:
                            continue
                        row_count = await session.scalar(
                            select(func.count()).select_from(table)
                        )
                        if row_count:
                            raise RuntimeError(
                                "Refusing to bind a database that already contains "
                                "application records; use a fresh, dedicated "
                                "workspace database"
                            )
                    session.add(
                        WorkspaceDatabaseBinding(id=1, workspace_id=workspace_id)
                    )
                    await session.flush()
                    return
                if binding.workspace_id != workspace_id:
                    raise RuntimeError(
                        "Database is already bound to a different workspace"
                    )
    except IntegrityError:
        # Two replicas may initialize the same workspace simultaneously. The
        # singleton constraint decides the winner; verify the committed row.
        async with session_factory() as session:
            binding = await session.get(WorkspaceDatabaseBinding, 1)
            if binding is None or binding.workspace_id != workspace_id:
                raise RuntimeError(
                    "Database is already bound to a different workspace"
                ) from None


async def validate_production_database_role(*, session_factory=Session) -> None:
    """Reject privileged PostgreSQL runtime accounts before serving traffic."""
    async with session_factory() as session:
        bind = session.get_bind()
        if bind.dialect.name != "postgresql":
            raise RuntimeError("Production application database must use PostgreSQL")
        append_only = ", ".join(f"'{name}'" for name in APPEND_ONLY_RUNTIME_TABLES)
        read_only = ", ".join(f"'{name}'" for name in READ_ONLY_RUNTIME_TABLES)
        mutable = ", ".join(f"'{name}'" for name in MUTABLE_RUNTIME_TABLES)
        classified = ", ".join(
            f"'{name}'"
            for name in (
                *MUTABLE_RUNTIME_TABLES,
                *APPEND_ONLY_RUNTIME_TABLES,
                *READ_ONLY_RUNTIME_TABLES,
            )
        )
        result = await session.execute(
            text(
                f"""
                SELECT r.rolsuper AS is_superuser,
                       r.rolbypassrls AS bypasses_row_security,
                       r.rolcreatedb AS can_create_databases,
                       r.rolcreaterole AS can_manage_roles,
                       r.rolreplication AS can_replicate,
                       has_database_privilege(current_user, current_database(), 'CREATE')
                           AS can_create_database_objects,
                       has_schema_privilege(current_user, current_schema(), 'CREATE')
                           AS can_create_schema_objects,
                       EXISTS (
                           SELECT 1
                           FROM pg_class c
                           JOIN pg_namespace n ON n.oid = c.relnamespace
                           WHERE n.nspname = current_schema()
                             AND c.relkind IN ('r', 'p', 'v', 'm', 'S', 'f')
                             AND pg_has_role(current_user, c.relowner, 'MEMBER')
                       ) OR EXISTS (
                           SELECT 1
                           FROM pg_proc p
                           JOIN pg_namespace n ON n.oid = p.pronamespace
                           WHERE n.nspname = current_schema()
                             AND p.proname = '{REQUIRED_CLEANUP_FUNCTION}'
                             AND pg_has_role(current_user, p.proowner, 'MEMBER')
                       ) AS owns_application_objects,
                       EXISTS (
                           SELECT 1
                           FROM pg_class c
                           JOIN pg_namespace n ON n.oid = c.relnamespace
                           WHERE n.nspname = current_schema()
                             AND c.relkind IN ('r', 'p')
                             AND NOT (
                                 has_table_privilege(current_user, c.oid, 'SELECT')
                                 AND (
                                     (c.relname IN ({append_only})
                                         AND has_table_privilege(current_user, c.oid, 'INSERT'))
                                     OR c.relname IN ({read_only})
                                     OR (c.relname IN ({mutable})
                                         AND has_table_privilege(current_user, c.oid, 'INSERT')
                                         AND has_table_privilege(current_user, c.oid, 'UPDATE')
                                         AND has_table_privilege(current_user, c.oid, 'DELETE')
                                     )
                                 )
                             )
                       ) AS missing_required_table_dml,
                       EXISTS (
                           SELECT 1
                           FROM pg_class c
                           JOIN pg_namespace n ON n.oid = c.relnamespace
                           WHERE n.nspname = current_schema()
                             AND c.relkind IN ('r', 'p')
                             AND c.relname IN ({append_only})
                             AND NOT (
                                 has_table_privilege(current_user, c.oid, 'SELECT')
                                 AND has_table_privilege(current_user, c.oid, 'INSERT')
                             )
                       ) AS missing_required_append_only_table_privileges,
                       EXISTS (
                           SELECT 1
                           FROM pg_class c
                           JOIN pg_namespace n ON n.oid = c.relnamespace
                           WHERE n.nspname = current_schema()
                             AND c.relkind IN ('r', 'p')
                             AND c.relname IN ({read_only})
                             AND NOT has_table_privilege(current_user, c.oid, 'SELECT')
                       ) AS missing_required_read_only_table_privileges,
                       EXISTS (
                           SELECT 1
                           FROM pg_class c
                           JOIN pg_namespace n ON n.oid = c.relnamespace
                           WHERE n.nspname = current_schema()
                             AND c.relkind IN ('r', 'p')
                             AND (
                                 has_table_privilege(current_user, c.oid, 'TRUNCATE')
                                 OR has_table_privilege(current_user, c.oid, 'REFERENCES')
                                 OR has_table_privilege(current_user, c.oid, 'TRIGGER')
                                 OR (
                                     c.relname IN ({append_only})
                                     AND (
                                         has_table_privilege(current_user, c.oid, 'UPDATE')
                                         OR has_table_privilege(current_user, c.oid, 'DELETE')
                                     )
                                 )
                                 OR (
                                     c.relname IN ({read_only})
                                     AND (
                                         has_table_privilege(current_user, c.oid, 'INSERT')
                                         OR has_table_privilege(current_user, c.oid, 'UPDATE')
                                         OR has_table_privilege(current_user, c.oid, 'DELETE')
                                     )
                                 )
                                 OR c.relname NOT IN ({classified})
                             )
                       ) AS has_unneeded_table_privileges,
                       NOT COALESCE(
                           has_function_privilege(
                               current_user,
                               to_regprocedure(format(
                                   '%I.%I()', current_schema(),
                                   '{REQUIRED_CLEANUP_FUNCTION}'
                               )),
                               'EXECUTE'
                           ),
                           false
                       ) AS missing_required_cleanup_function_privilege,
                       EXISTS (
                           SELECT 1
                           FROM pg_proc p
                           JOIN pg_namespace n ON n.oid = p.pronamespace
                           WHERE p.prosecdef
                             AND n.nspname NOT IN ('pg_catalog', 'information_schema')
                             AND has_function_privilege(current_user, p.oid, 'EXECUTE')
                             AND p.oid <> to_regprocedure(format(
                                 '%I.%I()', current_schema(),
                                 '{REQUIRED_CLEANUP_FUNCTION}'
                             ))
                       ) AS has_unapproved_security_definer_execution,
                       EXISTS (
                           SELECT 1
                           FROM pg_class c
                           JOIN pg_namespace n ON n.oid = c.relnamespace
                           WHERE n.nspname = current_schema()
                             AND c.relkind = 'S'
                             AND NOT (
                                 has_sequence_privilege(current_user, c.oid, 'USAGE')
                                 AND has_sequence_privilege(current_user, c.oid, 'SELECT')
                                 AND has_sequence_privilege(current_user, c.oid, 'UPDATE')
                             )
                       ) AS missing_required_sequence_privileges
                FROM pg_roles r
                WHERE r.rolname = current_user
                """
            )
        )
        privileges = result.mappings().one()
        if any(privileges.values()):
            raise RuntimeError(
                "Production application database role is privileged; use a non-owner "
                "runtime role without superuser, BYPASSRLS, CREATEDB, CREATEROLE, "
                "REPLICATION, CREATE, or application-object ownership, and grant only "
                "mutable-table DML, SELECT/INSERT on append-only evidence tables, "
                "SELECT only on read-only revocation and version tables, narrowly scoped cleanup "
                "function execution, no other SECURITY DEFINER execution, and the "
                "documented sequence privileges"
            )
