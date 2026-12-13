import os
from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from .registry import API_ROUTER_MODULES, domain_inventory
from .security import attestation
from .security.access import WorkspaceAccess
from .security.http_perimeter import RateLimitMiddleware, SecurityHeadersMiddleware
from .security.observability import ObservabilityMiddleware, get_metrics_snapshot
from .security.workspace import (
    bind_database_to_workspace,
    validate_production_database_role,
)
from .db import Session


@lru_cache(maxsize=1)
def schema_head():
    app_root = Path(__file__).resolve().parents[2]
    config = Config(str(app_root / "alembic.ini"))
    config.set_main_option("script_location", str(app_root / "migrations"))
    return ScriptDirectory.from_config(config).get_current_head()


@asynccontextmanager
async def lifespan(_app):
    if os.getenv("COMPUTECREDIT_MODE") == "production":
        attestation.validate_signing_key_config()
        await validate_production_database_role()
        await bind_database_to_workspace(os.getenv("COMPUTECREDIT_WORKSPACE_ID", ""))
    yield


app = FastAPI(title="ComputeCredit OS", version="1.0", lifespan=lifespan)
app.add_middleware(RateLimitMiddleware)
app.add_middleware(WorkspaceAccess)
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(ObservabilityMiddleware)
allowed_headers = [
    "Content-Type",
    "Authorization",
    "X-Workspace-Assertion",
    "X-Custodian-Assertion",
    "Idempotency-Key",
]
if (
    os.getenv("COMPUTECREDIT_TESTING") == "1"
    and os.getenv("COMPUTECREDIT_MODE") != "production"
):
    allowed_headers.append("X-Test-Actor")
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv(
        "WEB_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000"
    ).split(","),
    allow_methods=["GET", "POST"],
    allow_headers=allowed_headers,
    expose_headers=["X-Request-ID", "X-Original-Request-ID", "X-Response-Time-Ms"],
)
for module in API_ROUTER_MODULES:
    app.include_router(module.router, prefix="/api/v1")


@app.get("/health")
@app.get("/api/v1/health")
def health():
    return {"status": "ok"}


@app.get("/health/ready")
async def readiness():
    """Report readiness only when the DB is reachable and at the app schema head."""
    try:
        async with Session() as session:
            revision = await session.scalar(
                text("SELECT version_num FROM alembic_version")
            )
    except SQLAlchemyError:
        return JSONResponse(status_code=503, content={"status": "not_ready"})
    if revision != schema_head():
        return JSONResponse(status_code=503, content={"status": "not_ready"})
    return {"status": "ok"}


@app.get("/health/metrics")
def health_metrics():
    """Non-sensitive operational telemetry for production monitoring."""
    return {
        "status": "ok",
        "schema_head": schema_head(),
        "metrics": get_metrics_snapshot(),
    }


@app.get("/health/modules")
def health_modules():
    """Bounded domain module inventory for ComputeCredit OS."""
    domains = domain_inventory()
    return {
        "status": "ok",
        "domain_count": len(domains),
        "router_module_count": len(API_ROUTER_MODULES),
        "domains": domains,
    }
