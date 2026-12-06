"""Tests for Track 3: Portfolio-Wide Stress Testing & Mark-to-Market GPU Residual Curve Engine."""

import pytest

from apps.api import stress_engine
from apps.api.security import access as access_module
from apps.api.main import app
from apps.api.stress_engine import StressTestRequest, run_portfolio_stress


def _ensure_stress_router_mounted():
    registered = {getattr(route, "path", None) for route in app.routes}
    if "/api/v1/portfolio/stress-test" not in registered:
        app.include_router(stress_engine.router, prefix="/api/v1")


_ensure_stress_router_mounted()


def test_stress_presets_endpoint_returns_three_institutional_presets(client):
    res = client.get("/api/v1/portfolio/stress-test/presets")
    assert res.status_code == 200, res.text
    presets = res.json()
    assert isinstance(presets, list)
    assert len(presets) == 3

    by_id = {p["id"]: p for p in presets}
    assert set(by_id) == {
        "base_case",
        "ai_winter_35pct",
        "power_and_utilization_shock",
    }

    assert by_id["base_case"]["spot_rate_shock_pct"] == 0.0
    assert by_id["base_case"]["utilization_shock_pct"] == 0.0
    assert by_id["base_case"]["pue_delta"] == 0.0
    assert by_id["base_case"]["annual_depreciation_pct"] == 20.0
    assert by_id["base_case"]["horizon_months"] == 12

    assert by_id["ai_winter_35pct"]["spot_rate_shock_pct"] == -35.0
    assert by_id["ai_winter_35pct"]["utilization_shock_pct"] == -15.0
    assert by_id["ai_winter_35pct"]["pue_delta"] == 0.10
    assert by_id["ai_winter_35pct"]["annual_depreciation_pct"] == 30.0
    assert by_id["ai_winter_35pct"]["horizon_months"] == 12

    assert by_id["power_and_utilization_shock"]["spot_rate_shock_pct"] == -20.0
    assert by_id["power_and_utilization_shock"]["utilization_shock_pct"] == -25.0
    assert by_id["power_and_utilization_shock"]["pue_delta"] == 0.35
    assert by_id["power_and_utilization_shock"]["annual_depreciation_pct"] == 25.0
    assert by_id["power_and_utilization_shock"]["horizon_months"] == 12


