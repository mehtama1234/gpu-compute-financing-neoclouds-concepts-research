import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace

from fastapi import HTTPException, Response

from apps.api.security.audit_export import access_audit, idempotency_status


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


def test_idempotency_status_is_caller_scoped_and_returns_reconciliation_links():
    import hashlib

    now = datetime.now(timezone.utc)
    key = "retry-key-00000001"
    workspace_id = "workspace-a"
    principal = "officer-a"
    digest = hashlib.sha256(f"{workspace_id}\0{principal}\0{key}".encode()).hexdigest()
    reservation = SimpleNamespace(
        key_digest=digest,
        request_id="request-1",
        workspace_id=workspace_id,
        principal=principal,
        method="POST",
        resource="/api/v1/deals",
    )
    attempt = SimpleNamespace(
        request_id="request-1", workspace_id=workspace_id,
        principal=principal, occurred_at=now,
    )
    outcome = SimpleNamespace(
        response_status=201, decision="ALLOW", occurred_at=now,
    )
    link = SimpleNamespace(
        action="create", resource_type="deal", resource_id="deal-7",
        occurred_at=now,
    )

    class Session:
        async def get(self, model, _identity):
            return reservation if model.__name__ == "AccessIdempotencyReservation" else attempt

        async def scalar(self, _statement):
            return outcome

        async def scalars(self, _statement):
            return [link]

    request = SimpleNamespace(
        state=SimpleNamespace(workspace_id=workspace_id, actor=principal),
        headers={"idempotency-key": key},
    )
    response = Response()
    result = asyncio.run(idempotency_status(request, response, Session()))

    assert result["request_id"] == "request-1"
    assert result["outcome_state"] == "RECORDED"
    assert result["response_status"] == 201
    assert result["resource_links"][0]["resource_id"] == "deal-7"
    assert "key_digest" not in result and key not in str(result)
    assert response.headers["cache-control"] == "no-store"

    class MissingOutcomeSession(Session):
        async def scalar(self, _statement):
            return None

    committed = asyncio.run(
        idempotency_status(request, Response(), MissingOutcomeSession())
    )
    assert committed["outcome_state"] == "BUSINESS_LINK_COMMITTED"
    assert committed["response_status"] is None
    assert "same transaction" in committed["business_result"]

    class NoLinkSession(MissingOutcomeSession):
        async def scalars(self, _statement):
            return []

    indeterminate = asyncio.run(
        idempotency_status(request, Response(), NoLinkSession())
    )
    assert indeterminate["outcome_state"] == "INDETERMINATE"

    request.state.actor = "officer-b"
    try:
        asyncio.run(idempotency_status(request, Response(), Session()))
    except HTTPException as exc:
        assert exc.status_code == 404
        assert exc.headers["Cache-Control"] == "no-store"
    else:
        raise AssertionError("a different principal must not discover the request")
