"""End-to-end tests for Monthly ABS Trustee Waterfall, Turbo Rapid-Amortization Trigger & Hash-Chained Replay."""

from copy import deepcopy
import json
import pytest

from apps.api.abs_trustee import verify_remittance_chain
from test_facility import facility


def test_monthly_abs_trustee_normal_then_turbo_sweep_and_chain_replay(
    client, monkeypatch
):
    monkeypatch.setenv("CUSTODIANS", json.dumps({"collector": "test-sensor"}))
    base_1 = facility(client)
    base_2 = facility(client)
    deal_1 = base_1.split("/")[-1]
    deal_2 = base_2.split("/")[-1]

    for base in (base_1, base_2):
        client.post(
            base + "/facility-opening",
            json=dict(
                as_of="2020-11-20",
                redraw_policy="revolving",
                commitment_cents=50_000_000_00,  # $50M each -> $100M pool
                outstanding_cents=0,
                external_reserved_cents=0,
                encumbered_racks=[],
                source="ABS trustee test opening",
            ),
        ).raise_for_status()

    pool = client.post(
        "/api/v1/portfolio/abs-pools",
        json=dict(
            reference="ComputeCredit-ABS-Trustee-2026",
            deal_ids=[deal_1, deal_2],
            super_senior_pct=25.0,  # $25M
            mezzanine_pct=55.0,  # $55M
            equity_pct=20.0,  # $20M
            rvi_floor_pct=25.0,
            stress_loss_pct=80.0,
        ),
    ).json()
    pool_id = pool["id"]
    remit_url = f"/api/v1/portfolio/abs-pools/{pool_id}/remittances"

    # Period 1 (Healthy Pool): Normal mode -> scheduled principal paid, excess spread flows to Equity
    p1 = client.post(
        remit_url,
        json=dict(
            period_ref="2026-12",
            collected_cash_cents=3_000_000_00,  # $3.0M collected
            servicing_fee_bps=50,
            super_senior_coupon_bps=650,
            mezzanine_coupon_bps=1100,
            scheduled_senior_principal_cents=500_000_00,  # $500k scheduled
            scheduled_mezz_principal_cents=500_000_00,
        ),
    )
    assert p1.status_code == 201, p1.text
    r1 = p1.json()
    assert r1["rapid_amortization"] is False
    assert r1["waterfall"]["super_senior_principal_paid_cents"] == 500_000_00
    assert r1["waterfall"]["equity_distribution_paid_cents"] > 0
    assert r1["closing_balances"]["Super-Senior"] == 24_500_000_00

    # Period 2 Trigger: Deal 1 slips below 69.79% utilization cliff & records a DrawGateSnapshot HOLD
    client.post(
        f"/api/v1/radar/{deal_1}/telemetry",
        headers={"Authorization": "Bearer test-sensor"},
        json=dict(
            utilization=55.0,
            runway=18.0,
            dscr=0.9,
            ltv=70.0,
            limit=80.0,
            arrears=False,
            serial_drift=False,
            deferral=False,
        ),
    ).raise_for_status()
    client.post(
        f"/api/v1/radar/{deal_1}/evaluate-draw-gate",
        json=dict(reference="gate-abs-turbo-trigger"),
    ).raise_for_status()

    # Period 2 (Turbo Rapid-Amortization): $0 to Equity, 100% of remaining cash sweeps to Super-Senior!
    p2 = client.post(
        remit_url,
        json=dict(
            period_ref="2027-01",
            collected_cash_cents=3_000_000_00,
            servicing_fee_bps=50,
            super_senior_coupon_bps=650,
            mezzanine_coupon_bps=1100,
            scheduled_senior_principal_cents=500_000_00,
            scheduled_mezz_principal_cents=500_000_00,
        ),
    )
    assert p2.status_code == 201, p2.text
    r2 = p2.json()
    assert r2["rapid_amortization"] is True
    assert any("Telemetry draw gate HOLD" in reason for reason in r2["trigger_reasons"])
    assert r2["waterfall"]["equity_distribution_paid_cents"] == 0
    assert r2["waterfall"]["mezzanine_principal_paid_cents"] == 0
    # Super-Senior receives > $2.3M accelerated turbo paydown (far above $500k scheduled)
    assert r2["waterfall"]["super_senior_principal_paid_cents"] > 2_000_000_00
    assert r2["prev_sha256"] == r1["remittance_sha256"]

    # Independent multi-period hash-chain verification endpoint
    verified = client.post(remit_url + "/verify")
    assert verified.status_code == 200, verified.text
    v = verified.json()
    assert v["verified"] is True
    assert v["periods_verified"] == 2
    assert v["final_balances"] == r2["closing_balances"]

    # Tamper detection: changing 1 cent in Period 1 breaks Period 2 hash chain / digest
    chain = client.get(remit_url).json()
    tampered = deepcopy(chain)
    tampered[0]["collected_cash_cents"] += 1
    with pytest.raises(ValueError, match="digest"):
        verify_remittance_chain(pool, tampered)
