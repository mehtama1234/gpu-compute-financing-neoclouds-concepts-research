import asyncio
import base64
import hashlib
import json
import os
import re
import secrets
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
import httpx
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import Depends, FastAPI, HTTPException, Request, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient as FastAPITestClient
from starlette.websockets import WebSocketDisconnect
from sqlalchemy import delete, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from apps.api.security.access import (
    READ_ROLE_POLICIES,
    WEBSOCKET_ROLE_POLICIES,
    WorkspaceAccess,
    ROOT_RESOURCE_SCOPE_POLICIES,
    build_resource_scope_inventory,
    granted_resource_ids,
    _resource_grant_requirement,
    require_resource_grant,
    roles_for_read,
    roles_for_write,
    roles_for_websocket,
    resource_scope_classification,
    workspace_grant_requirement,
)
from apps.api.security.kms_escrow import verified_workspace_identity
from apps.api.security.kms_escrow import _workspace_resource_grants


class TestClient(FastAPITestClient):
    def request(self, method, url, *args, **kwargs):
        if method.upper() == "POST" and os.getenv("COMPUTECREDIT_MODE") == "production":
            headers = dict(kwargs.get("headers") or {})
            if not any(key.lower() == "idempotency-key" for key in headers):
                headers["Idempotency-Key"] = "pytest-" + secrets.token_urlsafe(18)
            kwargs["headers"] = headers
        return super().request(method, url, *args, **kwargs)


def _b64url(value):
    return base64.urlsafe_b64encode(value).decode().rstrip("=")


def _workspace_assertion_json(private_key, payload_json, key_id="gateway-2026", header=None):
    header = header or {"alg": "EdDSA", "typ": "JWT", "kid": key_id}
    header_segment = _b64url(json.dumps(header, separators=(",", ":")).encode())
    payload_segment = _b64url(payload_json.encode())
    signing_input = f"{header_segment}.{payload_segment}"
    signature = private_key.sign(signing_input.encode("ascii"))
    return signing_input + "." + _b64url(signature)


def _workspace_assertion(private_key, claims, key_id="gateway-2026"):
    payload_json = json.dumps(claims, separators=(",", ":"))
    return _workspace_assertion_json(private_key, payload_json, key_id=key_id)


def _claims(role="officer", **overrides):
    now = int(time.time())
    claims = {
        "iss": "https://identity.example.test",
        "aud": "computecredit-workspace",
        "sub": f"institution-member-{role}",
        "workspace_id": "institution-001",
        "role": role,
        "amr": ["pwd", "mfa"],
        "iat": now,
        "exp": now + 300,
        "jti": secrets.token_urlsafe(20),
        "resource_grants": [
            {
                "resource_type": "deal",
                "resource_id": "test",
                "actions": [
                    "list_facility_files",
                    "seal_facility_file",
                    "read_draws",
                    "create_draw",
                    "attach_draw_evidence",
                    "create_hold_plan",
                    "release_opening",
                    "redecide_draw",
                    "authorize_draw",
                    "post_servicing",
                    "record_facility_opening",
                    "read_statements",
                    "import_statement",
                    "dispose_statement",
                    "open_recovery",
                    "provision_vault",
                    "simulate_breach",
                    "read_breaches",
                    "record_cure",
                    "escalate_default",
                    "read_deal",
                    "read_red_flags",
                    "ingest_documents",
                    "simulate_structure",
                    "read_collateral_remarks",
                    "record_collateral_remark",
                    "read_exposure",
                    "add_assets",
                    "read_step_in_readiness",
                    "configure_backup_operator",
                    "bind_step_in_policy",
                    "read_draw_gates",
                    "evaluate_draw_gate",
                    "read_alerts",
                    "read_critical_path",
                    "configure_critical_path",
                    "record_invoice",
                    "record_telemetry",
                    "stream_radar",
                ],
            },
            {
                "resource_type": "deal",
                "resource_id": "demo",
                "actions": [
                    "read_draw_gates",
                    "evaluate_draw_gate",
                    "read_alerts",
                    "read_critical_path",
                    "configure_critical_path",
                    "record_invoice",
                    "record_telemetry",
                    "stream_radar",
                ],
            },
            {
                "resource_type": "facility_file",
                "resource_id": "file-1",
                "actions": ["read", "cosign"],
            },
            {
                "resource_type": "abs_pool",
                "resource_id": "test",
                "actions": ["read", "verify", "collect", "export", "cosign"],
            },
            {
                "resource_type": "recovery_case",
                "resource_id": "case",
                "actions": [
                    "read",
                    "record_disposition",
                    "approve_escrow",
                    "release_vault",
                    "advance_step",
                    "record_observation",
                ],
            },
            {
                "resource_type": "oracle_index",
                "resource_id": "rental_dscr/H100",
                "actions": ["read", "export", "publish_synthetic_print"],
            },
            {
                "resource_type": "oracle_index",
                "resource_id": "resale_ltv/H100",
                "actions": ["read_recovery_witness", "publish_recovery_print"],
            },
            {
                "resource_type": "recovery_observation",
                "resource_id": "obs-1",
                "actions": ["read", "review", "settle"],
            },
        ],
    }
    claims.update(overrides)
    return claims


def _configure_identity(monkeypatch):
    private_key = Ed25519PrivateKey.from_private_bytes(bytes(range(32)))
    public_key = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    monkeypatch.setenv("COMPUTECREDIT_MODE", "production")
    monkeypatch.delenv("CUSTODIANS", raising=False)
    monkeypatch.setenv("IDENTITY_ASSERTION_ISSUER", "https://identity.example.test")
    monkeypatch.setenv("COMPUTECREDIT_WORKSPACE_ID", "institution-001")
    monkeypatch.setenv(
        "IDENTITY_ASSERTION_PUBLIC_KEYS",
        json.dumps({"gateway-2026": public_key.hex()}),
    )
    return private_key


def test_oracle_permission_history_grants_are_validated_as_exact_resources():
    grants = _workspace_resource_grants([
        {
            "resource_type": "oracle_permission",
            "resource_id": "a" * 64,
            "actions": ["read_history", "revoke"],
        }
    ])
    assert grants == frozenset({
        ("oracle_permission", "a" * 64, "read_history"),
        ("oracle_permission", "a" * 64, "revoke"),
    })


