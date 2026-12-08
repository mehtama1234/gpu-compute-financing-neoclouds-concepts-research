#!/usr/bin/env python3
"""Lab 10: Delayed-Draw Term Loan (DDTL) Commitment Drag & Serial-Gated Draws.

Deterministic Zero-GPU verification of:
1. Undrawn commitment fee step-up (20 bps -> 40 bps after 6 months, DigitalOcean
   $725M benchmark) vs. full lump-sum interest carry (SOFR 3.98% + 2.75% = 6.73%)
   during a 90-day colocation energization delay.
2. Stranded debt exposure when a tranche is released against a pre-delivery
   quote vs. gated by LTA serial receipt and 72-hour burn-in if delay exceeds
   the offtaker's 45-day termination cutoff.
"""
from __future__ import annotations


def simulate() -> dict:
    # Exact integer-cent facility model ($725M DDTL split into 3 equal tranches)
    facility_cents = 725_000_000 * 100
    tranche_cents = facility_cents // 3
    # Rates in basis points (100 bps = 1%)
    all_in_rate_bps = 673       # 3.98% SOFR + 2.75% spread
    undrawn_early_bps = 20      # Months 1-6
    undrawn_stepup_bps = 40     # Months 7-12

    # 90-day delay on Tranche 2 & Tranche 3 (months 7-9, after step-up)
    delayed_undrawn_cents = facility_cents - tranche_cents
    lump_sum_idle_interest_cents = delayed_undrawn_cents * all_in_rate_bps * 90 // (10_000 * 365)
    ddtl_undrawn_fee_cents = delayed_undrawn_cents * undrawn_stepup_bps * 90 // (10_000 * 365)
    carry_saved_by_ddtl_cents = lump_sum_idle_interest_cents - ddtl_undrawn_fee_cents

    # Offtaker missed-delivery cancellation cutoff = 45 days; actual delay = 90 days
    offtake_cure_days = 45
    actual_delay_days = 90
    offtaker_can_terminate = actual_delay_days > offtake_cure_days

    # Quote-based draw releases Tranche 2 before energization; serial-gated holds it
    stranded_quote_draw_cents = tranche_cents if offtaker_can_terminate else 0
    stranded_lta_gated_cents = 0

    assert carry_saved_by_ddtl_cents > 0
    assert offtaker_can_terminate is True
    assert stranded_quote_draw_cents > stranded_lta_gated_cents

    return {
        "lab_id": "lab10_ddtl_commitment_and_covenant_breach",
        "topic": "DDTL Undrawn Fee Carry vs. Quote-Released Stranded Exposure",
        "fundamental_limit": "feedback_or_delay",
        "metrics": {
            "facility_usd": facility_cents // 100,
            "lump_sum_90d_idle_interest_usd": lump_sum_idle_interest_cents // 100,
            "ddtl_90d_undrawn_fee_usd": ddtl_undrawn_fee_cents // 100,
            "carry_saved_by_ddtl_usd": carry_saved_by_ddtl_cents // 100,
            "offtaker_termination_triggered": offtaker_can_terminate,
            "stranded_debt_quote_draw_usd": stranded_quote_draw_cents // 100,
            "stranded_debt_lta_gated_usd": stranded_lta_gated_cents // 100,
        },
    }


if __name__ == "__main__":
    import json
    print(json.dumps(simulate(), indent=2))
