"""Read-only Wave 2 Institutional Tabletop & Replay Simulator API routes."""
from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, Field

from packages.quant_kernel.wave2_tabletop import (
    PRESETS,
    ScenarioId,
    run_tabletop_rehearsal,
)

router = APIRouter(prefix="/tabletop", tags=["tabletop"])


class TabletopRehearsalRequest(BaseModel):
    scenario_id: ScenarioId
    params: dict[str, int] = Field(default_factory=dict)


@router.get("/presets")
def get_tabletop_presets():
    """Return the four Wave 2 institutional tabletop & replay preset definitions."""
    return {
        "format": "computecredit-tabletop-presets/1",
        "evidence_class": "SYNTHETIC_TABLETOP_REHEARSAL",
        "presets": list(PRESETS.values()),
    }


@router.post("/rehearse")
def post_tabletop_rehearsal(payload: TabletopRehearsalRequest):
    """Run a deterministic integer-cent tabletop rehearsal and return a SHA-256-sealed packet."""
    return run_tabletop_rehearsal(payload.scenario_id, payload.params)
