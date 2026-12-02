#!/usr/bin/env python3
"""Zero-GPU Lab 02: Accounting Depreciation vs Economic Obsolescence LTV Inversion."""


def simulate() -> dict:
    # $10M H100 fleet funded at 70% LTV ($7M loan) over 5-year straight-line amortization
    purchase_cost_m = 10.0
    initial_loan_m = 7.0
    loan_tenor_yr = 5
    accounting_life_yr = 6  # CoreWeave straight-line schedule

    # Economic decay: 33% annual compounding resale decline (hits ~$3.0M at year 3, matching RVI lower band)
    annual_economic_decay = 0.33
    yearly_curve = []
    peak_ltv_pct = 0.0
    inversion_year = None

    for yr in range(0, loan_tenor_yr + 1):
        book_val = round(purchase_cost_m * max(0.0, 1.0 - yr / accounting_life_yr), 2)
        market_resale = round(purchase_cost_m * ((1.0 - annual_economic_decay) ** yr), 2)
        loan_bal = round(initial_loan_m * max(0.0, 1.0 - yr / loan_tenor_yr), 2)
        ltv_pct = round((loan_bal / market_resale) * 100.0, 1) if market_resale > 0 else 0.0
        if ltv_pct > peak_ltv_pct:
            peak_ltv_pct = ltv_pct
        if ltv_pct > 100.0 and inversion_year is None:
            inversion_year = yr
        yearly_curve.append({
            "year": yr,
            "book_value_m": book_val,
            "market_resale_m": market_resale,
            "loan_balance_m": loan_bal,
            "economic_ltv_pct": ltv_pct,
        })

    yr3 = yearly_curve[3]
    return {
        "lab_id": "lab02_gpu_depreciation_ltv",
        "topic": "GPU Depreciation, Useful Life vs Economic Obsolescence, and Residual Value Risk",
        "fundamental_limit": "boundary_constraint",
        "metrics": {
            "initial_ltv_pct": 70.0,
            "year_3_book_value_m": yr3["book_value_m"],
            "year_3_market_resale_m": yr3["market_resale_m"],
            "year_3_loan_balance_m": yr3["loan_balance_m"],
            "year_3_book_vs_market_gap_m": round(yr3["book_value_m"] - yr3["market_resale_m"], 2),
            "peak_economic_ltv_pct": peak_ltv_pct,
            "first_underwater_year": inversion_year,
            "trajectory": yearly_curve,
        },
        "takeaway": (
            f"A 70% LTV 5-year loan goes underwater in year {inversion_year} (peak LTV {peak_ltv_pct}%) because year-3 market resale "
            f"(${yr3['market_resale_m']}M) trails 6-year straight-line book value (${yr3['book_value_m']}M) by "
            f"${round(yr3['book_value_m'] - yr3['market_resale_m'], 2)}M."
        ),
    }


if __name__ == "__main__":
    import json
    print(json.dumps(simulate(), indent=2))
