"""End-to-end tests for Phase 3 Capital Markets Endgame: Multi-Facility GPU ABS Waterfall & Replay."""

from copy import deepcopy
import pytest

from apps.api.securitization import (
    _percentage_cents,
    _single_deal_share_exceeds_cap,
    verify_abs_pool,
)
from test_facility import facility


@pytest.mark.parametrize(
    ("total_cents", "percentage", "expected"),
    [(2_500, 1.92, 48), (2_500, 1.94, 49), (2_500, 2.04, 51), (5_000, 0.01, 1)],
)
def test_pool_percentage_converts_cents_with_exact_half_up_rounding(
    total_cents, percentage, expected
):
    assert _percentage_cents(total_cents, percentage) == expected


@pytest.mark.parametrize(
    ("total_cents", "percentage"),
    [(True, 1.0), (-1, 1.0), (100, -0.1), (100, float("nan")), (100, float("inf"))],
)
def test_pool_percentage_rejects_invalid_money_or_rate(total_cents, percentage):
    with pytest.raises(ValueError):
        _percentage_cents(total_cents, percentage)


@pytest.mark.parametrize(
    ("contributions", "expected"),
    [([60_000, 40_000], False), ([60_001, 39_999], True), ([60_000, 40_001], False)],
)
def test_concentration_cap_uses_exact_integer_contributions(contributions, expected):
    members = [dict(contribution_cents=value) for value in contributions]
    assert _single_deal_share_exceeds_cap(members) is expected


def test_abs_pool_rejects_concentration_hidden_by_display_rounding(client):
    facilities = [facility(client), facility(client)]
    for base, commitment_cents in zip(facilities, (60_001, 39_999), strict=True):
        client.post(
            base + "/facility-opening",
            json=dict(
                as_of="2026-12-06",
                redraw_policy="revolving",
                commitment_cents=commitment_cents,
                outstanding_cents=0,
                external_reserved_cents=0,
                encumbered_racks=[],
                source="synthetic concentration boundary test",
            ),
        ).raise_for_status()

    pool = client.post(
        "/api/v1/portfolio/abs-pools",
        json=dict(
            reference="Synthetic-Concentration-60.001",
            deal_ids=[base.rsplit("/", 1)[-1] for base in facilities],
            super_senior_pct=25.0,
            mezzanine_pct=55.0,
            equity_pct=20.0,
            rvi_floor_pct=25.0,
            stress_loss_pct=80.0,
        ),
    )
    assert pool.status_code == 201, pool.text
    body = pool.json()
    assert body["max_single_deal_share_pct"] == 60.0  # rounded display field
    assert any("exceeds 60% cap" in flag for flag in body["rating_flags"])
    replay = client.post(f"/api/v1/portfolio/abs-pools/{body['id']}/verify")
    assert replay.status_code == 200, replay.text
    assert replay.json()["verified"] is True


def test_abs_pool_rvi_protected_super_senior_waterfall_and_replay(client):
    # Create two equal-sized facilities so neither exceeds the 60% single-deal concentration cap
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
                commitment_cents=50_000_000_00,  # $50M each -> $100M total pool
                outstanding_cents=0,
                external_reserved_cents=0,
                encumbered_racks=[],
                source="ABS pool opening",
            ),
        ).raise_for_status()

    # Structure 25% Super-Senior / 55% Mezzanine / 20% Equity with 25% RVI floor under 85% crash
    res = client.post(
        "/api/v1/portfolio/abs-pools",
        json=dict(
            reference="ComputeCredit-ABS-2026-1",
            deal_ids=[deal_1, deal_2],
            super_senior_pct=25.0,
            mezzanine_pct=55.0,
            equity_pct=20.0,
            rvi_floor_pct=25.0,
            stress_loss_pct=85.0,
        ),
    )
    assert res.status_code == 201, res.text
    pool = res.json()

    assert pool["total_pool_cents"] == 100_000_000_00
    assert pool["rvi_floor_cents"] == 25_000_000_00
    # 85% gross loss ($85M) capped at 75% ($75M) by 25% RVI floor -> $10M RVI payout
    assert pool["gross_stress_loss_cents"] == 85_000_000_00
    assert pool["rvi_payout_cents"] == 10_000_000_00
    assert pool["net_loss_after_rvi_cents"] == 75_000_000_00

    # Bottom-up waterfall: Equity ($20M) wiped, Mezzanine ($55M) wiped, Super-Senior ($25M) = $0 loss!
    tranches = {t["name"]: t for t in pool["tranches"]}
    assert sum(t["principal_cents"] for t in pool["tranches"]) == pool["total_pool_cents"]
    assert tranches["Equity"]["loss_cents"] == 20_000_000_00
    assert tranches["Mezzanine"]["loss_cents"] == 55_000_000_00
    assert tranches["Super-Senior"]["loss_cents"] == 0
    assert tranches["Super-Senior"]["recovery_pct"] == 100.0
    assert pool["super_senior_loss_cents"] == 0
    assert "A3 / A-" in pool["indicative_senior_tier"]

    # Independent replay verification endpoint + tamper detection
    replay = client.post(f"/api/v1/portfolio/abs-pools/{pool['id']}/verify")
    assert replay.status_code == 200, replay.text
    assert replay.json()["verified"] is True

    tampered = deepcopy(pool)
    tampered["super_senior_loss_cents"] = 1
    with pytest.raises(ValueError, match="waterfall"):
        verify_abs_pool(tampered)

    # Idempotent retry succeeds; conflicting reference returns 409
    assert (
        client.post(
            "/api/v1/portfolio/abs-pools",
            json=dict(
                reference="ComputeCredit-ABS-2026-1",
                deal_ids=[deal_1, deal_2],
                super_senior_pct=25.0,
                mezzanine_pct=55.0,
                equity_pct=20.0,
                rvi_floor_pct=25.0,
                stress_loss_pct=85.0,
            ),
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/portfolio/abs-pools",
            json=dict(
                reference="ComputeCredit-ABS-2026-1",
                deal_ids=[deal_1, deal_2],
                super_senior_pct=25.0,
                mezzanine_pct=55.0,
                equity_pct=20.0,
                rvi_floor_pct=10.0,
                stress_loss_pct=85.0,
            ),
        ).status_code
        == 409
    )
