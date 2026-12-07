"""End-to-end tests for Monthly ABS Trustee Waterfall, Turbo Rapid-Amortization Trigger & Hash-Chained Replay."""

from copy import deepcopy
import json
import pytest

from apps.api.abs_trustee import (
    _monthly_charge_cents,
    run_monthly_waterfall,
    verify_remittance_chain,
)
from test_facility import facility


@pytest.mark.parametrize(
    ("principal_cents", "rate_bps", "expected"),
    [(58_800, 1, 0), (60_000, 1, 1), (61_200, 1, 1), (12_000_000, 100, 10_000)],
)
def test_monthly_charge_uses_exact_half_up_cent_rounding(
    principal_cents, rate_bps, expected
):
    assert _monthly_charge_cents(principal_cents, rate_bps) == expected


@pytest.mark.parametrize(
    ("principal_cents", "rate_bps"), [(-1, 1), (100, -1), (True, 1), (100, 1.0)]
)
def test_monthly_charge_rejects_non_integer_or_negative_inputs(
    principal_cents, rate_bps
):
    with pytest.raises(ValueError):
        _monthly_charge_cents(principal_cents, rate_bps)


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

    # Caller-asserted cash is not an accepted remittance source.
    manual_post = client.post(
        remit_url,
        json=dict(period_ref="manual-cash-bypass", collected_cash_cents=3_000_000_00),
    )
    assert manual_post.status_code != 201

    opening_balances = {
        tranche["name"]: tranche["principal_cents"] for tranche in pool["tranches"]
    }
    # Deterministic synthetic cash scenario exercises the healthy waterfall math.
    normal = run_monthly_waterfall(
        opening_balances,
        3_000_000_00,
        50,
        650,
        1100,
        500_000_00,
        500_000_00,
        [],
    )
    assert normal["waterfall"]["super_senior_principal_paid_cents"] == 500_000_00
    assert normal["waterfall"]["equity_distribution_paid_cents"] > 0

    # The live collector has no verified receipts in this fixture and therefore posts zero cash.
    p1 = client.post(
        remit_url + "/collect",
        json=dict(
            period_ref="2026-12",
            servicing_fee_bps=50,
            super_senior_coupon_bps=650,
            mezzanine_coupon_bps=1100,
            scheduled_senior_principal_cents=500_000_00,
            scheduled_mezz_principal_cents=500_000_00,
        ),
    )
    assert p1.status_code == 201, p1.text
    r1 = p1.json()
    assert r1["collected_cash_cents"] == 0
    assert r1["cash_sources"] == []
    assert r1["rapid_amortization"] is False
    assert r1["waterfall"]["super_senior_principal_paid_cents"] == 0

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

    turbo = run_monthly_waterfall(
        opening_balances,
        3_000_000_00,
        50,
        650,
        1100,
        500_000_00,
        500_000_00,
        ["synthetic test trigger"],
    )
    assert turbo["waterfall"]["equity_distribution_paid_cents"] == 0
    assert turbo["waterfall"]["mezzanine_principal_paid_cents"] == 0
    assert turbo["waterfall"]["super_senior_principal_paid_cents"] > 2_000_000_00

    # The telemetry trigger changes mode, while cash remains limited to verified sources.
    p2 = client.post(
        remit_url + "/collect",
        json=dict(
            period_ref="2027-01",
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
    assert r2["collected_cash_cents"] == 0
    assert r2["cash_sources"] == []
    assert any("Telemetry draw gate HOLD" in reason for reason in r2["trigger_reasons"])
    assert r2["waterfall"]["equity_distribution_paid_cents"] == 0
    assert r2["waterfall"]["super_senior_principal_paid_cents"] == 0
    assert r2["prev_sha256"] == r1["remittance_sha256"]

    # Independent multi-period hash-chain verification endpoint
    verified = client.post(remit_url + "/verify")
    assert verified.status_code == 200, verified.text
    v = verified.json()
    assert v["verified"] is True
    assert v["periods_verified"] == 2
    assert v["cash_source_manifests_bound"] == 2
    assert v["final_balances"] == r2["closing_balances"]

    # Tamper detection: changing 1 cent in Period 1 breaks Period 2 hash chain / digest
    chain = client.get(remit_url).json()
    tampered = deepcopy(chain)
    tampered[0].pop("cash_sources")
    tampered[0].pop("cash_source_binding_version")
    with pytest.raises(ValueError, match="digest"):
        verify_remittance_chain(pool, tampered)
