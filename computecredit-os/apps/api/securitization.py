"""Phase 3 Endgame: Multi-facility GPU ABS pooling, RVI-floored super-senior waterfall, and independent replay."""

from hashlib import sha256
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from uuid import NAMESPACE_URL, uuid5

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .db import AbsPool, AbsPoolMembership, Deal, FacilityOpening, db, utc
from .draws import canonical
from .facility import identity
from .portfolio import build_exposure_graph, related_exposure_deal_ids
from .schema import RequestModel
from .security.audit import link_request_resource

router = APIRouter(prefix="/portfolio/abs-pools")


def _percentage_cents(total_cents: int, percentage: float) -> int:
    """Convert a percent of integer cents to cents using exact half-up rounding."""
    if type(total_cents) is not int or total_cents < 0:
        raise ValueError("Pool amount must be a non-negative integer number of cents")
    try:
        percent = Decimal(str(percentage))
    except (InvalidOperation, ValueError):
        raise ValueError("Percentage must be a finite decimal number") from None
    if not percent.is_finite() or not Decimal(0) <= percent <= Decimal(100):
        raise ValueError("Percentage must be finite and between 0 and 100")
    amount = Decimal(total_cents) * percent / Decimal(100)
    return int(amount.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _single_deal_share_exceeds_cap(members: list[dict], cap_pct: int = 60) -> bool:
    """Compare facility concentration in integer cents, without rounded display percentages."""
    contributions = [member.get("contribution_cents") for member in members]
    if not contributions or any(type(value) is not int or value < 0 for value in contributions):
        raise ValueError("Pool members must have non-negative integer cent contributions")
    total_cents = sum(contributions)
    if total_cents <= 0:
        raise ValueError("Pool member contributions must total a positive amount")
    return max(contributions) * 100 > total_cents * cap_pct


class AbsPoolRequest(RequestModel):
    reference: str = Field(min_length=1, max_length=160)
    deal_ids: list[str] = Field(min_length=2, max_length=100)
    super_senior_pct: float = Field(gt=0, le=50, default=25.0)
    mezzanine_pct: float = Field(ge=0, le=80, default=55.0)
    equity_pct: float = Field(gt=0, le=80, default=20.0)
    rvi_floor_pct: float = Field(ge=0, le=50, default=25.0)
    stress_loss_pct: float = Field(ge=0, le=100, default=80.0)

    @model_validator(mode="after")
    def validate_stack(self):
        if len(set(self.deal_ids)) != len(self.deal_ids):
            raise ValueError("Each facility may appear only once in an ABS pool")
        if abs((self.super_senior_pct + self.mezzanine_pct + self.equity_pct) - 100.0) > 1e-6:
            raise ValueError("Tranche percentages must sum to 100.0%")
        return self


def evaluate_abs_waterfall(
    total_pool_cents: int,
    super_senior_pct: float,
    mezzanine_pct: float,
    equity_pct: float,
    rvi_floor_pct: float,
    stress_loss_pct: float,
    contagion_alert_count: int = 0,
    max_single_deal_share_pct: float = 0.0,
    single_deal_share_exceeds_cap: bool = False,
) -> dict:
    """Pure deterministic integer-cent ABS waterfall (bottom-up loss absorption + RVI floor)."""
    if total_pool_cents <= 0:
        raise ValueError("Pool collateral balance must be positive")
    super_senior_cents = _percentage_cents(total_pool_cents, super_senior_pct)
    mezzanine_cents = _percentage_cents(total_pool_cents, mezzanine_pct)
    equity_cents = total_pool_cents - super_senior_cents - mezzanine_cents

    gross_loss_cents = _percentage_cents(total_pool_cents, stress_loss_pct)
    rvi_floor_cents = _percentage_cents(total_pool_cents, rvi_floor_pct)
    # Independent RVI guarantees net liquidation recovery >= rvi_floor_cents.
    max_loss_after_rvi_cents = max(0, total_pool_cents - rvi_floor_cents)
    rvi_payout_cents = max(0, gross_loss_cents - max_loss_after_rvi_cents)
    net_loss_cents = gross_loss_cents - rvi_payout_cents

    # Bottom-up loss allocation: Equity -> Mezzanine -> Super-Senior
    rem = net_loss_cents
    equity_loss = min(equity_cents, rem)
    rem -= equity_loss
    mezz_loss = min(mezzanine_cents, rem)
    rem -= mezz_loss
    senior_loss = min(super_senior_cents, rem)

    # Indicative rating gate: zero senior loss under stress + clean contagion + diversified pool
    rating_flags = []
    if senior_loss > 0:
        rating_flags.append("Super-senior tranche takes principal loss under stress")
    if contagion_alert_count > 0:
        rating_flags.append(f"{contagion_alert_count} active portfolio contagion alert(s)")
    if single_deal_share_exceeds_cap:
        rating_flags.append(
            f"Single-facility concentration {max_single_deal_share_pct:.1f}% exceeds 60% cap"
        )
    indicative_senior_tier = (
        "A3 / A- (RVI-Floored Super-Senior)"
        if not rating_flags
        else "Review Required (Concentration or Stress Exposure)"
    )

    return dict(
        total_pool_cents=total_pool_cents,
        rvi_floor_cents=rvi_floor_cents,
        gross_stress_loss_cents=gross_loss_cents,
        rvi_payout_cents=rvi_payout_cents,
        net_loss_after_rvi_cents=net_loss_cents,
        tranches=[
            dict(
                name="Super-Senior",
                share_pct=super_senior_pct,
                principal_cents=super_senior_cents,
                loss_cents=senior_loss,
                recovery_pct=round(
                    100.0 * (super_senior_cents - senior_loss) / super_senior_cents, 2
                )
                if super_senior_cents
                else 100.0,
            ),
            dict(
                name="Mezzanine",
                share_pct=mezzanine_pct,
                principal_cents=mezzanine_cents,
                loss_cents=mezz_loss,
                recovery_pct=round(
                    100.0 * (mezzanine_cents - mezz_loss) / mezzanine_cents, 2
                )
                if mezzanine_cents
                else 100.0,
            ),
            dict(
                name="Equity",
                share_pct=equity_pct,
                principal_cents=equity_cents,
                loss_cents=equity_loss,
                recovery_pct=round(
                    100.0 * (equity_cents - equity_loss) / equity_cents, 2
                )
                if equity_cents
                else 100.0,
            ),
        ],
        super_senior_loss_cents=senior_loss,
        indicative_senior_tier=indicative_senior_tier,
        rating_flags=rating_flags,
    )


def verify_abs_pool(pool: dict) -> dict:
    """Independent deterministic replay verifier for a sealed ABS pool."""
    replayed = evaluate_abs_waterfall(
        total_pool_cents=sum(m["contribution_cents"] for m in pool["members"]),
        super_senior_pct=pool["super_senior_pct"],
        mezzanine_pct=pool["mezzanine_pct"],
        equity_pct=pool["equity_pct"],
        rvi_floor_pct=pool["rvi_floor_pct"],
        stress_loss_pct=pool["stress_loss_pct"],
        contagion_alert_count=len(pool["contagion_alerts"]),
        max_single_deal_share_pct=pool["max_single_deal_share_pct"],
        single_deal_share_exceeds_cap=_single_deal_share_exceeds_cap(pool["members"]),
    )
    core = dict(
        reference=pool["reference"],
        members=pool["members"],
        super_senior_pct=pool["super_senior_pct"],
        mezzanine_pct=pool["mezzanine_pct"],
        equity_pct=pool["equity_pct"],
        rvi_floor_pct=pool["rvi_floor_pct"],
        stress_loss_pct=pool["stress_loss_pct"],
        contagion_alerts=pool["contagion_alerts"],
        max_single_deal_share_pct=pool["max_single_deal_share_pct"],
        **replayed,
    )
    digest = sha256(canonical(core)).hexdigest()
    if digest != pool["pool_sha256"]:
        raise ValueError("ABS pool digest differs")
    if any(pool[k] != replayed[k] for k in replayed):
        raise ValueError("ABS pool waterfall differs")
    return dict(
        verified=True,
        reference=pool["reference"],
        pool_sha256=digest,
        super_senior_loss_cents=replayed["super_senior_loss_cents"],
        indicative_senior_tier=replayed["indicative_senior_tier"],
    )


@router.post("", status_code=201)
async def create_pool(
    body: AbsPoolRequest, request: Request, s: AsyncSession = Depends(db)
):
    from .security.access import require_resource_grant

    for deal_id in sorted(body.deal_ids):
        require_resource_grant(
            request,
            "deal",
            deal_id,
            "include_in_abs_pool",
            hide_existence=True,
        )

    graph_deal_ids = set(body.deal_ids)
    for deal_id in sorted(body.deal_ids):
        graph_deal_ids.update(await related_exposure_deal_ids(s, deal_id))
    for deal_id in sorted(graph_deal_ids):
        require_resource_grant(
            request,
            "deal",
            deal_id,
            "read_exposure",
            hide_existence=True,
        )

    members = []
    for deal_id in sorted(body.deal_ids):
        deal = await s.get(Deal, deal_id)
        if not deal:
            raise HTTPException(404, "Resource not found")
        opening = await s.get(FacilityOpening, deal_id)
        cents = (
            int(opening.data["commitment_cents"])
            if opening
            else int(round(deal.data.get("principal", 0) * 100))
        )
        members.append(dict(deal_id=deal.id, name=deal.name, contribution_cents=cents))

    total_cents = sum(m["contribution_cents"] for m in members)
    max_share = round(
        100.0 * max(m["contribution_cents"] for m in members) / total_cents, 2
    )
    graph = await build_exposure_graph(s, deal_ids=graph_deal_ids)
    pool_set = set(body.deal_ids)
    contagion = [
        a
        for a in graph["contagion_alerts"]
        if pool_set & (set(a["source_deals"]) | set(a["exposed_deals"]))
    ]
    waterfall = evaluate_abs_waterfall(
        total_pool_cents=total_cents,
        super_senior_pct=body.super_senior_pct,
        mezzanine_pct=body.mezzanine_pct,
        equity_pct=body.equity_pct,
        rvi_floor_pct=body.rvi_floor_pct,
        stress_loss_pct=body.stress_loss_pct,
        contagion_alert_count=len(contagion),
        max_single_deal_share_pct=max_share,
        single_deal_share_exceeds_cap=_single_deal_share_exceeds_cap(members),
    )
    core = dict(
        reference=body.reference,
        members=members,
        super_senior_pct=body.super_senior_pct,
        mezzanine_pct=body.mezzanine_pct,
        equity_pct=body.equity_pct,
        rvi_floor_pct=body.rvi_floor_pct,
        stress_loss_pct=body.stress_loss_pct,
        contagion_alerts=contagion,
        max_single_deal_share_pct=max_share,
        **waterfall,
    )
    digest = sha256(canonical(core)).hexdigest()
    existing = await s.scalar(
        select(AbsPool).where(AbsPool.reference == body.reference)
    )
    if existing:
        if existing.data.get("pool_sha256") == digest:
            link_request_resource(s, request, action="create_abs_pool", resource_type="abs_pool", resource_id=existing.id)
            for deal_id in sorted(body.deal_ids):
                link_request_resource(s, request, action="create_abs_pool", resource_type="deal", resource_id=deal_id)
            return {"id": existing.id, **existing.data}
        raise HTTPException(409, "Use a distinct reference for a new ABS pool")

    payload = dict(
        **core,
        pool_sha256=digest,
        created_by=identity(request),
        created_at=utc().isoformat(),
    )
    key = str(uuid5(NAMESPACE_URL, f"abs_pool/{body.reference}"))
    row = AbsPool(id=key, reference=body.reference, data=payload)
    s.add(row)
    await s.flush()
    for deal_id in sorted(body.deal_ids):
        s.add(AbsPoolMembership(pool_id=row.id, deal_id=deal_id))
    link_request_resource(s, request, action="create_abs_pool", resource_type="abs_pool", resource_id=row.id)
    for deal_id in sorted(body.deal_ids):
        link_request_resource(s, request, action="create_abs_pool", resource_type="deal", resource_id=deal_id)
    return {"id": row.id, **payload}


@router.get("")
async def list_pools(request: Request, s: AsyncSession = Depends(db)):
    from .security.access import granted_resource_ids, visible_resource_ids

    query = select(AbsPool).order_by(AbsPool.reference)
    granted_ids = granted_resource_ids(request, "abs_pool", "read")
    if granted_ids is not None:
        query = query.where(AbsPool.id.in_(granted_ids))
    rows = list(await s.scalars(query))
    visible_ids = visible_resource_ids(
        request, "abs_pool", (row.id for row in rows), "read"
    )
    return [{"id": row.id, **row.data} for row in rows if row.id in visible_ids]


@router.get("/{pool_id}")
async def get_pool(pool_id: str, s: AsyncSession = Depends(db)):
    row = await s.get(AbsPool, pool_id)
    if not row:
        raise HTTPException(404, "ABS pool not found")
    return {"id": row.id, **row.data}


@router.post("/{pool_id}/verify")
async def replay_pool(pool_id: str, s: AsyncSession = Depends(db)):
    row = await s.get(AbsPool, pool_id)
    if not row:
        raise HTTPException(404, "ABS pool not found")
    return verify_abs_pool(row.data)
