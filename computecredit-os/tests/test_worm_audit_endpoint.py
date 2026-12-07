import base64
import json
import os
import secrets
import time

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import FastAPI
from fastapi.testclient import TestClient as FastAPITestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from apps.api import db as db_module
from apps.api.security import access as access_module, audit_export
from apps.api.security.access import WorkspaceAccess
from apps.api.security.attestation import ROLES, public_key_info
from packages.reviewer.signing_trust import create_bundle
from packages.reviewer.worm_audit_archive import (
    FORMAT,
    SCOPE,
    VERIFICATION_FORMAT,
    verify_worm_audit_chain,
)


class TestClient(FastAPITestClient):
    def request(self, method, url, *args, **kwargs):
        if method.upper() == "POST" and os.getenv("COMPUTECREDIT_MODE") == "production":
            headers = dict(kwargs.get("headers") or {})
            if not any(key.lower() == "idempotency-key" for key in headers):
                headers["Idempotency-Key"] = "pytest-" + secrets.token_urlsafe(18)
            kwargs["headers"] = headers
        return super().request(method, url, *args, **kwargs)


def _b64url(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode().rstrip("=")


def _workspace_assertion(
    private_key: Ed25519PrivateKey, claims: dict, key_id: str = "gateway-2026"
) -> str:
    header = {"alg": "EdDSA", "typ": "JWT", "kid": key_id}
    header_segment = _b64url(json.dumps(header, separators=(",", ":")).encode())
    payload_segment = _b64url(json.dumps(claims, separators=(",", ":")).encode())
    signing_input = f"{header_segment}.{payload_segment}"
    signature = private_key.sign(signing_input.encode("ascii"))
    return signing_input + "." + _b64url(signature)


def _claims(role: str, *, workspace_id: str, **overrides) -> dict:
    now = int(time.time())
    claims = {
        "iss": "https://identity.example.test",
        "aud": "computecredit-workspace",
        "sub": f"worm-member-{role}",
        "workspace_id": workspace_id,
        "role": role,
        "amr": ["pwd", "mfa"],
        "iat": now,
        "exp": now + 300,
        "jti": secrets.token_urlsafe(20),
        "resource_grants": [],
    }
    claims.update(overrides)
    return claims


def _configure_identity(monkeypatch, *, workspace_id: str) -> Ed25519PrivateKey:
    private_key = Ed25519PrivateKey.from_private_bytes(bytes(range(32)))
    public_key = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    monkeypatch.setenv("COMPUTECREDIT_MODE", "production")
    monkeypatch.delenv("CUSTODIANS", raising=False)
    monkeypatch.setenv("IDENTITY_ASSERTION_ISSUER", "https://identity.example.test")
    monkeypatch.setenv("COMPUTECREDIT_WORKSPACE_ID", workspace_id)
    monkeypatch.setenv(
        "IDENTITY_ASSERTION_PUBLIC_KEYS",
        json.dumps({"gateway-2026": public_key.hex()}),
    )
    return private_key


def _build_test_app(monkeypatch, *, workspace_id: str):
    private_key = _configure_identity(monkeypatch, workspace_id=workspace_id)
    if "/api/v1/security/access-audit/worm-segment" not in access_module.WRITE_ROLE_POLICIES:
        monkeypatch.setitem(
            access_module.WRITE_ROLE_POLICIES,
            "/api/v1/security/access-audit/worm-segment",
            frozenset({"admin"}),
        )
    isolated_engine = create_async_engine(os.environ["DATABASE_URL"], poolclass=NullPool)
    test_session = async_sessionmaker(isolated_engine, expire_on_commit=False)
    monkeypatch.setattr(access_module, "Session", test_session)
    monkeypatch.setattr(db_module, "Session", test_session)

    app = FastAPI()
    app.add_middleware(WorkspaceAccess)
    app.include_router(audit_export.router, prefix="/api/v1")

    @app.get("/api/v1/deals")
    def list_deals():
        return []

    return app, private_key, isolated_engine


def test_worm_audit_segment_export_chain_and_offline_verification(monkeypatch, client):
    workspace_id = f"worm-ws-{secrets.token_hex(4)}"
    app, private_key, isolated_engine = _build_test_app(
        monkeypatch, workspace_id=workspace_id
    )
    analyst_assertion = _workspace_assertion(
        private_key, _claims("analyst", workspace_id=workspace_id)
    )
    admin_assertion = _workspace_assertion(
        private_key, _claims("admin", workspace_id=workspace_id, sub="worm-admin-1")
    )
    trust_bundle = create_bundle({"keys": [public_key_info(role) for role in ROLES]})

    with TestClient(app) as test_client:
        read1 = test_client.get(
            "/api/v1/deals", headers={"X-Workspace-Assertion": analyst_assertion}
        )
        denied = test_client.post(
            "/api/v1/security/access-audit/worm-segment",
            json={"sequence": 1, "previous_segment_sha256": None, "limit": 100},
            headers={"X-Workspace-Assertion": analyst_assertion},
        )
        resp1 = test_client.post(
            "/api/v1/security/access-audit/worm-segment",
            json={"sequence": 1, "previous_segment_sha256": None, "limit": 100},
            headers={"X-Workspace-Assertion": admin_assertion},
        )
        assert resp1.status_code == 200, resp1.text
        seg1 = resp1.json()

        read2 = test_client.get(
            "/api/v1/deals", headers={"X-Workspace-Assertion": analyst_assertion}
        )
        resp2 = test_client.post(
            "/api/v1/security/access-audit/worm-segment",
            json={
                "sequence": 2,
                "previous_segment_sha256": seg1["segment_sha256"],
                "limit": 100,
            },
            headers={"X-Workspace-Assertion": admin_assertion},
        )
        test_client.portal.call(isolated_engine.dispose)

    assert read1.status_code == 200
    assert read2.status_code == 200
    assert denied.status_code == 403
    assert resp1.headers["cache-control"] == "no-store"
    assert resp2.status_code == 200, resp2.text
    assert resp2.headers["cache-control"] == "no-store"

    seg2 = resp2.json()
    assert seg1["header"]["format"] == FORMAT
    assert seg1["header"]["sequence"] == 1
    assert seg1["header"]["previous_segment_sha256"] is None
    assert seg1["header"]["workspace_id"] == workspace_id
    assert seg1["attestation"]["signer_role"] == "trustee"
    assert seg1["institutional_acceptance"] is False
    assert seg1["scope"] == SCOPE

    assert seg2["header"]["sequence"] == 2
    assert seg2["header"]["previous_segment_sha256"] == seg1["segment_sha256"]
    assert seg2["header"]["record_count"] > seg1["header"]["record_count"]

    summary = verify_worm_audit_chain([seg1, seg2], trust_bundle=trust_bundle)
    assert summary == {
        "format": VERIFICATION_FORMAT,
        "workspace_id": workspace_id,
        "segment_count": 2,
        "total_records": seg1["header"]["record_count"] + seg2["header"]["record_count"],
        "head_segment_sha256": seg2["segment_sha256"],
        "institutional_acceptance": False,
        "scope": SCOPE,
    }


def test_worm_audit_segment_rejects_invalid_sequence_and_link_inputs(
    monkeypatch, client
):
    workspace_id = f"worm-ws-err-{secrets.token_hex(4)}"
    app, private_key, isolated_engine = _build_test_app(
        monkeypatch, workspace_id=workspace_id
    )
    analyst_assertion = _workspace_assertion(
        private_key, _claims("analyst", workspace_id=workspace_id)
    )
    admin_assertion = _workspace_assertion(
        private_key, _claims("admin", workspace_id=workspace_id, sub="worm-admin-2")
    )

    with TestClient(app) as test_client:
        seed_read = test_client.get(
            "/api/v1/deals", headers={"X-Workspace-Assertion": analyst_assertion}
        )
        missing_prev = test_client.post(
            "/api/v1/security/access-audit/worm-segment",
            json={"sequence": 2, "previous_segment_sha256": None, "limit": 100},
            headers={"X-Workspace-Assertion": admin_assertion},
        )
        unexpected_prev = test_client.post(
            "/api/v1/security/access-audit/worm-segment",
            json={"sequence": 1, "previous_segment_sha256": "a" * 64, "limit": 100},
            headers={"X-Workspace-Assertion": admin_assertion},
        )
        bad_prev_digest = test_client.post(
            "/api/v1/security/access-audit/worm-segment",
            json={
                "sequence": 2,
                "previous_segment_sha256": "not-a-valid-sha256",
                "limit": 100,
            },
            headers={"X-Workspace-Assertion": admin_assertion},
        )
        zero_sequence = test_client.post(
            "/api/v1/security/access-audit/worm-segment",
            json={"sequence": 0, "previous_segment_sha256": None, "limit": 100},
            headers={"X-Workspace-Assertion": admin_assertion},
        )
        test_client.portal.call(isolated_engine.dispose)

    assert seed_read.status_code == 200
    assert missing_prev.status_code == 422
    assert unexpected_prev.status_code == 422
    assert bad_prev_digest.status_code == 422
    assert zero_sequence.status_code == 422