def test_production_access_uses_short_lived_workspace_assertions(monkeypatch):
    from apps.api.security import access as access_module

    class DiscardAuditSession:
        @classmethod
        def begin(cls):
            return cls()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        async def get(self, *_args):
            return None

        def add(self, _event):
            pass

    monkeypatch.setattr(access_module, "Session", DiscardAuditSession)
    private_key = _configure_identity(monkeypatch)
    assertions = {
        role: _workspace_assertion(private_key, _claims(role))
        for role in ("reader", "analyst", "settlement", "officer", "admin")
    }
    credit_officer_assertion = _workspace_assertion(
        private_key,
        _claims(
            "credit_officer",
            resource_grants=[
                {
                    "resource_type": "recovery_observation",
                    "resource_id": "obs-1",
                    "actions": ["review"],
                }
            ],
        ),
    )
    app = FastAPI()
    app.add_middleware(WorkspaceAccess)

    @app.get("/deals")
    def deals():
        return []

    @app.get("/identity")
    def identity(request: Request):
        return {
            "actor": request.state.actor,
            "role": request.state.role,
            "workspace_id": request.state.workspace_id,
        }

    @app.websocket("/stream")
    async def stream(websocket: WebSocket):
        await websocket.accept(subprotocol="computecredit")
        await websocket.send_json(
            {
                "actor": websocket.state.actor,
                "role": websocket.state.role,
                "workspace_id": websocket.state.workspace_id,
            }
        )

    @app.websocket("/api/v1/radar/demo/stream")
    async def radar_stream(websocket: WebSocket):
        await websocket.accept()
        await websocket.send_text("connected")

    @app.post("/api/v1/oracle/ticks")
    def ticks():
        return {"ok": True}

    @app.put("/api/v1/oracle/ticks")
    def replace_ticks():
        return {"ok": True}

    @app.get("/api/v1/deals")
    def workspace_deals():
        return []

    @app.get("/api/v1/unregistered/read")
    def unregistered_read():
        return []

    @app.get("/api/v1/recovery/case")
    def recovery_case():
        return {"id": "case"}

    @app.post("/api/v1/recovery/test/trigger")
    @app.post("/api/v1/recovery/test/vault")
    @app.post("/api/v1/recovery/case/disposition")
    @app.post("/api/v1/recovery/case/approve-escrow")
    @app.post("/api/v1/recovery/case/release/vault-1")
    @app.post("/api/v1/recovery/case/advance-step")
    def recovery_write():
        return {"ok": True}

    @app.get("/api/v1/deals/test/covenants/breaches")
    def covenant_reads():
        return {"ok": True}

    @app.post("/api/v1/deals/test/covenants/simulate-breach")
    @app.post("/api/v1/deals/test/covenants/breaches/breach-1/cure")
    @app.post(
        "/api/v1/deals/test/covenants/breaches/breach-1/escalate-default"
    )
    def covenant_writes():
        return {"ok": True}

    @app.get("/api/v1/oracle/indices/rental_dscr/H100/signed-bundle")
    @app.get("/api/v1/oracle/indices/rental_dscr/H200/signed-bundle")
    @app.get("/api/v1/portfolio/abs-pools/test/remittances/investor-package")
    def signed_export():
        return {"ok": True}

    @app.get("/api/v1/oracle/indices/rental_dscr/H100")
    @app.get("/api/v1/oracle/indices/resale_ltv/H100/recovery-witness/day")
    def oracle_index_read():
        return {"ok": True}

    @app.get("/api/v1/oracle/recovery-observations/obs-1")
    @app.get("/api/v1/oracle/recovery-observations/obs-2")
    def observation_read():
        return {"ok": True}

    @app.post("/api/v1/oracle/recovery-observations/obs-1/review")
    def observation_review():
        return {"ok": True}

    @app.get("/api/v1/portfolio/abs-pools/test")
    @app.get("/api/v1/portfolio/abs-pools/test/remittances")
    def abs_pool_read():
        return {"ok": True}

    @app.post("/api/v1/portfolio/abs-pools/test/remittances/verify")
    def abs_pool_verify():
        return {"ok": True}

    @app.post("/api/v1/portfolio/abs-pools/test/remittances/collect")
    def abs_pool_collect():
        return {"ok": True}

    @app.get("/api/v1/portfolio/abs-pools/test/remittances/1/distribution-plan")
    @app.post("/api/v1/portfolio/abs-pools/test/remittances/1/distribution-plan")
    def abs_distribution_plan():
        return {"ok": True}

    @app.post("/api/v1/portfolio/abs-pools/test/remittances/1/distribution-plan/payment-1/verify-receipt")
    def abs_distribution_receipt():
        return {"ok": True}

    @app.post("/api/v1/portfolio/abs-pools/test/verify")
    def abs_pool_verify_package():
        return {"ok": True}

    @app.get("/api/v1/deals/test/facility-files/file-1")
    def facility_file():
        return {"ok": True}

    @app.get("/api/v1/deals/test")
    @app.get("/api/v1/deals/test/red-flags")
    @app.get("/api/v1/deals/test/collateral-remarks")
    @app.get("/api/v1/deals/test/exposure")
    @app.get("/api/v1/deals/test/step-in/readiness")
    def facility_reads():
        return {"ok": True}

    @app.get("/api/v1/radar/demo/draw-gates")
    @app.get("/api/v1/radar/demo/alerts")
    @app.get("/api/v1/radar/demo/critical-path")
    def radar_reads():
        return {"ok": True}

    @app.get("/api/v1/deals/test/facility-files")
    def facility_files():
        return []

    @app.get("/api/v1/deals/test/draws")
    @app.get("/api/v1/deals/test/draws/review")
    def draw_reads():
        return {"ok": True}

    @app.get("/api/v1/deals/test/draws/review/hold-plan")
    @app.get("/api/v1/deals/test/draws/review/hold-outcome")
    @app.get("/api/v1/deals/test/draws/review/authorization")
    @app.get("/api/v1/deals/test/draws/review/servicing")
    def draw_detail_reads():
        return {"ok": True}

    @app.get("/api/v1/deals/test/statements")
    def statement_reads():
        return {"ok": True}

    @app.post("/api/v1/deals/test/facility-files/file-1/cosign")
    def facility_file_cosign():
        return {"ok": True}

    @app.post(
        "/api/v1/portfolio/abs-pools/test/remittances/investor-package/cosign"
    )
    def investor_package_cosign():
        return {"ok": True}

    @app.post("/api/v1/deals/test/statements")
    @app.post("/api/v1/deals/test/statements/id/disposition")
    @app.post("/api/v1/deals/test/ingest-documents")
    @app.post("/api/v1/deals/test/simulate-structure")
    @app.post("/api/v1/deals/test/collateral-remarks")
    @app.post("/api/v1/deals/test/assets")
    @app.post("/api/v1/deals/test/step-in/backup-operator")
    @app.post("/api/v1/deals/test/step-in/bind-policy")
    @app.post("/api/v1/radar/demo/evaluate-draw-gate")
    @app.post("/api/v1/radar/demo/critical-path")
    @app.post("/api/v1/radar/demo/invoices")
    @app.post("/api/v1/radar/demo/telemetry")
    @app.post("/api/v1/deals/test/draws")
    @app.post("/api/v1/deals/test/draw-evidence")
    @app.post("/api/v1/deals/test/draws/review/hold-plan")
    @app.post("/api/v1/deals/test/draws/review/opening-release")
    @app.post("/api/v1/deals/test/draws/review/redecision")
    @app.post("/api/v1/deals/test/facility-files")
    @app.post("/api/v1/deals/test/draws/review/servicing")
    @app.post("/api/v1/deals/test/draws/review/authorization")
    @app.post("/api/v1/deals/test/facility-opening")
    def record():
        return {"ok": True}

    with TestClient(app) as client:
        for endpoint in (
            "facility-opening",
            "draws/review/authorization",
            "draws/review/servicing",
            "draws/review/hold-plan",
            "draws/review/opening-release",
            "draws/review/redecision",
            "statements",
            "statements/id/disposition",
            "facility-files",
        ):
            for role, assertion in assertions.items():
                expected = 200 if role in {"officer", "admin"} else 403
                assert client.post(
                    "/api/v1/deals/test/" + endpoint,
                    headers={"X-Workspace-Assertion": assertion},
                ).status_code == expected
        assert client.get("/deals").status_code == 401
        assert client.get(
            "/deals", headers={"X-Workspace-Assertion": assertions["reader"]}
        ).status_code == 200
        assert client.get(
            "/identity", headers={"X-Workspace-Assertion": assertions["officer"]}
        ).json() == {
            "actor": "institution-member-officer",
            "role": "officer",
            "workspace_id": "institution-001",
        }
        for role, assertion in assertions.items():
            expected = 200 if role in {"reader", "analyst", "officer", "settlement", "admin"} else 403
            assert client.get(
                "/api/v1/deals",
                headers={"X-Workspace-Assertion": assertion},
            ).status_code == expected
            assert client.get(
                "/api/v1/unregistered/read",
                headers={"X-Workspace-Assertion": assertion},
            ).status_code == 403
            expected = 200 if role in {"officer", "admin"} else 403
            assert client.get(
                "/api/v1/recovery/case",
                headers={"X-Workspace-Assertion": assertion},
            ).status_code == expected
        assert client.get(
            "/api/v1/recovery/other-case",
            headers={"X-Workspace-Assertion": assertions["officer"]},
        ).status_code == 403
        assert client.post(
            "/api/v1/oracle/ticks",
            headers={"X-Workspace-Assertion": assertions["analyst"]},
        ).status_code == 403
        assert client.post(
            "/api/v1/oracle/ticks",
            headers={"X-Workspace-Assertion": assertions["settlement"]},
        ).status_code == 200
        for role, assertion in assertions.items():
            assert client.put(
                "/api/v1/oracle/ticks",
                headers={"X-Workspace-Assertion": assertion},
            ).status_code == 403
            oracle_expected = 200 if role in {"settlement", "admin"} else 403
            assert client.get(
                "/api/v1/oracle/indices/rental_dscr/H100/signed-bundle",
                headers={"X-Workspace-Assertion": assertion},
            ).status_code == oracle_expected
            abs_package_expected = 200 if role in {"settlement", "admin"} else 403
            assert client.get(
                "/api/v1/portfolio/abs-pools/test/remittances/investor-package",
                headers={"X-Workspace-Assertion": assertion},
            ).status_code == abs_package_expected
        assert client.post(
            "/api/v1/portfolio/abs-pools/test/verify",
            headers={"X-Workspace-Assertion": assertions["officer"]},
        ).status_code == 200
        assert client.post(
            "/api/v1/portfolio/abs-pools/other/verify",
            headers={"X-Workspace-Assertion": assertions["officer"]},
        ).status_code == 403
        assert client.get(
            "/api/v1/oracle/indices/rental_dscr/H200/signed-bundle",
            headers={"X-Workspace-Assertion": assertions["settlement"]},
        ).status_code == 403
        assert client.get(
            "/api/v1/oracle/indices/rental_dscr/H100",
            headers={"X-Workspace-Assertion": assertions["settlement"]},
        ).status_code == 200
        assert client.get(
            "/api/v1/oracle/indices/resale_ltv/H100/recovery-witness/day",
            headers={"X-Workspace-Assertion": assertions["settlement"]},
        ).status_code == 200
        assert client.get(
            "/api/v1/oracle/recovery-observations/obs-1",
            headers={"X-Workspace-Assertion": assertions["officer"]},
        ).status_code == 200
        assert client.get(
            "/api/v1/oracle/recovery-observations/obs-2",
            headers={"X-Workspace-Assertion": assertions["officer"]},
        ).status_code == 403
        assert client.post(
            "/api/v1/oracle/recovery-observations/obs-1/review",
            headers={"X-Workspace-Assertion": assertions["officer"]},
        ).status_code == 403
        assert client.post(
            "/api/v1/oracle/recovery-observations/obs-1/review",
            headers={"X-Workspace-Assertion": credit_officer_assertion},
        ).status_code == 200
        specialist = _workspace_assertion(
            private_key, _claims("collateral_agent")
        )
        trustee = _workspace_assertion(private_key, _claims("trustee"))
        settlement = assertions["settlement"]
        grantless_settlement = _workspace_assertion(
            private_key, _claims("settlement", resource_grants=[])
        )
        assert client.get(
            "/api/v1/deals/test/facility-files",
            headers={"X-Workspace-Assertion": specialist},
        ).status_code == 200
        assert client.get(
            "/api/v1/deals/test/facility-files",
            headers={
                "X-Workspace-Assertion": _workspace_assertion(
                    private_key,
                    _claims("collateral_agent", resource_grants=[]),
                )
            },
        ).status_code == 403
        assert client.get(
            "/api/v1/deals/test/facility-files/file-1",
            headers={"X-Workspace-Assertion": specialist},
        ).status_code == 200
        assert client.post(
            "/api/v1/deals/test/facility-files/file-1/cosign",
            headers={"X-Workspace-Assertion": specialist},
        ).status_code == 200
        assert client.get(
            "/api/v1/deals/test/facility-files/file-2",
            headers={"X-Workspace-Assertion": specialist},
        ).status_code == 403
        assert client.post(
            "/api/v1/deals/test/facility-files/file-1/cosign",
            headers={"X-Workspace-Assertion": _workspace_assertion(
                private_key,
                _claims(
                    "collateral_agent",
                    resource_grants=[
                        {
                            "resource_type": "facility_file",
                            "resource_id": "file-2",
                            "actions": ["cosign"],
                        }
                    ],
                ),
            )},
        ).status_code == 403
        assert client.get(
            "/api/v1/deals/test/draws",
            headers={"X-Workspace-Assertion": assertions["officer"]},
        ).status_code == 200
        assert client.get(
            "/api/v1/deals/other/draws",
            headers={"X-Workspace-Assertion": assertions["officer"]},
        ).status_code == 403
        assert client.get(
            "/api/v1/deals/test/statements",
            headers={"X-Workspace-Assertion": assertions["officer"]},
        ).status_code == 200
        for path in (
            "/api/v1/deals/test",
            "/api/v1/deals/test/red-flags",
            "/api/v1/deals/test/collateral-remarks",
            "/api/v1/deals/test/exposure",
            "/api/v1/deals/test/step-in/readiness",
        ):
            assert client.get(
                path, headers={"X-Workspace-Assertion": assertions["officer"]}
            ).status_code == 200
        assert client.get(
            "/api/v1/deals/other",
            headers={"X-Workspace-Assertion": assertions["officer"]},
        ).status_code == 403
        for path in (
            "/api/v1/radar/demo/draw-gates",
            "/api/v1/radar/demo/alerts",
            "/api/v1/radar/demo/critical-path",
        ):
            assert client.get(
                path, headers={"X-Workspace-Assertion": assertions["analyst"]}
            ).status_code == 200
        assert client.get(
            "/api/v1/radar/other/alerts",
            headers={"X-Workspace-Assertion": assertions["analyst"]},
        ).status_code == 403
        for path in (
            "/api/v1/radar/demo/evaluate-draw-gate",
            "/api/v1/radar/demo/critical-path",
            "/api/v1/radar/demo/invoices",
            "/api/v1/radar/demo/telemetry",
        ):
            assert client.post(
                path, headers={"X-Workspace-Assertion": assertions["analyst"]}
            ).status_code == 200
        assert client.post(
            "/api/v1/deals/test/draws",
            headers={"X-Workspace-Assertion": assertions["analyst"]},
        ).status_code == 200
        assert client.post(
            "/api/v1/deals/test/draw-evidence",
            headers={"X-Workspace-Assertion": assertions["analyst"]},
        ).status_code == 200
        for path in (
            "/api/v1/deals/test/ingest-documents",
            "/api/v1/deals/test/simulate-structure",
            "/api/v1/deals/test/assets",
        ):
            assert client.post(
                path, headers={"X-Workspace-Assertion": assertions["analyst"]}
            ).status_code == 200
        for path in (
            "/api/v1/deals/test/collateral-remarks",
            "/api/v1/deals/test/step-in/backup-operator",
            "/api/v1/deals/test/step-in/bind-policy",
        ):
            assert client.post(
                path, headers={"X-Workspace-Assertion": assertions["officer"]}
            ).status_code == 200
        assert client.post(
            "/api/v1/deals/test/draws/review/hold-plan",
            headers={"X-Workspace-Assertion": assertions["officer"]},
        ).status_code == 200
        assert client.post(
            "/api/v1/deals/test/draws/review/hold-plan",
            headers={"X-Workspace-Assertion": assertions["analyst"]},
        ).status_code == 403
        assert client.post(
            "/api/v1/deals/test/facility-opening",
            headers={"X-Workspace-Assertion": assertions["officer"]},
        ).status_code == 200
        assert client.post(
            "/api/v1/deals/test/statements",
            headers={"X-Workspace-Assertion": assertions["officer"]},
        ).status_code == 200
        assert client.post(
            "/api/v1/deals/test/statements/id/disposition",
            headers={"X-Workspace-Assertion": assertions["officer"]},
        ).status_code == 200
        for path in (
            "/api/v1/recovery/test/trigger",
            "/api/v1/recovery/test/vault",
        ):
            assert client.post(
                path, headers={"X-Workspace-Assertion": assertions["officer"]}
            ).status_code == 200
        for path in (
            "/api/v1/recovery/case/disposition",
            "/api/v1/recovery/case/approve-escrow",
            "/api/v1/recovery/case/release/vault-1",
            "/api/v1/recovery/case/advance-step",
        ):
            assert client.post(
                path, headers={"X-Workspace-Assertion": assertions["officer"]}
            ).status_code == 200
        case_grantless_officer = _workspace_assertion(
            private_key,
            _claims(
                "officer",
                resource_grants=[
                    {
                        "resource_type": "deal",
                        "resource_id": "test",
                        "actions": ["open_recovery"],
                    }
                ],
            ),
        )
        assert client.post(
            "/api/v1/recovery/case/disposition",
            headers={"X-Workspace-Assertion": case_grantless_officer},
        ).status_code == 403
        assert client.get(
            "/api/v1/deals/test/covenants/breaches",
            headers={"X-Workspace-Assertion": assertions["officer"]},
        ).status_code == 200
        for path, assertion in (
            ("/api/v1/deals/test/covenants/simulate-breach", assertions["analyst"]),
            ("/api/v1/deals/test/covenants/breaches/breach-1/cure", assertions["officer"]),
            (
                "/api/v1/deals/test/covenants/breaches/breach-1/escalate-default",
                assertions["officer"],
            ),
        ):
            assert client.post(
                path, headers={"X-Workspace-Assertion": assertion}
            ).status_code == 200
        mismatched_draw_grant = _workspace_assertion(
            private_key,
            _claims(
                "analyst",
                resource_grants=[
                    {
                        "resource_type": "deal",
                        "resource_id": "test",
                        "actions": ["read_draws"],
                    }
                ],
            ),
        )
        assert client.post(
            "/api/v1/deals/test/draws",
            headers={"X-Workspace-Assertion": mismatched_draw_grant},
        ).status_code == 403
        assert client.post(
            "/api/v1/portfolio/abs-pools/test/remittances/investor-package/cosign",
            headers={"X-Workspace-Assertion": trustee},
        ).status_code == 200
        assert client.get(
            "/api/v1/portfolio/abs-pools/test/remittances/investor-package",
            headers={"X-Workspace-Assertion": grantless_settlement},
        ).status_code == 403
        assert client.get(
            "/api/v1/portfolio/abs-pools/other/remittances/investor-package",
            headers={"X-Workspace-Assertion": settlement},
        ).status_code == 403
        for path in (
            "/api/v1/portfolio/abs-pools/test",
            "/api/v1/portfolio/abs-pools/test/remittances",
        ):
            assert client.get(
                path, headers={"X-Workspace-Assertion": settlement}
            ).status_code == 200
            assert client.get(
                path,
                headers={"X-Workspace-Assertion": _workspace_assertion(
                    private_key,
                    _claims("settlement", resource_grants=[]),
                )},
            ).status_code == 403
        assert client.post(
            "/api/v1/portfolio/abs-pools/test/remittances/verify",
            headers={"X-Workspace-Assertion": assertions["officer"]},
        ).status_code == 200
        assert client.post(
            "/api/v1/portfolio/abs-pools/test/remittances/verify",
            headers={"X-Workspace-Assertion": settlement},
        ).status_code == 403
        assert client.post(
            "/api/v1/portfolio/abs-pools/test/remittances/collect",
            headers={"X-Workspace-Assertion": settlement},
        ).status_code == 200
        assert client.post(
            "/api/v1/portfolio/abs-pools/other/remittances/collect",
            headers={"X-Workspace-Assertion": settlement},
        ).status_code == 403
        assert client.get(
            "/api/v1/portfolio/abs-pools/test/remittances",
            headers={"X-Workspace-Assertion": _workspace_assertion(
                private_key,
                _claims(
                    "settlement",
                    resource_grants=[
                        {
                            "resource_type": "abs_pool",
                            "resource_id": "test",
                            "actions": ["collect"],
                        }
                    ],
                ),
            )},
        ).status_code == 403
        with client.websocket_connect(
            "/stream",
            subprotocols=["computecredit", "credit." + assertions["analyst"]],
        ) as websocket:
            assert websocket.receive_json() == {
                "actor": "institution-member-analyst",
                "role": "analyst",
                "workspace_id": "institution-001",
            }
        for role, assertion in assertions.items():
            protocols = ["computecredit", "credit." + assertion]
            if role in {"analyst", "officer", "admin"}:
                with client.websocket_connect(
                    "/api/v1/radar/demo/stream",
                    subprotocols=protocols,
                ) as websocket:
                    assert websocket.receive_text() == "connected"
                with pytest.raises(WebSocketDisconnect):
                    with client.websocket_connect(
                        "/api/v1/radar/other/stream",
                        subprotocols=protocols,
                    ):
                        pass
            else:
                with pytest.raises(WebSocketDisconnect):
                    with client.websocket_connect(
                        "/api/v1/radar/demo/stream",
                        subprotocols=protocols,
                    ):
                        pass
        assert client.get(
            "/deals", headers={"X-Workspace-Token": "legacy-static-token"}
        ).status_code == 401


@pytest.mark.parametrize(
    ("workspace_id", "expires_in", "expected_status"),
    [
        ("institution-001", 120, 401),
        ("different-workspace", 120, 200),
        # An operator's recorded expiry is audit/retention metadata; it must
        # never silently reactivate a still-valid signed assertion.
        ("institution-001", -1, 401),
    ],
)
def test_workspace_assertion_revocation_is_workspace_scoped_and_expires(
    monkeypatch, workspace_id, expires_in, expected_status
):
    import hashlib
    from datetime import datetime, timedelta, timezone
    from apps.api.security import access as access_module

    private_key = _configure_identity(monkeypatch)
    claims = _claims("reader", jti="revocation-test-identifier-0001")
    assertion = _workspace_assertion(private_key, claims)
    revoked = SimpleNamespace(
        workspace_id=workspace_id,
        expires_at=datetime.now(timezone.utc) + timedelta(seconds=expires_in),
    )

    class RevocationSession:
        @classmethod
        def begin(cls):
            return cls()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        async def get(self, _model, jti_sha256):
            assert jti_sha256 == hashlib.sha256(claims["jti"].encode()).hexdigest()
            return revoked

        def add(self, _event):
            pass

    monkeypatch.setattr(access_module, "Session", RevocationSession)
    app = FastAPI()
    app.add_middleware(WorkspaceAccess)

    @app.get("/deals")
    def deals():
        return []

    with TestClient(app) as client:
        response = client.get("/deals", headers={"X-Workspace-Assertion": assertion})
    assert response.status_code == expected_status


def test_workspace_revocation_lookup_failure_fails_closed(monkeypatch):
    from apps.api.security import access as access_module

    private_key = _configure_identity(monkeypatch)
    assertion = _workspace_assertion(private_key, _claims("reader"))

    class UnavailableRevocationSession:
        @classmethod
        def begin(cls):
            return cls()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        async def get(self, *_args):
            raise RuntimeError("synthetic database outage")

        def add(self, _event):
            pass

    monkeypatch.setattr(access_module, "Session", UnavailableRevocationSession)
    app = FastAPI()
    app.add_middleware(WorkspaceAccess)

    @app.get("/deals")
    def deals():
        return []

    with TestClient(app) as client:
        response = client.get("/deals", headers={"X-Workspace-Assertion": assertion})
    assert response.status_code == 503


