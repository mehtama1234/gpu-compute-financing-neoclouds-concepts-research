import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from packages.reviewer.runtime_deployment_review import ReviewManifest, evaluate, main


FIXTURE = Path(__file__).parents[1] / "fixtures/synthetic-runtime-data-surface-deployment-review.json"


def _manifest():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def _validate(manifest):
    return ReviewManifest.model_validate_json(json.dumps(manifest))


def test_synthetic_deployment_surface_review_is_complete_and_stays_open():
    report = evaluate(json.dumps(_manifest()))
    assert report["status"] == "REVIEW_OPEN"
    assert report["evidence_kind"] == "synthetic"
    assert report["surface_count"] == 5
    assert report["copy_count"] == 15
    assert report["deployment_specific_surface_count"] == 1
    assert report["deployment_specific_surface_statuses"] == {
        "synthetic:surface-managed-backups-and-audit-logs": "deployed"
    }
    assert len(report["domains_inventoried"]) == 10
    assert "PROVIDER_COPY_COMPLETENESS_NOT_AUTHENTICATED" in report["acceptance_scope"]


def test_all_source_surfaces_require_a_deployment_or_scope_disposition():
    manifest = _manifest()
    manifest["surfaces"] = [
        item for item in manifest["surfaces"] if item["surface_id"] != "external_aws_kms"
    ]
    with pytest.raises(ValidationError, match="runtime surfaces are missing"):
        _validate(manifest)


def test_absent_surface_requires_scope_evidence_and_cannot_list_copies():
    manifest = _manifest()
    surface = manifest["surfaces"][2]
    surface["deployment_status"] = "not_deployed"
    domain = surface["domains"][0]
    domain["inventory_status"] = "not_present"
    surface["copies"] = []
    with pytest.raises(ValidationError, match="requires dated scope evidence"):
        _validate(manifest)
    domain["scope_evidence_ref"] = "synthetic:scope-check"
    with pytest.raises(ValidationError, match="requires dated scope evidence"):
        _validate(manifest)
    domain["scope_determined_on"] = "2026-12-06"
    surface.pop("owner_ref")
    _validate(manifest)


def test_absent_domain_requires_no_copy_and_scope_dates_within_review_period():
    manifest = _manifest()
    surface = manifest["surfaces"][0]
    domain = next(item for item in surface["domains"] if item["domain_id"] == "database_backups_wal")
    domain["inventory_status"] = "out_of_scope"
    domain["scope_evidence_ref"] = "synthetic:scope-backups"
    domain["scope_determined_on"] = "2026-12-06"
    surface["copies"] = [item for item in surface["copies"] if "database_backups_wal" not in item["domain_ids"]]
    external = manifest["deployment_specific_surfaces"][0]
    external_domain = next(item for item in external["domains"] if item["domain_id"] == "database_backups_wal")
    external_domain.update({
        "inventory_status": "out_of_scope",
        "scope_evidence_ref": "synthetic:scope-backups",
        "scope_determined_on": "2026-12-06",
    })
    external["copies"] = [item for item in external["copies"] if "database_backups_wal" not in item["domain_ids"]]
    _validate(manifest)
    domain["scope_determined_on"] = "2026-11-30"
    with pytest.raises(ValidationError, match="within the review period"):
        _validate(manifest)


def test_surface_domain_mismatch_is_rejected():
    manifest = _manifest()
    manifest["surfaces"][1]["copies"][0]["domain_ids"] = ["screening_telemetry"]
    with pytest.raises(ValidationError, match="does not map"):
        _validate(manifest)


def test_copy_ids_are_unique_across_surfaces():
    manifest = _manifest()
    manifest["surfaces"][1]["copies"][0]["copy_id"] = manifest["surfaces"][0]["copies"][0]["copy_id"]
    with pytest.raises(ValidationError, match="unique across the deployment"):
        _validate(manifest)


def test_active_copy_hold_requires_evidence_reference():
    manifest = _manifest()
    copy = manifest["surfaces"][1]["copies"][0]
    copy["legal_hold_status"] = "active"
    with pytest.raises(ValidationError, match="requires an evidence reference"):
        _validate(manifest)
    copy["legal_hold_ref"] = "synthetic:hold-authorization"
    _validate(manifest)


def test_synthetic_review_cannot_claim_institutional_acceptance():
    manifest = _manifest()
    manifest["review_decision"] = "accepted"
    with pytest.raises(ValidationError, match="cannot declare institutional review acceptance"):
        _validate(manifest)


def test_strict_json_rejects_duplicate_keys_and_cli_never_echoes_bad_values(tmp_path, capsys):
    with pytest.raises(ValueError, match="(?i)duplicate"):
        evaluate('{"format":"a","format":"b"}')
    manifest = _manifest()
    manifest["surfaces"][0]["copies"][0]["inventory_ref"] = "customer-secret-value"
    path = tmp_path / "invalid.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    assert main([str(path)]) == 1
    output = capsys.readouterr().out
    assert "customer-secret-value" not in output
    assert '"status": "INVALID"' in output
