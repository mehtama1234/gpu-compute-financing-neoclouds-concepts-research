#!/usr/bin/env python3
"""Zero-GPU Lab 06: Vendor Capacity Backstop vs EDP Property Insurance vs RVI Floor."""


def simulate() -> dict:
    # $10M H100 fleet (American Compute RVI Primer 2026), $7M loan, year-3 residual shock
    fleet_cost_m = 10.0
    loan_remaining_yr3_m = 4.2
    severe_slump_resale_m = 3.0  # Lower band ($3M on $10M fleet)
    rvi_insured_floor_m = 4.5  # Contractual RVI floor on eligible trigger sale
    rvi_premium_m = 0.35

    # Payouts under a year-3 market resale crash (no physical fire, capacity backstop ended or non-resale)
    edp_property_payout_m = 0.0  # Covers fire/water/theft only
    vendor_capacity_resale_payout_m = 0.0  # Covers unsold hours, zero signed used-GPU resale guarantee
    rvi_payout_m = round(max(0.0, rvi_insured_floor_m - severe_slump_resale_m), 2)

    unprotected_recovery_m = severe_slump_resale_m
    rvi_protected_recovery_m = round(severe_slump_resale_m + rvi_payout_m - rvi_premium_m, 2)

    unprotected_loss_m = round(max(0.0, loan_remaining_yr3_m - unprotected_recovery_m), 2)
    rvi_protected_loss_m = round(max(0.0, loan_remaining_yr3_m - rvi_protected_recovery_m), 2)

    return {
        "lab_id": "lab06_vendor_backstop_vs_rvi",
        "topic": "NVIDIA Financing Backstops, Residual Value Insurance, and Circular Credit Risk",
        "fundamental_limit": "incentive_or_proxy_gap",
        "metrics": {
            "fleet_purchase_cost_m": fleet_cost_m,
            "loan_balance_yr3_m": loan_remaining_yr3_m,
            "slump_market_resale_m": severe_slump_resale_m,
            "edp_property_payout_on_price_drop_m": edp_property_payout_m,
            "vendor_capacity_backstop_resale_payout_m": vendor_capacity_resale_payout_m,
            "rvi_floor_m": rvi_insured_floor_m,
            "rvi_payout_m": rvi_payout_m,
            "unprotected_lender_loss_m": unprotected_loss_m,
            "rvi_protected_lender_loss_m": rvi_protected_loss_m,
        },
        "takeaway": (
            f"In a year-3 resale crash to ${severe_slump_resale_m}M on a $10M fleet, physical EDP insurance and vendor capacity "
            f"backstops both pay $0.0M (leaving a ${unprotected_loss_m}M loss), whereas a ${rvi_insured_floor_m}M RVI floor "
            f"cuts net lender loss to ${rvi_protected_loss_m}M."
        ),
    }


if __name__ == "__main__":
    import json
    print(json.dumps(simulate(), indent=2))
