"""Track 3: Portfolio-Wide Stress Testing & Mark-to-Market GPU Residual Curve Engine."""

from collections import Counter, defaultdict

from fastapi import APIRouter, Depends, Request
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .db import (
    AbsPool,
    AbsPoolMembership,
    Asset,
    Deal,
    FacilityOpening,
    Print,
    Telemetry,
    db,
)
from .schema import RequestModel

router = APIRouter(prefix="/portfolio/stress-test")

DEFAULT_GPU_RATES_CENTS: dict[str, int] = {
    "H100": 250,
    "H200": 310,
    "B200": 425,
}
FALLBACK_GPU_RATE_CENTS = 250
HOURS_PER_MONTH = 730.0
KW_PER_GPU = 0.7
UTILIZATION_CLIFF_PCT = 69.79
DEFAULT_UTILIZATION_PCT = 82.0
DEFAULT_PUE = 1.25
DEFAULT_ANNUAL_RATE = 0.11
DEFAULT_BASE_LTV_RATIO = 0.70
AMORTIZATION_MONTHS = 36.0
SYNTHETIC_PRINCIPAL_PER_GPU_CENTS = 3_000_000
MIN_SYNTHETIC_GPUS = 8

STRESS_PRESETS: tuple[dict, ...] = (
    {
        "id": "base_case",
        "scenario_name": "Base Case",
        "description": "Baseline spot pricing, utilization, and PUE with standard 20% annual hardware depreciation.",
        "spot_rate_shock_pct": 0.0,
        "utilization_shock_pct": 0.0,
        "pue_delta": 0.0,
        "power_cost_cents_per_kwh": 8,
        "annual_depreciation_pct": 20.0,
        "horizon_months": 12,
        "ltv_limit_pct": 75.0,
    },
    {
        "id": "ai_winter_35pct",
        "scenario_name": "AI Winter (-35% Spot)",
        "description": "Severe compute demand contraction: -35% spot rental rates, -15% utilization, +0.10 PUE drift, 30% annual depreciation.",
        "spot_rate_shock_pct": -35.0,
        "utilization_shock_pct": -15.0,
        "pue_delta": 0.10,
        "power_cost_cents_per_kwh": 8,
        "annual_depreciation_pct": 30.0,
        "horizon_months": 12,
        "ltv_limit_pct": 75.0,
    },
    {
        "id": "power_and_utilization_shock",
        "scenario_name": "Power & Utilization Shock",
        "description": "Thermal/cooling degradation (+0.35 PUE) combined with -25% utilization drop and -20% spot compression.",
        "spot_rate_shock_pct": -20.0,
        "utilization_shock_pct": -25.0,
        "pue_delta": 0.35,
        "power_cost_cents_per_kwh": 8,
        "annual_depreciation_pct": 25.0,
        "horizon_months": 12,
        "ltv_limit_pct": 75.0,
    },
)


class StressTestRequest(RequestModel):
    scenario_name: str = Field(min_length=1, max_length=120, default="Custom Stress")
    spot_rate_shock_pct: float = Field(ge=-90.0, le=100.0, default=-30.0)
    utilization_shock_pct: float = Field(ge=-80.0, le=50.0, default=-15.0)
    pue_delta: float = Field(ge=-0.5, le=2.0, default=0.15)
    power_cost_cents_per_kwh: int = Field(strict=True, ge=1, le=100, default=8)
    annual_depreciation_pct: float = Field(ge=0.0, le=80.0, default=25.0)
    horizon_months: int = Field(ge=1, le=60, default=12)
    ltv_limit_pct: float = Field(gt=0.0, le=200.0, default=75.0)


def _compute_residual_factor(
    annual_depreciation_pct: float,
    horizon_months: int,
    spot_rate_shock_pct: float,
) -> float:
    depreciation_curve = (1.0 - annual_depreciation_pct / 100.0) ** (
        horizon_months / 12.0
    )
    spot_elasticity = max(0.20, 1.0 + 0.65 * (spot_rate_shock_pct / 100.0))
    return max(0.10, depreciation_curve * spot_elasticity)


