import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from packages.reviewer.identity_lifecycle_review import ReviewManifest, evaluate, main


FIXTURE = Path(__file__).parents[1] / "fixtures/synthetic-identity-lifecycle-review.json"


def _manifest():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def _validate(manifest):
    return ReviewManifest.model_validate_json(json.dumps(manifest))


def test_synthetic_identity_lifecycle_review_covers_all_cases_but_stays_open():
    report = evaluate(json.dumps(_manifest()))
    assert report["status"] == "REVIEW_OPEN"
    assert report["required_case_count"] == 9
    assert len(report["case_outcomes"]) == 9
    assert report["open_finding_count"] == 1
    assert report["revocation_delay_measurements_seconds"] == {
        "mover": 30, "leaver": 45, "grant_withdrawal": 30, "signing_key_rotation": 60,
    }
    assert "HUMAN_ACCEPTANCE_NOT_AUTHENTICATED" in report["acceptance_scope"]


def test_every_required_case_must_be_present_once():
    manifest = _manifest()
    manifest["cases"] = [case for case in manifest["cases"] if case["case_id"] != "gateway_outage"]
    with pytest.raises(ValidationError, match="required identity lifecycle cases are missing"):
        _validate(manifest)
    manifest = _manifest()
    manifest["cases"].append(dict(manifest["cases"][0]))
    with pytest.raises(ValidationError, match="cases must be unique"):
        _validate(manifest)


def test_passed_cases_need_evidence_and_revocation_cases_need_measurements():
    manifest = _manifest()
    manifest["cases"][0].pop("evidence_ref")
    with pytest.raises(ValidationError, match="requires a dated observer and evidence"):
        _validate(manifest)
    manifest = _manifest()
    next(case for case in manifest["cases"] if case["case_id"] == "leaver").pop("measured_revocation_delay_seconds")
    with pytest.raises(ValidationError, match="requires a measured delay"):
        _validate(manifest)


def test_revocation_target_rejects_slow_pass_but_retains_a_failed_measurement():
    manifest = _manifest()
    leaver = next(case for case in manifest["cases"] if case["case_id"] == "leaver")
    leaver["measured_revocation_delay_seconds"] = 61
    with pytest.raises(ValidationError, match="exceeds the institution-declared maximum"):
        _validate(manifest)
    leaver["outcome"] = "fail"
    _validate(manifest)


def test_acceptance_requires_all_passes_closed_findings_and_three_distinct_people():
    manifest = _manifest()
    manifest["evidence_kind"] = "institutional"
    manifest["review_decision"] = "accepted"
    manifest["accepted_on"] = "2026-12-07"
    manifest["acceptor_ref"] = "ref:institution-acceptor"
    with pytest.raises(ValidationError, match="open findings"):
        _validate(manifest)
    manifest["findings"][0].update({
        "status": "closed", "closure_ref": "ref:closure", "closed_on": "2026-12-06",
        "verifier_ref": "ref:independent-verifier",
    })
    _validate(manifest)
    manifest["acceptor_ref"] = manifest["prepared_by_ref"]
    with pytest.raises(ValidationError, match="must be distinct"):
        _validate(manifest)


def test_synthetic_evidence_cannot_claim_acceptance():
    manifest = _manifest()
    manifest["review_decision"] = "accepted"
    manifest["accepted_on"] = "2026-12-07"
    manifest["acceptor_ref"] = "synthetic:acceptor"
    manifest["findings"] = []
    with pytest.raises(ValidationError, match="synthetic evidence cannot"):
        _validate(manifest)


def test_duplicate_json_keys_and_cli_errors_do_not_echo_sensitive_values(tmp_path, capsys):
    with pytest.raises(ValueError, match="(?i)duplicate"):
        evaluate('{"format":"a","format":"b"}')
    manifest = _manifest()
    manifest["institution_ref"] = "customer-secret-value"
    path = tmp_path / "invalid.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    assert main([str(path)]) == 1
    output = capsys.readouterr().out
    assert "customer-secret-value" not in output
    assert '"status": "INVALID"' in output
