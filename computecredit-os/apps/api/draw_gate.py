"""Goal 3: Live telemetry & pre-RFS critical-path delayed-draw gate (immutable SHA-256 snapshots)."""

from datetime import date
from hashlib import sha256
from uuid import NAMESPACE_URL, uuid5

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .db import Deal, DrawGateSnapshot, db, utc
from .deals import find
from .draws import canonical
from .facility import identity, lock_deal
from .radar import schedule, snapshot
from .schema import RequestModel
from .security.audit import link_request_resource

router = APIRouter(prefix="/radar/{deal_id}")
BREAKEVEN_UTILIZATION_PCT = 69.79


class GateRequest(RequestModel):
    reference: str = Field(min_length=1, max_length=160)


def evaluate_draw_gate(critical_path: dict | None, monitoring: dict) -> dict:
    """Pure deterministic delayed-draw gate kernel (replayable in verify.py)."""
    reasons = []
    days_late = 0
    daily_carry_usd = 0.0
    if critical_path and critical_path.get("stages"):
        daily_carry_usd = float(critical_path.get("daily_carry", 0.0))
        if critical_path.get("late"):
            rfs = date.fromisoformat(critical_path["rfs"])
            cutoff = date.fromisoformat(critical_path["cutoff"])
            days_late = (rfs - cutoff).days
            reasons.append(
                f"Pre-RFS critical path slips {days_late} day(s) past offtake cutoff {critical_path['cutoff']} (daily carry ${daily_carry_usd:,.2f})."
            )

    util = monitoring.get("utilization")
    if util is not None and util < BREAKEVEN_UTILIZATION_PCT:
        reasons.append(
            f"Live utilization {util:.2f}% is below the {BREAKEVEN_UTILIZATION_PCT}% debt-financed breakeven cliff."
        )

    freshness = monitoring.get("telemetry_freshness")
    if isinstance(freshness, dict) and freshness.get("status") != "FRESH":
        reasons.append(
            "Telemetry cannot clear the draw gate because its freshness status is "
            f"{freshness.get('status', 'UNKNOWN')}."
        )
    if (
        monitoring.get("telemetry_observation") is not None
        and monitoring.get("telemetry_source_status") != "SOURCE_SIGNATURE_VERIFIED"
    ):
        reasons.append(
            "Telemetry cannot clear the draw gate because the source signature "
            "is not verified against the configured trust bundle."
        )

    blocker_names = {
        "Days-to-pay drift",
        "Utility arrears",
        "Quarterly LTV",
        "Debt service coverage",
        "Competing filings or serial drift",
    }
    for sig in monitoring.get("signals", []):
        if sig["name"] in blocker_names and sig["status"] == "BLOCKER":
            reasons.append(f"Radar covenant blocker: {sig['name']}.")

    return dict(
        gate_call="HOLD" if reasons else "PASS",
        reasons=reasons,
        days_late=days_late,
        daily_carry_usd=daily_carry_usd,
        utilization_pct=util,
        breakeven_utilization_pct=BREAKEVEN_UTILIZATION_PCT,
    )


@router.post("/evaluate-draw-gate", status_code=201)
async def create_gate(
    deal_id: str,
    body: GateRequest,
    request: Request,
    s: AsyncSession = Depends(db),
):
    await lock_deal(s, deal_id)
    deal = await find(s, Deal, deal_id)
    critical_path = schedule(deal.data) if "days" in deal.data else None
    monitoring = await snapshot(deal_id, s)
    decision = evaluate_draw_gate(critical_path, monitoring)

    core = dict(
        deal_id=deal_id,
        reference=body.reference,
        critical_path=critical_path,
        monitoring=monitoring,
        **decision,
    )
    digest = sha256(canonical(core)).hexdigest()
    existing = await s.scalar(
        select(DrawGateSnapshot).where(
            DrawGateSnapshot.deal_id == deal_id,
            DrawGateSnapshot.reference == body.reference,
        )
    )
    if existing:
        if existing.data.get("gate_sha256") == digest:
            link_request_resource(s, request, action="evaluate_draw_gate", resource_type="draw_gate_snapshot", resource_id=existing.id)
            link_request_resource(s, request, action="evaluate_draw_gate", resource_type="deal", resource_id=deal_id)
            return {"id": existing.id, **existing.data}
        raise HTTPException(409, "Use a distinct reference for a new draw gate snapshot")

    payload = dict(
        **core,
        gate_sha256=digest,
        recorded_by=identity(request),
        recorded_at=utc().isoformat(),
    )
    key = str(uuid5(NAMESPACE_URL, f"draw_gate/{deal_id}/{body.reference}"))
    row = DrawGateSnapshot(id=key, deal_id=deal_id, reference=body.reference, data=payload)
    s.add(row)
    await s.flush()
    link_request_resource(s, request, action="evaluate_draw_gate", resource_type="draw_gate_snapshot", resource_id=row.id)
    link_request_resource(s, request, action="evaluate_draw_gate", resource_type="deal", resource_id=deal_id)
    return {"id": row.id, **payload}


@router.get("/draw-gates")
async def list_gates(deal_id: str, s: AsyncSession = Depends(db)):
    await find(s, Deal, deal_id)
    rows = await s.scalars(
        select(DrawGateSnapshot)
        .where(DrawGateSnapshot.deal_id == deal_id)
        .order_by(DrawGateSnapshot.id)
    )
    return sorted(
        [{"id": r.id, **r.data} for r in rows],
        key=lambda x: x["recorded_at"],
        reverse=True,
    )
