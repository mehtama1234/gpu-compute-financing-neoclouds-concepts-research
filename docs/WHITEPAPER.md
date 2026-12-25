# Separating Signed Buyer Cash Flows From Hardware Resale Risk Cuts AI Server Loan Rates in Half

> **Document Class:** Canonical Ground-Zero Whitepaper · Grounded strictly in `research/deep-surveys/*.md` (12 surveys) and `data/exports/lab-verification-results.json` (12 verified Zero-GPU labs)
> **Review Status:** `draft_awaiting_meaning_review` (`claims_allowed: false`)

**Why can two loans backed by the exact same AI chips carry interest rates of 6.36% in one structure and over 14% in another?** Because lenders do not price GPU loans on physical chip lifespan alone; they price the gap between fixed power and debt bills, fast hardware resale drops, revocable data-center room licenses, and whether an investment-grade buyer has signed an enforceable payment promise inside a separate company box.

---

## 1. Executive Thesis: Six Fundamental Limits Govern AI Compute Credit

Independent neocloud operators—536 non-giant tech buyer providers across 45 countries generating over \$25 billion in 2025 revenue—cannot fund multi-billion-dollar server clusters from internal cash flow (`research/deep-surveys/neocloud-unit-economics-and-utilization.md`). When they borrow against GPUs, every structural failure or pricing gap traces back to six hard limits verified across our 12 deterministic labs (`data/exports/lab-verification-results.json`):

1. **Information (`information`):** Spot GPU rental indices are thin and fragmented. Ornn's `OCPI` revised 83.1% of overlapping daily values (143 of 172 days) by up to 5.6% between September and November 2026, and a \$480 order in a thin 1-hour window lifts an uncapped index by 5.71% (`lab08_compute_index_manipulation.py`). Meanwhile, across 13 floating-rate GPU loans, isolating investment-grade buyer contracts cut borrowing costs by 737 basis points from 14.92% in August 2023 to 6.36% in 2026 (`lab11_spread_compression_and_fixed rental contractr_rating.py`).
2. **Feedback and Delay (`feedback_or_delay`):** Physical grid hookups, voltage converters, and liquid-cooling retrofits impose rigid waiting times. A 45-day power delay—from 120 to 165 days—breaches a 150-day buyer cancellation cutoff, adds \$1.57M in pre-revenue interest and standby burn (`lab05_power-room_schedule_delay.py`), and drops debt coverage from $1.29 per $1.00 owed to $0.58 per $1.00 owed (`lab01_spv_debt_stack.py`). Staged-draw term loans gated by serial-number and power checks save \$7.54M in 90-day idle carry and prevent \$241.67M in stranded debt (`lab10_ddtl_commitment_and_loan rule_breach.py`).
3. **Boundary Constraints (`boundary_constraint`):** Power-room agreements are revocable service licenses rather than real-estate leases, and U.S. bankruptcy law grants no 60-day fast-track repossession for AI servers. A 15-month court freeze reduces net recovery on a \$30.0M loan (against \$36.0M initial financed servers) from 88.0% at 2 months to 56.6%—creating \$9.41M in extra delay-induced loan balance loss (`lab04_bankruptcy_stay_recovery.py`). Securing landlord room-entry rights and a backup operator keeps power on in place and recovers \$89.5M on a \$100M loan versus \$45.0M in a forced pull-out (`lab12_colo_step_in_and_backup_servicer.py`).
4. **Sample Support (`sample_support`):** Accounting schedules spread GPU used-value drop over 4 to 6 years, while market resale prices drop steeply inside 24 months. On a 70% initial loan, Year-2 market resale falls to \$4.49M against a \$4.20M loan balance, pushing economic loan share to 93.5% (`lab02_gpu_used-value drop_ltv.py`). Padded parts bills (+12.5%) push Day-1 true loan share from 70.0% to 78.7%, while Tier-1 server maker servers hold a \$3.05M Year-2 resale advantage over custom un-warranted builds (`lab07_bom_oem_haircut.py`).
5. **Waiting and Movement (`waiting_or_movement`):** Fixed monthly power, power-room, and debt bills of \$1.565M on a 1,024-GPU cluster create a 69.79% busyness cliff: dropping from 85% to 55% busyness swings monthly net cash flow by -\$672,768, from +\$341,176 to -\$331,592 (`lab03_neocloud_utilization_cliff.py`).
6. **Incentive and Proxy Gaps (`incentive_or_proxy_gap`):** SEC-filed chip-maker commitments—\$36B in unsold capacity backstops, \$3.5B in lease guarantees, and \$105B in campus real-estate guaranties—provide \$0 in signed protection on Year-4 used-GPU resale prices, whereas Residual Value Insurance caps lender loss at \$0.05M versus \$1.20M unprotected (`lab06_vendor_backstop_vs_rvi.py`). Inside loan lender groups, lead banks hold 72.41% of decision seats and can pass payment rule exceptions with a 60.0% vote, leaving silent side-contract lenders with \$27.75M in extra loss (`lab09_lender group_voting_and_participation.py`).

