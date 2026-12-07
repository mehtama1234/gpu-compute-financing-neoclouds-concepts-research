"""Registration links only caller-supplied bundle review claims to access audit."""

import asyncio
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from apps.api import recovery


class Session:
    def __init__(self):
        self.rows = []

    def add(self, row):
        self.rows.append(row)


def _request():
    return SimpleNamespace(state=SimpleNamespace(
        request_id="request-123",
        workspace_id="workspace-abc",
        actor="reviewer:independent-1",
    ))


def _body(**overrides):
    values = {
        "bundle_sha256": "a" * 64,
        "replay_report_sha256": "b" * 64,
        "manifest_sha256": "c" * 64,
        "custody_report_sha256": "d" * 64,
        "review_attestation_sha256": "e" * 64,
        "reviewer_trust_bundle_sha256": "f" * 64,
        "operator_reference": "operator:preparer",
        "reviewer_reference": "reviewer:independent-1",
        "decision": "confirmed",
        "rationale": "Offline review completed against the pinned artifact.",
    }
    values.update(overrides)
    return recovery.LifecycleCustodyBundleReview(**values)


def test_review_registration_binds_all_supplied_digests_to_unique_audit_link(monkeypatch):
    async def sign_claim(claim, reviewer, request, route):
        assert reviewer == "reviewer:independent-1"
        assert route == "/api/v1/recovery/lifecycle-custody-bundle-reviews"
        return {**claim, "api_signed": True}

    monkeypatch.setattr("apps.api.security.attestation.sign_reviewer_claim", sign_claim)
    session = Session()
    claim = asyncio.run(recovery.register_lifecycle_custody_bundle_review(
        _body(), _request(), "reviewer:independent-1", session
    ))

    assert claim["status"] == "OFFLINE_CUSTODY_BUNDLE_REVIEW_REGISTERED"
    assert claim["api_signed"] is True
    assert claim["offline_signature_status"].startswith("CALLER_SUPPLIED_DIGEST")
    assert claim["access_request_id"] == "request-123"
    assert len(session.rows) == 1
    link = session.rows[0]
    assert link.request_id == "request-123"
    assert link.workspace_id == "workspace-abc"
    assert link.principal == "reviewer:independent-1"
    assert link.action == "review_lifecycle_custody_bundle"
    assert link.resource_type == "lifecycle_custody_bundle_review"
    assert link.resource_id == f"{'a' * 64}:{'e' * 64}"


def test_review_registration_rejects_self_review_and_mismatched_actor(monkeypatch):
    async def sign_claim(*args, **kwargs):
        raise AssertionError("invalid claims must be rejected before signing")

    monkeypatch.setattr("apps.api.security.attestation.sign_reviewer_claim", sign_claim)
    with pytest.raises(HTTPException) as same_actor:
        asyncio.run(recovery.register_lifecycle_custody_bundle_review(
            _body(operator_reference="reviewer:independent-1"), _request(),
            "reviewer:independent-1", Session(),
        ))
    assert same_actor.value.status_code == 403

    with pytest.raises(HTTPException) as wrong_reviewer:
        asyncio.run(recovery.register_lifecycle_custody_bundle_review(
            _body(), _request(), "reviewer:other", Session(),
        ))
    assert wrong_reviewer.value.status_code == 403
