"""Real-Time Telemetry & Covenant Breach Simulator + Automated Cure / Default Recovery Workflow."""

from datetime import timedelta
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .db import AbsPool, Case, Deal, Event, Telemetry, db, utc
from .deals import find
from .schema import RequestModel

router = APIRouter(prefix="/deals/{deal_id}/covenants")

UTILIZATION_CLIFF_PCT = 69.79
DSCR_FLOOR = 1.0


class SimulateBreachRequest(RequestModel):
    reference: str = Field(min_length=1, max_length=160)
    utilization_pct: float = Field(ge=0, le=100)
    dscr: float = Field(ge=0)
    ltv_pct: float = Field(ge=0, le=500)
    ltv_limit_pct: float = Field(gt=0, le=200, default=75.0)
    lessee_revenue_shortfall_cents: int = Field(strict=True, ge=0, default=0)
    cure_window_days: int = Field(ge=1, le=90, default=15)


class CurePaymentRequest(RequestModel):
    cure_payment_cents: int = Field(strict=True, gt=0)
    evidence: str = Field(min_length=1, max_length=1000)


class EscalateDefaultRequest(RequestModel):
    trigger: Literal["borrower_default", "offtaker_default"] = "borrower_default"
    gross_remarketing_proceeds_cents: int = Field(strict=True, ge=0)
    remarketing_fee_bps: int = Field(ge=0, le=2000, default=300)
    colo_cure_cents: int = Field(strict=True, ge=0, default=0)
    rvi_payout_cents: int = Field(strict=True, ge=0, default=0)
    rationale: str = Field(min_length=1, max_length=2000)


def _evaluate_triggers(body: SimulateBreachRequest) -> list[dict]:
    triggers: list[dict] = []
    if body.utilization_pct < UTILIZATION_CLIFF_PCT:
        triggers.append(
            {
                "code": "UTILIZATION_CLIFF",
                "metric": "utilization_pct",
                "observed": body.utilization_pct,
                "threshold": UTILIZATION_CLIFF_PCT,
                "detail": (
                    f"Cluster utilization {body.utilization_pct:.2f}% fell below "
                    f"breakeven cliff {UTILIZATION_CLIFF_PCT:.2f}%"
                ),
            }
        )
    if body.dscr <= DSCR_FLOOR:
        triggers.append(
            {
                "code": "DSCR_FLOOR",
                "metric": "dscr",
                "observed": body.dscr,
                "threshold": DSCR_FLOOR,
                "detail": f"DSCR {body.dscr:.2f}x breached floor <= {DSCR_FLOOR:.2f}x",
            }
        )
    if body.ltv_pct > body.ltv_limit_pct:
        triggers.append(
            {
                "code": "LTV_CEILING",
                "metric": "ltv_pct",
                "observed": body.ltv_pct,
                "threshold": body.ltv_limit_pct,
                "detail": (
                    f"LTV {body.ltv_pct:.2f}% exceeded ceiling "
                    f"{body.ltv_limit_pct:.2f}%"
                ),
            }
        )
    if body.lessee_revenue_shortfall_cents > 0:
        triggers.append(
            {
                "code": "LESSEE_REVENUE_SHORTFALL",
                "metric": "lessee_revenue_shortfall_cents",
                "observed": body.lessee_revenue_shortfall_cents,
                "threshold": 0,
                "detail": (
                    f"Lessee revenue shortfall of "
                    f"{body.lessee_revenue_shortfall_cents} cents recorded"
                ),
            }
        )
    return triggers


def _pool_contains_deal(pool_data: dict, deal_id: str) -> bool:
    if deal_id in pool_data.get("deal_ids", []):
        return True
    for member in pool_data.get("members", []):
        if isinstance(member, dict) and member.get("deal_id") == deal_id:
            return True
    return False


