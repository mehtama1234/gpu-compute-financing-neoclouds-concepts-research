"""End-to-end tests for Track 2: Real-Time Telemetry & Covenant Breach Simulator + Cure / Default Recovery."""

from apps.api import covenant_breach
from apps.api.main import app


def _ensure_router_mounted():
    paths = {getattr(route, "path", None) for route in app.routes}
    if "/api/v1/deals/{deal_id}/covenants/breaches" not in paths:
        app.include_router(covenant_breach.router, prefix="/api/v1")


def _create_deal(client, name: str, principal: float = 50_000_000.0) -> str:
    res = client.post(
        "/api/v1/deals",
        json=dict(
            name=name,
            principal=principal,
            annual_revenue=24_000_000.0,
            tenor_months=36,
            rate=0.11,
        ),
    )
    assert res.status_code == 201, res.text
    return res.json()["id"]


def test_compliant_telemetry_does_not_emit_breach(client):
    _ensure_router_mounted()
    deal_id = _create_deal(client, "Zeta Compliant GPU Facility")

    res = client.post(
        f"/api/v1/deals/{deal_id}/covenants/simulate-breach",
        json=dict(
            reference="TELEM-COMP-001",
            utilization_pct=84.5,
            dscr=1.45,
            ltv_pct=68.0,
            ltv_limit_pct=75.0,
            lessee_revenue_shortfall_cents=0,
            cure_window_days=15,
        ),
    )
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["status"] == "COMPLIANT"
    assert body["breached"] is False
    assert body["triggers"] == []
    assert body["telemetry_id"]

    # No breach notices persisted for compliant telemetry
    listed = client.get(f"/api/v1/deals/{deal_id}/covenants/breaches")
    assert listed.status_code == 200
    assert listed.json() == []

    # Telemetry row was persisted and is visible to radar alerts
    alerts = client.get(f"/api/v1/radar/{deal_id}/alerts")
    assert alerts.status_code == 200
    assert alerts.json()["utilization"] == 84.5


