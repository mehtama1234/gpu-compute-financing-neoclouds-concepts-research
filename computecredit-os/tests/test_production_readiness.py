"""Production readiness, modularity, pooling, and observability regression tests."""
from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy.pool import NullPool

from apps.api.db import build_engine_options
from apps.api.main import API_ROUTER_MODULES, app
from apps.api.registry import DOMAIN_SLICES, domain_inventory
from apps.api.security.observability import reset_metrics_for_testing


def test_build_engine_options_dialects_and_testing():
    testing_opts = build_engine_options(
        "postgresql+asyncpg://user:pass@db/cc",
        env={"COMPUTECREDIT_TESTING": "1"},
    )
    assert testing_opts["poolclass"] is NullPool
    assert "pool_size" not in testing_opts

    sqlite_opts = build_engine_options(
        "sqlite+aiosqlite:///./computecredit.db",
        env={},
    )
    assert sqlite_opts == {"pool_pre_ping": True}

    pg_default = build_engine_options(
        "postgresql+asyncpg://user:pass@db/cc",
        env={},
    )
    assert pg_default == {
        "pool_pre_ping": True,
        "pool_size": 10,
        "max_overflow": 20,
        "pool_timeout": 30,
        "pool_recycle": 1800,
    }

    pg_custom = build_engine_options(
        "postgresql+asyncpg://user:pass@db/cc",
        env={
            "DATABASE_POOL_SIZE": "24",
            "DATABASE_MAX_OVERFLOW": "40",
            "DATABASE_POOL_TIMEOUT": "15",
            "DATABASE_POOL_RECYCLE": "900",
        },
    )
    assert pg_custom["pool_size"] == 24
    assert pg_custom["max_overflow"] == 40
    assert pg_custom["pool_timeout"] == 15
    assert pg_custom["pool_recycle"] == 900


def test_modular_domain_registry_has_no_duplicates():
    assert len(DOMAIN_SLICES) == 7
    assert len(API_ROUTER_MODULES) == 20
    assert len(set(API_ROUTER_MODULES)) == len(API_ROUTER_MODULES)
    inv = domain_inventory()
    assert sum(d["module_count"] for d in inv) == len(API_ROUTER_MODULES)


def test_observability_headers_and_health_endpoints():
    reset_metrics_for_testing()
    with TestClient(app) as client:
        r1 = client.get("/health", headers={"X-Request-ID": "req-prod-check-01"})
        assert r1.status_code == 200
        assert r1.headers["x-request-id"] == "req-prod-check-01"
        assert float(r1.headers["x-response-time-ms"]) >= 0.0

        r_bad = client.get("/health", headers={"X-Request-ID": "invalid\nheader"})
        assert r_bad.status_code == 200
        assert r_bad.headers["x-request-id"] != "invalid\nheader"

        r_metrics = client.get("/health/metrics")
        assert r_metrics.status_code == 200
        body = r_metrics.json()
        assert body["status"] == "ok"
        assert body["schema_head"]
        assert body["metrics"]["requests_total"] >= 2
        assert body["metrics"]["errors_5xx_total"] == 0

        r_mods = client.get("/health/modules")
        assert r_mods.status_code == 200
        mods = r_mods.json()
        assert mods["domain_count"] == 7
        assert mods["router_module_count"] == 20
