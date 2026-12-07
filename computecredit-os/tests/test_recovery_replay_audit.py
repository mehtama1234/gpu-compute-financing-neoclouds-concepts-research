import json
from hashlib import sha256

import pytest

from apps.api.draws import canonical


def test_recovery_replay_review_is_case_bound_append_only_and_idempotent(
    client, monkeypatch
):
    from apps.api.db import Asset, RecoveryDisposition, Session
    from sqlalchemy import select

    monkeypatch.setenv(
        "CUSTODIANS",
        json.dumps({"authenticated-reviewer": "review-token", "operator": "operator-token"}),
    )
    deal_id = client.get("/api/v1/deals").json()[0]["id"]
    opened = client.post(
        f"/api/v1/recovery/{deal_id}/trigger",
        json={"trigger": "borrower_default"},
    )
    assert opened.status_code == 201
    case_id = opened.json()["case_id"]

    async def add_disposition():
        async with Session() as session:
            row = RecoveryDisposition(
                deal_id=deal_id,
                case_id=case_id,
                reference="SYNTHETIC-REPLAY-DISPOSITION-001",
                data={
                    "command": {
                        "reference": "SYNTHETIC-REPLAY-DISPOSITION-001",
                        "serials": [
                            asset.serial
                            for asset in await session.scalars(
                                select(Asset).where(Asset.deal_id == deal_id)
                            )
                        ],
                        "proceeds_cents": 2500,
                        "evidence": "Synthetic disposition source bytes.",
                        "rationale": "Synthetic integration exercise.",
                    },
                    "case_id": case_id,
                    "deal_id": deal_id,
                    "officer": "original-officer",
                    "synthetic": True,
                    "proceeds_status": "SYNTHETIC_SCENARIO",
                    "source_sha256": sha256(b"Synthetic disposition source bytes.").hexdigest(),
                    "facility_before": {
                        "available_cents": 100_000,
                        "total_outstanding_cents": 100_000,
                    },
                    "facility_after": {
                        "available_cents": 100_000,
                        "total_outstanding_cents": 97_500,
                    },
                },
            )
            session.add(row)
            await session.flush()
            result = (row.id, dict(row.data))
            await session.commit()
            return result

    disposition_id, disposition_data = client.portal.call(add_disposition)
    body = {
        "disposition_id": disposition_id,
        "disposition_sha256": sha256(canonical(disposition_data)).hexdigest(),
        "replay_record_sha256": "2" * 64,
        "replay_report_sha256": "3" * 64,
        "review_attestation_sha256": "4" * 64,
        "reviewer_trust_bundle_sha256": "5" * 64,
        "operator_reference": "synthetic-operator",
        "reviewer_reference": "authenticated-reviewer",
        "decision": "confirmed",
        "rationale": "Synthetic exercise only; exact hashes are linked.",
    }
    endpoint = f"/api/v1/recovery/{case_id}/replay-review"
    headers = {"Authorization": "Bearer review-token"}
    first = client.post(endpoint, headers=headers, json=body)
    assert first.status_code == 201, first.text
    assert first.json()["evidence_classification"] == "SYNTHETIC_SCENARIO"
    assert first.json()["offline_signature_status"] == (
        "CALLER_SUPPLIED_DIGEST; API_DID_NOT_REVERIFY_OFFLINE_ATTESTATION"
    )
    repeated = client.post(endpoint, headers=headers, json=body)
    assert repeated.status_code == 201, repeated.text
    assert repeated.json() == first.json()
    conflict = client.post(endpoint, headers=headers, json={**body, "decision": "disputed"})
    assert conflict.status_code == 409
    wrong_disposition = client.post(
        endpoint,
        headers=headers,
        json={**body, "disposition_sha256": "0" * 64},
    )
    assert wrong_disposition.status_code == 409
    same_actor = client.post(
        endpoint,
        headers={"Authorization": "Bearer operator-token"},
        json={
            **body,
            "operator_reference": "operator",
            "reviewer_reference": "operator",
        },
    )
    assert same_actor.status_code == 403

    details = client.get(f"/api/v1/recovery/{case_id}").json()
    assert len(details["replay_reviews"]) == 1
    assert details["replay_reviews"][0]["replay_report_sha256"] == body["replay_report_sha256"]
    assert details["replay_reviews"][0]["reviewer_reference"] == "authenticated-reviewer"
    file_response = client.post(f"/api/v1/deals/{deal_id}/facility-files", json={})
    assert file_response.status_code == 201, file_response.text
    facility_file = client.get(
        f"/api/v1/deals/{deal_id}/facility-files/{file_response.json()['id']}"
    ).json()
    from packages.reviewer.verify import verify as verify_facility_package

    facility_verification = verify_facility_package(
        facility_file,
        require_servicing_receipt_artifacts=False,
        require_recovery_receipt_artifacts=False,
    )
    assert facility_verification["record_integrity_status"] == "DIGEST_AND_REPLAY_VERIFIED"
    replay_summary = facility_verification["recovery_replay_reviews"][0]
    assert replay_summary["record_sha256"] == body["replay_record_sha256"]
    assert replay_summary["report_sha256"] == body["replay_report_sha256"]
    assert replay_summary["reviewer_reference"] == body["reviewer_reference"]
    assert replay_summary["access_audit_status"] == "NO_PRODUCTION_REQUEST_ID"
    exported_case = next(
        item for item in facility_file["record"]["recovery"]
        if item["case_id"] == case_id
    )
    assert exported_case["disposition"]["id"] == disposition_id
    assert any(
        event.get("action") == "offline recovery replay review registered"
        and event["replay_review"]["replay_report_sha256"] == body["replay_report_sha256"]
        for event in exported_case["history"]
    )