def _extract_tranche_principals(pool_data: dict) -> tuple[int, int, int]:
    """Return (equity_cents, mezzanine_cents, super_senior_cents) for an ABS pool."""
    tranches = pool_data.get("tranches")
    if isinstance(tranches, list) and tranches:
        by_name = {
            t.get("name"): int(t.get("principal_cents", 0))
            for t in tranches
            if isinstance(t, dict)
        }
        return (
            by_name.get("Equity", 0),
            by_name.get("Mezzanine", 0),
            by_name.get("Super-Senior", 0),
        )

    total_pool_cents = int(pool_data.get("total_pool_cents", 0))
    super_senior_pct = float(pool_data.get("super_senior_pct", 25.0))
    mezzanine_pct = float(pool_data.get("mezzanine_pct", 55.0))
    super_senior_cents = int(round(total_pool_cents * super_senior_pct / 100.0))
    mezzanine_cents = int(round(total_pool_cents * mezzanine_pct / 100.0))
    equity_cents = max(0, total_pool_cents - super_senior_cents - mezzanine_cents)
    return equity_cents, mezzanine_cents, super_senior_cents


def _propagate_loss_to_abs_pool(pool: AbsPool, facility_loss_cents: int) -> dict:
    """Apply facility loss bottom-up through Equity -> Mezzanine -> Super-Senior tranches."""
    equity_cents, mezzanine_cents, super_senior_cents = _extract_tranche_principals(
        pool.data
    )
    total_pool_cents = equity_cents + mezzanine_cents + super_senior_cents

    rem = max(0, facility_loss_cents)
    equity_loss = min(equity_cents, rem)
    rem -= equity_loss
    mezz_loss = min(mezzanine_cents, rem)
    rem -= mezz_loss
    senior_loss = min(super_senior_cents, rem)
    total_absorbed_cents = equity_loss + mezz_loss + senior_loss

    tranche_rows = [
        (
            "Equity",
            equity_cents,
            equity_loss,
        ),
        (
            "Mezzanine",
            mezzanine_cents,
            mezz_loss,
        ),
        (
            "Super-Senior",
            super_senior_cents,
            senior_loss,
        ),
    ]
    return {
        "pool_id": pool.id,
        "pool_reference": pool.reference,
        "total_pool_cents": total_pool_cents,
        "facility_loss_cents": facility_loss_cents,
        "total_absorbed_cents": total_absorbed_cents,
        "tranches": [
            {
                "name": name,
                "principal_cents": principal,
                "loss_cents": loss,
                "remaining_principal_cents": principal - loss,
                "loss_pct": round((loss / principal) * 100.0, 2)
                if principal > 0
                else 0.0,
            }
            for name, principal, loss in tranche_rows
        ],
    }


def _find_breach(deal: Deal, breach_id: str) -> tuple[list[dict], int, dict]:
    breaches = list(deal.data.get("covenant_breaches", []))
    for idx, entry in enumerate(breaches):
        if entry.get("id") == breach_id:
            return breaches, idx, entry
    raise HTTPException(404, "Covenant breach notice not found")


