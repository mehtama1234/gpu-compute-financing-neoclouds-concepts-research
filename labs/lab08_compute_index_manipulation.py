#!/usr/bin/env python3
"""Zero-GPU Lab 08: Thin Compute-Index Manipulation & Retroactive Restatement Impact."""


def simulate() -> dict:
    # Verified empirical findings from arXiv:2611.20242 (Nov 2026)
    gpu_rental_prices_prior = 122.96
    gpu_rental_prices_restated = 109.72
    restatement_drop_pct = round(((gpu_rental_prices_restated - gpu_rental_prices_prior) / gpu_rental_prices_prior) * 100.0, 2)

    ornn_overlapping_days = 172
    ornn_revised_days = 143
    ornn_revised_share_pct = round((ornn_revised_days / ornn_overlapping_days) * 100.0, 1)
    ornn_max_revision_pct = 5.6

    # Thin 1-hour settlement window manipulation model
    normal_window_gpu_hours = 2_000.0
    true_market_price = 3.00
    manipulator_trade_hours = 800.0
    manipulator_trade_price = 3.60  # Overpays $0.60/hr to lift settlement print

    # Cost of loss-making trade vs payoff on a $20M derivative/covenant avoiding margin call
    manipulated_vwap = round(
        (normal_window_gpu_hours * true_market_price + manipulator_trade_hours * manipulator_trade_price)
        / (normal_window_gpu_hours + manipulator_trade_hours),
        4,
    )
    index_lift_pct = round(((manipulated_vwap - true_market_price) / true_market_price) * 100.0, 2)
    manipulation_cost_usd = round(manipulator_trade_hours * (manipulator_trade_price - true_market_price), 2)
    # With 10% per-participant share cap, max allowed hours = 222.2 -> capped lift
    capped_hours = normal_window_gpu_hours * (0.10 / 0.90)
    capped_vwap = round(
        (normal_window_gpu_hours * true_market_price + capped_hours * manipulator_trade_price)
        / (normal_window_gpu_hours + capped_hours),
        4,
    )
    capped_lift_pct = round(((capped_vwap - true_market_price) / true_market_price) * 100.0, 2)

    return {
        "lab_id": "lab08_compute_index_manipulation",
        "topic": "Compute Price Indices, Re-Leasing Risk, and Thin-Market Settlement",
        "fundamental_limit": "information",
        "metrics": {
            "gpu_rental_prices_restatement_pct": restatement_drop_pct,
            "ornn_days_revised_pct": ornn_revised_share_pct,
            "ornn_max_revision_pct": ornn_max_revision_pct,
            "thin_window_uncapped_vwap_usd": manipulated_vwap,
            "thin_window_uncapped_lift_pct": index_lift_pct,
            "manipulation_cost_usd": manipulation_cost_usd,
            "share_capped_10pct_vwap_usd": capped_vwap,
            "share_capped_10pct_lift_pct": capped_lift_pct,
        },
        "takeaway": (
            f"Real GPU indices revised up to {abs(restatement_drop_pct)}% (GPU Rental Prices) and {ornn_revised_share_pct}% of days "
            f"(Ornn); in a thin 1-hour window, just ${manipulation_cost_usd:,.0f} of overpaying lifts an uncapped index by "
            f"{index_lift_pct}% versus {capped_lift_pct}% under a 10% participant share cap."
        ),
    }


if __name__ == "__main__":
    import json
    print(json.dumps(simulate(), indent=2))
