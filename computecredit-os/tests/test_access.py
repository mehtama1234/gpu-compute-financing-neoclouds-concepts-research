import hashlib
import json
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from apps.api.security.access import WorkspaceAccess


def test_production_access(monkeypatch):
    monkeypatch.setenv("COMPUTECREDIT_MODE", "production")
    monkeypatch.setenv("WORKSPACE_TOKEN_HASHES", "{}")
    with pytest.raises(RuntimeError):
        WorkspaceAccess(None)
    hashes = {
        hashlib.sha256(s.encode()).hexdigest(): s
        for s in ["reader", "analyst", "settlement"]
    }
    monkeypatch.setenv("WORKSPACE_TOKEN_HASHES", json.dumps(hashes))
    app = FastAPI()
    app.add_middleware(WorkspaceAccess)

    @app.get("/deals")
    def deals():
        return []

    @app.post("/api/v1/oracle/ticks")
    def ticks():
        return {"ok": True}

    with TestClient(app) as c:
        assert c.get("/deals").status_code == 401
        assert (
            c.get("/deals", headers={"X-Workspace-Token": "reader"}).status_code == 200
        )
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
