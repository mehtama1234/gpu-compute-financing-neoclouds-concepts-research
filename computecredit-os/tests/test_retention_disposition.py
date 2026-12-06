import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from packages.reviewer.retention_disposition import DOMAIN_RUNTIME_SURFACES, ReviewManifest, evaluate, main
from packages.reviewer.runtime_data_surfaces import RUNTIME_SURFACES


FIXTURE = Path(__file__).parents[1] / "fixtures/synthetic-retention-disposition-review.json"


def _manifest():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def test_synthetic_retention_disposition_is_reviewable_but_never_closes_gate():
    report = evaluate(json.dumps(_manifest()))
    assert report["status"] == "REVIEW_OPEN"
    assert report["declared_review_decision"] == "open"
    assert report["evidence_kind"] == "synthetic"
    assert report["class_count"] == 10
    assert report["copy_count"] == 15
    assert set(report["required_repository_domains_covered"]) <= set(report["data_domains"])
    assert "NO_DELETION_EXECUTED" in report["acceptance_scope"]
    assert report["runtime_surface_links"]["business_decision_records"] == [
        "application_database", "uploaded_document_ingest"
    ]
    assert report["additional_surface_links"]["database_backups_wal"] == [
        "synthetic:surface-managed-backups-and-audit-logs"
    ]
    assert report["additional_surface_links"]["provider_audit_logs"] == [
        "synthetic:surface-managed-backups-and-audit-logs"
    ]


def test_retention_domain_surface_allowlist_matches_runtime_inventory():
    observed = {}
    for surface in RUNTIME_SURFACES:
        for domain in surface["domains"]:
            observed.setdefault(domain, set()).add(surface["surface_id"])
    assert observed == DOMAIN_RUNTIME_SURFACES


def test_known_domain_rejects_missing_or_mismatched_runtime_surface():
    manifest = _manifest()
    manifest["classes"][0]["runtime_surface_ids"] = []
    with pytest.raises(ValidationError, match="requires a runtime surface link"):
        ReviewManifest.model_validate_json(json.dumps(manifest))
    manifest = _manifest()
    manifest["classes"][0]["runtime_surface_ids"] = ["external_aws_kms"]
    with pytest.raises(ValidationError, match="does not map"):
        ReviewManifest.model_validate_json(json.dumps(manifest))


def test_active_hold_blocks_delete_disposition_for_any_copy():
    manifest = _manifest()
    manifest["classes"][2]["copies"][0]["decision"] = "delete"
    manifest["classes"][2]["copies"][0]["approved_by_ref"] = "synthetic:legal-approver"
    manifest["classes"][2]["copies"][0]["actioned_by_ref"] = "synthetic:db-operator"
    manifest["classes"][2]["copies"][0]["approved_method_ref"] = "synthetic:method"
    manifest["classes"][2]["copies"][0]["verification_ref"] = "synthetic:verify"
    manifest["classes"][2]["copies"][0]["verified_by_ref"] = "synthetic:db-reviewer"
    manifest["classes"][2]["copies"][0]["verified_on"] = "2026-12-02"
    with pytest.raises(ValidationError, match="hold must cover every extant copy"):
        ReviewManifest.model_validate_json(json.dumps(manifest))


def test_delete_requires_approved_method_and_independent_verification():
    manifest = _manifest()
    manifest["classes"][1]["copies"][0].pop("verification_ref")
    with pytest.raises(ValidationError, match="independent verification"):
        ReviewManifest.model_validate_json(json.dumps(manifest))


def test_delete_approver_operator_and_verifier_must_be_distinct():
    manifest = _manifest()
    copy = manifest["classes"][1]["copies"][0]
    copy["verified_by_ref"] = copy["actioned_by_ref"]
    with pytest.raises(ValidationError, match="must be distinct"):
        ReviewManifest.model_validate_json(json.dumps(manifest))


def test_deletion_verification_must_follow_the_disposition():
    manifest = _manifest()
    copy = manifest["classes"][1]["copies"][0]
    copy["verified_on"] = "2026-11-30"
    with pytest.raises(ValidationError, match="verification predates its disposition"):
        ReviewManifest.model_validate_json(json.dumps(manifest))


def test_review_must_be_independent_and_cannot_predate_preparation():
    manifest = _manifest()
    manifest["independent_reviewer_ref"] = manifest["prepared_by_ref"]
    with pytest.raises(ValidationError, match="must differ"):
        ReviewManifest.model_validate_json(json.dumps(manifest))


def test_synthetic_manifest_cannot_declare_institutional_acceptance():
    manifest = _manifest()
    manifest["review_decision"] = "accepted"
    with pytest.raises(ValidationError, match="synthetic evidence cannot"):
        ReviewManifest.model_validate_json(json.dumps(manifest))


def test_copy_and_data_class_identifiers_cannot_be_duplicated():
    manifest = _manifest()
    manifest["classes"][0]["copies"].append(dict(manifest["classes"][0]["copies"][0]))
    with pytest.raises(ValidationError, match="copy classes must be unique"):
        ReviewManifest.model_validate_json(json.dumps(manifest))

    manifest = _manifest()
    manifest["classes"].append(dict(manifest["classes"][0]))
    with pytest.raises(ValidationError, match="data class identifiers must be unique"):
        ReviewManifest.model_validate_json(json.dumps(manifest))


def test_policy_effective_date_must_cover_the_review_date():
    manifest = _manifest()
    manifest["classes"][0]["policy_effective_on"] = "2027-01-01"
    with pytest.raises(ValidationError, match="after the review date"):
        ReviewManifest.model_validate_json(json.dumps(manifest))


def test_every_known_repository_data_domain_must_be_accounted_for():
    manifest = _manifest()
    manifest["classes"] = [
        item for item in manifest["classes"] if item["domain_id"] != "access_audit"
    ]
    with pytest.raises(ValidationError, match="required repository data domains are missing: access_audit"):
        ReviewManifest.model_validate_json(json.dumps(manifest))


def test_absent_or_out_of_scope_domain_requires_inventory_basis():
    manifest = _manifest()
    item = manifest["classes"][0]
    item["inventory_status"] = "out_of_scope"
    item["copies"] = []
    with pytest.raises(ValidationError, match="requires supporting evidence"):
        ReviewManifest.model_validate_json(json.dumps(manifest))
    item["scope_basis_ref"] = "synthetic:scope-exclusion-review"
    ReviewManifest.model_validate_json(json.dumps(manifest))


def test_references_reject_embedded_sensitive_payloads():
    manifest = _manifest()
    manifest["classes"][0]["copies"][0]["inventory_ref"] = "customer@example.test"
    with pytest.raises(ValidationError, match="opaque ref"):
        ReviewManifest.model_validate_json(json.dumps(manifest))


def test_unknown_fields_fail_closed():
    manifest = _manifest()
    manifest["customer_name"] = "Synthetic Customer"
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        ReviewManifest.model_validate_json(json.dumps(manifest))


def test_cli_never_echoes_rejected_sensitive_manifest_values(tmp_path, capsys):
    manifest = _manifest()
    manifest["classes"][0]["copies"][0]["inventory_ref"] = "customer-secret-value"
    path = tmp_path / "invalid.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    assert main([str(path)]) == 1
    output = capsys.readouterr().out
    assert "customer-secret-value" not in output
    assert "INVALID" in output
