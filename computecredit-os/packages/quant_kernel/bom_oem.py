#!/usr/bin/env python3
"""Zero-GPU Lab 07: BOM Overpayment & OEM Warranty/Cooling Resale Haircut."""


def simulate() -> dict:
    # 64 nodes x 8 H100 GPUs = 512 GPUs
    nodes = 64
    fair_node_bom_usd = 280_000.0
    inflated_node_bom_usd = 315_000.0  # +12.5% opaque BOM markup

    fair_cluster_m = round((nodes * fair_node_bom_usd) / 1e6, 2)
    inflated_cluster_m = round((nodes * inflated_node_bom_usd) / 1e6, 2)
    # Lender advances 70% of invoice price
    loan_fair_m = round(fair_cluster_m * 0.70, 2)
    loan_inflated_m = round(inflated_cluster_m * 0.70, 2)

    # Effective day-1 LTV against true fair market value
    true_day1_ltv_fair_pct = round((loan_fair_m / fair_cluster_m) * 100.0, 1)
    true_day1_ltv_inflated_pct = round((loan_inflated_m / fair_cluster_m) * 100.0, 1)

    # Year-2 liquidation: Tier-1 OEM transferable warranty (55% of fair) vs non-transferable custom build (38% of fair)
    tier1_resale_m = round(fair_cluster_m * 0.55, 2)
    custom_resale_m = round(fair_cluster_m * 0.38, 2)

    return {
        "lab_id": "lab07_bom_oem_haircut",
        "topic": "Reading the BOM, Ampere-to-Blackwell Economics, and OEM/ODM Supply Chains",
        "fundamental_limit": "boundary_constraint",
        "metrics": {
            "nodes": nodes,
            "fair_cluster_bom_m": fair_cluster_m,
            "inflated_cluster_bom_m": inflated_cluster_m,
            "bom_overpayment_m": round(inflated_cluster_m - fair_cluster_m, 2),
            "true_day1_ltv_audited_bom_pct": true_day1_ltv_fair_pct,
            "true_day1_ltv_inflated_bom_pct": true_day1_ltv_inflated_pct,
            "yr2_tier1_oem_resale_m": tier1_resale_m,
            "yr2_custom_no_warranty_resale_m": custom_resale_m,
            "oem_liquidity_advantage_m": round(tier1_resale_m - custom_resale_m, 2),
        },
        "takeaway": (
            f"A 12.5% BOM overcharge on 64 nodes silently lifts true day-1 LTV from {true_day1_ltv_fair_pct}% to "
            f"{true_day1_ltv_inflated_pct}%, while choosing a non-transferable custom build cuts year-2 resale by "
            f"${round(tier1_resale_m - custom_resale_m, 2)}M."
        ),
    }


if __name__ == "__main__":
    import json
    print(json.dumps(simulate(), indent=2))
