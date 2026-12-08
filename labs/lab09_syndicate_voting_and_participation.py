#!/usr/bin/env python3
"""Lab 09: GPU Loan Syndication Voting Asymmetry & Participation Risk.

Deterministic Zero-GPU verification of:
1. Empirical lead vs. participant seat split (Banks 105/70, Private Credit 19/8,
   Insurers & Pensions 0/4) from American Compute's 88-deal syndication tracker.
2. Majority (51%) vs. unanimous (100%) waiver voting in an 8-lender $1.85B
   syndicate, showing how a sub-participant buying a slice from a lead bank
   has 0% direct blocking power when the lead grants a 90-day delivery waiver
   while GPU collateral depreciates.
"""
from __future__ import annotations


def simulate() -> dict:
    # Observed seat totals from amcompute.com/gpu-loan-syndication (Dec 2026)
    bank_lead, bank_part = 105, 70
    pc_lead, pc_part = 19, 8
    insurer_lead, insurer_part = 0, 4
    total_leads = bank_lead + pc_lead + 11 + 4 + 4 + insurer_lead + 1 + 1 + 0
    bank_lead_share_pct = round(100.0 * bank_lead / total_leads, 2)

    # Stylized 8-lender $1.85B syndicate (integer cents)
    facility_cents = 1_850_000_000 * 100
    # 2 leads hold 30% each (60% combined), 6 participants hold ~6.67% each;
    # one insurer buys a 10% sub-participation out of Lead A's 30% ticket.
    lead_a_cents = facility_cents * 30 // 100
    lead_b_cents = facility_cents * 30 // 100
    sub_participant_cents = facility_cents * 10 // 100  # carved from Lead A
    lead_a_net_cents = lead_a_cents - sub_participant_cents
    direct_participants_cents = facility_cents - lead_a_cents - lead_b_cents

    assert lead_a_net_cents + sub_participant_cents + lead_b_cents + direct_participants_cents == facility_cents

    # Operational covenant waiver requires >50% of lenders of record.
    # Both leads vote YES (60% of record) even though sub-participant objects.
    yes_vote_record_bps = (lead_a_cents + lead_b_cents) * 10_000 // facility_cents
    majority_waiver_passes = yes_vote_record_bps > 5_000
    sub_participant_direct_vote_bps = 0

    # If the 90-day waiver coincides with a 15% collateral mark drop and default:
    immediate_recovery_bps = 8_500  # 85% recovery without waiver delay
    delayed_recovery_bps = 7_000    # 70% recovery after 90-day depreciation
    sub_participant_extra_loss_cents = (
        sub_participant_cents * (immediate_recovery_bps - delayed_recovery_bps) // 10_000
    )

    assert majority_waiver_passes is True
    assert sub_participant_direct_vote_bps == 0
    assert sub_participant_extra_loss_cents > 0

    return {
        "lab_id": "lab09_syndicate_voting_and_participation",
        "topic": "GPU Loan Syndication, Majority Waivers, and Sub-Participation Asymmetry",
        "fundamental_limit": "incentive_or_proxy_gap",
        "metrics": {
            "bank_lead_seat_share_pct": bank_lead_share_pct,
            "insurer_lead_seats": insurer_lead,
            "insurer_participant_seats": insurer_part,
            "leads_record_vote_pct": round(yes_vote_record_bps / 100.0, 2),
            "majority_waiver_passes_over_objection": majority_waiver_passes,
            "sub_participant_direct_vote_pct": sub_participant_direct_vote_bps / 100.0,
            "sub_participant_extra_loss_usd": sub_participant_extra_loss_cents // 100,
        },
    }


if __name__ == "__main__":
    import json
    print(json.dumps(simulate(), indent=2))