@router.post("/simulate-breach", status_code=201)
async def simulate_breach(
    deal_id: str,
    body: SimulateBreachRequest,
    request: Request,
    s: AsyncSession = Depends(db),
):
    deal = await find(s, Deal, deal_id)
    existing_breaches = list(deal.data.get("covenant_breaches", []))
    if any(b.get("reference") == body.reference for b in existing_breaches):
        raise HTTPException(409, "Covenant breach reference already exists for this deal")

    telemetry = Telemetry(
        deal_id=deal_id,
        utilization=body.utilization_pct,
        data={
            "reference": body.reference,
            "dscr": body.dscr,
            "ltv": body.ltv_pct,
            "limit": body.ltv_limit_pct,
            "ltv_pct": body.ltv_pct,
            "ltv_limit_pct": body.ltv_limit_pct,
            "lessee_revenue_shortfall_cents": body.lessee_revenue_shortfall_cents,
            "source": "covenant_breach_simulator",
        },
    )
    s.add(telemetry)
    await s.flush()
    from .security.audit import link_request_resource

    link_request_resource(
        s,
        request,
        action="simulate_breach",
        resource_type="deal",
        resource_id=deal_id,
    )
    link_request_resource(
        s,
        request,
        action="simulate_breach",
        resource_type="telemetry",
        resource_id=telemetry.id,
    )

    triggers = _evaluate_triggers(body)
    if not triggers:
        return {
            "deal_id": deal_id,
            "reference": body.reference,
            "telemetry_id": telemetry.id,
            "status": "COMPLIANT",
            "breached": False,
            "triggers": [],
            "cure_shortfall_cents": 0,
            "remaining_shortfall_cents": 0,
        }

    principal_cents = int(round(deal.data.get("principal", 0) * 100))
    excess_ltv_cents = (
        int(
            round(
                principal_cents
                * (body.ltv_pct - body.ltv_limit_pct)
                / body.ltv_pct
            )
        )
        if body.ltv_pct > body.ltv_limit_pct
        else 0
    )
    cure_shortfall_cents = max(
        0, body.lessee_revenue_shortfall_cents + excess_ltv_cents
    )

    now = utc()
    breach = {
        "id": str(uuid4()),
        "deal_id": deal_id,
        "reference": body.reference,
        "source_status": "SYNTHETIC_SIMULATION",
        "telemetry_id": telemetry.id,
        "breached": True,
        "opened_at": now.isoformat(),
        "cure_deadline": (now + timedelta(days=body.cure_window_days)).isoformat(),
        "cure_window_days": body.cure_window_days,
        "status": "CURE_WINDOW_OPEN",
        "triggers": triggers,
        "telemetry_snapshot": {
            "utilization_pct": body.utilization_pct,
            "dscr": body.dscr,
            "ltv_pct": body.ltv_pct,
            "ltv_limit_pct": body.ltv_limit_pct,
            "lessee_revenue_shortfall_cents": body.lessee_revenue_shortfall_cents,
        },
        "excess_ltv_cents": excess_ltv_cents,
        "lessee_revenue_shortfall_cents": body.lessee_revenue_shortfall_cents,
        "cure_shortfall_cents": cure_shortfall_cents,
        "cured_amount_cents": 0,
        "remaining_shortfall_cents": cure_shortfall_cents,
        "cure_payments": [],
        "recovery_case_id": None,
        "recovery_waterfall": None,
    }
    deal.data = {**deal.data, "covenant_breaches": [*existing_breaches, breach]}
    link_request_resource(
        s,
        request,
        action="simulate_breach",
        resource_type="covenant_breach",
        resource_id=breach["id"],
    )
    return breach


@router.get("/breaches")
async def list_breaches(deal_id: str, s: AsyncSession = Depends(db)):
    deal = await find(s, Deal, deal_id)
    breaches = list(deal.data.get("covenant_breaches", []))
    return list(reversed(breaches))


@router.post("/breaches/{breach_id}/cure")
async def record_cure_payment(
    deal_id: str,
    breach_id: str,
    body: CurePaymentRequest,
    request: Request,
    s: AsyncSession = Depends(db),
):
    deal = await find(s, Deal, deal_id)
    breaches, idx, breach = _find_breach(deal, breach_id)
    if breach.get("status") in {"CURED", "ESCALATED_TO_DEFAULT"}:
        raise HTTPException(
            409, f"Breach is already closed with status {breach['status']}"
        )

    cured_amount_cents = int(breach["cured_amount_cents"]) + body.cure_payment_cents
    remaining_shortfall_cents = max(
        0, int(breach["cure_shortfall_cents"]) - cured_amount_cents
    )
    now = utc().isoformat()
    payment_entry = {
        "recorded_at": now,
        "cure_payment_cents": body.cure_payment_cents,
        "evidence": body.evidence,
        "source_status": breach.get("source_status", "UNVERIFIED_LEGACY_SOURCE"),
        "remaining_shortfall_cents_after": remaining_shortfall_cents,
    }
    updated = {
        **breach,
        "cured_amount_cents": cured_amount_cents,
        "remaining_shortfall_cents": remaining_shortfall_cents,
        "cure_payments": [*breach.get("cure_payments", []), payment_entry],
        "status": "CURED" if remaining_shortfall_cents == 0 else breach["status"],
    }
    if remaining_shortfall_cents == 0:
        updated["cured_at"] = now

    breaches[idx] = updated
    deal.data = {**deal.data, "covenant_breaches": breaches}
    from .security.audit import link_request_resource

    link_request_resource(
        s,
        request,
        action="record_cure",
        resource_type="deal",
        resource_id=deal_id,
    )
    link_request_resource(
        s,
        request,
        action="record_cure",
        resource_type="covenant_breach",
        resource_id=breach_id,
    )
    return updated


