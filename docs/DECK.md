# Twelve Structural Rules Decide Whether AI Compute Debt Earns 6.36% Safely or Loses Principal

> **Document Class:** Canonical Executive Deck · Grounded strictly in `research/deep-surveys/*.md` (12 surveys) and `data/exports/lab-verification-results.json` (12 verified Zero-GPU labs)
> **Review Status:** `draft_awaiting_meaning_review` (`claims_allowed: false`)

**Why does GPU compute financing depend on power schedules, fast chip used-value drop, and thin rental markets rather than traditional property financed servers?** Because an AI server earns zero revenue without continuous grid power and cooling, loses market resale value steeply in its first 24 months, and sits inside a data center governed by revocable service licenses rather than tenant leases.

---

## Slide 1: The Core Divide — Hardware Financed servers vs. Isolated Buyer Credit
- **The Market Split:** 536 non-giant tech buyer neoclouds generated over \$25B in 2025 revenue, yet 10 operators hold 87% of disclosed equity funding.
- **The Rate Gap:** Across 13 floating-rate GPU loans (2023–2026), isolating an investment-grade buyer inside a separate company box cut borrowing rates by 737 basis points—from 14.92% to 6.36% (`lab11_spread_compression_and_fixed rental contractr_rating.py`).
- **Parent vs. Box:** CoreWeave priced an \$8.5B Moody's A3 box at SOFR + 2.25%, while unsecured parent bonds traded at a 14.04% median yield (`lab01_spv_debt_stack.py`).

## Slide 2: Fixed Bills Create a Sharp 69.79% Busyness Cliff
- **Monthly Meter:** A 1,024-GPU cluster carries \$1,565,000/month in fixed power, power-room, and debt bills (`lab03_neocloud_utilization_cliff.py`).
- **Sensitivity:** At \$3.00/GPU-hour, breakeven is 69.79% busyness. Dropping from 85% to 55% flips cash flow by -\$672,768/month (+\$341,176 to -\$331,592).
- **3-Year Cost:** A 256-GPU B200 cluster carries \$28.0M total 3-year cost at 15% residual value, rising to \$31.0M at 0% residual.

## Slide 3: Six-Year Accounting Hides a Two-Year Resale Cliff
- **The Divergence:** Accounting writes down GPUs over 4 to 6 years, but secondary market resale drops steeply in Months 1–24.
- **Year-2 Squeeze:** On a 70% initial loan (\$7.0M on \$10.0M), Year-2 market resale falls to \$4.49M against a \$4.20M loan balance—93.5% economic loan share (`lab02_gpu_used-value drop_ltv.py`).
- **Parts Markups & server maker Choice:** A +12.5% parts markup pushes Day-1 true loan share from 70.0% to 78.7%; Tier-1 server maker servers hold a +\$3.05M Year-2 resale advantage over custom un-warranted builds (`lab07_bom_oem_haircut.py`).

## Slide 4: Power Hookup Delays Turn $1.29 per $1.00 owed Coverage Into $0.58 per $1.00 owed Default
- **Revocable Licenses:** Power-room contracts grant revocable service permissions, not statutory tenant leases.
- **45-Day Slip:** Extending ready-for-service from 120 to 165 days breaches a 150-day buyer cancellation cutoff, adds \$1.57M in pre-revenue burn (`lab05_power-room_schedule_delay.py`), and drops debt coverage from $1.29 per $1.00 owed to $0.58 per $1.00 owed (`lab01_spv_debt_stack.py`).
- **Staged Draws:** Releasing cash rack by rack after serial and power checks saves \$7.54M in 90-day idle interest and prevents \$241.67M in stranded debt (`lab10_ddtl_commitment_and_loan rule_breach.py`).

## Slide 5: Bankruptcy Freezes vs. Landlord Room-Entry Rights
- **No Fast Track:** Unlike aircraft, AI servers have no 60-day bankruptcy repossession carve-out.
- **15-Month Freeze:** On a \$30.0M loan (\$36.0M initial financed servers), recovery falls from 88.0% at 2 months to 56.6% at 15 months—adding \$9.41M in principal loss (`lab04_bankruptcy_stay_recovery.py`).
- **In-Place Recovery:** Tri-party landlord room-entry rights and a backup operator recover \$89.5M (89.5%) on a \$100M loan versus \$45.0M (45.0%) in a forced pull-out (`lab12_colo_step_in_and_backup_servicer.py`).

## Slide 6: Backstops, Thin Indices, and Lender group Voting Traps
- **SEC Backstops ≠ Resale Floors:** \$36B in chip-maker capacity commitments pay \$0 on Year-4 used-GPU resale drops; Residual Value Insurance caps lender loss at \$0.05M vs. \$1.20M unprotected (`lab06_vendor_backstop_vs_rvi.py`).
- **Thin Price Indices:** Ornn's `OCPI` revised 83.1% of overlapping days by up to 5.6%, and \$480 moves an uncapped 1-hour rental index by 5.71% (`lab08_compute_index_manipulation.py`).
- **Lender group Governance:** Lead banks hold 72.41% of decision seats; a 60.0% waiver vote leaves silent sub-participants with +\$27.75M in extra loss (`lab09_lender group_voting_and_participation.py`).
