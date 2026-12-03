from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from . import (
    abs_trustee,
    collateral,
    collateral_lifecycle,
    covenant_breach,
    deals,
    draw_gate,
    draws,
    holds,
    facility,
    facility_file,
    portfolio,
    reconciliation,
    oracle,
    radar,
    recovery,
    securitization,
    step_in_readiness,
    stress_engine,
)
import os
from .security import attestation
from .security.access import WorkspaceAccess
from .security.workspace import bind_database_to_workspace
from .db import Session


@asynccontextmanager
async def lifespan(_app):
    if os.getenv("COMPUTECREDIT_MODE") == "production":
        attestation.validate_signing_key_config()
        await bind_database_to_workspace(os.getenv("COMPUTECREDIT_WORKSPACE_ID", ""))
    yield


app = FastAPI(title="ComputeCredit OS", version="1.0", lifespan=lifespan)
app.add_middleware(WorkspaceAccess)
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv(
        "WEB_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000"
    ).split(","),
    allow_methods=["GET", "POST"],
    allow_headers=[
        "Content-Type",
        "Authorization",
        "X-Workspace-Assertion",
        "X-Custodian-Assertion",
    ],
    expose_headers=["X-Request-ID"],
)
for module in (
    abs_trustee,
    attestation,
    deals,
    collateral,
    collateral_lifecycle,
    covenant_breach,
    draws,
    draw_gate,
    holds,
    facility,
    facility_file,
    portfolio,
    reconciliation,
    radar,
    recovery,
    oracle,
    securitization,
    step_in_readiness,
    stress_engine,
):
    app.include_router(module.router, prefix="/api/v1")


@app.get("/health")
@app.get("/api/v1/health")
def health():
    return {"status": "ok"}


@app.get("/health/ready")
async def readiness():
    """Report readiness only when the configured application database responds."""
    try:
        async with Session() as session:
            await session.execute(text("SELECT 1"))
    except SQLAlchemyError:
        return JSONResponse(status_code=503, content={"status": "not_ready"})
    return {"status": "ok"}
