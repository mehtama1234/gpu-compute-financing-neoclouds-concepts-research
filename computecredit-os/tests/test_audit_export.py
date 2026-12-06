import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace

from fastapi import Response

from apps.api.security.audit_export import access_audit


def test_access_audit_export_marks_reserved_requests_without_exporting_digest():
    now = datetime.now(timezone.utc)
    attempt = SimpleNamespace(
        request_id="request-1",
        principal="operator-1",
        role="credit_officer",
        workspace_id="institution-001",
        identity_policy_sha256="a" * 64,
        identity_groups_sha256="b" * 64,
        resource_grants_sha256="c" * 64,
        assertion_jti_sha256="d" * 64,
        oidc_signing_key_id="institution-idp-key",
        oidc_id_token_sha256="e" * 64,
        method="POST",
        resource="/api/v1/deals",
        decision="allow",
        policy_version="1",
        occurred_at=now,
    )
    outcome = SimpleNamespace(
        request_id="request-1",
        principal="operator-1",
        role="credit_officer",
        workspace_id="institution-001",
        identity_policy_sha256="a" * 64,
        identity_groups_sha256="b" * 64,
        resource_grants_sha256="c" * 64,
        assertion_jti_sha256="d" * 64,
        oidc_signing_key_id="institution-idp-key",
        oidc_id_token_sha256="e" * 64,
        method="POST",
        resource="/api/v1/deals",
        decision="ALLOW",
        response_status=201,
        socket_close_code=None,
        policy_version="1",
        occurred_at=now,
    )

    class Session:
        results = [[attempt], [outcome], [], ["request-1"]]

        async def scalars(self, _statement):
            return self.results.pop(0)

    request = SimpleNamespace(state=SimpleNamespace(workspace_id="institution-001"))
    response = Response()
    result = asyncio.run(
        access_audit(
            request,
            response,
            limit=100,
            before=None,
            before_request_id=None,
            session=Session(),
        )
    )

    assert result["records"][0]["idempotency_reserved"] is True
    assert "key_digest" not in result["records"][0]
    assert result["cursor"] is None
    assert result["next_cursor"] is None
    assert result["records"][0]["outcome_decision"] == "ALLOW"
    assert result["records"][0]["identity_policy_sha256"] == "a" * 64
    assert result["records"][0]["outcome_trace"] == {
        "principal": "operator-1",
        "role": "credit_officer",
        "workspace_id": "institution-001",
        "identity_policy_sha256": "a" * 64,
        "identity_groups_sha256": "b" * 64,
        "resource_grants_sha256": "c" * 64,
        "assertion_jti_sha256": "d" * 64,
        "oidc_signing_key_id": "institution-idp-key",
        "oidc_id_token_sha256": "e" * 64,
        "method": "POST",
        "resource": "/api/v1/deals",
        "policy_version": "1",
    }
    assert response.headers["cache-control"] == "no-store"


def test_access_audit_export_marks_only_its_pending_self_outcome():
    now = datetime.now(timezone.utc)
    attempt = SimpleNamespace(
        request_id="request-1", principal="officer-1", workspace_id="workspace-a",
        method="GET", resource="/api/v1/security/access-audit", decision="ALLOW",
        policy_version="workspace-access/1", occurred_at=now,
    )

    class Session:
        results = [[attempt], [], [], []]

        async def scalars(self, _statement):
            return self.results.pop(0)

    request = SimpleNamespace(state=SimpleNamespace(
        workspace_id="workspace-a", request_id="request-1"
    ))
    result = asyncio.run(access_audit(
        request, Response(), limit=100, before=None,
        before_request_id=None, session=Session(),
    ))
    record = result["records"][0]
    assert record["outcome_snapshot"] == "PENDING_SELF_EXPORT"
    assert record["response_status"] is None
