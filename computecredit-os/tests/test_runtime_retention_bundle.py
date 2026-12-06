import json
from pathlib import Path

import pytest

from packages.reviewer.runtime_retention_bundle import evaluate


FIXTURES = Path(__file__).parents[1] / "fixtures"
RUNTIME = FIXTURES / "synthetic-runtime-data-surface-deployment-review.json"
RETENTION = FIXTURES / "synthetic-retention-disposition-review.json"


def _inputs():
    return (
        json.loads(RUNTIME.read_text(encoding="utf-8")),
        json.loads(RETENTION.read_text(encoding="utf-8")),
    )


def test_runtime_inventory_and_retention_disposition_reconcile_end_to_end():
    runtime, retention = _inputs()
    report = evaluate(json.dumps(runtime), json.dumps(retention))
    assert report["status"] == "BUNDLE_RECONCILED_OPEN"
    assert report["evidence_kind"] == "synthetic"
    assert report["domain_count_reconciled"] == 10
    assert report["copy_reference_count_reconciled"] == 15
    assert report["deployment_specific_surface_count"] == 1
    assert report["deployment_specific_domain_count"] == 1
    assert "ACCEPTANCE_NOT_AUTHENTICATED" in report["scope"]


def test_bundle_rejects_retention_copy_omitted_from_runtime_inventory():
    runtime, retention = _inputs()
    retention["classes"][0]["copies"][0]["inventory_ref"] = "synthetic:unlinked-copy"
    with pytest.raises(ValueError, match="copy references differ"):
        evaluate(json.dumps(runtime), json.dumps(retention))


def test_bundle_rejects_runtime_copy_omitted_from_retention_review():
    runtime, retention = _inputs()
    retention["classes"][0]["copies"].pop()
    with pytest.raises(ValueError, match="copy references differ"):
        evaluate(json.dumps(runtime), json.dumps(retention))


def test_bundle_binds_holds_and_next_review_dates():
    runtime, retention = _inputs()
    retention["classes"][2]["copies"][0]["decision_ref"] = "synthetic:wrong-hold"
    with pytest.raises(ValueError, match="hold references differ"):
        evaluate(json.dumps(runtime), json.dumps(retention))

    runtime, retention = _inputs()
    retention["classes"][0]["copies"][0]["expiry_or_review_on"] = "2027-12-01"
    with pytest.raises(ValueError, match="review dates differ"):
        evaluate(json.dumps(runtime), json.dumps(retention))


def test_bundle_requires_same_deployment_and_review_date():
    runtime, retention = _inputs()
    retention["deployment_ref"] = "synthetic:other-deployment"
    with pytest.raises(ValueError, match="same institution, deployment, and review date"):
        evaluate(json.dumps(runtime), json.dumps(retention))


def test_bundle_links_absence_evidence_between_manifests():
    runtime, retention = _inputs()
    db = runtime["surfaces"][0]
    domain = next(item for item in db["domains"] if item["domain_id"] == "database_backups_wal")
    domain.update({
        "inventory_status": "out_of_scope",
        "scope_evidence_ref": "synthetic:backup-scope-review",
        "scope_determined_on": "2026-12-06",
    })
    db["copies"] = [item for item in db["copies"] if "database_backups_wal" not in item["domain_ids"]]
    external = runtime["deployment_specific_surfaces"][0]
    external_domain = next(item for item in external["domains"] if item["domain_id"] == "database_backups_wal")
    external_domain.update({
        "inventory_status": "out_of_scope",
        "scope_evidence_ref": "synthetic:backup-scope-review",
        "scope_determined_on": "2026-12-06",
    })
    external["copies"] = [item for item in external["copies"] if "database_backups_wal" not in item["domain_ids"]]
    retention_domain = next(item for item in retention["classes"] if item["domain_id"] == "database_backups_wal")
    retention_domain.update({
        "inventory_status": "out_of_scope",
        "scope_basis_ref": "synthetic:backup-scope-review",
        "copies": [],
    })
    report = evaluate(json.dumps(runtime), json.dumps(retention))
    assert report["status"] == "BUNDLE_RECONCILED_OPEN"

    retention_domain["scope_basis_ref"] = "synthetic:different-scope-record"
    with pytest.raises(ValueError, match="scope evidence is not linked"):
        evaluate(json.dumps(runtime), json.dumps(retention))


def test_bundle_reconciles_deployment_specific_domain_and_surface_references():
    runtime, retention = _inputs()
    runtime_domain = next(
        item for item in runtime["deployment_specific_surfaces"][0]["domains"]
        if item["domain_id"] == "provider_audit_logs"
    )
    runtime_domain.update({
        "inventory_status": "out_of_scope",
        "scope_evidence_ref": "synthetic:provider-log-scope",
        "scope_determined_on": "2026-12-06",
    })
    external = runtime["deployment_specific_surfaces"][0]
    external["copies"] = [item for item in external["copies"] if "provider_audit_logs" not in item["domain_ids"]]
    domain = next(item for item in retention["classes"] if item["domain_id"] == "provider_audit_logs")
    domain.update({
        "inventory_status": "out_of_scope",
        "scope_basis_ref": "synthetic:provider-log-scope",
        "copies": [],
    })
    report = evaluate(json.dumps(runtime), json.dumps(retention))
    assert report["status"] == "BUNDLE_RECONCILED_OPEN"

    domain["additional_surface_refs"] = ["synthetic:different-external-surface"]
    with pytest.raises(ValueError, match="external surface references differ"):
        evaluate(json.dumps(runtime), json.dumps(retention))


def test_bundle_strict_json_rejects_duplicate_keys():
    with pytest.raises(ValueError, match="(?i)duplicate"):
        evaluate('{"format":"a","format":"b"}', json.dumps(_inputs()[1]))
