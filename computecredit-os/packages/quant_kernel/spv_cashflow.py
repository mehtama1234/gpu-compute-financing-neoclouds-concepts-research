#!/usr/bin/env python3
"""Zero-GPU Lab 01: SPV Spread Compression & Offtake Cancellation Shock."""


def simulate() -> dict:
    principal_m = 100.0
    term_years = 3
    sofr_pct = 4.25

    # Verified spread bands from Houlihan Lokey Q1 2026 & Peony 2026
    spv_ig_spread_bps = 225  # CoreWeave Mar 2026 Moody's A3 / DBRS A (low)
    private_credit_spread_bps = 850  # 2023 first GPU-backed facility
    parent_unsecured_yield_pct = 14.04  # Tracked CoreWeave bonds Oct 2026

    ig_rate = (sofr_pct + spv_ig_spread_bps / 100.0) / 100.0
    pc_rate = (sofr_pct + private_credit_spread_bps / 100.0) / 100.0
    parent_rate = parent_unsecured_yield_pct / 100.0

    # Simple 3-year interest cost on amortizing average balance (~60% avg principal)
    avg_bal = principal_m * 0.60
    ig_interest_m = round(avg_bal * ig_rate * term_years, 2)
    pc_interest_m = round(avg_bal * pc_rate * term_years, 2)
    parent_interest_m = round(avg_bal * parent_rate * term_years, 2)

    # Delivery-delay cancellation shock: if offtaker walks, spot revenue drops 55%
    contracted_annual_rev_m = 48.0
    spot_fallback_annual_rev_m = contracted_annual_rev_m * 0.45
    annual_debt_service_m = principal_m / term_years + (principal_m * 0.60 * ig_rate)
    dscr_contracted = round(contracted_annual_rev_m / annual_debt_service_m, 2)
    dscr_cancelled_spot = round(spot_fallback_annual_rev_m / annual_debt_service_m, 2)

    return {
        "lab_id": "lab01_spv_debt_stack",
        "topic": "SPV Debt Stack, Private Credit vs ABS, and Compute Offtake Underwriting",
        "fundamental_limit": "incentive_or_proxy_gap",
        "metrics": {
            "principal_usd_m": principal_m,
            "spv_ig_all_in_rate_pct": round(ig_rate * 100, 2),
            "private_credit_all_in_rate_pct": round(pc_rate * 100, 2),
            "parent_unsecured_yield_pct": parent_unsecured_yield_pct,
            "spread_compression_bps": private_credit_spread_bps - spv_ig_spread_bps,
            "interest_saved_spv_vs_private_credit_m": round(pc_interest_m - ig_interest_m, 2),
            "interest_saved_spv_vs_parent_m": round(parent_interest_m - ig_interest_m, 2),
            "dscr_with_ig_offtake": dscr_contracted,
            "dscr_after_delivery_cancellation_to_spot": dscr_cancelled_spot,
        },
        "takeaway": (
            f"Ring-fencing an investment-grade offtake compresses spreads by {private_credit_spread_bps - spv_ig_spread_bps} bps "
            f"(saving ${round(pc_interest_m - ig_interest_m, 2)}M interest per $100M loan), but missing a delivery cure window drops "
            f"DSCR from {dscr_contracted}x to {dscr_cancelled_spot}x."
        ),
    }


if __name__ == "__main__":
    import json
    print(json.dumps(simulate(), indent=2))
