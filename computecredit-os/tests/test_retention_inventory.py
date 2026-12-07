from pathlib import Path

from sqlalchemy import Column, Integer, MetaData, Table

from apps.api.main import app  # noqa: F401 - imports every API model
from apps.api.db import Base
from packages.reviewer.retention_inventory import evaluate


MIGRATIONS = Path(__file__).parents[1] / "migrations" / "versions"


def test_all_repository_orm_and_raw_migration_tables_have_lifecycle_domains():
    report = evaluate(Base.metadata, MIGRATIONS)
    assert report["status"] == "REPOSITORY_SCHEMA_COVERED"
    assert report["orm_table_count"] == 63
    assert report["raw_migration_table_count"] == 1
    assert "abs_cash_source_allocations" in report["tables_by_domain"]["business_decision_records"]
    assert "abs_cash_corrections" in report["tables_by_domain"]["business_decision_records"]
    assert "abs_cash_correction_reviews" in report["tables_by_domain"]["business_decision_records"]
    assert "abs_cash_correction_applications" in report["tables_by_domain"]["business_decision_records"]
    assert "abs_cash_correction_evidence" in report["tables_by_domain"]["source_manifests_uploads"]
    assert "abs_investor_package_snapshots" in report["tables_by_domain"]["business_decision_records"]
    assert "abs_cash_exception_followups" in report["tables_by_domain"]["business_decision_records"]
    assert "abs_cash_exception_evidence" in report["tables_by_domain"]["source_manifests_uploads"]
    assert "abs_cash_exception_evidence_reviews" in report["tables_by_domain"]["business_decision_records"]
    assert "abs_distribution_plans" in report["tables_by_domain"]["business_decision_records"]
    assert "abs_distribution_receipt_reviews" in report["tables_by_domain"]["business_decision_records"]
    assert "abs_distribution_statements" in report["tables_by_domain"]["business_decision_records"]
    assert "oracle_permission_revocations" in report["tables_by_domain"]["business_decision_records"]
    assert "rental_market_observations" in report["tables_by_domain"]["business_decision_records"]
    assert "rental_market_observation_reviews" in report["tables_by_domain"]["business_decision_records"]
    assert report["tables_by_domain"]["signing_identity_material"] == [
        "attestation_cosignatures"
    ]


def test_unmapped_orm_table_fails_closed():
    metadata = MetaData()
    Table("new_sensitive_table", metadata, Column("id", Integer, primary_key=True))
    report = evaluate(metadata, MIGRATIONS)
    assert report["status"] == "BLOCKED"
    assert report["missing_orm_mappings"] == ["new_sensitive_table"]


def test_unmapped_raw_migration_table_fails_closed(tmp_path):
    (tmp_path / "migration.py").write_text(
        'op.execute("CREATE TABLE IF NOT EXISTS new_raw_table (id integer)")',
        encoding="utf-8",
    )
    report = evaluate(MetaData(), tmp_path)
    assert report["status"] == "BLOCKED"
    assert report["missing_raw_migration_mappings"] == ["new_raw_table"]
