#!/usr/bin/env python3
"""Zero-GPU Lab 03: Neocloud Utilization Cliff & Own-vs-Rent TCO."""


def simulate() -> dict:
    # Calibrated to 1,024-GPU H100 cluster (ModulEdge / American Compute 2026)
    gpus = 1024
    hours_per_month = 730.0
    hourly_rate_usd = 3.00  # Early 2026 market band ($2.85-$3.50/hr)

    # Fixed monthly meter: debt service + colocation power + staff + insurance
    fixed_monthly_cost_usd = 1_565_000.0

    def monthly_net(util_pct: float) -> float:
        rev = gpus * hours_per_month * hourly_rate_usd * (util_pct / 100.0)
        return round(rev - fixed_monthly_cost_usd, 2)

    net_55 = monthly_net(55.0)
    net_70 = monthly_net(70.0)
    net_85 = monthly_net(85.0)
    breakeven_util_pct = round((fixed_monthly_cost_usd / (gpus * hours_per_month * hourly_rate_usd)) * 100.0, 2)

    # 256 B200 3-year TCO sensitivity to residual value (American Compute 2026)
    tco_15pct_res_m = 28.0
    tco_0pct_res_m = 31.0

    return {
        "lab_id": "lab03_neocloud_utilization_cliff",
        "topic": "Neocloud Business Models, Utilization Breakeven, and Own-vs-Rent TCO",
        "fundamental_limit": "waiting_or_movement",
        "metrics": {
            "cluster_gpus": gpus,
            "hourly_rate_usd": hourly_rate_usd,
            "fixed_monthly_meter_usd": fixed_monthly_cost_usd,
            "breakeven_utilization_pct": breakeven_util_pct,
            "monthly_net_at_55pct_usd": net_55,
            "monthly_net_at_70pct_usd": net_70,
            "monthly_net_at_85pct_usd": net_85,
            "swing_55_to_85pct_usd": round(net_85 - net_55, 2),
            "b200_256gpu_3yr_tco_15pct_residual_m": tco_15pct_res_m,
            "b200_256gpu_3yr_tco_0pct_residual_m": tco_0pct_res_m,
        },
        "takeaway": (
            f"Fixed debt and hosting meters set breakeven at {breakeven_util_pct}% utilization; moving a 1,024-GPU cluster from "
            f"55% to 85% utilization swings monthly cash flow by ${round(net_85 - net_55, 0):,.0f} "
            f"(${net_55:,.0f} to +${net_85:,.0f})."
        ),
    }


if __name__ == "__main__":
    import json
    print(json.dumps(simulate(), indent=2))