def test_breach_triggers_exact_cure_shortfall_and_two_step_cure(client):
    _ensure_router_mounted()
    deal_id = _create_deal(client, "Zeta Cure Window GPU Facility", principal=50_000_000.0)

    # Utilization cliff (< 69.79%), LTV breach (80% > 75%), lessee shortfall ($500,000)
    # principal_cents = 5_000_000_000
    # excess_ltv_cents = round(5_000_000_000 * (80 - 75) / 80) = 312_500_000
    # cure_shortfall_cents = 312_500_000 + 50_000_000 = 362_500_000
    res = client.post(
        f"/api/v1/deals/{deal_id}/covenants/simulate-breach",
        json=dict(
            reference="BREACH-2026-Q1",
            utilization_pct=62.5,
            dscr=0.92,
            ltv_pct=80.0,
            ltv_limit_pct=75.0,
            lessee_revenue_shortfall_cents=50_000_000,
            cure_window_days=15,
        ),
    )
    assert res.status_code == 201, res.text
    breach = res.json()
    assert breach["status"] == "CURE_WINDOW_OPEN"
    assert breach["breached"] is True
    trigger_codes = {t["code"] for t in breach["triggers"]}
    assert trigger_codes == {
        "UTILIZATION_CLIFF",
        "DSCR_FLOOR",
        "LTV_CEILING",
        "LESSEE_REVENUE_SHORTFALL",
    }
    assert breach["cure_shortfall_cents"] == 362_500_000
    assert breach["cured_amount_cents"] == 0
    assert breach["remaining_shortfall_cents"] == 362_500_000

    # Duplicate reference for the same deal is rejected with 409
    dup = client.post(
        f"/api/v1/deals/{deal_id}/covenants/simulate-breach",
        json=dict(
            reference="BREACH-2026-Q1",
            utilization_pct=60.0,
            dscr=0.85,
            ltv_pct=82.0,
            ltv_limit_pct=75.0,
            lessee_revenue_shortfall_cents=10_000_000,
        ),
    )
    assert dup.status_code == 409

    # Step 1: Partial cure payment ($162,500,000 cents)
    breach_id = breach["id"]
    p1 = client.post(
        f"/api/v1/deals/{deal_id}/covenants/breaches/{breach_id}/cure",
        json=dict(
            cure_payment_cents=162_500_000,
            evidence="Wire receipt #WR-101 equity cure injection",
        ),
    )
    assert p1.status_code == 200, p1.text
    after_p1 = p1.json()
    assert after_p1["status"] == "CURE_WINDOW_OPEN"
    assert after_p1["cured_amount_cents"] == 162_500_000
    assert after_p1["remaining_shortfall_cents"] == 200_000_000
    assert len(after_p1["cure_payments"]) == 1

    # Step 2: Final cure payment completes cure ($200,000,000 cents)
    p2 = client.post(
        f"/api/v1/deals/{deal_id}/covenants/breaches/{breach_id}/cure",
        json=dict(
            cure_payment_cents=200_000_000,
            evidence="Wire receipt #WR-102 reserve top-up",
        ),
    )
    assert p2.status_code == 200, p2.text
    after_p2 = p2.json()
    assert after_p2["status"] == "CURED"
    assert after_p2["cured_amount_cents"] == 362_500_000
    assert after_p2["remaining_shortfall_cents"] == 0
    assert len(after_p2["cure_payments"]) == 2

    # Further cure or escalation on an already CURED breach returns 409
    extra_cure = client.post(
        f"/api/v1/deals/{deal_id}/covenants/breaches/{breach_id}/cure",
        json=dict(cure_payment_cents=100, evidence="Duplicate wire"),
    )
    assert extra_cure.status_code == 409

    late_escalate = client.post(
        f"/api/v1/deals/{deal_id}/covenants/breaches/{breach_id}/escalate-default",
        json=dict(
            trigger="borrower_default",
            gross_remarketing_proceeds_cents=10_000_000_00,
            rationale="Should fail because breach is already cured",
        ),
    )
    assert late_escalate.status_code == 409


