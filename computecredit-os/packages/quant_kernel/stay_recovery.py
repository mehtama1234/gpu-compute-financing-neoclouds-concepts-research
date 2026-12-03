#!/usr/bin/env python3
"""Zero-GPU Lab 04: Bankruptcy Automatic Stay Delay & Lender Recovery Erosion."""


def simulate() -> dict:
    # $50M cluster financed at 70% LTV ($35M loan), borrower defaults at month 12
    initial_hw_m = 50.0
    loan_bal_at_default_m = 30.0  # After 1 year partial amortization
    hw_value_at_default_m = 36.0  # Already down 28% by default date

    monthly_decay_rate = 0.03  # 3%/month resale erosion during new-gen rollout
    colo_cure_and_legal_m = 2.4  # Colocation arrears + bankruptcy counsel
    unrack_remarket_haircut = 0.15  # 15% physical removal, testing & remarketing drag

    scenarios = {}
    for label, stay_months in [("fast_step_in_2mo", 2), ("contested_stay_12mo", 12), ("core_scientific_15mo", 15)]:
        gross_resale = hw_value_at_default_m * ((1.0 - monthly_decay_rate) ** stay_months)
        net_after_haircut = gross_resale * (1.0 - unrack_remarket_haircut) - colo_cure_and_legal_m
        net_recovery_m = round(max(0.0, net_after_haircut), 2)
        recovery_pct_of_loan = round((net_recovery_m / loan_bal_at_default_m) * 100.0, 1)
        principal_loss_m = round(max(0.0, loan_bal_at_default_m - net_recovery_m), 2)
        scenarios[label] = {
            "stay_months": stay_months,
            "gross_resale_m": round(gross_resale, 2),
            "net_recovery_m": net_recovery_m,
            "recovery_pct_of_loan": recovery_pct_of_loan,
            "principal_loss_m": principal_loss_m,
        }

    fast = scenarios["fast_step_in_2mo"]
    slow = scenarios["core_scientific_15mo"]
    return {
        "lab_id": "lab04_bankruptcy_stay_recovery",
        "topic": "Loan Defaults, Bankruptcy Automatic Stay, and Lender Recovery Mechanics",
        "fundamental_limit": "feedback_or_delay",
        "metrics": {
            "loan_balance_at_default_m": loan_bal_at_default_m,
            "collateral_value_at_default_m": hw_value_at_default_m,
            "scenarios": scenarios,
            "delay_induced_extra_loss_m": round(slow["principal_loss_m"] - fast["principal_loss_m"], 2),
        },
        "takeaway": (
            f"A 15-month Chapter 11 stay (matching Core Scientific's duration) slashes lender recovery from "
            f"{fast['recovery_pct_of_loan']}% (2-month step-in) down to {slow['recovery_pct_of_loan']}%, adding "
            f"${round(slow['principal_loss_m'] - fast['principal_loss_m'], 2)}M in delay-driven principal loss."
        ),
    }


if __name__ == "__main__":
    import json
    print(json.dumps(simulate(), indent=2))
