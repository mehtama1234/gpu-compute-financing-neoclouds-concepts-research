"""Check repository persistence tables against the lifecycle-domain inventory."""

from __future__ import annotations

import re
from pathlib import Path

from packages.reviewer.retention_disposition import REQUIRED_DATA_DOMAINS

ORM_TABLE_DOMAIN = {
    "abs_pools": "business_decision_records",
    "abs_pool_memberships": "business_decision_records",
    "abs_remittances": "business_decision_records",
    "abs_cash_source_allocations": "business_decision_records",
    "abs_cash_corrections": "business_decision_records",
    "abs_cash_correction_reviews": "business_decision_records",
    "abs_cash_correction_evidence": "source_manifests_uploads",
    "abs_cash_correction_authority_evidence": "source_manifests_uploads",
    "abs_cash_correction_applications": "business_decision_records",
    "abs_distribution_plans": "business_decision_records",
    "abs_distribution_receipt_reviews": "business_decision_records",
    "abs_distribution_statements": "business_decision_records",
    "abs_investor_package_snapshots": "business_decision_records",
    "abs_cash_exception_followups": "business_decision_records",
    "abs_cash_exception_evidence": "source_manifests_uploads",
    "abs_cash_exception_evidence_reviews": "business_decision_records",
    "ar_invoice_ledger": "business_decision_records",
    "bom_items": "business_decision_records",
    "cluster_telemetry": "screening_telemetry",
    "collateral_remarks": "business_decision_records",
    "colocation_licenses": "business_decision_records",
    "compute_index_ticks": "screening_telemetry",
    "custodian_assertion_uses": "custodian_assertion_use",
    "deals": "business_decision_records",
    "documents": "source_manifests_uploads",
    "draw_authorizations": "business_decision_records",
    "draw_evidence": "business_decision_records",
    "draw_gate_snapshots": "business_decision_records",
    "draw_replay_reviews": "business_decision_records",
    "draw_replay_sessions": "business_decision_records",
    "draw_reviews": "business_decision_records",
    "draw_disbursement_statements": "business_decision_records",
    "draw_disbursement_replay_reviews": "business_decision_records",
    "draw_funding_instructions": "business_decision_records",
    "escrow_approvals": "recovery_vault",
    "escrow_vault": "recovery_vault",
    "facility_files": "source_manifests_uploads",
    "facility_openings": "business_decision_records",
    "facility_statements": "business_decision_records",
    "gpu_assets": "business_decision_records",
    "hold_plans": "business_decision_records",
    "insurance_policies": "business_decision_records",
    "offtake_contracts": "business_decision_records",
    "opening_releases": "business_decision_records",
    "recovery_audit": "business_decision_records",
    "recovery_cases": "business_decision_records",
    "recovery_dispositions": "business_decision_records",
    "recovery_observation_reviews": "business_decision_records",
    "oracle_permission_revocations": "business_decision_records",
    "recovery_sale_observations": "business_decision_records",
    "rental_market_observations": "business_decision_records",
    "rental_market_observation_reviews": "business_decision_records",
    "rvi_receipt_reviews": "business_decision_records",
    "servicing_events": "business_decision_records",
    "servicing_receipt_reviews": "business_decision_records",
    "servicing_receipt_review_events": "business_decision_records",
    "statement_dispositions": "business_decision_records",
    "workspace_access_attempts": "access_audit",
    "workspace_access_audit": "access_audit",
    "workspace_access_idempotency": "access_audit",
    "workspace_access_resource_links": "access_audit",
    "workspace_assertion_revocations": "access_audit",
    "workspace_database_binding": "access_audit",
}

RAW_MIGRATION_TABLE_DOMAIN = {
    "attestation_cosignatures": "signing_identity_material",
}
CREATE_TABLE = re.compile(
    r"\bCREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?(?:[\"`]?)([A-Za-z_][A-Za-z0-9_]*)(?:[\"`]?)",
    re.IGNORECASE,
)


def evaluate(metadata, migration_directory: Path) -> dict:
    orm_tables = set(metadata.tables)
    discovered_raw_tables = set()
    for migration in sorted(migration_directory.glob("*.py")):
        text = migration.read_text(encoding="utf-8")
        discovered_raw_tables.update(name for name in CREATE_TABLE.findall(text))
    missing_orm = sorted(orm_tables - ORM_TABLE_DOMAIN.keys())
    stale_orm = sorted(ORM_TABLE_DOMAIN.keys() - orm_tables)
    missing_raw = sorted(discovered_raw_tables - RAW_MIGRATION_TABLE_DOMAIN.keys())
    stale_raw = sorted(RAW_MIGRATION_TABLE_DOMAIN.keys() - discovered_raw_tables)
    invalid_domain = sorted(
        (name, domain)
        for name, domain in (*ORM_TABLE_DOMAIN.items(), *RAW_MIGRATION_TABLE_DOMAIN.items())
        if domain not in REQUIRED_DATA_DOMAINS
    )
    mapping_by_domain = {}
    for name, domain in (*ORM_TABLE_DOMAIN.items(), *RAW_MIGRATION_TABLE_DOMAIN.items()):
        mapping_by_domain.setdefault(domain, []).append(name)
    failures = bool(missing_orm or stale_orm or missing_raw or stale_raw or invalid_domain)
    return {
        "format": "computecredit-retention-persistence-inventory/1",
        "status": "BLOCKED" if failures else "REPOSITORY_SCHEMA_COVERED",
        "orm_table_count": len(orm_tables),
        "raw_migration_table_count": len(discovered_raw_tables),
        "tables_by_domain": {
            domain: sorted(mapping_by_domain.get(domain, []))
            for domain in sorted(REQUIRED_DATA_DOMAINS)
        },
        "missing_orm_mappings": missing_orm,
        "stale_orm_mappings": stale_orm,
        "missing_raw_migration_mappings": missing_raw,
        "stale_raw_migration_mappings": stale_raw,
        "invalid_domain_mappings": invalid_domain,
        "scope": "REPOSITORY_ORM_AND_RAW_CREATE_TABLE_MAPPINGS_ONLY; NOT_DEPLOYMENT_INVENTORY_OR_INSTITUTIONAL_ACCEPTANCE",
    }
