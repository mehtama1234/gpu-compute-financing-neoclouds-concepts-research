from copy import deepcopy
from hashlib import sha256
import json

from packages.reviewer.access_audit_export import main, verify_pages


def _record(request_id, attempted_at, *, workspace="workspace-a", outcome=True):
    return {
        "request_id": request_id,
        "principal": "officer-1",
        "workspace_id": workspace,
        "method": "POST",
        "resource": "/api/v1/deals",
        "decision": "ALLOW",
        "policy_version": "workspace-access/1",
        "attempted_at": attempted_at,
        "response_status": 201 if outcome else None,
        "socket_close_code": None,
        "outcome_decision": "ALLOW" if outcome else None,
        "outcome_trace": {
            "principal": "officer-1",
            "workspace_id": workspace,
            "method": "POST",
            "resource": "/api/v1/deals",
            "policy_version": "workspace-access/1",
        } if outcome else None,
        "completed_at": "2026-12-05T12:00:05Z" if outcome else None,
        "idempotency_reserved": False,
        "resource_links": [
            {
                "workspace_id": workspace,
                "action": "create_deal",
                "resource_type": "deal",
                "resource_id": "deal-1",
                "principal": "officer-1",
                "occurred_at": attempted_at,
            }
        ] if outcome else [],
    }


def _pages():
    first_record = _record("request-3", "2026-12-05T12:00:03Z")
    second_record = _record("request-2", "2026-12-05T12:00:02Z")
    return [
        {
            "cursor": None,
            "records": [first_record],
            "next_cursor": {"before": first_record["attempted_at"], "before_request_id": "request-3"},
        },
        {
            "cursor": {"before": first_record["attempted_at"], "before_request_id": "request-3"},
            "records": [second_record],
            "next_cursor": None,
        },
    ]


def test_verifier_accepts_contiguous_pages_and_records_open_acceptance_boundary():
    report = verify_pages(_pages(), expected_workspace_id="workspace-a")

    assert report["status"] == "STRUCTURE_VALID"
    assert report["page_count"] == 2
    assert report["record_count"] == 2
    assert report["outcome_coverage"] == "COMPLETE"
    assert report["source_authenticity"] == "NOT_ESTABLISHED"
    assert report["institutional_acceptance"] is False


def test_verifier_binds_identity_provenance_across_attempt_and_outcome():
    pages = _pages()
    record = pages[0]["records"][0]
    provenance = {
        "role": "credit_officer",
        "identity_policy_sha256": "a" * 64,
        "identity_groups_sha256": "b" * 64,
        "resource_grants_sha256": "c" * 64,
        "assertion_jti_sha256": "d" * 64,
        "oidc_signing_key_id": "institution-idp-key",
        "oidc_id_token_sha256": "e" * 64,
    }
    record.update(provenance)
    record["outcome_trace"].update(provenance)
    assert verify_pages(pages)["status"] == "STRUCTURE_VALID"

    changed = deepcopy(pages)
    changed[0]["records"][0]["outcome_trace"]["identity_policy_sha256"] = "e" * 64
    report = verify_pages(changed)
    assert report["status"] == "INVALID"
    assert any("identity_policy_sha256 differs" in error for error in report["errors"])

    malformed = deepcopy(pages)
    malformed[0]["records"][0]["identity_groups_sha256"] = "not-a-digest"
    report = verify_pages(malformed)
    assert report["status"] == "INVALID"
    assert any("invalid identity_groups_sha256" in error for error in report["errors"])


def test_verifier_detects_truncated_or_disconnected_pagination():
    pages = _pages()[:1]
    report = verify_pages(pages)
    assert report["status"] == "INVALID"
    assert any("cursor does not continue" in error or "terminal" in error for error in report["errors"])

    pages = _pages()
    pages[1]["cursor"]["before_request_id"] = "missing-page-boundary"
    report = verify_pages(pages)
    assert report["status"] == "INVALID"
    assert any("does not continue" in error for error in report["errors"])


def test_verifier_detects_duplicate_requests_and_workspace_mix():
    pages = _pages()
    pages[1]["records"][0] = deepcopy(pages[0]["records"][0])
    pages[1]["cursor"] = pages[0]["next_cursor"]
    pages[1]["next_cursor"] = None
    report = verify_pages(pages)
    assert report["status"] == "INVALID"
    assert any("duplicates a request ID" in error for error in report["errors"])

    pages = _pages()
    pages[1]["records"][0]["workspace_id"] = "workspace-b"
    report = verify_pages(pages)
    assert any("different workspace" in error for error in report["errors"])


def test_verifier_reports_missing_outcomes_as_open_not_as_valid_complete_evidence():
    pages = [{"cursor": None, "records": [_record("request-1", "2026-12-05T12:00:01Z", outcome=False)], "next_cursor": None}]

    report = verify_pages(pages)

    assert report["status"] == "STRUCTURE_VALID_WITH_OPEN_OUTCOMES"
    assert report["incomplete_outcome_count"] == 1
    assert report["outcome_coverage"] == "INCOMPLETE"