def run_portfolio_stress(
    deals: list[dict],
    assets: list[dict],
    latest_telemetry_by_deal: dict[str, float],
    latest_print_rates_cents: dict[str, int],
    abs_pools: list[dict],
    params: StressTestRequest,
) -> dict:
    """Pure deterministic integer-cent portfolio stress test & MTM GPU residual curve engine."""
    baseline_rates: dict[str, int] = dict(DEFAULT_GPU_RATES_CENTS)
    for sku, rate_cents in latest_print_rates_cents.items():
        if rate_cents > 0:
            baseline_rates[sku.upper()] = int(rate_cents)

    assets_by_deal: dict[str, list[dict]] = defaultdict(list)
    for asset in assets:
        assets_by_deal[asset["deal_id"]].append(asset)

    residual_factor = _compute_residual_factor(
        annual_depreciation_pct=params.annual_depreciation_pct,
        horizon_months=params.horizon_months,
        spot_rate_shock_pct=params.spot_rate_shock_pct,
    )

    facilities: list[dict] = []
    facility_by_id: dict[str, dict] = {}

    for deal in sorted(deals, key=lambda d: (d["name"], d["id"])):
        deal_id = deal["id"]
        deal_data = deal.get("data") or {}
        principal_cents = int(deal["principal_cents"])

        deal_assets = assets_by_deal.get(deal_id, [])
        if deal_assets:
            gpu_count = len(deal_assets)
            gpu_count_source = "registered_assets"
            sku_counts = Counter(
                str((a.get("data") or {}).get("sku", "H100")).upper()
                for a in deal_assets
            )
            primary_sku = sorted(sku_counts.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
        else:
            gpu_count = max(
                MIN_SYNTHETIC_GPUS, principal_cents // SYNTHETIC_PRINCIPAL_PER_GPU_CENTS
            )
            gpu_count_source = "inferred_from_principal"
            primary_sku = str(deal_data.get("sku", "H100")).upper()

        base_rate_cents = baseline_rates.get(primary_sku, FALLBACK_GPU_RATE_CENTS)
        stressed_rate_cents = max(
            0, int(round(base_rate_cents * (1.0 + params.spot_rate_shock_pct / 100.0)))
        )

        base_util = float(
            latest_telemetry_by_deal.get(deal_id, DEFAULT_UTILIZATION_PCT)
        )
        stressed_util = round(
            max(0.0, min(100.0, base_util + params.utilization_shock_pct)), 2
        )

        base_pue = float(deal_data.get("pue", DEFAULT_PUE))
        stressed_pue = round(max(1.0, base_pue + params.pue_delta), 4)

        monthly_gross_revenue_cents = int(
            round(
                HOURS_PER_MONTH
                * gpu_count
                * (stressed_util / 100.0)
                * stressed_rate_cents
            )
        )
        monthly_power_cost_cents = int(
            round(
                gpu_count
                * KW_PER_GPU
                * stressed_pue
                * HOURS_PER_MONTH
                * params.power_cost_cents_per_kwh
            )
        )
        monthly_noi_cents = max(
            0, monthly_gross_revenue_cents - monthly_power_cost_cents
        )

        annual_rate = float(deal_data.get("rate", DEFAULT_ANNUAL_RATE))
        monthly_debt_service_cents = int(
            round(
                principal_cents * (annual_rate / 12.0)
                + principal_cents / AMORTIZATION_MONTHS
            )
        )
        stressed_dscr = (
            round(monthly_noi_cents / monthly_debt_service_cents, 4)
            if monthly_debt_service_cents > 0
            else 0.0
        )

        raw_collateral = deal_data.get("collateral_cents")
        base_collateral_cents = (
            int(raw_collateral)
            if raw_collateral
            else int(round(principal_cents / DEFAULT_BASE_LTV_RATIO))
        )
        mtm_collateral_cents = int(round(base_collateral_cents * residual_factor))

        if mtm_collateral_cents > 0:
            stressed_ltv_pct = round(
                100.0 * principal_cents / mtm_collateral_cents, 2
            )
        else:
            stressed_ltv_pct = 999.99 if principal_cents > 0 else 0.0

        ltv_breached = stressed_ltv_pct > params.ltv_limit_pct
        utilization_cliff_breached = stressed_util < UTILIZATION_CLIFF_PCT
        projected_loss_cents = max(0, principal_cents - mtm_collateral_cents)

        row = {
            "deal_id": deal_id,
            "name": deal["name"],
            "primary_sku": primary_sku,
            "gpu_count": gpu_count,
            "gpu_count_source": gpu_count_source,
            "principal_cents": principal_cents,
            "base_collateral_cents": base_collateral_cents,
            "residual_factor": round(residual_factor, 6),
            "mtm_collateral_cents": mtm_collateral_cents,
            "base_rate_cents_per_hr": base_rate_cents,
            "stressed_rate_cents_per_hr": stressed_rate_cents,
            "base_utilization_pct": round(base_util, 2),
            "stressed_utilization_pct": stressed_util,
            "base_pue": round(base_pue, 4),
            "stressed_pue": stressed_pue,
            "monthly_gross_revenue_cents": monthly_gross_revenue_cents,
            "monthly_power_cost_cents": monthly_power_cost_cents,
            "monthly_noi_cents": monthly_noi_cents,
            "monthly_debt_service_cents": monthly_debt_service_cents,
            "stressed_dscr": stressed_dscr,
            "stressed_ltv_pct": stressed_ltv_pct,
            "ltv_limit_pct": params.ltv_limit_pct,
            "ltv_breached": ltv_breached,
            "utilization_cliff_breached": utilization_cliff_breached,
            "projected_loss_cents": projected_loss_cents,
        }
        facilities.append(row)
        facility_by_id[deal_id] = row

    stressed_pools: list[dict] = []
    for pool in sorted(abs_pools, key=lambda p: (p["reference"], p["id"])):
        pool_data = pool.get("data") or {}
        members = pool_data.get("members") or []
        member_deal_ids = [
            m["deal_id"] for m in members if isinstance(m, dict) and "deal_id" in m
        ]
        if not member_deal_ids and pool_data.get("deal_ids"):
            member_deal_ids = list(pool_data["deal_ids"])

        pool_loss_cents = sum(
            facility_by_id[did]["projected_loss_cents"]
            for did in member_deal_ids
            if did in facility_by_id
        )
        breached_members = [
            did
            for did in member_deal_ids
            if did in facility_by_id
            and (
                facility_by_id[did]["ltv_breached"]
                or facility_by_id[did]["utilization_cliff_breached"]
            )
        ]
        any_member_breached = len(breached_members) > 0
        turbo_amortization_triggered = bool(any_member_breached or pool_loss_cents > 0)

        # Build tranche principal map from stored pool tranches or tranche percentages
        existing_tranches = pool_data.get("tranches") or []
        tranche_by_name: dict[str, dict] = {}
        for t in existing_tranches:
            if isinstance(t, dict) and t.get("name"):
                tranche_by_name[t["name"]] = t

        if all(
            name in tranche_by_name
            for name in ("Super-Senior", "Mezzanine", "Equity")
        ):
            senior_cents = int(tranche_by_name["Super-Senior"]["principal_cents"])
            mezz_cents = int(tranche_by_name["Mezzanine"]["principal_cents"])
            equity_cents = int(tranche_by_name["Equity"]["principal_cents"])
            senior_pct = float(
                tranche_by_name["Super-Senior"].get(
                    "share_pct", pool_data.get("super_senior_pct", 25.0)
                )
            )
            mezz_pct = float(
                tranche_by_name["Mezzanine"].get(
                    "share_pct", pool_data.get("mezzanine_pct", 55.0)
                )
            )
            equity_pct = float(
                tranche_by_name["Equity"].get(
                    "share_pct", pool_data.get("equity_pct", 20.0)
                )
            )
            total_pool_cents = senior_cents + mezz_cents + equity_cents
        else:
            total_pool_cents = int(
                pool_data.get("total_pool_cents")
                or sum(
                    facility_by_id[did]["principal_cents"]
                    for did in member_deal_ids
                    if did in facility_by_id
                )
            )
            senior_pct = float(pool_data.get("super_senior_pct", 25.0))
            mezz_pct = float(pool_data.get("mezzanine_pct", 55.0))
            equity_pct = float(pool_data.get("equity_pct", 20.0))
            senior_cents = int(round(total_pool_cents * senior_pct / 100.0))
            mezz_cents = int(round(total_pool_cents * mezz_pct / 100.0))
            equity_cents = max(0, total_pool_cents - senior_cents - mezz_cents)

        # Bottom-up loss allocation: Equity -> Mezzanine -> Super-Senior
        absorbed_loss_cents = min(pool_loss_cents, total_pool_cents)
        rem = absorbed_loss_cents
        equity_loss = min(equity_cents, rem)
        rem -= equity_loss
        mezz_loss = min(mezz_cents, rem)
        rem -= mezz_loss
        senior_loss = min(senior_cents, rem)

        def _recovery_pct(principal: int, loss: int) -> float:
            if principal <= 0:
                return 100.0
            return round(100.0 * (principal - loss) / principal, 2)

        tranches_out = [
            {
                "name": "Super-Senior",
                "share_pct": senior_pct,
                "principal_cents": senior_cents,
                "stressed_loss_cents": senior_loss,
                "stressed_recovery_pct": _recovery_pct(senior_cents, senior_loss),
            },
            {
                "name": "Mezzanine",
                "share_pct": mezz_pct,
                "principal_cents": mezz_cents,
                "stressed_loss_cents": mezz_loss,
                "stressed_recovery_pct": _recovery_pct(mezz_cents, mezz_loss),
            },
            {
                "name": "Equity",
                "share_pct": equity_pct,
                "principal_cents": equity_cents,
                "stressed_loss_cents": equity_loss,
                "stressed_recovery_pct": _recovery_pct(equity_cents, equity_loss),
            },
        ]

        stressed_pools.append(
            {
                "pool_id": pool["id"],
                "reference": pool["reference"],
                "member_deal_ids": member_deal_ids,
                "breached_member_deal_ids": breached_members,
                "total_pool_cents": total_pool_cents,
                "pool_loss_cents": pool_loss_cents,
                "absorbed_loss_cents": absorbed_loss_cents,
                "turbo_amortization_triggered": turbo_amortization_triggered,
                "tranches": tranches_out,
            }
        )

    total_principal_cents = sum(f["principal_cents"] for f in facilities)
    total_mtm_collateral_cents = sum(f["mtm_collateral_cents"] for f in facilities)
    if total_mtm_collateral_cents > 0:
        portfolio_stressed_ltv_pct = round(
            100.0 * total_principal_cents / total_mtm_collateral_cents, 2
        )
    else:
        portfolio_stressed_ltv_pct = 999.99 if total_principal_cents > 0 else 0.0

    total_projected_loss_cents = sum(f["projected_loss_cents"] for f in facilities)
    breached_facility_count = sum(
        1
        for f in facilities
        if f["ltv_breached"] or f["utilization_cliff_breached"]
    )
    turbo_triggered_pool_count = sum(
        1 for p in stressed_pools if p["turbo_amortization_triggered"]
    )

    return {
        "scenario_name": params.scenario_name,
        "parameters": params.model_dump(),
        "baseline_rates_cents_per_hr": baseline_rates,
        "total_principal_cents": total_principal_cents,
        "total_mtm_collateral_cents": total_mtm_collateral_cents,
        "portfolio_stressed_ltv_pct": portfolio_stressed_ltv_pct,
        "total_projected_loss_cents": total_projected_loss_cents,
        "breached_facility_count": breached_facility_count,
        "turbo_triggered_pool_count": turbo_triggered_pool_count,
        "facilities": facilities,
        "abs_pools": stressed_pools,
    }


@router.get("/presets")
async def get_stress_presets():
    return [dict(p) for p in STRESS_PRESETS]


@router.post("")
async def run_stress_test(
    body: StressTestRequest, request: Request, s: AsyncSession = Depends(db)
):
    from .security.access import granted_resource_ids

    granted_deal_ids = granted_resource_ids(request, "deal", "read_exposure")
    deal_query = select(Deal).order_by(Deal.name, Deal.id)
    if granted_deal_ids is not None:
        deal_query = deal_query.where(Deal.id.in_(granted_deal_ids))
    deal_rows = list(await s.scalars(deal_query))
    scoped_deal_ids = {deal.id for deal in deal_rows}

    opening_query = select(FacilityOpening)
    asset_query = select(Asset).order_by(Asset.serial)
    telemetry_query = select(Telemetry).order_by(Telemetry.ts.asc(), Telemetry.id.asc())
    if granted_deal_ids is not None:
        opening_query = opening_query.where(FacilityOpening.id.in_(scoped_deal_ids))
        asset_query = asset_query.where(Asset.deal_id.in_(scoped_deal_ids))
        telemetry_query = telemetry_query.where(Telemetry.deal_id.in_(scoped_deal_ids))
    opening_rows = {o.id: o for o in await s.scalars(opening_query)}
    asset_rows = list(await s.scalars(asset_query))
    telemetry_rows = list(await s.scalars(telemetry_query))

    print_query = (
        select(Print)
        .where(Print.family == "rental_dscr")
        .order_by(Print.day.asc(), Print.id.asc())
    )
    pool_query = select(AbsPool).order_by(AbsPool.reference, AbsPool.id)
    if granted_deal_ids is not None:
        granted_index_ids = granted_resource_ids(request, "oracle_index", "read")
        granted_skus = {
            resource_id.split("/", 1)[1]
            for resource_id in granted_index_ids
            if resource_id.startswith("rental_dscr/")
        }
        granted_pool_ids = granted_resource_ids(request, "abs_pool", "read")
        print_query = print_query.where(Print.sku.in_(granted_skus))
        pool_query = pool_query.where(AbsPool.id.in_(granted_pool_ids))
        unauthorized_member = select(AbsPoolMembership.id).where(
            AbsPoolMembership.pool_id == AbsPool.id,
            AbsPoolMembership.deal_id.not_in(scoped_deal_ids),
        )
        pool_query = pool_query.where(~unauthorized_member.exists())
    print_rows = list(await s.scalars(print_query))
    pool_rows = list(await s.scalars(pool_query))

    deals_payload: list[dict] = []
    for d in deal_rows:
        d_data = d.data or {}
        opening = opening_rows.get(d.id)
        if "principal_cents" in d_data and d_data["principal_cents"] is not None:
            principal_cents = int(d_data["principal_cents"])
        elif opening and opening.data and opening.data.get("commitment_cents") is not None:
            principal_cents = int(opening.data["commitment_cents"])
        else:
            principal_cents = int(round(float(d_data.get("principal", 0)) * 100))
        deals_payload.append(
            {
                "id": d.id,
                "name": d.name,
                "principal_cents": principal_cents,
                "data": d_data,
            }
        )

    assets_payload = [
        {"id": a.id, "deal_id": a.deal_id, "serial": a.serial, "data": a.data or {}}
        for a in asset_rows
    ]

    latest_telemetry_by_deal: dict[str, float] = {}
    for t in telemetry_rows:
        latest_telemetry_by_deal[t.deal_id] = float(t.utilization)

    latest_print_rates_cents: dict[str, int] = {}
    for p in print_rows:
        val = (p.data or {}).get("value")
        if val is not None and float(val) > 0:
            latest_print_rates_cents[p.sku.upper()] = int(round(float(val) * 100))

    pools_payload = [
        {"id": p.id, "reference": p.reference, "data": p.data or {}}
        for p in pool_rows
    ]

    return run_portfolio_stress(
        deals=deals_payload,
        assets=assets_payload,
        latest_telemetry_by_deal=latest_telemetry_by_deal,
        latest_print_rates_cents=latest_print_rates_cents,
        abs_pools=pools_payload,
        params=body,
    )