def test_portfolio_stress_base_vs_severe_shock_and_abs_waterfall(client):
    # Create two $50M facilities with no custom telemetry (defaults to 82.0% utilization)
    # and pool them into a $100M ABS structure (25% Super-Senior / 55% Mezzanine / 20% Equity).
    deal_ids = []
    for idx in (1, 2):
        r = client.post(
            "/api/v1/deals",
            json=dict(
                name=f"Stress Test Neocloud {idx}",
                principal=50_000_000,
                annual_revenue=24_000_000,
                tenor_months=36,
                rate=0.10,
            ),
        )
        assert r.status_code == 201, r.text
        deal_ids.append(r.json()["id"])

    pool_ref = "StressEngine-ABS-2026-1"
    pool_res = client.post(
        "/api/v1/portfolio/abs-pools",
        json=dict(
            reference=pool_ref,
            deal_ids=deal_ids,
            super_senior_pct=25.0,
            mezzanine_pct=55.0,
            equity_pct=20.0,
            rvi_floor_pct=25.0,
            stress_loss_pct=80.0,
        ),
    )
    assert pool_res.status_code == 201, pool_res.text

    # 1. Run base_case with 90% LTV limit so baseline 87.5% MTM LTV does not trigger turbo
    base_res = client.post(
        "/api/v1/portfolio/stress-test",
        json=dict(
            scenario_name="Base Case",
            spot_rate_shock_pct=0.0,
            utilization_shock_pct=0.0,
            pue_delta=0.0,
            power_cost_cents_per_kwh=8,
            annual_depreciation_pct=20.0,
            horizon_months=12,
            ltv_limit_pct=90.0,
        ),
    )
    assert base_res.status_code == 200, base_res.text
    base = base_res.json()

    base_facs = {f["deal_id"]: f for f in base["facilities"]}
    base_pool = next(p for p in base["abs_pools"] if p["reference"] == pool_ref)

    for did in deal_ids:
        fac = base_facs[did]
        assert fac["gpu_count_source"] == "inferred_from_principal"
        assert fac["gpu_count"] == 50_000_000_00 // 3_000_000
        assert fac["ltv_breached"] is False
        assert fac["utilization_cliff_breached"] is False
        assert fac["projected_loss_cents"] == 0

    assert base_pool["pool_loss_cents"] == 0
    assert base_pool["turbo_amortization_triggered"] is False
    assert sum(t["stressed_loss_cents"] for t in base_pool["tranches"]) == 0

    # 2. Run severe shock: -40% spot, -20% utilization, +0.30 PUE, 30% annual depreciation
    shock_res = client.post(
        "/api/v1/portfolio/stress-test",
        json=dict(
            scenario_name="Severe Multi-Factor Shock",
            spot_rate_shock_pct=-40.0,
            utilization_shock_pct=-20.0,
            pue_delta=0.30,
            power_cost_cents_per_kwh=8,
            annual_depreciation_pct=30.0,
            horizon_months=12,
            ltv_limit_pct=75.0,
        ),
    )
    assert shock_res.status_code == 200, shock_res.text
    shock = shock_res.json()

    # Portfolio stressed LTV strictly increases under shock
    assert shock["portfolio_stressed_ltv_pct"] > base["portfolio_stressed_ltv_pct"]
    assert shock["total_mtm_collateral_cents"] < base["total_mtm_collateral_cents"]
    assert shock["total_projected_loss_cents"] > base["total_projected_loss_cents"]
    assert shock["breached_facility_count"] >= 2
    assert shock["turbo_triggered_pool_count"] >= 1

    shock_facs = {f["deal_id"]: f for f in shock["facilities"]}
    for did in deal_ids:
        fac = shock_facs[did]
        # 82.0% - 20.0% = 62.0% < 69.79% utilization cliff
        assert fac["stressed_utilization_pct"] == 62.0
        assert fac["utilization_cliff_breached"] is True
        # residual_factor = 0.70 * (1 - 0.65 * 0.40) = 0.518 -> LTV = 135.14% > 75%
        assert fac["stressed_ltv_pct"] > 75.0
        assert fac["ltv_breached"] is True
        assert fac["stressed_pue"] == pytest.approx(1.55)
        assert fac["projected_loss_cents"] > 0
        # NOI drops and power cost rises vs base case
        assert fac["monthly_power_cost_cents"] > base_facs[did]["monthly_power_cost_cents"]
        assert fac["monthly_noi_cents"] < base_facs[did]["monthly_noi_cents"]

    # Verify ABS pool turbo amortization and strict bottom-up integer-cent loss waterfall
    shock_pool = next(p for p in shock["abs_pools"] if p["reference"] == pool_ref)
    assert shock_pool["turbo_amortization_triggered"] is True
    expected_pool_loss = sum(shock_facs[did]["projected_loss_cents"] for did in deal_ids)
    assert shock_pool["pool_loss_cents"] == expected_pool_loss
    assert expected_pool_loss > 20_000_000_00  # Exceeds $20M Equity tranche

    tranches = {t["name"]: t for t in shock_pool["tranches"]}
    # Equity ($20M) is wiped completely before Mezzanine takes a single cent
    assert tranches["Equity"]["stressed_loss_cents"] == tranches["Equity"]["principal_cents"]
    assert tranches["Equity"]["stressed_recovery_pct"] == 0.0
    # Mezzanine ($55M) absorbs the excess above Equity
    assert tranches["Mezzanine"]["stressed_loss_cents"] == (
        expected_pool_loss - tranches["Equity"]["principal_cents"]
    )
    assert 0.0 < tranches["Mezzanine"]["stressed_recovery_pct"] < 100.0
    # Super-Senior ($25M) remains untouched because Mezzanine was not exhausted
    assert tranches["Super-Senior"]["stressed_loss_cents"] == 0
    assert tranches["Super-Senior"]["stressed_recovery_pct"] == 100.0

    # Exact integer-cent conservation
    assert sum(t["stressed_loss_cents"] for t in shock_pool["tranches"]) == min(
        shock_pool["pool_loss_cents"], shock_pool["total_pool_cents"]
    )


