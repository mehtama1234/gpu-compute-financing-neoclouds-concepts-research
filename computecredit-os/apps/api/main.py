from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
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

app = FastAPI(title="ComputeCredit OS", version="1.0")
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
