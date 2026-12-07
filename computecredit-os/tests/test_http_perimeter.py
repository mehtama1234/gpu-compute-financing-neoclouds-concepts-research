from pathlib import Path

from fastapi import FastAPI, WebSocket
from fastapi.testclient import TestClient
import pytest

from apps.api.security.http_perimeter import (
    PrincipalRateLimiter,
    RateLimitMiddleware,
    SecurityHeadersMiddleware,
)

try:
    import yaml
except ImportError:  # pragma: no cover - fallback when PyYAML is absent
    yaml = None


def _build_header_test_app() -> FastAPI:
    app = FastAPI()
    app.add_middleware(SecurityHeadersMiddleware)

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/custom-frame")
    def custom_frame():
        from fastapi.responses import JSONResponse

        return JSONResponse(
            {"status": "ok"}, headers={"X-Frame-Options": "SAMEORIGIN"}
        )

    @app.websocket("/ws")
    async def ws_endpoint(websocket: WebSocket):
        await websocket.accept()
        payload = await websocket.receive_text()
        await websocket.send_text(f"echo:{payload}")
        await websocket.close()

    return app


def test_security_headers_dev_mode_no_hsts(monkeypatch):
    monkeypatch.delenv("COMPUTECREDIT_MODE", raising=False)
    monkeypatch.delenv("ENABLE_HSTS", raising=False)
    app = _build_header_test_app()

    with TestClient(app) as client:
        resp = client.get("/health")

    assert resp.status_code == 200
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert resp.headers["x-frame-options"] == "DENY"
    assert resp.headers["referrer-policy"] == "no-referrer"
    assert (
        resp.headers["permissions-policy"]
        == "camera=(), microphone=(), geolocation=()"
    )
    assert (
        resp.headers["content-security-policy"]
        == "default-src 'none'; frame-ancestors 'none'"
    )
    assert "strict-transport-security" not in resp.headers


def test_security_headers_production_mode_enables_hsts(monkeypatch):
    monkeypatch.setenv("COMPUTECREDIT_MODE", "production")
    monkeypatch.delenv("ENABLE_HSTS", raising=False)
    app = _build_header_test_app()

    with TestClient(app) as client:
        resp = client.get("/health")

    assert resp.status_code == 200
    assert (
        resp.headers["strict-transport-security"]
        == "max-age=63072000; includeSubDomains"
    )


def test_security_headers_enable_hsts_flag(monkeypatch):
    monkeypatch.setenv("COMPUTECREDIT_MODE", "demo")
    monkeypatch.setenv("ENABLE_HSTS", "1")
    app = _build_header_test_app()

    with TestClient(app) as client:
        resp = client.get("/health")

    assert resp.status_code == 200
    assert (
        resp.headers["strict-transport-security"]
        == "max-age=63072000; includeSubDomains"
    )


def test_security_headers_preserves_existing_header(monkeypatch):
    monkeypatch.delenv("COMPUTECREDIT_MODE", raising=False)
    monkeypatch.delenv("ENABLE_HSTS", raising=False)
    app = _build_header_test_app()

    with TestClient(app) as client:
        resp = client.get("/custom-frame")

    assert resp.status_code == 200
    assert resp.headers["x-frame-options"] == "SAMEORIGIN"
    assert resp.headers["x-content-type-options"] == "nosniff"


def test_security_headers_websocket_passthrough(monkeypatch):
    monkeypatch.setenv("COMPUTECREDIT_MODE", "production")
    app = _build_header_test_app()

    with TestClient(app) as client:
        with client.websocket_connect("/ws") as ws:
            ws.send_text("ping")
            assert ws.receive_text() == "echo:ping"


def test_principal_rate_limiter_window_and_reset():
    limiter = PrincipalRateLimiter(max_requests=3, window_seconds=10, max_buckets=100)

    assert limiter.check("POST:ws1:alice", now=100.0) == (True, 0)
    assert limiter.check("POST:ws1:alice", now=101.0) == (True, 0)
    assert limiter.check("POST:ws1:alice", now=102.0) == (True, 0)

    allowed, retry_after = limiter.check("POST:ws1:alice", now=103.0)
    assert allowed is False
    assert retry_after == 7

    # After the first request at t=100.0 expires at t=110.0, a new request is allowed.
    assert limiter.check("POST:ws1:alice", now=110.0) == (True, 0)