def test_production_access_emits_append_only_audit_events(monkeypatch, client):
    from sqlalchemy import delete, select, update
    from sqlalchemy.exc import DBAPIError
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from sqlalchemy.pool import NullPool
    from apps.api.db import (
        engine,
        AccessAuditAttempt,
        AccessAuditEvent,
        AccessAuditResourceLink,
        Deal,
        db,
    )
    from apps.api.security import access as access_module
    from apps.api.security.audit import link_request_resource

    private_key = _configure_identity(monkeypatch)
    assertion = _workspace_assertion(
        private_key,
        _claims(
            "analyst",
            identity_policy_sha256="a" * 64,
            identity_groups_sha256="b" * 64,
            oidc_signing_key_id="institution-idp-key",
            oidc_id_token_sha256="e" * 64,
            resource_grants=[
                {
                    "resource_type": "workspace",
                    "resource_id": "institution-001",
                    "actions": ["create_deal"],
                }
            ],
        ),
    )
    test_engine = create_async_engine(os.environ["DATABASE_URL"], poolclass=NullPool)
    test_session = async_sessionmaker(test_engine, expire_on_commit=False)
    monkeypatch.setattr(access_module, "Session", test_session)
    app = FastAPI()
    app.add_middleware(WorkspaceAccess)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["https://portal.example.test"],
        allow_methods=["GET"],
        allow_headers=["X-Workspace-Assertion", "Idempotency-Key"],
        expose_headers=["X-Request-ID"],
    )

    @app.get("/api/v1/deals")
    async def deals(request: Request, s=Depends(db)):
        # The link is written in the same transaction as this endpoint's
        # business work; the request attempt was committed by middleware first.
        link_request_resource(
            s,
            request,
            action="list",
            resource_type="deal",
            resource_id="deal-123",
        )
        return []

    @app.post("/api/v1/deals")
    async def fail_deal_write(request: Request, s=Depends(db)):
        if request.headers.get("x-test-body-deny") == "true":
            raise HTTPException(403, "Simulated resource-level denial")
        s.add(Deal(name="rolled-back resource link test"))
        link_request_resource(
            s,
            request,
            action="create",
            resource_type="deal",
            resource_id="rolled-back-deal",
        )
        raise HTTPException(409, "Simulated rejected business transaction")

    @app.get("/api/v1/unregistered/read")
    def unregistered():
        return []

    async def make_requests():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as http_client:
            allowed = await http_client.get(
                "/api/v1/deals",
                headers={
                    "X-Workspace-Assertion": assertion,
                    "Origin": "https://portal.example.test",
                },
            )
            denied = await http_client.get(
                "/api/v1/unregistered/read",
                headers={"X-Workspace-Assertion": assertion},
            )
            rejected_write = await http_client.post(
                "/api/v1/deals",
                headers={
                    "X-Workspace-Assertion": assertion,
                    "Idempotency-Key": "test-rejected-write-key-001",
                },
            )
            body_denied_write = await http_client.post(
                "/api/v1/deals",
                headers={
                    "X-Workspace-Assertion": assertion,
                    "X-Test-Body-Deny": "true",
                    "Idempotency-Key": "test-body-denied-write-001",
                },
            )
            unauthenticated = await http_client.get("/api/v1/deals")
            return allowed, denied, rejected_write, body_denied_write, unauthenticated

    allowed, denied, rejected_write, body_denied_write, unauthenticated = client.portal.call(make_requests)

    assert allowed.status_code == 200
    assert denied.status_code == 403
    assert rejected_write.status_code == 409
    assert body_denied_write.status_code == 403
    assert unauthenticated.status_code == 401
    assert allowed.headers["x-request-id"]
    assert "x-request-id" in allowed.headers["access-control-expose-headers"].lower()
    assert denied.headers["x-request-id"]
    assert unauthenticated.headers["x-request-id"]

    async def fetch_events():
        async with test_session() as session:
            events = (
                await session.execute(
                    select(AccessAuditEvent).where(
                        AccessAuditEvent.request_id.in_(
                            [
                                allowed.headers["x-request-id"],
                                denied.headers["x-request-id"],
                                rejected_write.headers["x-request-id"],
                                body_denied_write.headers["x-request-id"],
                                unauthenticated.headers["x-request-id"],
                            ]
                        )
                    )
                )
            ).scalars().all()
            attempts = (
                await session.execute(
                    select(AccessAuditAttempt).where(
                        AccessAuditAttempt.request_id.in_(
                            [event.request_id for event in events]
                        )
                    )
                )
            ).scalars().all()
            links = (
                await session.execute(
                    select(AccessAuditResourceLink).where(
                        AccessAuditResourceLink.request_id.in_(
                            [event.request_id for event in events]
                        )
                    )
                )
            ).scalars().all()
            return (
                {event.request_id: event for event in events},
                {attempt.request_id: attempt for attempt in attempts},
                {link.request_id: link for link in links},
            )

    events, attempts, links = client.portal.call(fetch_events)
    allow_event = events[allowed.headers["x-request-id"]]
    deny_event = events[denied.headers["x-request-id"]]
    rejected_event = events[rejected_write.headers["x-request-id"]]
    body_denied_event = events[body_denied_write.headers["x-request-id"]]
    unauthenticated_event = events[unauthenticated.headers["x-request-id"]]
    assert (allow_event.principal, allow_event.workspace_id) == (
        "institution-member-analyst",
        "institution-001",
    )
    assert allow_event.role == "analyst"
    assert attempts[allowed.headers["x-request-id"]].identity_policy_sha256 == "a" * 64
    assert attempts[allowed.headers["x-request-id"]].identity_groups_sha256 == "b" * 64
    assert attempts[allowed.headers["x-request-id"]].oidc_signing_key_id == "institution-idp-key"
    assert attempts[allowed.headers["x-request-id"]].oidc_id_token_sha256 == "e" * 64
    assert allow_event.identity_policy_sha256 == "a" * 64
    assert allow_event.identity_groups_sha256 == "b" * 64
    assert allow_event.oidc_signing_key_id == "institution-idp-key"
    assert allow_event.oidc_id_token_sha256 == "e" * 64
    assert re.fullmatch(
        r"[0-9a-f]{64}",
        attempts[allowed.headers["x-request-id"]].assertion_jti_sha256,
    )
    assert re.fullmatch(
        r"[0-9a-f]{64}",
        attempts[allowed.headers["x-request-id"]].resource_grants_sha256,
    )
    assert attempts[allowed.headers["x-request-id"]].resource_grants_sha256 == hashlib.sha256(
        json.dumps(
            [["workspace", "institution-001", "create_deal"]],
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()
    assert (allow_event.resource, allow_event.decision, allow_event.response_status) == (
        "/api/v1/deals",
        "ALLOW",
        200,
    )
    assert (deny_event.resource, deny_event.decision, deny_event.response_status) == (
        "UNMATCHED",
        "DENY",
        403,
    )
    assert (
        unauthenticated_event.principal,
        unauthenticated_event.resource,
        unauthenticated_event.decision,
        unauthenticated_event.response_status,
    ) == (None, "/api/v1/deals", "DENY", 401)
    assert (
        rejected_event.decision,
        rejected_event.response_status,
    ) == ("ALLOW", 409)
    assert (
        body_denied_event.decision,
        body_denied_event.response_status,
    ) == ("DENY", 403)
    assert attempts[body_denied_write.headers["x-request-id"]].decision == "ALLOW"
    assert body_denied_write.headers["x-request-id"] not in links
    assert (
        attempts[allowed.headers["x-request-id"]].decision,
        attempts[allowed.headers["x-request-id"]].resource,
    ) == ("ALLOW", "/api/v1/deals")
    assert (
        attempts[denied.headers["x-request-id"]].decision,
        attempts[denied.headers["x-request-id"]].resource,
    ) == ("DENY", "UNMATCHED")
    assert (
        links[allowed.headers["x-request-id"]].principal,
        links[allowed.headers["x-request-id"]].workspace_id,
        links[allowed.headers["x-request-id"]].resource_type,
        links[allowed.headers["x-request-id"]].resource_id,
    ) == (
        "institution-member-analyst",
        "institution-001",
        "deal",
        "deal-123",
    )
    assert denied.headers["x-request-id"] not in links
    assert rejected_write.headers["x-request-id"] not in links
    assert unauthenticated.headers["x-request-id"] not in links

    async def rolled_back_business_record_is_absent():
        async with test_session() as session:
            return await session.scalar(
                select(Deal).where(Deal.name == "rolled-back resource link test")
            )

    assert client.portal.call(rolled_back_business_record_is_absent) is None

    async def mutation_is_rejected():
        async with test_session() as session:
            with pytest.raises(DBAPIError):
                await session.execute(
                    update(AccessAuditEvent)
                    .where(AccessAuditEvent.request_id == allow_event.request_id)
                    .values(decision="DENY")
                )

    client.portal.call(mutation_is_rejected)

    async def deletion_is_rejected():
        async with test_session() as session:
            with pytest.raises(DBAPIError):
                await session.execute(
                    delete(AccessAuditEvent).where(
                        AccessAuditEvent.request_id == allow_event.request_id
                    )
                )

    client.portal.call(deletion_is_rejected)

    async def attempt_mutation_is_rejected():
        async with test_session() as session:
            with pytest.raises(DBAPIError):
                await session.execute(
                    update(AccessAuditAttempt)
                    .where(
                        AccessAuditAttempt.request_id
                        == allowed.headers["x-request-id"]
                    )
                    .values(decision="DENY")
                )

    client.portal.call(attempt_mutation_is_rejected)

    async def attempt_deletion_is_rejected():
        async with test_session() as session:
            with pytest.raises(DBAPIError):
                await session.execute(
                    delete(AccessAuditAttempt).where(
                        AccessAuditAttempt.request_id
                        == allowed.headers["x-request-id"]
                    )
                )

    client.portal.call(attempt_deletion_is_rejected)

    async def resource_link_mutation_is_rejected():
        async with test_session() as session:
            with pytest.raises(DBAPIError):
                await session.execute(
                    update(AccessAuditResourceLink)
                    .where(
                        AccessAuditResourceLink.request_id
                        == allowed.headers["x-request-id"]
                    )
                    .values(resource_id="deal-456")
                )

    client.portal.call(resource_link_mutation_is_rejected)

    async def resource_link_deletion_is_rejected():
        async with test_session() as session:
            with pytest.raises(DBAPIError):
                await session.execute(
                    delete(AccessAuditResourceLink).where(
                        AccessAuditResourceLink.request_id
                        == allowed.headers["x-request-id"]
                    )
                )

    client.portal.call(resource_link_deletion_is_rejected)
    client.portal.call(test_engine.dispose)


def test_production_api_fails_closed_when_access_attempt_cannot_be_recorded(
    monkeypatch,
):
    from apps.api.security import access as access_module

    private_key = _configure_identity(monkeypatch)
    assertion = _workspace_assertion(private_key, _claims("analyst"))
    dispatched = False

    class FailedAuditTransaction:
        async def __aenter__(self):
            raise RuntimeError("audit database unavailable")

        async def __aexit__(self, *_args):
            return False

    class FailedAuditSession:
        @classmethod
        def begin(cls):
            return FailedAuditTransaction()

    monkeypatch.setattr(access_module, "Session", FailedAuditSession)
    app = FastAPI()
    app.add_middleware(WorkspaceAccess)

    @app.get("/api/v1/deals")
    def deals():
        nonlocal dispatched
        dispatched = True
        return []

    with TestClient(app) as test_client:
        response = test_client.get(
            "/api/v1/deals",
            headers={"X-Workspace-Assertion": assertion},
        )

    assert response.status_code == 503
    assert response.headers["x-request-id"]
    assert dispatched is False


def test_production_api_does_not_acknowledge_success_without_durable_outcome(
    monkeypatch,
):
    from apps.api.security import access as access_module

    private_key = _configure_identity(monkeypatch)
    assertion = _workspace_assertion(private_key, _claims("analyst"))
    dispatched = False

    class AuditTransaction:
        def __init__(self, fail):
            self.fail = fail

        async def __aenter__(self):
            if self.fail:
                raise RuntimeError("audit database unavailable")
            return self

        async def __aexit__(self, *_args):
            return False

        def add(self, _record):
            pass

    class AuditSession:
        calls = 0

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        async def get(self, _model, _key):
            return None

        @classmethod
        def begin(cls):
            cls.calls += 1
            return AuditTransaction(fail=cls.calls == 2)

    monkeypatch.setattr(access_module, "Session", AuditSession)
    app = FastAPI()
    app.add_middleware(WorkspaceAccess)

    @app.get("/api/v1/deals")
    def deals():
        nonlocal dispatched
        dispatched = True
        return {"result": "completed"}

    with TestClient(app) as test_client:
        response = test_client.get(
            "/api/v1/deals",
            headers={"X-Workspace-Assertion": assertion},
        )

    assert dispatched is True
    assert response.status_code == 503
    assert response.headers["x-request-id"]
    assert response.json() == {
        "detail": "Access audit outcome could not be recorded; request result is indeterminate. Check operation state before retrying.",
        "request_id": response.headers["x-request-id"],
    }


def test_production_post_requires_idempotency_key_before_dispatch(monkeypatch, client):
    from apps.api.db import engine

    private_key = _configure_identity(monkeypatch)
    assertion = _workspace_assertion(
        private_key,
        _claims(
            "analyst",
            resource_grants=[
                {
                    "resource_type": "workspace",
                    "resource_id": "institution-001",
                    "actions": ["create_deal"],
                }
            ],
        ),
    )
    dispatched = []
    app = FastAPI()
    app.add_middleware(WorkspaceAccess)

    @app.post("/api/v1/deals")
    def create_deal():
        dispatched.append(True)
        return {"created": True}

    client.portal.call(engine.dispose)
    with FastAPITestClient(app) as test_client:
        missing = test_client.post(
            "/api/v1/deals",
            headers={"X-Workspace-Assertion": assertion},
        )
        headers = {
            "X-Workspace-Assertion": assertion,
            "Idempotency-Key": "production-write-key-0001",
        }
        first = test_client.post("/api/v1/deals", headers=headers)
        retry = test_client.post("/api/v1/deals", headers=headers)
        test_client.portal.call(engine.dispose)

    assert missing.status_code == 400
    assert "requires an Idempotency-Key" in missing.json()["detail"]
    assert first.status_code == 200
    assert retry.status_code == 409
    assert len(dispatched) == 1


def test_production_api_idempotency_key_blocks_retry_after_indeterminate_write(
    monkeypatch, client
):
    from apps.api.db import Deal
    from apps.api.security.audit import link_request_resource
    from apps.api.security import audit_export
    from apps.api.security import access as access_module
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from sqlalchemy.pool import NullPool

    private_key = _configure_identity(monkeypatch)
    assertion = _workspace_assertion(
        private_key,
        _claims(
            "analyst",
            resource_grants=[
                {
                    "resource_type": "workspace",
                    "resource_id": "institution-001",
                    "actions": ["create_deal"],
                }
            ],
        ),
    )
    dispatched = []

    class FailedOutcomeTransaction:
        async def __aenter__(self):
            raise RuntimeError("audit database unavailable after route completion")

        async def __aexit__(self, *_args):
            return False

    isolated_engine = create_async_engine(os.environ["DATABASE_URL"], poolclass=NullPool)
    real_session = async_sessionmaker(isolated_engine, expire_on_commit=False)

    class FailOutcomeSession:
        calls = 0

        def __new__(cls):
            return real_session()

        @classmethod
        def begin(cls):
            cls.calls += 1
            if cls.calls == 2:
                return FailedOutcomeTransaction()
            return real_session.begin()

    monkeypatch.setattr(access_module, "Session", FailOutcomeSession)
    app = FastAPI()
    app.add_middleware(WorkspaceAccess)
    app.include_router(audit_export.router, prefix="/api/v1")

    @app.post("/api/v1/deals")
    async def create_deal(request: Request):
        async with real_session.begin() as session:
            deal = Deal(name="created-before-outcome-failure", data={})
            session.add(deal)
            await session.flush()
            link_request_resource(
                session,
                request,
                action="create_deal",
                resource_type="deal",
                resource_id=deal.id,
            )
            deal_id = deal.id
        dispatched.append(deal_id)
        return {"deal_id": deal_id}

    with TestClient(app) as test_client:
        headers = {
            "X-Workspace-Assertion": assertion,
            "Idempotency-Key": "attempt-0000000000001",
        }
        first = test_client.post("/api/v1/deals", headers=headers)
        retry = test_client.post("/api/v1/deals", headers=headers)
        status = test_client.get(
            "/api/v1/security/idempotency-status", headers=headers
        )
        async def read_created_deal():
            async with real_session() as session:
                return await session.get(Deal, dispatched[0])

        created_deal = test_client.portal.call(read_created_deal)
        test_client.portal.call(isolated_engine.dispose)

    assert first.status_code == 503
    assert retry.status_code == 409
    assert len(dispatched) == 1
    assert retry.headers["x-original-request-id"] == first.headers["x-request-id"]
    assert retry.json() == {
        "detail": "An earlier request used this idempotency key; inspect its outcome before submitting a new request",
        "original_request_id": first.headers["x-request-id"],
    }
    assert status.status_code == 200
    assert status.json()["request_id"] == first.headers["x-request-id"]
    assert status.json()["outcome_state"] == "BUSINESS_LINK_COMMITTED"
    assert status.json()["response_status"] is None
    assert len(status.json()["resource_links"]) == 1
    assert status.json()["resource_links"][0]["action"] == "create_deal"
    assert status.json()["resource_links"][0]["resource_type"] == "deal"
    assert status.json()["resource_links"][0]["resource_id"] == dispatched[0]
    assert "same transaction" in status.json()["business_result"]
    assert created_deal.name == "created-before-outcome-failure"


def test_idempotency_reservations_are_scoped_to_authenticated_principal(monkeypatch, client):
    from sqlalchemy import select
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from sqlalchemy.pool import NullPool
    from apps.api.db import AccessIdempotencyReservation
    from apps.api.security import access as access_module

    private_key = _configure_identity(monkeypatch)
    grant = [
        {
            "resource_type": "workspace",
            "resource_id": "institution-001",
            "actions": ["create_deal"],
        }
    ]
    first_assertion = _workspace_assertion(
        private_key, _claims("analyst", resource_grants=grant)
    )
    second_assertion = _workspace_assertion(
        private_key,
        _claims("analyst", sub="analyst-2", resource_grants=grant),
    )
    dispatched = []
    isolated_engine = create_async_engine(os.environ["DATABASE_URL"], poolclass=NullPool)
    real_session = async_sessionmaker(isolated_engine, expire_on_commit=False)
    monkeypatch.setattr(access_module, "Session", real_session)
    app = FastAPI()
    app.add_middleware(WorkspaceAccess)

    @app.post("/api/v1/deals")
    def create_deal(request: Request):
        dispatched.append(request.state.actor)
        return {"created_by": request.state.actor}

    with TestClient(app) as test_client:
        headers = {"Idempotency-Key": "shared-browser-key-0001"}
        first = test_client.post(
            "/api/v1/deals",
            headers={**headers, "X-Workspace-Assertion": first_assertion},
        )
        retry = test_client.post(
            "/api/v1/deals",
            headers={**headers, "X-Workspace-Assertion": first_assertion},
        )
        second = test_client.post(
            "/api/v1/deals",
            headers={**headers, "X-Workspace-Assertion": second_assertion},
        )

        async def read_reservations():
            async with real_session() as session:
                return list(
                    await session.scalars(
                        select(AccessIdempotencyReservation).where(
                            AccessIdempotencyReservation.workspace_id == "institution-001",
                            AccessIdempotencyReservation.resource == "/api/v1/deals",
                        )
                    )
                )

        reservations = test_client.portal.call(read_reservations)
        test_client.portal.call(isolated_engine.dispose)

    assert first.status_code == 200
    assert retry.status_code == 409
    assert retry.headers["x-original-request-id"] == first.headers["x-request-id"]
    assert second.status_code == 200
    assert dispatched == ["institution-member-analyst", "analyst-2"]
    assert {row.principal for row in reservations} == {
        "institution-member-analyst",
        "analyst-2",
    }


def test_signed_admin_audit_export_shows_retry_reservation_state(monkeypatch, client):
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from sqlalchemy.pool import NullPool
    from apps.api import db as db_module
    from apps.api.security import access as access_module, audit_export

    private_key = _configure_identity(monkeypatch)
    analyst_assertion = _workspace_assertion(
        private_key,
        _claims(
            "analyst",
            resource_grants=[
                {
                    "resource_type": "workspace",
                    "resource_id": "institution-001",
                    "actions": ["create_deal"],
                }
            ],
        ),
    )
    admin_assertion = _workspace_assertion(
        private_key, _claims("admin", sub="audit-admin-1")
    )
    isolated_engine = create_async_engine(os.environ["DATABASE_URL"], poolclass=NullPool)
    test_session = async_sessionmaker(isolated_engine, expire_on_commit=False)
    monkeypatch.setattr(access_module, "Session", test_session)
    monkeypatch.setattr(db_module, "Session", test_session)
    app = FastAPI()
    app.add_middleware(WorkspaceAccess)
    app.include_router(audit_export.router, prefix="/api/v1")

    @app.post("/api/v1/deals")
    def create_deal():
        return {"created": True}

    @app.get("/api/v1/deals")
    def list_deals():
        return []

    with TestClient(app) as test_client:
        write = test_client.post(
            "/api/v1/deals",
            headers={
                "X-Workspace-Assertion": analyst_assertion,
                "Idempotency-Key": "audit-export-retry-key-001",
            },
        )
        read = test_client.get(
            "/api/v1/deals", headers={"X-Workspace-Assertion": analyst_assertion}
        )
        denied = test_client.get(
            "/api/v1/security/access-audit",
            headers={"X-Workspace-Assertion": analyst_assertion},
        )
        exported = test_client.get(
            "/api/v1/security/access-audit",
            headers={"X-Workspace-Assertion": admin_assertion},
        )
        test_client.portal.call(isolated_engine.dispose)

    assert write.status_code == 200
    assert read.status_code == 200
    assert denied.status_code == 403
    assert exported.status_code == 200, exported.text
    assert exported.headers["cache-control"] == "no-store"
    records = {row["request_id"]: row for row in exported.json()["records"]}
    assert records[write.headers["x-request-id"]]["idempotency_reserved"] is True
    assert records[read.headers["x-request-id"]]["idempotency_reserved"] is False
    assert "key_digest" not in exported.text


@pytest.mark.parametrize(
    "overrides",
    [
        {"role": "root"},
        {"workspace_id": "another-workspace"},
        {"aud": "computecredit-custodian"},
        {"amr": ["pwd"]},
        {"exp": int(time.time()) - 1},
        {"exp": int(time.time()) + 3601},
        {"iat": int(time.time()) + 60},
        {"sub": " "},
        {"resource_grants": "all"},
        {
            "resource_grants": [
                {
                    "resource_type": "deal",
                    "resource_id": "deal-1",
                    "actions": ["read"],
                }
            ]
        },
        {
            "resource_grants": [
                {
                    "resource_type": "facility_file",
                    "resource_id": "file-1",
                    "actions": ["admin"],
                }
            ]
        },
        {
            "resource_grants": [
                {
                    "resource_type": "facility_file",
                    "resource_id": " file-1",
                    "actions": ["read"],
                }
            ]
        },
        {
            "resource_grants": [
                {
                    "resource_type": "facility_file",
                    "resource_id": "file-1",
                    "actions": ["read", "read"],
                }
            ]
        },
    ],
)
def test_workspace_assertion_rejects_invalid_claims(monkeypatch, overrides):
    private_key = _configure_identity(monkeypatch)
    assertion = _workspace_assertion(private_key, _claims(**overrides))
    with pytest.raises(HTTPException) as exc:
        verified_workspace_identity(assertion)
    assert exc.value.status_code == 401


def test_workspace_assertion_rejects_not_before_after_expiration(monkeypatch):
    private_key = _configure_identity(monkeypatch)
    now = int(time.time())
    assertion = _workspace_assertion(
        private_key,
        _claims(nbf=now + 20, exp=now + 10),
    )

    with pytest.raises(HTTPException) as exc:
        verified_workspace_identity(assertion)

    assert exc.value.status_code == 401


def test_workspace_assertion_rejects_duplicate_claim_keys(monkeypatch):
    private_key = _configure_identity(monkeypatch)
    payload = json.dumps(_claims(), separators=(",", ":"))
    payload = payload.replace('"role":"officer"', '"role":"officer","role":"admin"')
    assertion = _workspace_assertion_json(private_key, payload)

    with pytest.raises(HTTPException) as exc:
        verified_workspace_identity(assertion)

    assert exc.value.status_code == 401


@pytest.mark.parametrize(
    "header_update",
    [
        {"crit": ["b64"]},
        {"b64": False},
        {"x5u": "https://attacker.invalid/key"},
    ],
)
def test_workspace_assertion_rejects_unimplemented_jose_header_fields(
    monkeypatch, header_update
):
    private_key = _configure_identity(monkeypatch)
    header = {"alg": "EdDSA", "typ": "JWT", "kid": "gateway-2026", **header_update}
    assertion = _workspace_assertion_json(
        private_key,
        json.dumps(_claims(), separators=(",", ":")),
        header=header,
    )

    with pytest.raises(HTTPException) as exc:
        verified_workspace_identity(assertion)

    assert exc.value.status_code == 401


def test_workspace_assertion_rejects_tampering_and_unknown_key(monkeypatch):
    private_key = _configure_identity(monkeypatch)
    assertion = _workspace_assertion(private_key, _claims())
    header, claims, signature = assertion.split(".")
    tampered_claims = ("A" if claims[0] != "A" else "B") + claims[1:]
    with pytest.raises(HTTPException):
        verified_workspace_identity(".".join((header, tampered_claims, signature)))
    unknown_key_assertion = _workspace_assertion(private_key, _claims(), key_id="not-trusted")
    with pytest.raises(HTTPException):
        verified_workspace_identity(unknown_key_assertion)


def test_every_api_read_and_write_route_has_an_explicit_policy():
    from apps.api import radar
    from apps.api.main import app

    for path, operations in app.openapi()["paths"].items():
        if "post" in operations:
            assert roles_for_write(path) is not None, path
        if "get" in operations and path not in {
            "/health",
            "/api/v1/health",
            "/health/ready",
            "/health/metrics",
            "/health/modules",
        }:
            assert roles_for_read(path) is not None, path
    assert roles_for_write("/api/v1/unregistered/write") is None
    assert roles_for_read("/api/v1/unregistered/read") is None
    assert roles_for_write(
        "/api/v1/deals/deal-1/facility-files/file-1/cosign"
    ) == frozenset({"credit_officer", "collateral_agent", "trustee"})
    assert "collateral_agent" in roles_for_read(
        "/api/v1/deals/deal-1/facility-files/file-1"
    )
    assert "officer" not in roles_for_write(
        "/api/v1/deals/deal-1/facility-files/file-1/cosign"
    )
    assert roles_for_write(
        "/api/v1/oracle/recovery-observations/observation-1/review"
    ) == frozenset({"credit_officer"})
    assert roles_for_read(
        "/api/v1/portfolio/abs-pools/pool-1/remittances/investor-package"
    ) == frozenset({"settlement", "admin"})
    followups_path = "/api/v1/portfolio/abs-pools/pool-1/remittances/cash-exception-ledger/" + "a" * 64 + "/follow-ups"
    assert roles_for_read(followups_path) == frozenset({"settlement", "admin"})
    assert roles_for_write(followups_path) == frozenset({"settlement", "admin"})
    assert _resource_grant_requirement(followups_path, "GET") == (
        "abs_pool", "pool-1", "read"
    )
    assert _resource_grant_requirement(followups_path, "POST") == (
        "abs_pool", "pool-1", "record_cash_exception_followup"
    )
    evidence_path = followups_path + "/" + "b" * 64 + "/evidence"
    evidence_get_path = evidence_path + "/" + "c" * 64
    evidence_review_path = evidence_get_path + "/review"
    assert roles_for_write(evidence_path) == frozenset({"settlement", "admin"})
    assert roles_for_read(evidence_get_path) == frozenset({"settlement", "admin"})
    assert roles_for_write(evidence_review_path) == frozenset({"settlement", "admin"})
    assert _resource_grant_requirement(evidence_path, "POST") == (
        "abs_pool", "pool-1", "upload_cash_exception_evidence"
    )
    assert _resource_grant_requirement(evidence_get_path, "GET") == (
        "abs_pool", "pool-1", "read_cash_exception_evidence"
    )
    assert _resource_grant_requirement(evidence_review_path, "POST") == (
        "abs_pool", "pool-1", "review_cash_exception_evidence"
    )
    paths = app.openapi()["paths"]
    for path in READ_ROLE_POLICIES:
        assert path in paths and "get" in paths[path], path
        assert roles_for_read(path) is not None
    websocket_paths = {
        "/api/v1" + route.path
        for route in radar.router.routes
        if route.__class__.__name__ == "APIWebSocketRoute"
    }
    assert websocket_paths == set(WEBSOCKET_ROLE_POLICIES)
    for path in WEBSOCKET_ROLE_POLICIES:
        assert roles_for_websocket(path) is not None
    assert roles_for_websocket("/api/v1/unregistered/stream") is None


def test_every_parameterized_api_route_requires_a_resource_grant():
    from apps.api.main import app

    for path, operations in app.openapi()["paths"].items():
        if not path.startswith("/api/v1/") or "{" not in path:
            continue
        concrete_path = re.sub(
            r"\{[^{}]+\}",
            lambda match: "inventory-" + match.group(0)[1:-1],
            path,
        )
        for method, operation in (("GET", "get"), ("HEAD", "get"), ("POST", "post")):
            if operation in operations:
                assert _resource_grant_requirement(
                    concrete_path, method
                ) is not None, (method, path)
    for route in app.routes:
        if route.__class__.__name__ != "APIWebSocketRoute" or "{" not in route.path:
            continue
        path = "/api/v1" + route.path
        concrete_path = re.sub(
            r"\{[^{}]+\}",
            lambda match: "inventory-" + match.group(0)[1:-1],
            path,
        )
        assert _resource_grant_requirement(concrete_path, "WEBSOCKET") is not None, path


def test_every_root_api_read_and_write_has_explicit_scope_classification():
    from apps.api import radar
    from apps.api.main import app

    expected_static = set()
    for path, operations in app.openapi()["paths"].items():
        if not path.startswith("/api/v1/") or "{" in path:
            continue
        for method, operation in (("GET", "get"), ("HEAD", "get"), ("POST", "post")):
            if operation not in operations:
                continue
            if method != "HEAD":
                expected_static.add((method, path))
            assert resource_scope_classification(path, method) is not None, (method, path)

    assert set(ROOT_RESOURCE_SCOPE_POLICIES) == expected_static
    websocket_paths = {
        "/api/v1" + route.path
        for route in radar.router.routes
        if route.__class__.__name__ == "APIWebSocketRoute"
    }
    for path in websocket_paths:
        assert _resource_grant_requirement(path, "WEBSOCKET") is not None, path

    assert resource_scope_classification("/api/v1/deals", "POST") == "WORKSPACE_CAPABILITY_CREATE_DEAL"
    assert workspace_grant_requirement("/api/v1/deals", "POST") == "create_deal"


def test_generated_access_inventory_is_complete_and_has_resource_actions():
    from apps.api.main import app

    inventory = build_resource_scope_inventory(app)
    assert inventory
    assert all(row["classification"] != "UNCLASSIFIED" for row in inventory)
    assert {row["scope_kind"] for row in inventory} <= {
        "PATH_RESOURCE_GRANT",
        "BODY_RESOLVED_RESOURCE_GRANT",
        "WORKSPACE_SCOPED_CAPABILITY",
        "WORKSPACE_SCOPED_SELF_SERVICE",
        "GRANT_FILTERED_COLLECTION",
        "GRANT_FILTERED_AGGREGATE",
        "ALL_INCLUDED_RESOURCES_REQUIRE_GRANT",
        "ROLE_SCOPED_GLOBAL_OR_ADMIN_EXCEPTION",
        "PUBLIC_GLOBAL_EXCEPTION",
    }
    assert inventory == sorted(inventory, key=lambda row: (row["path"], row["method"]))

    by_route = {(row["method"], row["path"]): row for row in inventory}
    assert by_route[("POST", "/api/v1/deals")]["workspace_action"] == "create_deal"
    assert by_route[("POST", "/api/v1/deals/{deal_id}/draws")]["action"] == "create_draw"
    assert by_route[("GET", "/api/v1/portfolio/abs-pools")]["scope"] == "FILTERED_ABS_POOL_COLLECTION"
    stress = by_route[("POST", "/api/v1/portfolio/stress-test")]
    assert stress["scope"] == "GRANT_FILTERED_PORTFOLIO_CALCULATION"
    assert {item["resource_type"] for item in stress["resource_requirements"]} == {
        "deal",
        "oracle_index",
        "abs_pool",
    }
    assert by_route[("POST", "/api/v1/oracle/recovery-ticks")]["resource_requirements"] == [
        {
            "resource_type": "recovery_observation",
            "action": "settle",
            "resource_id_source": "each observation_id",
        },
        {
            "resource_type": "oracle_index",
            "action": "publish_recovery_print",
            "resource_id_source": "resale_ltv/{sku}",
        },
    ]
    assert by_route[("WEBSOCKET", "/api/v1/radar/{key}/stream")]["action"] == "stream_radar"
    inventory_path = (
        Path(__file__).resolve().parents[2]
        / "platform-north-star"
        / "API-ACCESS-POLICY-INVENTORY.json"
    )
    assert json.loads(inventory_path.read_text()) == inventory


def test_granted_resource_ids_are_exact_and_production_only(monkeypatch):
    request = SimpleNamespace(
        state=SimpleNamespace(
            resource_grants=frozenset(
                {
                    ("deal", "deal-1", "read_exposure"),
                    ("deal", "deal-2", "read_deal"),
                    ("abs_pool", "pool-1", "read"),
                }
            )
        )
    )
    monkeypatch.setenv("COMPUTECREDIT_MODE", "production")
    assert granted_resource_ids(request, "deal", "read_exposure") == {"deal-1"}
    assert granted_resource_ids(request, "abs_pool", "read") == {"pool-1"}
    assert granted_resource_ids(request, "oracle_index", "read") == set()
    monkeypatch.setenv("COMPUTECREDIT_MODE", "development")
    assert granted_resource_ids(request, "deal", "read_exposure") is None


def test_signed_production_assertion_scopes_real_deal_routes_and_audit(
    monkeypatch, client
):
    from datetime import date, timedelta
    from sqlalchemy import select
    from apps.api import deals, draws, facility_file, oracle
    from apps.api.db import (
        engine,
        AccessAuditEvent,
        AccessAuditAttempt,
        AccessAuditResourceLink,
        Session,
    )

    available = client.get("/api/v1/deals").json()
    assert len(available) >= 2
    allowed_id, denied_resource_id = available[0]["id"], available[1]["id"]
    private_key = _configure_identity(monkeypatch)
    assertion = _workspace_assertion(
        private_key,
        _claims(
            "settlement",
            resource_grants=[
                {
                    "resource_type": "deal",
                    "resource_id": allowed_id,
                    "actions": ["read_deal", "read_draws"],
                }
            ],
        ),
    )
    quote_assertion = _workspace_assertion(
        private_key,
        _claims(
            "analyst",
            resource_grants=[
                {
                    "resource_type": "deal",
                    "resource_id": allowed_id,
                    "actions": ["read_risk_transfer_quote"],
                }
            ],
        ),
    )
    create_assertion = _workspace_assertion(
        private_key,
        _claims(
            "analyst",
            resource_grants=[
                {
                    "resource_type": "workspace",
                    "resource_id": "institution-001",
                    "actions": ["create_deal"],
                }
            ],
        ),
    )
    oracle_sku = "SIGNED-GRANT-" + secrets.token_hex(5)
    oracle_assertion = _workspace_assertion(
        private_key,
        _claims(
            "settlement",
            resource_grants=[
                {
                    "resource_type": "oracle_index",
                    "resource_id": f"rental_dscr/{oracle_sku}",
                    "actions": ["publish_synthetic_print", "export"],
                }
            ],
        ),
    )

    app = FastAPI()
    app.add_middleware(WorkspaceAccess)
    app.include_router(deals.router, prefix="/api/v1")
    app.include_router(draws.router, prefix="/api/v1")
    app.include_router(facility_file.router, prefix="/api/v1")
    app.include_router(oracle.router, prefix="/api/v1")
    # The fixture client and this isolated production app use separate event loops.
    # Dispose fixture-created pooled connections before crossing into the new loop.
    client.portal.call(engine.dispose)
    queried_deal_ids = []
    original_find = oracle.find

    async def observe_deal_lookup(session, model, resource_id):
        queried_deal_ids.append(resource_id)
        return await original_find(session, model, resource_id)

    monkeypatch.setattr(oracle, "find", observe_deal_lookup)
    published_skus = []
    original_settle = oracle.settle

    def observe_settle(body):
        published_skus.append(body.sku)
        return original_settle(body)

    monkeypatch.setattr(oracle, "settle", observe_settle)
    async def read_audit():
        async with Session() as session:
            request_ids = [
                collection.headers["x-request-id"],
                allowed.headers["x-request-id"],
                denied.headers["x-request-id"],
                draws_allowed.headers["x-request-id"],
                draws_denied.headers["x-request-id"],
                created.headers["x-request-id"],
                sealed_file.headers["x-request-id"],
                file_download.headers["x-request-id"],
                quote_allowed.headers["x-request-id"],
                quote_denied.headers["x-request-id"],
                oracle_allowed.headers["x-request-id"],
                oracle_denied.headers["x-request-id"],
                oracle_bundle.headers["x-request-id"],
            ]
            events = (
                await session.execute(
                    select(AccessAuditEvent).where(
                        AccessAuditEvent.request_id.in_(request_ids)
                    )
                )
            ).scalars().all()
            attempts = (
                await session.execute(
                    select(AccessAuditAttempt).where(
                        AccessAuditAttempt.request_id.in_(request_ids)
                    )
                )
            ).scalars().all()
            links = (
                await session.execute(
                    select(AccessAuditResourceLink).where(
                        AccessAuditResourceLink.request_id.in_(request_ids)
                    )
                )
            ).scalars().all()
            return (
                {event.request_id: event for event in events},
                {attempt.request_id: attempt for attempt in attempts},
                links,
            )


    with TestClient(app) as scoped_client:
        collection = scoped_client.get(
            "/api/v1/deals",
            headers={"X-Workspace-Assertion": assertion},
        )
        allowed = scoped_client.get(
            f"/api/v1/deals/{allowed_id}",
            headers={"X-Workspace-Assertion": assertion},
        )
        denied = scoped_client.get(
            f"/api/v1/deals/{denied_resource_id}",
            headers={"X-Workspace-Assertion": assertion},
        )
        draws_allowed = scoped_client.get(
            f"/api/v1/deals/{allowed_id}/draws",
            headers={"X-Workspace-Assertion": assertion},
        )
        draws_denied = scoped_client.get(
            f"/api/v1/deals/{denied_resource_id}/draws",
            headers={"X-Workspace-Assertion": assertion},
        )
        created = scoped_client.post(
            "/api/v1/deals",
            headers={"X-Workspace-Assertion": create_assertion},
            json={
            "name": "ZZZ Access Goal End-to-End " + secrets.token_hex(8),
                "principal": 2_000_000,
                "annual_revenue": 1_000_000,
                "tenor_months": 36,
                "rate": 0.10,
            },
        )
        created_deal_id = created.json()["id"] if created.status_code == 201 else ""
        seal_assertion = _workspace_assertion(
            private_key,
            _claims(
                "officer",
                resource_grants=[
                    {
                        "resource_type": "deal",
                        "resource_id": created_deal_id,
                        "actions": ["seal_facility_file"],
                    }
                ],
            ),
        )
        sealed_file = scoped_client.post(
            f"/api/v1/deals/{created_deal_id}/facility-files",
            headers={"X-Workspace-Assertion": seal_assertion},
            json={},
        )
        facility_file_id = sealed_file.json()["id"] if sealed_file.status_code == 201 else ""
        file_read_assertion = _workspace_assertion(
            private_key,
            _claims(
                "officer",
                resource_grants=[
                    {
                        "resource_type": "facility_file",
                        "resource_id": facility_file_id,
                        "actions": ["read"],
                    }
                ],
            ),
        )
        file_download = scoped_client.get(
            f"/api/v1/deals/{created_deal_id}/facility-files/{facility_file_id}",
            headers={"X-Workspace-Assertion": file_read_assertion},
        )
        quote_body = {
            "product": "RVI",
            "limit": 1_000_000,
            "tria": False,
            "insured_value": 1_250_000,
        }
        quote_allowed = scoped_client.post(
            "/api/v1/oracle/risk-transfer/quote",
            headers={"X-Workspace-Assertion": quote_assertion},
            json={**quote_body, "deal_id": allowed_id},
        )
        quote_denied = scoped_client.post(
            "/api/v1/oracle/risk-transfer/quote",
            headers={"X-Workspace-Assertion": quote_assertion},
            json={**quote_body, "deal_id": denied_resource_id},
        )
        oracle_day = date(2025, 1, 3)

        def oracle_payload(sku):
            return {
                "family": "rental_dscr",
                "sku": sku,
                "day": oracle_day.isoformat(),
                "synthetic": True,
                "trades": [
                    {
                        "reference": f"{sku}-{number}",
                        "participant": f"participant-{number}",
                        "day": (oracle_day - timedelta(days=number % 3)).isoformat(),
                        "price": 3.0,
                        "volume": 200,
                        "arm_length": True,
                        "family": "rental_dscr",
                        "sku": sku,
                    }
                    for number in range(10)
                ],
            }

        oracle_allowed = scoped_client.post(
            "/api/v1/oracle/ticks",
            headers={"X-Workspace-Assertion": oracle_assertion},
            json=oracle_payload(oracle_sku),
        )
        oracle_denied = scoped_client.post(
            "/api/v1/oracle/ticks",
            headers={"X-Workspace-Assertion": oracle_assertion},
            json=oracle_payload(oracle_sku + "-outside"),
        )
        oracle_bundle = scoped_client.get(
            f"/api/v1/oracle/indices/rental_dscr/{oracle_sku}/signed-bundle",
            headers={"X-Workspace-Assertion": oracle_assertion},
        )

        events, attempts, links = scoped_client.portal.call(read_audit)

        scoped_client.portal.call(engine.dispose)

    assert collection.status_code == allowed.status_code == 200
    assert [row["id"] for row in collection.json()] == [allowed_id]
    assert allowed.json()["id"] == allowed_id
    assert denied.status_code == 403
    assert draws_allowed.status_code == 200, draws_allowed.text
    assert draws_denied.status_code == 403
    assert created.status_code == 201, created.text
    assert sealed_file.status_code == 201, sealed_file.text
    assert file_download.status_code == 200, file_download.text
    assert quote_allowed.status_code == 200, quote_allowed.text
    assert quote_denied.status_code == 404
    assert oracle_allowed.status_code == 201, oracle_allowed.text
    assert oracle_denied.status_code == 403
    assert published_skus == [oracle_sku]
    assert oracle_bundle.status_code == 200, oracle_bundle.text
    assert queried_deal_ids.count(allowed_id) == 1
    assert denied_resource_id not in queried_deal_ids

    assert events[collection.headers["x-request-id"]].decision == "ALLOW"
    assert events[allowed.headers["x-request-id"]].decision == "ALLOW"
    assert events[draws_allowed.headers["x-request-id"]].decision == "ALLOW"
    assert events[created.headers["x-request-id"]].decision == "ALLOW"
    assert events[created.headers["x-request-id"]].response_status == 201
    assert any(
        link.resource_type == "deal"
        and link.resource_id == created.json()["id"]
        and link.action == "create_deal"
        for link in links
    )
    assert any(
        link.request_id == file_download.headers["x-request-id"]
        and link.resource_type == "facility_file"
        and link.resource_id == facility_file_id
        and link.action == "read"
        for link in links
    )
    assert events[quote_allowed.headers["x-request-id"]].decision == "ALLOW"
    quote_denied_request_id = quote_denied.headers["x-request-id"]
    assert events[quote_denied_request_id].decision == "DENY"
    assert events[quote_denied_request_id].response_status == 404
    assert attempts[quote_denied_request_id].decision == "ALLOW"
    assert not any(link.request_id == quote_denied_request_id for link in links)
    oracle_allowed_id = oracle_allowed.headers["x-request-id"]
    oracle_denied_id = oracle_denied.headers["x-request-id"]
    assert events[oracle_allowed_id].decision == "ALLOW"
    assert events[oracle_allowed_id].response_status == 201
    assert any(
        link.request_id == oracle_allowed_id
        and link.resource_type == "oracle_index"
        and link.resource_id == f"rental_dscr/{oracle_sku}"
        for link in links
    )
    assert events[oracle_denied_id].decision == "DENY"
    assert events[oracle_denied_id].response_status == 403
    assert attempts[oracle_denied_id].decision == "ALLOW"
    oracle_bundle_id = oracle_bundle.headers["x-request-id"]
    assert events[oracle_bundle_id].decision == "ALLOW"
    assert any(
        link.request_id == oracle_bundle_id
        and link.resource_type == "oracle_index"
        and link.resource_id == f"rental_dscr/{oracle_sku}"
        and link.action == "export"
        for link in links
    )
    assert any(
        link.request_id == oracle_bundle_id
        and link.resource_type == "oracle_bundle"
        and link.resource_id == f"rental_dscr/{oracle_sku}:{oracle_bundle.json()['sha256']}"
        for link in links
    )

    denied_request_id = denied.headers["x-request-id"]
    assert events[denied_request_id].decision == "DENY"
    assert events[denied_request_id].response_status == 403
    assert attempts[denied_request_id].decision == "DENY"
    draws_denied_id = draws_denied.headers["x-request-id"]
    assert events[draws_denied_id].decision == "DENY"
    assert events[draws_denied_id].response_status == 403


def test_signed_production_assertion_drives_draw_authorization_and_servicing(
    monkeypatch, client, tmp_path
):
    from sqlalchemy import select
    from apps.api import deals, draws, facility, facility_file
    from apps.api.db import (
        AccessAuditAttempt,
        AccessAuditEvent,
        AccessAuditResourceLink,
        Session,
        engine,
    )

    existing_deals = client.get("/api/v1/deals").json()
    assert len(existing_deals) >= 2
    other_deal_id = existing_deals[0]["id"]
    private_key = _configure_identity(monkeypatch)
    create_assertion = _workspace_assertion(
        private_key,
        _claims(
            "analyst",
            resource_grants=[
                {
                    "resource_type": "workspace",
                    "resource_id": "institution-001",
                    "actions": ["create_deal"],
                }
            ],
        ),
    )
    app = FastAPI()
    app.add_middleware(WorkspaceAccess)
    app.include_router(deals.router, prefix="/api/v1")
    app.include_router(draws.router, prefix="/api/v1")
    app.include_router(facility.router, prefix="/api/v1")
    app.include_router(facility_file.router, prefix="/api/v1")
    client.portal.call(engine.dispose)
    locked_deals = []
    original_lock = facility.lock_deal

    async def observe_lock(session, deal_id):
        locked_deals.append(deal_id)
        return await original_lock(session, deal_id)

    monkeypatch.setattr(facility, "lock_deal", observe_lock)
    with TestClient(app) as scoped_client:
        created = scoped_client.post(
            "/api/v1/deals",
            headers={"X-Workspace-Assertion": create_assertion},
            json={
                "name": "ZZZZ Signed draw servicing " + secrets.token_hex(6),
                "principal": 100_000,
                "annual_revenue": 50_000,
                "tenor_months": 12,
                "rate": 0.10,
            },
        )
        deal_id = created.json()["id"] if created.status_code == 201 else ""
        draw_assertion = _workspace_assertion(
            private_key,
            _claims(
                "officer",
                resource_grants=[
                    {
                        "resource_type": "deal",
                        "resource_id": deal_id,
                        "actions": [
                            "record_facility_opening",
                            "attach_draw_evidence",
                            "create_draw",
                            "read_draws",
                            "start_independent_draw_review",
                            "record_independent_draw_review",
                            "authorize_draw",
                            "post_servicing",
                            "seal_facility_file",
                        ],
                    }
                ],
            ),
        )
        analyst_draw_assertion = _workspace_assertion(
            private_key,
            _claims(
                "analyst",
                resource_grants=[
                    {
                        "resource_type": "deal",
                        "resource_id": deal_id,
                        "actions": [
                            "attach_draw_evidence",
                            "create_draw",
                            "read_draws",
                        ],
                    }
                ],
            ),
        )
        preparer_officer_assertion = _workspace_assertion(
            private_key,
            _claims(
                "officer",
                sub="institution-member-analyst",
                resource_grants=[
                    {
                        "resource_type": "deal",
                        "resource_id": deal_id,
                        "actions": ["read_draws"],
                    }
                ],
            ),
        )
        opening = scoped_client.post(
            f"/api/v1/deals/{deal_id}/facility-opening",
            headers={"X-Workspace-Assertion": draw_assertion},
            json={
                "redraw_policy": "revolving",
                "as_of": "2020-01-01",
                "commitment_cents": 10_000,
                "outstanding_cents": 2_000,
                "external_reserved_cents": 1_000,
                "encumbered_racks": ["PRIOR"],
                "source": "Synthetic opening ledger",
            },
        )
        evidence_responses = []
        for kind, fact_date in [
            ("signed_order", "2020-03-01"),
            ("shipment", "2020-01-02"),
            ("site_schedule", "2020-02-15"),
        ]:
            evidence = {
                "kind": kind,
                "rack": "R",
                "order": "ORDER",
                "fact_date": fact_date,
                "issued_on": "2020-01-02",
                "available_on": "2020-01-02",
                "text": "synthetic source " + fact_date,
                "excerpt": fact_date,
                "title": kind,
                "issuer": "Synthetic issuer",
            }
            if kind == "signed_order":
                evidence["milestone"] = "shipment"
            evidence_responses.append(
                scoped_client.post(
                    f"/api/v1/deals/{deal_id}/draw-evidence",
                    headers={"X-Workspace-Assertion": analyst_draw_assertion},
                    json=evidence,
                )
            )
        draw_review = scoped_client.post(
            f"/api/v1/deals/{deal_id}/draws",
            headers={"X-Workspace-Assertion": analyst_draw_assertion},
            json={
                "reference": "Signed access draw " + secrets.token_hex(5),
                "as_of": "2020-02-01",
                "racks": [{"rack": "R", "order": "ORDER", "requested_cents": 5_000}],
            },
        )
        draw_id = draw_review.json()["id"] if draw_review.status_code == 201 else ""
        replay_packet_url = (
            f"/api/v1/deals/{deal_id}/draws/{draw_id}/replay-packet"
        )
        premature_packet = scoped_client.get(
            replay_packet_url,
            headers={"X-Workspace-Assertion": draw_assertion},
        )
        preparer_packet = scoped_client.get(
            replay_packet_url,
            headers={"X-Workspace-Assertion": preparer_officer_assertion},
        )
        replay_session = scoped_client.post(
            f"/api/v1/deals/{deal_id}/draws/{draw_id}/replay-session",
            headers={"X-Workspace-Assertion": draw_assertion},
        )
        rack_lines = draw_review.json()["racks"]
        replay_body = {
            "racks": [
                {
                    "rack": item["rack"],
                    "call": item["call"],
                    "rationale": "The frozen synthetic evidence supports this independent call.",
                    "required_actions": sorted(
                        check["name"] for check in item["checks"] if not check["passed"]
                    ),
                    "cited_evidence_ids": sorted(
                        {
                            evidence_id
                            for check in item["checks"]
                            for evidence_id in check.get("evidence_ids", [])
                        }
                    ),
                }
                for item in rack_lines
            ],
            "fund_cents": draw_review.json()["fund_cents"],
            "hold_cents": draw_review.json()["hold_cents"],
        }
        review_before_packet = scoped_client.post(
            f"/api/v1/deals/{deal_id}/draws/{draw_id}/independent-review",
            headers={"X-Workspace-Assertion": draw_assertion},
            json=replay_body,
        )
        replay_packet = scoped_client.get(
            replay_packet_url,
            headers={"X-Workspace-Assertion": draw_assertion},
        )
        independent_review = scoped_client.post(
            f"/api/v1/deals/{deal_id}/draws/{draw_id}/independent-review",
            headers={"X-Workspace-Assertion": draw_assertion},
            json=replay_body,
        )
        authorization_url = f"/api/v1/deals/{deal_id}/draws/{draw_id}/authorization"
        preview = scoped_client.get(
            authorization_url, headers={"X-Workspace-Assertion": draw_assertion}
        )
        authorization = scoped_client.post(
            authorization_url,
            headers={"X-Workspace-Assertion": draw_assertion},
            json={
                "preview_hash": preview.json().get("preview_hash", ""),
                "hold_all": False,
                "rationale": "Synthetic source review passed",
            },
        )
        servicing_url = f"/api/v1/deals/{deal_id}/draws/{draw_id}/servicing"
        servicing_state = scoped_client.get(
            servicing_url, headers={"X-Workspace-Assertion": draw_assertion}
        )
        posting = scoped_client.post(
            servicing_url,
            headers={"X-Workspace-Assertion": draw_assertion},
            json={
                "version": servicing_state.json().get("version", ""),
                "rack": "R",
                "action": "book",
                "amount_cents": 5_000,
                "reference": "SIGNED-ACCESS-BOOK-" + secrets.token_hex(5),
            },
        )
        denied = scoped_client.post(
            f"/api/v1/deals/{other_deal_id}/draws/{draw_id}/servicing",
            headers={"X-Workspace-Assertion": draw_assertion},
            json={
                "version": servicing_state.json().get("version", ""),
                "rack": "R",
                "action": "book",
                "amount_cents": 1,
                "reference": "DENIED-CROSS-DEAL",
            },
        )
        facility_file = scoped_client.post(
            f"/api/v1/deals/{deal_id}/facility-files",
            headers={"X-Workspace-Assertion": draw_assertion},
            json={},
        )
        file_read_assertion = _workspace_assertion(
            private_key,
            _claims(
                "officer",
                resource_grants=[
                    {
                        "resource_type": "facility_file",
                        "resource_id": facility_file.json().get("id", "missing"),
                        "actions": ["read"],
                    }
                ],
            ),
        )
        sealed_file = scoped_client.get(
            f"/api/v1/deals/{deal_id}/facility-files/{facility_file.json().get('id', 'missing')}",
            headers={"X-Workspace-Assertion": file_read_assertion},
        )

        async def read_audit():
            async with Session() as session:
                request_ids = [
                    opening.headers["x-request-id"],
                    draw_review.headers["x-request-id"],
                    authorization.headers["x-request-id"],
                    posting.headers["x-request-id"],
                    denied.headers["x-request-id"],
                ]
                events = (
                    await session.execute(
                        select(AccessAuditEvent).where(
                            AccessAuditEvent.request_id.in_(request_ids)
                        )
                    )
                ).scalars().all()
                attempts = (
                    await session.execute(
                        select(AccessAuditAttempt).where(
                            AccessAuditAttempt.request_id.in_(request_ids)
                        )
                    )
                ).scalars().all()
                links = (
                    await session.execute(
                        select(AccessAuditResourceLink).where(
                            AccessAuditResourceLink.request_id.in_(request_ids)
                        )
                    )
                ).scalars().all()
                return (
                    {row.request_id: row for row in events},
                    {row.request_id: row for row in attempts},
                    links,
                )

        events, attempts, links = scoped_client.portal.call(read_audit)
        scoped_client.portal.call(engine.dispose)

    assert created.status_code == 201, created.text
    assert opening.status_code == 201, opening.text
    assert all(
        response.status_code == 201 for response in evidence_responses
    ), [(response.status_code, response.text) for response in evidence_responses]
    assert draw_review.status_code == 201, draw_review.text
    assert premature_packet.status_code == 409, premature_packet.text
    assert preparer_packet.status_code == 409, preparer_packet.text
    assert replay_session.status_code == 201, replay_session.text
    assert review_before_packet.status_code == 409, review_before_packet.text
    assert replay_packet.status_code == 200, replay_packet.text
    assert replay_packet.json()["review_id"] == draw_id
    assert independent_review.status_code == 201, independent_review.text
    assert independent_review.json()["comparison_version"] == 5
    replay_attestation = independent_review.json()["review_attestation"]
    assert replay_attestation["signer_role"] == "credit_officer"
    assert replay_attestation["signer_subject_hash"] == hashlib.sha256(
        b"institution-member-officer"
    ).hexdigest()
    assert independent_review.json()["review_packet_sha256"]
    assert independent_review.json()["workspace_id"] == "institution-001"
    assert independent_review.json()["reviewer_role"] == "officer"
    assert facility_file.status_code == 201, facility_file.text
    assert sealed_file.status_code == 200, sealed_file.text
    from packages.reviewer.verify import verify_independent_replays

    sealed_draw = next(
        item
        for item in sealed_file.json()["record"]["draws"]
        if item["id"] == draw_id
    )
    from apps.api.security.attestation import ROLES, public_key_info
    from packages.reviewer.signing_trust import create_bundle

    replay_trust_bundle = create_bundle(
        {"keys": [public_key_info(role) for role in ROLES]}
    )
    with pytest.raises(ValueError, match="requires a signing trust bundle"):
        verify_independent_replays(sealed_draw, workspace_id="institution-001")
    assert verify_independent_replays(
        sealed_draw,
        workspace_id="institution-001",
        trust_bundle=replay_trust_bundle,
    ) == ["CRYPTOGRAPHICALLY_VALID; TRUST_BUNDLE_ACTIVE"]
    with pytest.raises(ValueError, match="workspace binding differs"):
        verify_independent_replays(
            sealed_draw,
            workspace_id="institution-002",
            trust_bundle=replay_trust_bundle,
        )
    unauthorized_role = json.loads(json.dumps(sealed_draw))
    unauthorized_role["independent_replays"][0]["data"]["reviewer_role"] = "analyst"
    with pytest.raises(ValueError, match="role is not authorized"):
        verify_independent_replays(
            unauthorized_role,
            workspace_id="institution-001",
            trust_bundle=replay_trust_bundle,
        )
    trust_bundle_bytes = json.dumps(
        replay_trust_bundle, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    trust_bundle_path = tmp_path / "replay-trust-bundle.json"
    trust_bundle_path.write_bytes(trust_bundle_bytes)
    trust_bundle_sha256 = hashlib.sha256(trust_bundle_bytes).hexdigest()
    facility_artifact_path = tmp_path / "signed-replay-facility.json"
    facility_artifact_path.write_text(
        json.dumps(sealed_file.json()), encoding="utf-8"
    )
    untrusted_result = subprocess.run(
        [sys.executable, "-m", "packages.reviewer.verify", str(facility_artifact_path)],
        capture_output=True,
        text=True,
    )
    assert untrusted_result.returncode != 0
    assert "requires a signing trust bundle" in untrusted_result.stderr
    trusted_result = subprocess.run(
        [
            sys.executable,
            "-m",
            "packages.reviewer.verify",
            str(facility_artifact_path),
            "--trust-bundle",
            str(trust_bundle_path),
            "--trust-bundle-sha256",
            trust_bundle_sha256,
        ],
        capture_output=True,
        text=True,
    )
    assert trusted_result.returncode == 0, trusted_result.stderr
    assert json.loads(trusted_result.stdout)[
        "independent_replay_attestation_statuses"
    ] == {"CRYPTOGRAPHICALLY_VALID; TRUST_BUNDLE_ACTIVE": 1}
    tampered_replay = json.loads(json.dumps(sealed_draw))
    tampered_replay["independent_replays"][0]["data"]["racks"][0][
        "rationale"
    ] += " tampered"
    with pytest.raises(ValueError, match="Attestation digest mismatch"):
        verify_independent_replays(
            tampered_replay,
            workspace_id="institution-001",
            trust_bundle=replay_trust_bundle,
        )
    tampered_view = json.loads(json.dumps(sealed_draw))
    tampered_view["evidence"][0]["text"] += " tampered after review"
    with pytest.raises(ValueError, match="Independent replay viewed packet differs"):
        verify_independent_replays(
            tampered_view,
            workspace_id="institution-001",
            trust_bundle=replay_trust_bundle,
        )
    tampered_audit = json.loads(json.dumps(sealed_draw))
    tampered_audit["independent_replays"][0]["packet_access"]["outcome"][
        "response_status"
    ] = 403
    with pytest.raises(ValueError, match="packet-access audit attribution differs"):
        verify_independent_replays(
            tampered_audit,
            workspace_id="institution-001",
            trust_bundle=replay_trust_bundle,
        )
    assert preview.status_code == 200, preview.text
    assert authorization.status_code == 200, authorization.text
    assert posting.status_code == 200, posting.text
    assert denied.status_code == 403
    assert locked_deals.count(deal_id) == 3
    assert other_deal_id not in locked_deals
    assert events[opening.headers["x-request-id"]].decision == "ALLOW"
    assert any(
        link.request_id == draw_review.headers["x-request-id"]
        and link.resource_type == "deal"
        and link.resource_id == deal_id
        and link.action == "create_draw_review"
        for link in links
    )
    assert any(
        link.request_id == authorization.headers["x-request-id"]
        and link.resource_type == "deal"
        and link.resource_id == deal_id
        and link.action == "authorize_draw"
        for link in links
    )
    assert any(
        link.request_id == posting.headers["x-request-id"]
        and link.resource_type == "deal"
        and link.resource_id == deal_id
        and link.action == "servicing_book"
        for link in links
    )
    denied_id = denied.headers["x-request-id"]
    assert events[denied_id].decision == "DENY"
    assert attempts[denied_id].decision == "DENY"


def test_workspace_scoped_creation_routes_have_an_explicit_capability():
    from apps.api.main import app

    operations = app.openapi()["paths"]["/api/v1/deals"]
    assert "post" in operations
    assert workspace_grant_requirement("/api/v1/deals", "POST") == "create_deal"


def test_signed_production_assertion_scopes_recovery_case_and_audit(
    monkeypatch, client
):
    from sqlalchemy import select
    from apps.api import deals, recovery
    from apps.api.db import (
        AccessAuditAttempt,
        AccessAuditEvent,
        AccessAuditResourceLink,
        Case,
        Session,
        engine,
    )

    available = client.get("/api/v1/deals").json()
    assert available
    deal_id = available[0]["id"]
    private_key = _configure_identity(monkeypatch)
    app = FastAPI()
    app.add_middleware(WorkspaceAccess)
    app.include_router(deals.router, prefix="/api/v1")
    app.include_router(recovery.router, prefix="/api/v1")
    client.portal.call(engine.dispose)
    inspected_cases = []
    original_find = recovery.find

    async def observe_case_read(session, model, key):
        if model is Case:
            inspected_cases.append(key)
        return await original_find(session, model, key)

    monkeypatch.setattr(recovery, "find", observe_case_read)
    with TestClient(app) as scoped_client:
        open_assertion = _workspace_assertion(
            private_key,
            _claims(
                "officer",
                resource_grants=[
                    {
                        "resource_type": "deal",
                        "resource_id": deal_id,
                        "actions": ["open_recovery"],
                    }
                ],
            ),
        )
        opened = scoped_client.post(
            f"/api/v1/recovery/{deal_id}/trigger",
            headers={"X-Workspace-Assertion": open_assertion},
            json={"trigger": "hardware_damage"},
        )
        case_id = opened.json()["case_id"] if opened.status_code == 201 else ""
        read_assertion = _workspace_assertion(
            private_key,
            _claims(
                "officer",
                resource_grants=[
                    {
                        "resource_type": "recovery_case",
                        "resource_id": case_id,
                        "actions": ["read"],
                    }
                ],
            ),
        )
        allowed = scoped_client.get(
            f"/api/v1/recovery/{case_id}",
            headers={"X-Workspace-Assertion": read_assertion},
        )
        denied = scoped_client.get(
            "/api/v1/recovery/ungranted-case",
            headers={"X-Workspace-Assertion": read_assertion},
        )

        async def read_audit_and_cleanup():
            async with Session() as session:
                request_ids = [
                    opened.headers["x-request-id"],
                    allowed.headers["x-request-id"],
                    denied.headers["x-request-id"],
                ]
                events = (
                    await session.execute(
                        select(AccessAuditEvent).where(
                            AccessAuditEvent.request_id.in_(request_ids)
                        )
                    )
                ).scalars().all()
                attempts = (
                    await session.execute(
                        select(AccessAuditAttempt).where(
                            AccessAuditAttempt.request_id.in_(request_ids)
                        )
                    )
                ).scalars().all()
                links = (
                    await session.execute(
                        select(AccessAuditResourceLink).where(
                            AccessAuditResourceLink.request_id.in_(request_ids)
                        )
                    )
                ).scalars().all()
                audit = (
                    {row.request_id: row for row in events},
                    {row.request_id: row for row in attempts},
                    links,
                )
                return audit

        events, attempts, links = scoped_client.portal.call(read_audit_and_cleanup)
        scoped_client.portal.call(engine.dispose)

    assert opened.status_code == 201, opened.text
    assert allowed.status_code == 200, allowed.text
    assert denied.status_code == 403
    assert inspected_cases == [case_id]
    assert events[opened.headers["x-request-id"]].decision == "ALLOW"
    assert any(
        link.request_id == opened.headers["x-request-id"]
        and link.resource_type == "recovery_case"
        and link.resource_id == case_id
        for link in links
    )
    assert any(
        link.request_id == allowed.headers["x-request-id"]
        and link.resource_type == "recovery_case"
        and link.resource_id == case_id
        and link.action == "read"
        for link in links
    )
    denied_id = denied.headers["x-request-id"]
    assert events[denied_id].decision == "DENY"
    assert events[denied_id].response_status == 403
    assert attempts[denied_id].decision == "DENY"


def test_signed_production_assertion_scopes_abs_pool_creation_and_read(
    monkeypatch, client
):
    from sqlalchemy import select
    from apps.api import deals, securitization
    from apps.api.db import (
        AbsPoolMembership,
        AccessAuditAttempt,
        AccessAuditEvent,
        AccessAuditResourceLink,
        Session,
        engine,
    )

    available = client.get("/api/v1/deals").json()
    assert len(available) >= 2
    member_ids = [available[0]["id"], available[1]["id"]]
    private_key = _configure_identity(monkeypatch)
    reference = "SIGNED-ABS-" + secrets.token_hex(6)
    pool_assertion = _workspace_assertion(
        private_key,
        _claims(
            "officer",
            resource_grants=[
                {
                    "resource_type": "deal",
                    "resource_id": deal_id,
                    "actions": ["include_in_abs_pool", "read_exposure"],
                }
                for deal_id in member_ids
            ],
        ),
    )
    app = FastAPI()
    app.add_middleware(WorkspaceAccess)
    app.include_router(deals.router, prefix="/api/v1")
    app.include_router(securitization.router, prefix="/api/v1")
    from apps.api import abs_trustee
    from apps.api import stress_engine

    app.include_router(abs_trustee.router, prefix="/api/v1")
    app.include_router(stress_engine.router, prefix="/api/v1")
    client.portal.call(engine.dispose)
    with TestClient(app) as scoped_client:
        created = scoped_client.post(
            "/api/v1/portfolio/abs-pools",
            headers={"X-Workspace-Assertion": pool_assertion},
            json={"reference": reference, "deal_ids": member_ids},
        )
        pool_id = created.json()["id"] if created.status_code == 201 else ""
        pool_read_assertion = _workspace_assertion(
            private_key,
            _claims(
                "settlement",
                resource_grants=[
                    {
                        "resource_type": "abs_pool",
                        "resource_id": pool_id,
                        "actions": ["read", "export"],
                    }
                ],
            ),
        )
        allowed = scoped_client.get(
            f"/api/v1/portfolio/abs-pools/{pool_id}",
            headers={"X-Workspace-Assertion": pool_read_assertion},
        )
        collection = scoped_client.get(
            "/api/v1/portfolio/abs-pools",
            headers={"X-Workspace-Assertion": pool_read_assertion},
        )
        partial_pool_assertion = _workspace_assertion(
            private_key,
            _claims(
                "analyst",
                resource_grants=[
                    {
                        "resource_type": "deal",
                        "resource_id": member_ids[0],
                        "actions": ["read_exposure"],
                    },
                    {
                        "resource_type": "abs_pool",
                        "resource_id": pool_id,
                        "actions": ["read"],
                    },
                ],
            ),
        )
        partial_stress = scoped_client.post(
            "/api/v1/portfolio/stress-test",
            headers={"X-Workspace-Assertion": partial_pool_assertion},
            json={"scenario_name": "Partial pool grant"},
        )
        package = scoped_client.get(
            f"/api/v1/portfolio/abs-pools/{pool_id}/remittances/investor-package",
            headers={"X-Workspace-Assertion": pool_read_assertion},
        )
        denied = scoped_client.get(
            "/api/v1/portfolio/abs-pools/ungranted-pool",
            headers={"X-Workspace-Assertion": pool_read_assertion},
        )

        async def read_audit():
            async with Session() as session:
                membership_deal_ids = list(
                    await session.scalars(
                        select(AbsPoolMembership.deal_id).where(
                            AbsPoolMembership.pool_id == pool_id
                        )
                    )
                )
                request_ids = [
                    created.headers["x-request-id"],
                    allowed.headers["x-request-id"],
                    package.headers["x-request-id"],
                    denied.headers["x-request-id"],
                ]
                events = (
                    await session.execute(
                        select(AccessAuditEvent).where(
                            AccessAuditEvent.request_id.in_(request_ids)
                        )
                    )
                ).scalars().all()
                attempts = (
                    await session.execute(
                        select(AccessAuditAttempt).where(
                            AccessAuditAttempt.request_id.in_(request_ids)
                        )
                    )
                ).scalars().all()
                links = (
                    await session.execute(
                        select(AccessAuditResourceLink).where(
                            AccessAuditResourceLink.request_id.in_(request_ids)
                        )
                    )
                ).scalars().all()
                return (
                    {row.request_id: row for row in events},
                    {row.request_id: row for row in attempts},
                    links,
                    membership_deal_ids,
                )

        events, attempts, links, membership_deal_ids = scoped_client.portal.call(read_audit)
        scoped_client.portal.call(engine.dispose)

    assert created.status_code == 201, created.text
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["id"] == pool_id
    assert collection.status_code == 200, collection.text
    assert [row["id"] for row in collection.json()] == [pool_id]
    assert sorted(membership_deal_ids) == sorted(member_ids)
    assert partial_stress.status_code == 200, partial_stress.text
    assert [row["deal_id"] for row in partial_stress.json()["facilities"]] == [
        member_ids[0]
    ]
    assert partial_stress.json()["abs_pools"] == []
    assert package.status_code == 200, package.text
    assert denied.status_code == 403
    create_id = created.headers["x-request-id"]
    assert events[create_id].decision == "ALLOW"
    assert events[create_id].response_status == 201
    assert any(
        link.request_id == create_id
        and link.resource_type == "abs_pool"
        and link.resource_id == pool_id
        and link.action == "create_abs_pool"
        for link in links
    )
    for deal_id in member_ids:
        assert any(
            link.request_id == create_id
            and link.resource_type == "deal"
            and link.resource_id == deal_id
            and link.action == "create_abs_pool"
            for link in links
        )
    package_id = package.headers["x-request-id"]
    assert events[package_id].decision == "ALLOW"
    assert any(
        link.request_id == package_id
        and link.resource_type == "abs_pool"
        and link.resource_id == pool_id
        and link.action == "export"
        for link in links
    )
    assert any(
        link.request_id == package_id
        and link.resource_type == "abs_investor_package"
        and link.resource_id == f"{pool_id}:{package.json()['sha256']}"
        and link.action == "export"
        for link in links
    )
    denied_id = denied.headers["x-request-id"]
    assert events[allowed.headers["x-request-id"]].decision == "ALLOW"
    assert events[denied_id].decision == "DENY"
    assert events[denied_id].response_status == 403
    assert attempts[denied_id].decision == "DENY"


@pytest.mark.parametrize(
    ("method", "path", "expected"),
    [
        ("GET", "/api/v1/deals/d-1/draws", ("deal", "d-1", "read_draws")),
        ("POST", "/api/v1/deals/d-1/draws", ("deal", "d-1", "create_draw")),
        ("POST", "/api/v1/deals/d-1/draw-evidence", ("deal", "d-1", "attach_draw_evidence")),
        ("GET", "/api/v1/deals/d-1/draws/r-1", ("deal", "d-1", "read_draws")),
        ("POST", "/api/v1/deals/d-1/draws/r-1/hold-plan", ("deal", "d-1", "create_hold_plan")),
        ("POST", "/api/v1/deals/d-1/draws/r-1/opening-release", ("deal", "d-1", "release_opening")),
        ("POST", "/api/v1/deals/d-1/draws/r-1/redecision", ("deal", "d-1", "redecide_draw")),
        ("POST", "/api/v1/deals/d-1/draws/r-1/authorization", ("deal", "d-1", "authorize_draw")),
        ("POST", "/api/v1/deals/d-1/draws/r-1/servicing", ("deal", "d-1", "post_servicing")),
        ("POST", "/api/v1/deals/d-1/servicing/repay-1/verify-receipt", ("deal", "d-1", "verify_servicing_receipt")),
        ("POST", "/api/v1/deals/d-1/collateral-remarks/rm-1/verify-rvi-receipt", ("deal", "d-1", "verify_rvi_receipt")),
        ("POST", "/api/v1/deals/d-1/facility-opening", ("deal", "d-1", "record_facility_opening")),
        ("GET", "/api/v1/deals/d-1/statements", ("deal", "d-1", "read_statements")),
        ("POST", "/api/v1/deals/d-1/statements", ("deal", "d-1", "import_statement")),
        ("POST", "/api/v1/deals/d-1/statements/s-1/disposition", ("deal", "d-1", "dispose_statement")),
        ("GET", "/api/v1/portfolio/abs-pools/p-1", ("abs_pool", "p-1", "read")),
        ("GET", "/api/v1/portfolio/abs-pools/p-1/remittances", ("abs_pool", "p-1", "read")),
        ("POST", "/api/v1/portfolio/abs-pools/p-1/remittances/verify", ("abs_pool", "p-1", "verify")),
        ("POST", "/api/v1/portfolio/abs-pools/p-1/remittances/collect", ("abs_pool", "p-1", "collect")),
        ("GET", "/api/v1/portfolio/abs-pools/p-1/remittances/1/distribution-plan", ("abs_pool", "p-1", "read")),
        ("POST", "/api/v1/portfolio/abs-pools/p-1/remittances/1/distribution-plan", ("abs_pool", "p-1", "record_distribution")),
        ("GET", "/api/v1/portfolio/abs-pools/p-1/remittances/1/distribution-statements", ("abs_pool", "p-1", "read")),
        ("POST", "/api/v1/portfolio/abs-pools/p-1/remittances/1/distribution-statements", ("abs_pool", "p-1", "record_distribution_statement")),
        ("POST", "/api/v1/portfolio/abs-pools/p-1/remittances/1/distribution-plan/payment-1/verify-receipt", ("abs_pool", "p-1", "verify_distribution_receipt")),
        ("GET", "/api/v1/deals/d-1/covenants/breaches", ("deal", "d-1", "read_breaches")),
        ("POST", "/api/v1/deals/d-1/covenants/simulate-breach", ("deal", "d-1", "simulate_breach")),
        ("POST", "/api/v1/deals/d-1/covenants/breaches/b-1/cure", ("deal", "d-1", "record_cure")),
        ("POST", "/api/v1/deals/d-1/covenants/breaches/b-1/escalate-default", ("deal", "d-1", "escalate_default")),
        ("GET", "/api/v1/recovery/c-1", ("recovery_case", "c-1", "read")),
        ("POST", "/api/v1/recovery/d-1/trigger", ("deal", "d-1", "open_recovery")),
        ("POST", "/api/v1/recovery/d-1/vault", ("deal", "d-1", "provision_vault")),
        ("POST", "/api/v1/recovery/c-1/disposition", ("recovery_case", "c-1", "record_disposition")),
        ("POST", "/api/v1/recovery/c-1/approve-escrow", ("recovery_case", "c-1", "approve_escrow")),
        ("POST", "/api/v1/recovery/c-1/release/v-1", ("recovery_case", "c-1", "release_vault")),
        ("POST", "/api/v1/recovery/c-1/advance-step", ("recovery_case", "c-1", "advance_step")),
        ("GET", "/api/v1/oracle/indices/rental_dscr/H100", ("oracle_index", "rental_dscr/H100", "read")),
        ("GET", "/api/v1/oracle/indices/rental_dscr/H100/signed-bundle", ("oracle_index", "rental_dscr/H100", "export")),
        ("GET", "/api/v1/oracle/indices/resale_ltv/H100/recovery-witness/day", ("oracle_index", "resale_ltv/H100", "read_recovery_witness")),
        ("GET", "/api/v1/oracle/permission-history/" + "a" * 64, ("oracle_permission", "a" * 64, "read_history")),
        ("GET", "/api/v1/oracle/recovery-observations/o-1", ("recovery_observation", "o-1", "read")),
        ("POST", "/api/v1/oracle/recovery-observations/o-1/review", ("recovery_observation", "o-1", "review")),
        ("GET", "/api/v1/deals/d-1", ("deal", "d-1", "read_deal")),
        ("GET", "/api/v1/deals/d-1/red-flags", ("deal", "d-1", "read_red_flags")),
        ("HEAD", "/api/v1/deals/d-1/red-flags", ("deal", "d-1", "read_red_flags")),
        ("POST", "/api/v1/deals/d-1/ingest-documents", ("deal", "d-1", "ingest_documents")),
        ("POST", "/api/v1/deals/d-1/simulate-structure", ("deal", "d-1", "simulate_structure")),
        ("GET", "/api/v1/deals/d-1/collateral-remarks", ("deal", "d-1", "read_collateral_remarks")),
        ("HEAD", "/api/v1/deals/d-1/collateral-remarks", ("deal", "d-1", "read_collateral_remarks")),
        ("POST", "/api/v1/deals/d-1/collateral-remarks", ("deal", "d-1", "record_collateral_remark")),
        ("GET", "/api/v1/deals/d-1/exposure", ("deal", "d-1", "read_exposure")),
        ("POST", "/api/v1/deals/d-1/assets", ("deal", "d-1", "add_assets")),
        ("GET", "/api/v1/deals/d-1/step-in/readiness", ("deal", "d-1", "read_step_in_readiness")),
        ("POST", "/api/v1/deals/d-1/step-in/backup-operator", ("deal", "d-1", "configure_backup_operator")),
        ("POST", "/api/v1/deals/d-1/step-in/bind-policy", ("deal", "d-1", "bind_step_in_policy")),
        ("GET", "/api/v1/radar/d-1/draw-gates", ("deal", "d-1", "read_draw_gates")),
        ("HEAD", "/api/v1/radar/d-1/draw-gates", ("deal", "d-1", "read_draw_gates")),
        ("POST", "/api/v1/radar/d-1/evaluate-draw-gate", ("deal", "d-1", "evaluate_draw_gate")),
        ("GET", "/api/v1/radar/d-1/alerts", ("deal", "d-1", "read_alerts")),
        ("HEAD", "/api/v1/radar/d-1/alerts", ("deal", "d-1", "read_alerts")),
        ("GET", "/api/v1/radar/d-1/critical-path", ("deal", "d-1", "read_critical_path")),
        ("HEAD", "/api/v1/radar/d-1/critical-path", ("deal", "d-1", "read_critical_path")),
        ("POST", "/api/v1/radar/d-1/critical-path", ("deal", "d-1", "configure_critical_path")),
        ("POST", "/api/v1/radar/d-1/invoices", ("deal", "d-1", "record_invoice")),
        ("POST", "/api/v1/radar/d-1/telemetry", ("deal", "d-1", "record_telemetry")),
        ("WEBSOCKET", "/api/v1/radar/d-1/stream", ("deal", "d-1", "stream_radar")),
        ("POST", "/api/v1/portfolio/abs-pools/p-1/verify", ("abs_pool", "p-1", "verify")),
    ],
)
def test_resource_grant_inventory_binds_sensitive_lifecycle_routes(method, path, expected):
    assert _resource_grant_requirement(path, method) == expected


def test_body_resolved_resource_grant_uses_exact_recovery_case(monkeypatch):
    monkeypatch.setenv("COMPUTECREDIT_MODE", "production")
    request = SimpleNamespace(
        state=SimpleNamespace(
            resource_grants=frozenset(
                {
                    ("recovery_case", "case-1", "record_observation"),
                    ("deal", "deal-1", "read_risk_transfer_quote"),
                    ("recovery_observation", "obs-1", "settle"),
                    ("oracle_index", "resale_ltv/H100", "publish_recovery_print"),
                    ("oracle_index", "rental_dscr/H100", "publish_synthetic_print"),
                    ("oracle_permission", "a" * 64, "read_history"),
                }
            )
        )
    )
    require_resource_grant(
        request, "recovery_case", "case-1", "record_observation"
    )
    require_resource_grant(
        request, "deal", "deal-1", "read_risk_transfer_quote"
    )
    require_resource_grant(request, "recovery_observation", "obs-1", "settle")
    require_resource_grant(
        request, "oracle_index", "resale_ltv/H100", "publish_recovery_print"
    )
    require_resource_grant(
        request, "oracle_index", "rental_dscr/H100", "publish_synthetic_print"
    )
    require_resource_grant(request, "oracle_permission", "a" * 64, "read_history")
    with pytest.raises(HTTPException) as exc:
        require_resource_grant(
            request,
            "recovery_case",
            "case-2",
            "record_observation",
            hide_existence=True,
        )
    assert exc.value.status_code == 404
    assert exc.value.detail == "Resource not found"
    with pytest.raises(HTTPException) as deal_exc:
        require_resource_grant(
            request,
            "deal",
            "deal-2",
            "read_risk_transfer_quote",
            hide_existence=True,
        )
    assert deal_exc.value.status_code == 404
    assert deal_exc.value.detail == exc.value.detail


def test_collateral_remark_checks_oracle_grant_before_deal_lock(monkeypatch):
    from apps.api import collateral_lifecycle

    monkeypatch.setenv("COMPUTECREDIT_MODE", "production")
    request = SimpleNamespace(state=SimpleNamespace(resource_grants=frozenset()))
    body = collateral_lifecycle.RemarkRequest(
        reference="remark-1",
        sku="H100",
        oracle_day="2026-12-04",
        unit_count=1,
    )
    lock_attempts = []

    async def unexpected_lock(*args):
        lock_attempts.append(args)
        raise AssertionError("unauthorized oracle access reached the deal lock")

    monkeypatch.setattr(collateral_lifecycle, "lock_deal", unexpected_lock)

    with pytest.raises(HTTPException) as exc:
        asyncio.run(
            collateral_lifecycle.create_remark(
                "deal-1", body, request, s=object()
            )
        )

    assert exc.value.status_code == 404
    assert exc.value.detail == "Resource not found"
    assert lock_attempts == []


def test_recovery_observation_checks_case_grant_before_sqlite_write_lock(monkeypatch):
    from apps.api import oracle

    monkeypatch.setenv("COMPUTECREDIT_MODE", "production")
    request = SimpleNamespace(state=SimpleNamespace(resource_grants=frozenset()))
    body = oracle.RecoveryObservationInput(
        disposition_id="disposition-1",
        sku="H100",
        sale_day="2026-12-03",
        serials=["GPU-1"],
        participant="synthetic-participant-001",
        unit_proceeds_cents=100,
        buyer_independent=True,
        share_permission=True,
        evidence_reference="synthetic-sale-receipt",
        evidence_sha256="a" * 64,
        synthetic=True,
    )

    class FakeSession:
        def __init__(self):
            self.executed = []

        def get_bind(self):
            return SimpleNamespace(dialect=SimpleNamespace(name="sqlite"))

        async def scalar(self, statement):
            return "case-1"

        async def execute(self, statement):
            self.executed.append(statement)

    session = FakeSession()
    with pytest.raises(HTTPException) as exc:
        asyncio.run(oracle.record_recovery_observation(body, request, session))

    assert exc.value.status_code == 404
    assert exc.value.detail == "Resource not found"
    assert session.executed == []


def test_recovery_print_checks_grants_before_loading_observations(monkeypatch):
    from apps.api import oracle

    monkeypatch.setenv("COMPUTECREDIT_MODE", "production")
    request = SimpleNamespace(state=SimpleNamespace(resource_grants=frozenset()))
    body = oracle.RecoveryWindowInput(
        sku="H100",
        day="2026-12-02",
        observation_ids=[f"observation-{index:03d}" for index in range(10)],
    )

    class FakeSession:
        async def scalars(self, statement):
            raise AssertionError("unauthorized request loaded oracle observations")

    with pytest.raises(HTTPException) as exc:
        asyncio.run(oracle.settle_recovery_observations(body, request, FakeSession()))

    assert exc.value.status_code == 404
    assert exc.value.detail == "Resource not found"


def test_risk_transfer_quote_checks_deal_grant_before_lookup(monkeypatch):
    from apps.api import oracle

    monkeypatch.setenv("COMPUTECREDIT_MODE", "production")
    request = SimpleNamespace(state=SimpleNamespace(resource_grants=frozenset()))
    body = oracle.Quote(
        deal_id="deal-1",
        product="All-Risk EDP",
        limit=100,
        insured_value=100,
        tria=True,
    )

    class FakeSession:
        pass

    async def unexpected_find(*args):
        raise AssertionError("unauthorized request looked up the deal")

    monkeypatch.setattr(oracle, "find", unexpected_find)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(oracle.quote(body, request, FakeSession()))

    assert exc.value.status_code == 404
    assert exc.value.detail == "Resource not found"


def test_abs_pool_creation_requires_grants_for_every_deal(monkeypatch):
    from apps.api import securitization

    monkeypatch.setenv("COMPUTECREDIT_MODE", "production")

    class FakeSession:
        async def get(self, model, key):
            raise AssertionError("unauthorized pool request queried a deal")

    request = SimpleNamespace(
        state=SimpleNamespace(
            resource_grants=frozenset(
                {("deal", "deal-1", "include_in_abs_pool")}
            )
        )
    )
    body = securitization.AbsPoolRequest(
        reference="synthetic-pool",
        deal_ids=["deal-1", "deal-2"],
    )
    with pytest.raises(HTTPException) as denied:
        asyncio.run(securitization.create_pool(body, request, FakeSession()))
    assert denied.value.status_code == 404
    assert denied.value.detail == "Resource not found"


def test_abs_pool_requires_related_grants_before_building_graph(monkeypatch):
    from apps.api import securitization
    from apps.api.db import Deal, FacilityOpening

    monkeypatch.setenv("COMPUTECREDIT_MODE", "production")

    class FakeSession:
        async def get(self, model, key):
            if model is Deal:
                return SimpleNamespace(id=key, name=key, data={"principal": 100})
            if model is FacilityOpening:
                return None
            raise AssertionError(f"Unexpected lookup: {model}")

    async def fake_related_deals(_session, deal_id):
        return {deal_id, "deal-3"} if deal_id == "deal-1" else {deal_id}

    async def unexpected_exposure_graph(*args, **kwargs):
        raise AssertionError("portfolio graph built before related grants")

    monkeypatch.setattr(securitization, "related_exposure_deal_ids", fake_related_deals)
    monkeypatch.setattr(securitization, "build_exposure_graph", unexpected_exposure_graph)
    request = SimpleNamespace(
        state=SimpleNamespace(
            resource_grants=frozenset(
                {
                    ("deal", "deal-1", "include_in_abs_pool"),
                    ("deal", "deal-2", "include_in_abs_pool"),
                    ("deal", "deal-1", "read_exposure"),
                    ("deal", "deal-2", "read_exposure"),
                }
            )
        )
    )
    body = securitization.AbsPoolRequest(
        reference="synthetic-pool",
        deal_ids=["deal-1", "deal-2"],
    )
    with pytest.raises(HTTPException) as denied:
        asyncio.run(securitization.create_pool(body, request, FakeSession()))
    assert denied.value.status_code == 404
    assert denied.value.detail == "Resource not found"


def test_abs_pool_builds_graph_only_for_granted_facilities(monkeypatch):
    from apps.api import securitization
    from apps.api.db import Deal, FacilityOpening

    monkeypatch.setenv("COMPUTECREDIT_MODE", "production")

    class FakeSession:
        async def get(self, model, key):
            if model is Deal:
                return SimpleNamespace(id=key, name=key, data={"principal": 100})
            if model is FacilityOpening:
                return None
            raise AssertionError(f"Unexpected lookup: {model}")

        async def scalar(self, _statement):
            return None

        def add(self, _row):
            pass

        async def flush(self):
            pass

    async def fake_related_deals(_session, deal_id):
        return {deal_id, "deal-3"} if deal_id == "deal-1" else {deal_id}

    async def scoped_graph(_session, *, deal_ids):
        assert deal_ids == {"deal-1", "deal-2", "deal-3"}
        return {"contagion_alerts": [
            {"source_deals": ["deal-1"], "exposed_deals": ["deal-3"]}
        ]}

    monkeypatch.setattr(securitization, "related_exposure_deal_ids", fake_related_deals)
    monkeypatch.setattr(securitization, "build_exposure_graph", scoped_graph)
    grants = frozenset(
        ("deal", deal_id, action)
        for deal_id in ("deal-1", "deal-2", "deal-3")
        for action in ("include_in_abs_pool", "read_exposure")
    )
    request = SimpleNamespace(state=SimpleNamespace(resource_grants=grants))
    body = securitization.AbsPoolRequest(
        reference="synthetic-pool-scoped",
        deal_ids=["deal-1", "deal-2"],
    )
    result = asyncio.run(securitization.create_pool(body, request, FakeSession()))
    assert result["contagion_alerts"][0]["exposed_deals"] == ["deal-3"]


def test_abs_collection_requires_member_grants_before_remittance_or_cash_reads(monkeypatch):
    from apps.api import abs_trustee
    from apps.api.db import AbsPool

    monkeypatch.setenv("COMPUTECREDIT_MODE", "production")
    query_attempts = []

    class FakeSession:
        async def get(self, model, key):
            assert model is AbsPool and key == "pool-1"
            return SimpleNamespace(
                data={"members": [{"deal_id": "deal-1"}, {"deal_id": "deal-2"}]}
            )

        async def scalars(self, statement):
            query_attempts.append(statement)
            raise AssertionError("collection queried evidence before member authorization")

    async def scoped_member(_session, deal_id):
        return {deal_id}

    monkeypatch.setattr(abs_trustee, "related_exposure_deal_ids", scoped_member)

    request = SimpleNamespace(
        state=SimpleNamespace(
            resource_grants=frozenset(
                {
                    ("abs_pool", "pool-1", "collect"),
                    ("deal", "deal-1", "read_exposure"),
                }
            )
        )
    )
    body = abs_trustee.CollectRemittanceRequest(period_ref="synthetic-period")
    with pytest.raises(HTTPException) as denied:
        asyncio.run(
            abs_trustee.collect_and_post_remittance(
                "pool-1", body, request, FakeSession()
            )
        )

    assert denied.value.status_code == 404
    assert denied.value.detail == "Resource not found"
    assert query_attempts == []


def test_facility_file_seal_checks_peer_grant_before_loading_file_evidence(monkeypatch):
    from apps.api import facility_file, portfolio

    monkeypatch.setenv("COMPUTECREDIT_MODE", "production")

    class FakeSession:
        def get_bind(self):
            return SimpleNamespace(dialect=SimpleNamespace(name="sqlite"))

        async def execute(self, _statement):
            return None

        async def scalars(self, _statement):
            raise AssertionError("facility evidence loaded before peer grant")

    async def existing_deal(_session, model, deal_id):
        assert deal_id == "deal-1"
        return SimpleNamespace(id=deal_id)

    async def related_deals(_session, deal_id):
        return {deal_id, "deal-2"}

    monkeypatch.setattr(facility_file, "find", existing_deal)
    monkeypatch.setattr(portfolio, "related_exposure_deal_ids", related_deals)
    monkeypatch.setattr(
        portfolio,
        "build_exposure_graph",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("exposure graph built before peer grant")
        ),
    )
    request = SimpleNamespace(state=SimpleNamespace(resource_grants=frozenset()))
    with pytest.raises(HTTPException) as denied:
        asyncio.run(facility_file.seal("deal-1", request, FakeSession()))
    assert denied.value.status_code == 404
    assert denied.value.detail == "Resource not found"


def test_trustee_collection_checks_peer_grants_before_contagion_graph(monkeypatch):
    from apps.api import abs_trustee

    monkeypatch.setenv("COMPUTECREDIT_MODE", "production")

    class FakeSession:
        async def scalars(self, _statement):
            return []

    async def related_deals(_session, deal_id):
        return {deal_id, "deal-2"}

    async def unexpected_graph(*args, **kwargs):
        raise AssertionError("contagion graph built before peer grant")

    monkeypatch.setattr(abs_trustee, "related_exposure_deal_ids", related_deals)
    monkeypatch.setattr(abs_trustee, "build_exposure_graph", unexpected_graph)
    request = SimpleNamespace(
        state=SimpleNamespace(
            resource_grants=frozenset({("deal", "deal-1", "read_exposure")})
        )
    )
    with pytest.raises(HTTPException) as denied:
        asyncio.run(abs_trustee._collect_pool_triggers(FakeSession(), ["deal-1"], request))
    assert denied.value.status_code == 404
    assert denied.value.detail == "Resource not found"


def test_portfolio_exposure_graph_requires_each_deal_grant(monkeypatch):
    from apps.api import portfolio

    monkeypatch.setenv("COMPUTECREDIT_MODE", "production")

    class FakeSession:
        async def scalars(self, _statement):
            return ["deal-1", "deal-2"]

    request = SimpleNamespace(
        state=SimpleNamespace(
            resource_grants=frozenset({("deal", "deal-1", "read_exposure")})
        )
    )
    with pytest.raises(HTTPException) as denied:
        asyncio.run(portfolio.portfolio_exposure(request, FakeSession()))
    assert denied.value.status_code == 404
    assert denied.value.detail == "Resource not found"


def test_deal_exposure_requires_grants_for_related_facilities(monkeypatch):
    from apps.api import portfolio

    monkeypatch.setenv("COMPUTECREDIT_MODE", "production")

    async def fake_graph(_session):
        raise AssertionError("peer exposure graph built before related grants")

    async def fake_related_deals(_session, deal_id):
        assert deal_id == "deal-1"
        return {"deal-1", "deal-2"}

    async def fake_find(_session, _model, key):
        return SimpleNamespace(id=key)

    monkeypatch.setattr(portfolio, "find", fake_find)
    monkeypatch.setattr(portfolio, "related_exposure_deal_ids", fake_related_deals)
    monkeypatch.setattr(portfolio, "build_exposure_graph", fake_graph)
    request = SimpleNamespace(
        state=SimpleNamespace(
            resource_grants=frozenset({("deal", "deal-1", "read_exposure")})
        )
    )
    with pytest.raises(HTTPException) as denied:
        asyncio.run(portfolio.deal_exposure("deal-1", request, object()))
    assert denied.value.status_code == 404
    assert denied.value.detail == "Resource not found"


def test_deal_exposure_builds_only_the_preflighted_graph_scope(monkeypatch):
    from apps.api import portfolio

    monkeypatch.setenv("COMPUTECREDIT_MODE", "production")

    async def scoped_graph(_session, *, deal_ids):
        assert deal_ids == {"deal-1", "deal-2"}
        return {
            "shared_colocation_hosts": [],
            "shared_offtakers": [],
            "contagion_alerts": [],
        }

    async def related_deals(_session, deal_id):
        assert deal_id == "deal-1"
        return {"deal-1", "deal-2"}

    async def existing_deal(_session, _model, deal_id):
        return SimpleNamespace(id=deal_id)

    monkeypatch.setattr(portfolio, "build_exposure_graph", scoped_graph)
    monkeypatch.setattr(portfolio, "related_exposure_deal_ids", related_deals)
    monkeypatch.setattr(portfolio, "find", existing_deal)
    request = SimpleNamespace(
        state=SimpleNamespace(
            resource_grants=frozenset(
                {
                    ("deal", "deal-1", "read_exposure"),
                    ("deal", "deal-2", "read_exposure"),
                }
            )
        )
    )
    result = asyncio.run(portfolio.deal_exposure("deal-1", request, object()))
    assert result == {
        "deal_id": "deal-1",
        "shared_colocation_hosts": [],
        "shared_offtakers": [],
        "contagion_alerts": [],
    }


def test_deal_exposure_requires_grant_for_target_before_lookup(monkeypatch):
    from apps.api import portfolio

    monkeypatch.setenv("COMPUTECREDIT_MODE", "production")

    async def unexpected_find(*args):
        raise AssertionError("unauthorized request looked up the target deal")

    monkeypatch.setattr(portfolio, "find", unexpected_find)
    request = SimpleNamespace(state=SimpleNamespace(resource_grants=frozenset()))
    with pytest.raises(HTTPException) as denied:
        asyncio.run(portfolio.deal_exposure("deal-1", request, object()))
    assert denied.value.status_code == 404
    assert denied.value.detail == "Resource not found"


def test_risk_transfer_quote_rejects_missing_deal_grant(monkeypatch):
    from apps.api import oracle

    monkeypatch.setenv("COMPUTECREDIT_MODE", "production")

    async def fake_find(_session, _model, key):
        assert key == "deal-1"
        return SimpleNamespace(id="deal-1", name="Synthetic deal", data={})

    monkeypatch.setattr(oracle, "find", fake_find)
    request = SimpleNamespace(state=SimpleNamespace(resource_grants=frozenset()))
    body = oracle.Quote(
        deal_id="deal-1",
        product="RVI",
        limit=100,
        insured_value=120,
    )
    with pytest.raises(HTTPException) as denied:
        asyncio.run(oracle.quote(body, request, object()))
    assert denied.value.status_code == 404
    assert denied.value.detail == "Resource not found"


def test_body_resolved_resource_grants_remain_optional_outside_production(monkeypatch):
    monkeypatch.setenv("COMPUTECREDIT_MODE", "development")
    request = SimpleNamespace(state=SimpleNamespace())
    require_resource_grant(
        request, "recovery_case", "case-1", "record_observation"
    )
    require_resource_grant(
        request, "deal", "deal-1", "read_risk_transfer_quote"
    )


def test_workspace_scoped_creation_denies_before_route_dispatch(monkeypatch):
    from fastapi import Request

    from apps.api.security import access as access_module

    class DiscardAuditSession:
        @classmethod
        def begin(cls):
            return cls()

        async def get(self, _model, _key):
            return None

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        def add(self, _event):
            pass

    monkeypatch.setattr(access_module, "Session", DiscardAuditSession)
    private_key = _configure_identity(monkeypatch)
    app = FastAPI()
    app.add_middleware(WorkspaceAccess)
    dispatched = []

    @app.post("/api/v1/deals")
    def create(request: Request):
        dispatched.append(request.state.workspace_id)
        return {"workspace_id": request.state.workspace_id}

    with TestClient(app) as scoped_client:
        no_capability = scoped_client.post(
            "/api/v1/deals",
            headers={
                "X-Workspace-Assertion": _workspace_assertion(
                    private_key, _claims("analyst", resource_grants=[])
                )
            },
        )
        wrong_workspace = scoped_client.post(
            "/api/v1/deals",
            headers={
                "X-Workspace-Assertion": _workspace_assertion(
                    private_key,
                    _claims(
                        "analyst",
                        resource_grants=[
                            {
                                "resource_type": "workspace",
                                "resource_id": "institution-002",
                                "actions": ["create_deal"],
                            }
                        ],
                    ),
                )
            },
        )
        allowed = scoped_client.post(
            "/api/v1/deals",
            headers={
                "X-Workspace-Assertion": _workspace_assertion(
                    private_key,
                    _claims(
                        "analyst",
                        resource_grants=[
                            {
                                "resource_type": "workspace",
                                "resource_id": "institution-001",
                                "actions": ["create_deal"],
                            }
                        ],
                    ),
                )
            },
        )

    assert no_capability.status_code == 403
    assert wrong_workspace.status_code == 403
    assert allowed.status_code == 200
    assert allowed.json() == {"workspace_id": "institution-001"}
    assert dispatched == ["institution-001"]
