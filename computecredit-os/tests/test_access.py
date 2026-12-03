import hashlib
import json
import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from apps.api.security.access import WorkspaceAccess, roles_for_write


def test_production_access(monkeypatch):
    monkeypatch.setenv("COMPUTECREDIT_MODE", "production")
    monkeypatch.setenv("WORKSPACE_TOKEN_HASHES", "{}")
    with pytest.raises(RuntimeError):
        WorkspaceAccess(None)
    hashes = {
        hashlib.sha256(s.encode()).hexdigest(): {
            "role": s,
            "subject": f"institution-member-{s}",
        }
        for s in ["reader", "analyst", "settlement", "officer", "admin"]
    }
    monkeypatch.setenv("WORKSPACE_TOKEN_HASHES", json.dumps(hashes))
    monkeypatch.delenv("CUSTODIANS", raising=False)
    monkeypatch.setenv("CUSTODIAN_ASSERTION_ISSUER", "https://identity.example.test")
    monkeypatch.setenv("COMPUTECREDIT_WORKSPACE_ID", "institution-001")
    monkeypatch.setenv(
        "CUSTODIAN_ASSERTION_PUBLIC_KEYS",
        json.dumps({"gateway-2026": bytes(range(32)).hex()}),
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

    @app.post("/api/v1/oracle/ticks")
    def ticks():
        return {"ok": True}

    @app.post("/api/v1/deals/test/statements")
    @app.post("/api/v1/deals/test/statements/id/disposition")
    @app.post("/api/v1/deals/test/draws/review/hold-plan")
    @app.post("/api/v1/deals/test/draws/review/opening-release")
    @app.post("/api/v1/deals/test/draws/review/redecision")
    @app.post("/api/v1/deals/test/facility-files")
    @app.post("/api/v1/deals/test/draws/review/servicing")
    @app.post("/api/v1/deals/test/draws/review/authorization")
    @app.post("/api/v1/deals/test/facility-opening")
    def record():
        return {"ok": True}

    with TestClient(app) as c:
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
            for role in [member["role"] for member in hashes.values()]:
                expected = 200 if role in {"officer", "admin"} else 403
                assert (
                    c.post(
                        "/api/v1/deals/test/" + endpoint,
                        headers={"X-Workspace-Token": role},
                    ).status_code
                    == expected
                )
        assert c.get("/deals").status_code == 401
        assert (
            c.get("/deals", headers={"X-Workspace-Token": "reader"}).status_code == 200
        )
        assert c.get("/identity", headers={"X-Workspace-Token": "officer"}).json() == {
            "actor": "institution-member-officer",
            "role": "officer",
            "workspace_id": "institution-001",
        }
        assert (
            c.post(
                "/api/v1/oracle/ticks", headers={"X-Workspace-Token": "analyst"}
            ).status_code
            == 403
        )
        assert (
            c.post(
                "/api/v1/oracle/ticks", headers={"X-Workspace-Token": "settlement"}
            ).status_code
            == 200
        )


@pytest.mark.parametrize(
    "members",
    [
        {"a" * 64: "officer"},
        {"a" * 64: {"role": "officer"}},
        {"a" * 64: {"role": "root", "subject": "member-1"}},
        {"g" * 64: {"role": "officer", "subject": "member-1"}},
        {"a" * 64: {"role": "officer", "subject": " "}},
    ],
)
def test_production_rejects_tokens_without_stable_subjects(monkeypatch, members):
    monkeypatch.setenv("COMPUTECREDIT_MODE", "production")
    monkeypatch.setenv("WORKSPACE_TOKEN_HASHES", json.dumps(members))
    monkeypatch.setenv("CUSTODIAN_ASSERTION_ISSUER", "https://identity.example.test")
    monkeypatch.setenv("COMPUTECREDIT_WORKSPACE_ID", "institution-001")
    monkeypatch.setenv(
        "CUSTODIAN_ASSERTION_PUBLIC_KEYS",
        json.dumps({"gateway-2026": bytes(range(32)).hex()}),
    )
    with pytest.raises(RuntimeError, match="stable subjects"):
        WorkspaceAccess(None)


def test_every_post_route_has_an_explicit_write_policy():
    from apps.api.main import app

    for path, operations in app.openapi()["paths"].items():
        if "post" in operations:
            assert roles_for_write(path) is not None, path
    assert roles_for_write("/api/v1/unregistered/write") is None