---

## 2. Quantitative Verification Matrix (12 Deterministic Labs)

| Lab ID | Core Mechanism Tested | Key Verified Metric | Source Survey |
|---|---|---|---|
| `lab01_spv_debt_stack` | Separate company box vs. parent debt & power slip | 6.50% IG separate company box vs. 14.04% parent; incoming cash vs. debt due $1.29 per $1.00 owed -> $0.58 per $1.00 owed | [separate company box Debt Stack](../research/deep-surveys/spv-debt-stack-and-fixed rental contract-deal checking.md) |
| `lab02_gpu_used-value drop_ltv` | 6-yr book vs. 2-yr market resale cliff | Peak economic loan share 93.5% at Year 2 | [GPU Used-value drop](../research/deep-surveys/gpu-used-value drop-and-residual-value-risk.md) |
| `lab03_neocloud_utilization_cliff` | Fixed power/debt meter vs. hourly rent | 69.79% breakeven; -\$331,592/mo at 55% | [Neocloud Unit Economics](../research/deep-surveys/neocloud-unit-economics-and-utilization.md) |
| `lab04_bankruptcy_stay_recovery` | 2-mo room-entry vs. 15-mo court freeze | Recovery 88.0% -> 56.6% (+\$9.41M extra loss) | [Default & Bankruptcy Stay](../research/deep-surveys/default-recovery-and-bankruptcy-stay.md) |
| `lab05_power-room_schedule_delay` | 45-day power slip past 150-day cutoff | +\$1.57M pre-revenue burn; cancellation triggered | [Power-room Power & Schedule](../research/deep-surveys/power-room-power-and-deployment-schedule-risk.md) |
| `lab06_vendor_backstop_vs_rvi` | Chip-maker capacity promise vs. used-chip resale insurance floor | \$0 resale payout vs. \$1.50M used-chip resale insurance payout | [NVIDIA Backstops](../research/deep-surveys/nvidia-backstops-and-circular-financing.md) |
| `lab07_bom_oem_haircut` | +12.5% parts markup & Tier-1 server maker resale | Day-1 loan share of hardware value 78.7%; +\$3.05M Year-2 server maker edge | [parts bill & server maker Selection](../research/deep-surveys/bom-hardware-generations-and-oem-selection.md) |
| `lab08_compute_index_manipulation` | Thin 1-hr rental window & restatement | \$480 moves index +5.71%; 83.1% days revised | [Compute Price Indices](../research/deep-surveys/compute-price-indices-and-market-risk.md) |
| `lab09_lender group_voting_and_participation` | Lead bank seat share vs. side-contract lenders | 72.41% lead seats; +\$27.75M silent-lender loss | [GPU Loan Group Lending](../research/deep-surveys/gpu-loan-syndication-and-participations.md) |
| `lab10_ddtl_commitment_and_loan rule_breach` | Staged draws gated by serial & power checks | \$7.54M carry saved; \$0 vs. \$241.67M stranded | [Delayed-Draw Term Loans](../research/deep-surveys/delayed-draw-term-loans-and-loan rules.md) |
| `lab11_spread_compression_and_fixed rental contractr_rating` | 2023-2026 spread drop by buyer rating | -7.37 percentage points compression; IG 6.36% vs. 8.73% other | [Spread Compression & rated asset-backed debt](../research/deep-surveys/gpu-loan-spread-compression-and-rated-abs.md) |
| `lab12_colo_step_in_and_backup_servicer` | In-place room-entry vs. forced pull-out | \$89.5M (89.5%) vs. \$45.0M (45.0%) recovery | [Power-room Room-Entry Rights](../research/deep-surveys/colo-room-entry-rights-and-backup-servicers.md) |

---

## 3. Deal checking Architecture: Five Rules That Protect Loan Balance

1. **Isolate Cash Flows Inside a Bankruptcy-Remote Box:** Isolate investment-grade buyer receivables and first-ownership claim hardware in a dedicated company box so parent-level construction delays and uncontracted capacity cannot dilute senior debt.
2. **Gate Every Dollar Behind Serial-Number and Power-On Milestones:** Use staged-draw term loans that release cash rack by rack only after independent technical advisors verify physical delivery, serial numbers, and live power-room power.
3. **Require Tri-Party Landlord Room-Entry and Backup-Operator Agreements:** Never rely on an ownership claim alone; secure direct landlord access rights and a pre-contracted backup operator so servers stay powered and earning rent during a borrower default.
4. **Check to Economic Resale Curves and Audited Parts Bills:** Benchmark Day-1 financed servers against Tier-1 server maker quotes rather than padded invoices, and size loan paydown so loan balances stay below Year-2 secondary resale cliffs.
5. **Distinguish Capacity Backstops From Resale Guarantees:** Treat chip-maker capacity promises as conditional revenue support—never as a floor under Year-4 hardware forced sale—and use rated Residual Value Insurance or direct lender group voting rights where needed.