@router.post("/breaches/{breach_id}/escalate-default", status_code=201)
async def escalate_default(
    deal_id: str,
    breach_id: str,
    body: EscalateDefaultRequest,
    request: Request,
    s: AsyncSession = Depends(db),
):
    deal = await find(s, Deal, deal_id)
    breaches, idx, breach = _find_breach(deal, breach_id)
    if breach.get("status") in {"CURED", "ESCALATED_TO_DEFAULT"}:
        raise HTTPException(
            409, f"Breach is already closed with status {breach['status']}"
        )

    pools = list(await s.scalars(select(AbsPool).order_by(AbsPool.reference)))
    related_pools = [pool for pool in pools if _pool_contains_deal(pool.data, deal_id)]
    from .security.access import require_resource_grant

    for pool in related_pools:
        require_resource_grant(
            request, "abs_pool", pool.id, "read", hide_existence=True
        )

    case = Case(
        deal_id=deal_id,
        trigger=body.trigger,
        data={
            "breach_id": breach_id,
            "rationale": body.rationale,
            "source_status": breach.get("source_status", "UNVERIFIED_LEGACY_SOURCE"),
        },
    )
    s.add(case)
    await s.flush()

    remarketing_fee_cents = int(
        round(
            body.gross_remarketing_proceeds_cents * body.remarketing_fee_bps / 10_000.0
        )
    )
    net_remarketing_cents = max(
        0,
        body.gross_remarketing_proceeds_cents
        - remarketing_fee_cents
        - body.colo_cure_cents,
    )
    total_recovery_cents = net_remarketing_cents + body.rvi_payout_cents
    facility_exposure_cents = int(round(deal.data.get("principal", 0) * 100))
    facility_loss_cents = max(0, facility_exposure_cents - total_recovery_cents)
    facility_recovery_pct = (
        round(min(100.0, (total_recovery_cents / facility_exposure_cents) * 100.0), 2)
        if facility_exposure_cents > 0
        else 100.0
    )

    abs_tranche_impacts = [
        _propagate_loss_to_abs_pool(pool, facility_loss_cents)
        for pool in related_pools
    ]

    recovery_waterfall = {
        "trigger": body.trigger,
        "rationale": body.rationale,
        "gross_remarketing_proceeds_cents": body.gross_remarketing_proceeds_cents,
        "remarketing_fee_bps": body.remarketing_fee_bps,
        "remarketing_fee_cents": remarketing_fee_cents,
        "colo_cure_cents": body.colo_cure_cents,
        "net_remarketing_cents": net_remarketing_cents,
        "rvi_payout_cents": body.rvi_payout_cents,
        "total_recovery_cents": total_recovery_cents,
        "facility_exposure_cents": facility_exposure_cents,
        "facility_loss_cents": facility_loss_cents,
        "facility_recovery_pct": facility_recovery_pct,
        "abs_tranche_impacts": abs_tranche_impacts,
    }

    s.add(
        Event(
            case_id=case.id,
            data={
                "action": "covenant_breach_escalated_to_default",
                "breach_id": breach_id,
                "reference": breach["reference"],
                "trigger": body.trigger,
                "rationale": body.rationale,
                "facility_loss_cents": facility_loss_cents,
                "total_recovery_cents": total_recovery_cents,
            },
        )
    )

    updated = {
        **breach,
        "status": "ESCALATED_TO_DEFAULT",
        "escalated_at": utc().isoformat(),
        "recovery_case_id": case.id,
        "recovery_waterfall": recovery_waterfall,
    }
    breaches[idx] = updated
    deal.data = {**deal.data, "case_id": case.id, "covenant_breaches": breaches}
    from .security.audit import link_request_resource

    link_request_resource(
        s,
        request,
        action="escalate_default",
        resource_type="deal",
        resource_id=deal_id,
    )
    link_request_resource(
        s,
        request,
        action="escalate_default",
        resource_type="covenant_breach",
        resource_id=breach_id,
    )
    link_request_resource(
        s,
        request,
        action="escalate_default",
        resource_type="recovery_case",
        resource_id=case.id,
    )
    for pool in related_pools:
        link_request_resource(
            s,
            request,
            action="read_abs_tranche_impact",
            resource_type="abs_pool",
            resource_id=pool.id,
        )
    return updated
