#!/usr/bin/env python3
"""Lab 11: GPU Loan Spread Compression & Offtaker Credit-Tier Economics.

Deterministic Zero-GPU verification of:
1. Empirical spread compression from CoreWeave DDTL 1.0 (Aug 2023: SOFR+962 bps)
   to IG-backed 2026 bank syndicates (SOFR+225 bps, median SOFR+237.5 bps) vs.
   non-IG customer floating loans (median SOFR+475 bps) at FRBNY SOFR 398 bps.
2. Impact of Basel slotting advance rates (80% Strong IG vs. 50% Weak B/B-) on
   required sponsor equity and annual debt interest for an identical $100M cluster.
"""
from __future__ import annotations


def simulate() -> dict:
    sofr_bps = 398  # Nov 27, 2026 FRBNY fixing
    spread_2023_bps = 962
    spread_2026_ig_min_bps = 225
    spread_2026_ig_median_bps = 238  # 237.5 bps rounded for integer-bps calc
    spread_2026_other_median_bps = 475

    compression_2023_to_2026_ig_bps = spread_2023_bps - spread_2026_ig_min_bps
    ig_vs_other_spread_gap_bps = spread_2026_other_median_bps - spread_2026_ig_median_bps

    # Identical $100M GPU cluster financed under Strong IG vs. Weak B/B- offtaker
    cluster_cost_cents = 100_000_000 * 100
    ig_advance_pct = 80
    weak_advance_pct = 50

    ig_debt_cents = cluster_cost_cents * ig_advance_pct // 100
    ig_equity_cents = cluster_cost_cents - ig_debt_cents
    weak_debt_cents = cluster_cost_cents * weak_advance_pct // 100
    weak_equity_cents = cluster_cost_cents - weak_debt_cents

    ig_all_in_bps = sofr_bps + spread_2026_ig_median_bps
    other_all_in_bps = sofr_bps + spread_2026_other_median_bps
    ig_annual_interest_per_100m_debt_cents = cluster_cost_cents * ig_all_in_bps // 10_000
    other_annual_interest_per_100m_debt_cents = cluster_cost_cents * other_all_in_bps // 10_000
    annual_interest_penalty_per_100m_cents = (
        other_annual_interest_per_100m_debt_cents - ig_annual_interest_per_100m_debt_cents
    )

    assert compression_2023_to_2026_ig_bps == 737
    assert weak_equity_cents > ig_equity_cents
    assert annual_interest_penalty_per_100m_cents > 0

    return {
        "lab_id": "lab11_spread_compression_and_offtaker_rating",
        "topic": "2023-2026 Spread Compression & Offtaker Credit-Tier Advance Rates",
        "fundamental_limit": "information",
        "metrics": {
            "compression_2023_to_2026_ig_bps": compression_2023_to_2026_ig_bps,
            "ig_vs_other_median_gap_bps": ig_vs_other_spread_gap_bps,
            "ig_all_in_rate_pct": round(ig_all_in_bps / 100.0, 2),
            "other_all_in_rate_pct": round(other_all_in_bps / 100.0, 2),
            "ig_equity_required_on_100m_usd": ig_equity_cents // 100,
            "weak_equity_required_on_100m_usd": weak_equity_cents // 100,
            "annual_interest_penalty_per_100m_debt_usd": annual_interest_penalty_per_100m_cents // 100,
        },
    }


if __name__ == "__main__":
    import json
    print(json.dumps(simulate(), indent=2))