def test_verifier_reconstructs_reserved_write_recovery_states():
    recorded = _record("request-recorded", "2026-12-05T12:00:03Z")
    recorded["idempotency_reserved"] = True
    linked = _record(
        "request-linked", "2026-12-05T12:00:02Z", outcome=False
    )
    linked["idempotency_reserved"] = True
    linked["resource_links"] = _record(
        "link-source", "2026-12-05T12:00:02Z"
    )["resource_links"]
    indeterminate = _record(
        "request-indeterminate", "2026-12-05T12:00:01Z", outcome=False
    )
    indeterminate["idempotency_reserved"] = True
    pages = [{
        "cursor": None,
        "records": [recorded, linked, indeterminate],
        "next_cursor": None,
    }]

    report = verify_pages(pages)

    assert report["write_recovery_states"] == [
        {
            "request_id": "request-recorded",
            "outcome_state": "RECORDED",
            "resource_links": [{
                "action": "create_deal",
                "resource_type": "deal",
                "resource_id": "deal-1",
            }],
        },
        {
            "request_id": "request-linked",
            "outcome_state": "BUSINESS_LINK_COMMITTED",
            "resource_links": [{
                "action": "create_deal",
                "resource_type": "deal",
                "resource_id": "deal-1",
            }],
        },
        {
            "request_id": "request-indeterminate",
            "outcome_state": "INDETERMINATE",
            "resource_links": [],
        },
    ]
    assert report["write_recovery_state_counts"] == {
        "RECORDED": 1,
        "BUSINESS_LINK_COMMITTED": 1,
        "INDETERMINATE": 1,
    }

    malformed = deepcopy(pages)
    malformed[0]["records"][0]["idempotency_reserved"] = "true"
    assert verify_pages(malformed)["status"] == "INVALID"


def test_verifier_accepts_only_the_precisely_scoped_pending_self_export():
    record = _record("request-1", "2026-12-05T12:00:01Z", outcome=False)
    record.update({
        "method": "GET",
        "resource": "/api/v1/security/access-audit",
        "outcome_snapshot": "PENDING_SELF_EXPORT",
    })
    pages = [{"cursor": None, "records": [record], "next_cursor": None}]

    report = verify_pages(pages)
    assert report["status"] == "STRUCTURE_VALID_WITH_SELF_EXPORT_PENDING"
    assert report["self_export_pending_outcome_count"] == 1
    assert report["unresolved_incomplete_outcome_count"] == 0
    assert report["outcome_coverage"] == "COMPLETE_EXCEPT_SELF_EXPORT"

    for field, value in (("resource", "/api/v1/deals"), ("method", "POST"), ("decision", "DENY")):
        invalid = deepcopy(pages)
        invalid[0]["records"][0][field] = value
        assert verify_pages(invalid)["status"] == "INVALID"

    invalid = deepcopy(pages)
    invalid[0]["records"][0]["response_status"] = 200
    assert verify_pages(invalid)["status"] == "INVALID"

    invalid = deepcopy(pages)
    invalid[0]["records"].insert(0, _record("request-2", "2026-12-05T12:00:02Z"))
    assert verify_pages(invalid)["status"] == "INVALID"


def test_verifier_accepts_a_complete_websocket_outcome():
    record = _record("socket-1", "2026-12-05T12:00:01Z")
    record["response_status"] = None
    record["socket_close_code"] = 1000
    page = {"cursor": None, "records": [record], "next_cursor": None}

    report = verify_pages([page])

    assert report["status"] == "STRUCTURE_VALID"
    assert report["outcome_coverage"] == "COMPLETE"


def test_verifier_rejects_mismatched_resource_link_identity_and_time():
    pages = [{"cursor": None, "records": [_record("request-1", "2026-12-05T12:00:01Z")], "next_cursor": None}]
    pages[0]["records"][0]["resource_links"][0]["principal"] = "other-officer"
    pages[0]["records"][0]["resource_links"][0]["occurred_at"] = "2026-12-05T12:00:06Z"

    report = verify_pages(pages)

    assert report["status"] == "INVALID"
    assert any("principal differs" in error for error in report["errors"])
    assert any("follows its outcome" in error for error in report["errors"])


def test_verifier_checks_attempt_and_outcome_attribution_and_decision_consistency():
    pages = [{"cursor": None, "records": [_record("request-1", "2026-12-05T12:00:01Z")], "next_cursor": None}]
    pages[0]["records"][0]["outcome_trace"]["workspace_id"] = "workspace-b"
    pages[0]["records"][0]["outcome_decision"] = "DENY"
    pages[0]["records"][0]["response_status"] = 200

    report = verify_pages(pages)

    assert report["status"] == "INVALID"
    assert any("outcome workspace_id differs" in error for error in report["errors"])
    assert any("denied HTTP outcome" in error for error in report["errors"])


def test_cli_reads_export_bundle_and_returns_nonzero_for_open_outcomes(tmp_path, capsys):
    path = tmp_path / "pages.json"
    path.write_text(
        json.dumps(
            {
                "pages": [
                    {
                        "cursor": None,
                        "records": [
                            _record("request-1", "2026-12-05T12:00:01Z", outcome=False)
                        ],
                        "next_cursor": None,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    assert main([str(path), "--workspace-id", "workspace-a"]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["status"] == "STRUCTURE_VALID_WITH_OPEN_OUTCOMES"
    assert report["input_sha256"] == sha256(path.read_bytes()).hexdigest()
    assert report["input_bytes"] == path.stat().st_size


def test_cli_returns_zero_for_expected_self_export_snapshot_boundary(tmp_path, capsys):
    record = _record("request-1", "2026-12-05T12:00:01Z", outcome=False)
    record.update({
        "method": "GET",
        "resource": "/api/v1/security/access-audit",
        "outcome_snapshot": "PENDING_SELF_EXPORT",
    })
    path = tmp_path / "pages.json"
    path.write_text(json.dumps({"pages": [{"cursor": None, "records": [record], "next_cursor": None}]}), encoding="utf-8")

    assert main([str(path), "--workspace-id", "workspace-a"]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "STRUCTURE_VALID_WITH_SELF_EXPORT_PENDING"