def test_escalate_default_opens_case_and_propagates_abs_tranche_losses(client):
    _ensure_router_mounted()
    deal_1 = _create_deal(client, "Zeta ABS Defaulted Cluster A", principal=50_000_000.0)
    deal_2 = _create_deal(client, "Zeta ABS Performing Cluster B", principal=50_000_000.0)

    # Create a $100M ABS pool (25% Super-Senior = $25M, 55% Mezzanine = $55M, 20% Equity = $20M)
    pool_res = client.post(
        "/api/v1/portfolio/abs-pools",
        json=dict(
            reference="ABS-BREACH-WATERFALL-2026",
            deal_ids=[deal_1, deal_2],
            super_senior_pct=25.0,
            mezzanine_pct=55.0,
            equity_pct=20.0,
            rvi_floor_pct=25.0,
            stress_loss_pct=80.0,
        ),
    )
    assert pool_res.status_code == 201, pool_res.text
    pool = pool_res.json()

    # Open two breaches to verify most-recent-first ordering in GET /breaches
    b1 = client.post(
        f"/api/v1/deals/{deal_1}/covenants/simulate-breach",
        json=dict(
            reference="BREACH-ESC-001",
            utilization_pct=65.0,
            dscr=0.95,
            ltv_pct=78.0,
            ltv_limit_pct=75.0,
        ),
    )
    assert b1.status_code == 201, b1.text

    b2 = client.post(
        f"/api/v1/deals/{deal_1}/covenants/simulate-breach",
        json=dict(
            reference="BREACH-ESC-002",
            utilization_pct=52.0,
            dscr=0.72,
            ltv_pct=90.0,
            ltv_limit_pct=75.0,
            lessee_revenue_shortfall_cents=125_000_000,
        ),
    )
    assert b2.status_code == 201, b2.text
    breach_2 = b2.json()

    listed = client.get(f"/api/v1/deals/{deal_1}/covenants/breaches")
    assert listed.status_code == 200
    assert [b["reference"] for b in listed.json()] == [
        "BREACH-ESC-002",
        "BREACH-ESC-001",
    ]

    # Escalate uncured breach to default with deterministic remarketing & RVI waterfall:
    # gross = $20M (2_000_000_000), fee 300 bps = $600k (60_000_000), colo cure = $400k (40_000_000)
    # net_remarketing = $19M (1_900_000_000), rvi_payout = $6M (600_000_000)
    # total_recovery = $25M (2_500_000_000), exposure = $50M (5_000_000_000)
    # facility_loss = $25M (2_500_000_000), facility_recovery_pct = 50.0%
    esc = client.post(
        f"/api/v1/deals/{deal_1}/covenants/breaches/{breach_2['id']}/escalate-default",
        json=dict(
            trigger="borrower_default",
            gross_remarketing_proceeds_cents=2_000_000_000,
            remarketing_fee_bps=300,
            colo_cure_cents=40_000_000,
            rvi_payout_cents=600_000_000,
            rationale="Cure window expired with uncured LTV and revenue shortfall",
        ),
    )
    assert esc.status_code == 201, esc.text
    escalated = esc.json()
    assert escalated["status"] == "ESCALATED_TO_DEFAULT"
    case_id = escalated["recovery_case_id"]
    assert case_id

    # Verify a real Case row exists in the DB via /api/v1/recovery/{case_id}
    case_res = client.get(f"/api/v1/recovery/{case_id}")
    assert case_res.status_code == 200, case_res.text
    case_data = case_res.json()
    assert case_data["deal_id"] == deal_1
    assert case_data["trigger"] == "borrower_default"
    assert case_data["breach_id"] == breach_2["id"]

    # Verify integer-cent remarketing & recovery waterfall
    wf = escalated["recovery_waterfall"]
    assert wf["remarketing_fee_cents"] == 60_000_000
    assert wf["net_remarketing_cents"] == 1_900_000_000
    assert wf["total_recovery_cents"] == 2_500_000_000
    assert wf["facility_exposure_cents"] == 5_000_000_000
    assert wf["facility_loss_cents"] == 2_500_000_000
    assert wf["facility_recovery_pct"] == 50.0

    # Verify bottom-up ABS tranche loss propagation: Equity ($20M) wiped, Mezzanine takes $5M, Super-Senior $0
    impacts = [i for i in wf["abs_tranche_impacts"] if i["pool_id"] == pool["id"]]
    assert len(impacts) == 1
    impact = impacts[0]
    assert impact["total_pool_cents"] == 10_000_000_000
    assert [t["name"] for t in impact["tranches"]] == [
        "Equity",
        "Mezzanine",
        "Super-Senior",
    ]
    by_name = {t["name"]: t for t in impact["tranches"]}
    assert by_name["Equity"]["loss_cents"] == 2_000_000_000
    assert by_name["Equity"]["remaining_principal_cents"] == 0
    assert by_name["Mezzanine"]["loss_cents"] == 500_000_000
    assert by_name["Mezzanine"]["remaining_principal_cents"] == 5_000_000_000
    assert by_name["Super-Senior"]["loss_cents"] == 0
    assert by_name["Super-Senior"]["remaining_principal_cents"] == 2_500_000_000
    assert sum(t["loss_cents"] for t in impact["tranches"]) == min(
        wf["facility_loss_cents"], impact["total_pool_cents"]
    )

    # Re-escalating an already escalated breach returns 409
    dup_esc = client.post(
        f"/api/v1/deals/{deal_1}/covenants/breaches/{breach_2['id']}/escalate-default",
        json=dict(
            trigger="borrower_default",
            gross_remarketing_proceeds_cents=2_000_000_000,
            rationale="Duplicate escalation",
        ),
    )
    assert dup_esc.status_code == 409