def test_tabletop_replay_review_registers_record_and_attestation_in_request_audit():
    import asyncio
    from types import SimpleNamespace

    from apps.api.recovery import TabletopReplayReview, register_tabletop_replay_review

    class SessionSpy:
        def __init__(self):
            self.rows = []

        def add(self, row):
            self.rows.append(row)

    request = SimpleNamespace(
        state=SimpleNamespace(
            request_id="request-tabletop-001",
            workspace_id="workspace-001",
            actor="reviewer-001",
        )
    )
    body = TabletopReplayReview(
        replay_record_sha256="1" * 64,
        replay_report_sha256="2" * 64,
        review_attestation_sha256="3" * 64,
        reviewer_trust_bundle_sha256="4" * 64,
        operator_reference="operator-001",
        reviewer_reference="reviewer-001",
        decision="confirmed",
        rationale="Synthetic audit link exercise.",
    )
    session = SessionSpy()
    claim = asyncio.run(register_tabletop_replay_review(
        body=body,
        request=request,
        actor="reviewer-001",
        s=session,
    ))
    assert claim["status"] == "OFFLINE_TABLETOP_REVIEW_REGISTERED"
    assert claim["offline_signature_status"] == (
        "CALLER_SUPPLIED_DIGEST; OFFLINE REVIEWER SIGNATURE NOT VERIFIED BY API"
    )
    assert len(session.rows) == 1
    link = session.rows[0]
    assert link.request_id == "request-tabletop-001"
    assert link.action == "review_recovery_tabletop"
    assert link.resource_type == "recovery_tabletop_replay_record"
    assert link.resource_id == ("1" * 64 + ":" + "3" * 64)


def test_offline_facility_verifier_binds_replay_review_to_disposition():
    from packages.reviewer.verify import verify_recovery_replay_reviews

    disposition_data = {
        "command": {"serials": ["SERIAL-001"], "proceeds_cents": 2500},
        "synthetic": False,
    }
    disposition_sha256 = sha256(canonical(disposition_data)).hexdigest()
    review = {
        "status": "OFFLINE_REPLAY_REVIEW_REGISTERED",
        "evidence_classification": "REPORTED_UNVERIFIED",
        "case_id": "case-001",
        "deal_id": "deal-001",
        "disposition_id": "disposition-001",
        "disposition_sha256": disposition_sha256,
        "replay_record_sha256": "a" * 64,
        "replay_report_sha256": "b" * 64,
        "review_attestation_sha256": "c" * 64,
        "reviewer_trust_bundle_sha256": "d" * 64,
        "operator_reference": "operator-001",
        "reviewer_reference": "reviewer-002",
        "verified_by": "reviewer-002",
        "decision": "confirmed",
        "rationale": "Digest and disposition bindings reviewed.",
        "offline_signature_status": "CALLER_SUPPLIED_DIGEST; API_DID_NOT_REVERIFY_OFFLINE_ATTESTATION",
        "scope": "API claim only",
    }
    case = {
        "case_id": "case-001",
        "deal_id": "deal-001",
        "disposition": {**disposition_data, "id": "disposition-001", "reference": "REF-001"},
        "history": [{
            "action": "offline recovery replay review registered",
            "access_request_id": None,
            "replay_review": review,
        }],
    }
    summary = verify_recovery_replay_reviews([case], None, None)
    assert summary[0]["record_sha256"] == "a" * 64
    assert summary[0]["reviewer_signature_status"] == "UNSIGNED_REVIEWER_CLAIM"
    assert summary[0]["access_audit_status"] == "NO_PRODUCTION_REQUEST_ID"
    linked_case = json.loads(json.dumps(case))
    linked_case["history"][0]["access_request_id"] = "request-001"
    linked_case["history"][0]["access_audit"] = {
        "resource_link": {
            "request_id": "request-001",
            "workspace_id": "workspace-001",
            "principal": "reviewer-002",
            "action": "record_replay_review",
            "resource_type": "recovery_case",
            "resource_id": "case-001",
            "occurred_at": "2026-12-07T10:00:01+00:00",
        },
        "attempt": {
            "request_id": "request-001",
            "workspace_id": "workspace-001",
            "principal": "reviewer-002",
            "method": "POST",
            "resource": "/api/v1/recovery/{key}/replay-review",
            "decision": "ALLOW",
            "policy_version": "workspace-access/1",
            "occurred_at": "2026-12-07T10:00:00+00:00",
        },
        "outcome": {
            "request_id": "request-001",
            "workspace_id": "workspace-001",
            "principal": "reviewer-002",
            "method": "POST",
            "resource": "/api/v1/recovery/{key}/replay-review",
            "decision": "ALLOW",
            "response_status": 201,
            "policy_version": "workspace-access/1",
            "occurred_at": "2026-12-07T10:00:02+00:00",
        },
    }
    linked = verify_recovery_replay_reviews([linked_case], "workspace-001", None)
    assert linked[0]["access_audit_status"] == "LINKED_TO_PRODUCTION_ACCESS_JOURNAL"
    bad_audit = json.loads(json.dumps(linked_case))
    bad_audit["history"][0]["access_audit"]["outcome"]["principal"] = "other-reviewer"
    with pytest.raises(ValueError, match="access audit attribution differs"):
        verify_recovery_replay_reviews([bad_audit], "workspace-001", None)
    tampered_case = json.loads(json.dumps(case))
    tampered_case["disposition"]["command"]["proceeds_cents"] += 1
    with pytest.raises(ValueError, match="sealed disposition"):
        verify_recovery_replay_reviews([tampered_case], None, None)
