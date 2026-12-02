#!/usr/bin/env python3
"""Zero-GPU Lab 05: Serial Deployment Schedule Delay & Negative Interest Carry."""


def simulate() -> dict:
    # $80M drawn equipment + fit-out facility at 9.5% interest during deployment
    drawn_debt_m = 80.0
    annual_rate = 0.095
    daily_interest_usd = (drawn_debt_m * 1_000_000.0 * annual_rate) / 365.0
    daily_colo_standby_usd = 14_000.0  # Reserved power/cage standby charges

    # Serial critical path (days)
    baseline_days = {
        "substation_energization": 45,
        "liquid_cooling_fitout": 30,
        "oem_delivery": 25,
        "cabling_and_burnin": 20,
    }
    offtake_outside_cutoff_days = 150  # 30-day buffer over 120-day baseline

    baseline_total = sum(baseline_days.values())
    delayed_substation_slip = 45  # 45-day utility switchgear slip
    delayed_total = baseline_total + delayed_substation_slip
    breaches_cutoff = delayed_total > offtake_outside_cutoff_days

    negative_carry_baseline_usd = round(baseline_total * (daily_interest_usd + daily_colo_standby_usd), 2)
    negative_carry_delayed_usd = round(delayed_total * (daily_interest_usd + daily_colo_standby_usd), 2)
    extra_burn_usd = round(negative_carry_delayed_usd - negative_carry_baseline_usd, 2)

    return {
        "lab_id": "lab05_colocation_schedule_delay",
        "topic": "Colocation Contracts, Power Delivery, and Deployment Schedule Risk",
        "fundamental_limit": "waiting_or_movement",
        "metrics": {
            "baseline_rfs_days": baseline_total,
            "offtake_cancellation_cutoff_days": offtake_outside_cutoff_days,
            "delayed_rfs_days": delayed_total,
            "breaches_offtake_cutoff": breaches_cutoff,
            "daily_interest_and_standby_usd": round(daily_interest_usd + daily_colo_standby_usd, 2),
            "baseline_pre_revenue_burn_usd": negative_carry_baseline_usd,
            "delayed_pre_revenue_burn_usd": negative_carry_delayed_usd,
            "extra_burn_from_45d_slip_usd": extra_burn_usd,
        },
        "takeaway": (
            f"A 45-day substation slip pushes Ready-for-Service from {baseline_total} to {delayed_total} days "
            f"(breaching the {offtake_outside_cutoff_days}-day buyer cancellation cutoff) while burning an extra "
            f"${extra_burn_usd:,.0f} in pre-revenue interest and standby fees."
        ),
    }


if __name__ == "__main__":
    import json
    print(json.dumps(simulate(), indent=2))