def test_principal_rate_limiter_enforces_max_buckets():
    limiter = PrincipalRateLimiter(max_requests=2, window_seconds=60, max_buckets=3)

    for idx in range(10):
        allowed, retry_after = limiter.check(f"POST:ws:actor-{idx}", now=100.0 + idx)
        assert allowed is True
        assert retry_after == 0
        assert limiter.bucket_count <= 3

    assert limiter.bucket_count == 3


def test_rate_limit_middleware_throttles_post_and_allows_get_health():
    now = [1000.0]
    app = FastAPI()
    app.add_middleware(
        RateLimitMiddleware,
        max_requests=2,
        window_seconds=30,
        clock=lambda: now[0],
    )
    app.add_middleware(SecurityHeadersMiddleware)

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.post("/submit")
    def submit():
        return {"ok": True}

    with TestClient(app) as client:
        # GET /health is never throttled even beyond max_requests
        for _ in range(5):
            r = client.get("/health")
            assert r.status_code == 200

        headers = {"X-Actor": "officer-1", "X-Workspace-ID": "ws-alpha"}
        assert client.post("/submit", headers=headers).status_code == 200
        assert client.post("/submit", headers=headers).status_code == 200

        blocked = client.post("/submit", headers=headers)
        assert blocked.status_code == 429
        assert blocked.json() == {"detail": "Rate limit exceeded"}
        assert int(blocked.headers["retry-after"]) >= 1
        assert blocked.headers["x-content-type-options"] == "nosniff"

        # Different principal is isolated
        other = client.post(
            "/submit", headers={"X-Actor": "officer-2", "X-Workspace-ID": "ws-alpha"}
        )
        assert other.status_code == 200

        # Window expires -> principal can submit again
        now[0] += 31.0
        assert client.post("/submit", headers=headers).status_code == 200


def test_rate_limit_middleware_disabled_by_default(monkeypatch):
    monkeypatch.delenv("COMPUTECREDIT_RATE_LIMIT_MAX", raising=False)
    app = FastAPI()
    app.add_middleware(RateLimitMiddleware)

    @app.post("/submit")
    def submit():
        return {"ok": True}

    with TestClient(app) as client:
        for _ in range(10):
            assert client.post("/submit").status_code == 200


def test_prod_compose_profile_hardening():
    compose_path = Path(__file__).resolve().parents[1] / "docker-compose.prod.yml"
    raw_text = compose_path.read_text(encoding="utf-8")

    # Zero private signing key env vars anywhere in the prod compose manifest.
    assert "ATTESTATION_PRIVATE_KEY" not in raw_text

    if yaml is not None:
        doc = yaml.safe_load(raw_text)
        services = doc["services"]
        api = services["api"]
        web = services["web"]

        for svc in (api, web):
            assert svc["read_only"] is True
            assert "/tmp" in svc["tmpfs"]
            assert "no-new-privileges:true" in svc["security_opt"]
            assert "ALL" in svc["cap_drop"]

        api_env = api["environment"]
        assert api_env["COMPUTECREDIT_MODE"] == "production"
        assert str(api_env["COMPUTECREDIT_RATE_LIMIT_MAX"]) == "120"
        assert str(api_env["ENABLE_HSTS"]) == "1"

        required_vars = (
            "APPLICATION_DATABASE_URL",
            "MIGRATION_DATABASE_URL",
            "COMPUTECREDIT_WORKSPACE_ID",
            "IDENTITY_ASSERTION_ISSUER",
            "IDENTITY_ASSERTION_PUBLIC_KEYS",
            "ATTESTATION_KMS_KEY_ID_CREDIT_OFFICER",
            "ATTESTATION_KMS_KEY_ID_COLLATERAL_AGENT",
            "ATTESTATION_KMS_KEY_ID_TRUSTEE",
            "KMS_KEY_ID",
            "WEB_ORIGINS",
        )
        for var in required_vars:
            assert var in api_env
            assert ":?" in str(api_env[var])

        health_test = " ".join(api["healthcheck"]["test"])
        assert "http://127.0.0.1:8000/health/ready" in health_test

        web_build_args = web["build"]["args"]
        assert ":?" in str(web_build_args["NEXT_PUBLIC_API_URL"])
    else:  # pragma: no cover - fallback without PyYAML
        assert "read_only: true" in raw_text
        assert "no-new-privileges:true" in raw_text
        assert "- ALL" in raw_text
        assert "COMPUTECREDIT_MODE: production" in raw_text
        assert "http://127.0.0.1:8000/health/ready" in raw_text