def test_pure_stress_engine_waterfall_exhaustion_and_synthetic_min_gpus():
    # Extreme crash that wipes Equity + Mezzanine and pierces Super-Senior
    deals = [
        {
            "id": "d-1",
            "name": "Small Edge Cluster",
            "principal_cents": 10_000_000,  # $100k -> synthetic count floors at 8 GPUs
            "data": {"rate": 0.12, "pue": 1.30, "sku": "B200"},
        },
        {
            "id": "d-2",
            "name": "Peer Edge Cluster",
            "principal_cents": 10_000_000,
            "data": {"rate": 0.12, "pue": 1.30, "sku": "B200"},
        },
    ]
    abs_pools = [
        {
            "id": "p-1",
            "reference": "EXTREME-ABS-1",
            "data": {
                "members": [
                    {"deal_id": "d-1", "name": "Small Edge Cluster", "contribution_cents": 10_000_000},
                    {"deal_id": "d-2", "name": "Peer Edge Cluster", "contribution_cents": 10_000_000},
                ],
                "total_pool_cents": 20_000_000,
                "super_senior_pct": 25.0,
                "mezzanine_pct": 55.0,
                "equity_pct": 20.0,
            },
        }
    ]
    params = StressTestRequest(
        scenario_name="Catastrophic Obsolescence",
        spot_rate_shock_pct=-85.0,
        utilization_shock_pct=-50.0,
        pue_delta=0.50,
        power_cost_cents_per_kwh=12,
        annual_depreciation_pct=75.0,
        horizon_months=24,
        ltv_limit_pct=75.0,
    )
    out = run_portfolio_stress(
        deals=deals,
        assets=[],
        latest_telemetry_by_deal={},
        latest_print_rates_cents={},
        abs_pools=abs_pools,
        params=params,
    )

    for fac in out["facilities"]:
        assert fac["gpu_count"] == 8  # Minimum synthetic floor
        assert fac["base_rate_cents_per_hr"] == 425  # Institutional B200 default
        assert fac["ltv_breached"] is True
        assert fac["utilization_cliff_breached"] is True

    pool = out["abs_pools"][0]
    tranches = {t["name"]: t for t in pool["tranches"]}
    assert pool["turbo_amortization_triggered"] is True
    # Equity ($40k) and Mezzanine ($110k) both wiped; Super-Senior ($50k) absorbs remainder
    assert tranches["Equity"]["stressed_loss_cents"] == tranches["Equity"]["principal_cents"]
    assert tranches["Mezzanine"]["stressed_loss_cents"] == tranches["Mezzanine"]["principal_cents"]
    assert tranches["Super-Senior"]["stressed_loss_cents"] > 0
    assert sum(t["stressed_loss_cents"] for t in pool["tranches"]) == min(
        pool["pool_loss_cents"], pool["total_pool_cents"]
    )


def test_stress_result_is_filtered_by_exact_object_grants(client, monkeypatch):
    authorized = client.post(
        "/api/v1/deals",
        json=dict(
            name="Authorized Stress Scope Facility",
            principal=10_000_000,
            annual_revenue=5_000_000,
            tenor_months=36,
            rate=0.10,
        ),
    )
    unauthorized = client.post(
        "/api/v1/deals",
        json=dict(
            name="Outside Stress Scope Facility",
            principal=20_000_000,
            annual_revenue=8_000_000,
            tenor_months=36,
            rate=0.10,
        ),
    )
    assert authorized.status_code == unauthorized.status_code == 201
    authorized_id = authorized.json()["id"]
    unauthorized_id = unauthorized.json()["id"]
    assert authorized_id != unauthorized_id

    scoped_ids = {
        ("deal", "read_exposure"): {authorized_id},
        ("oracle_index", "read"): set(),
        ("abs_pool", "read"): set(),
    }
    monkeypatch.setattr(
        access_module,
        "granted_resource_ids",
        lambda _request, resource_type, action: scoped_ids[(resource_type, action)],
    )
    result = client.post(
        "/api/v1/portfolio/stress-test",
        json=dict(
            scenario_name="Exact grant scope",
            spot_rate_shock_pct=0.0,
            utilization_shock_pct=0.0,
            pue_delta=0.0,
            power_cost_cents_per_kwh=8,
            annual_depreciation_pct=20.0,
            horizon_months=12,
            ltv_limit_pct=90.0,
        ),
    )

    assert result.status_code == 200, result.text
    payload = result.json()
    assert {facility["deal_id"] for facility in payload["facilities"]} == {authorized_id}
    assert unauthorized_id not in {facility["deal_id"] for facility in payload["facilities"]}
    assert payload["abs_pools"] == []
