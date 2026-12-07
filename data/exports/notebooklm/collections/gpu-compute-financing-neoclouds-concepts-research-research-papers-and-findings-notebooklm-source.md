# gpu-compute-financing-neoclouds-concepts-research — Collection: research-papers-and-findings

> Auto-compiled by Signal-Desk Backfill Engine (`2026-12-07`) | Files: 2

## Source: `research/papers-and-findings/PAPERS-AND-FILINGS-LEDGER.md`

# Papers, SEC Filings & Empirical Findings Ledger

> **Scope & Provenance:** Every paper, rating-agency report, legal client alert, SEC filing, and empirical dataset below is pinned to verified local files in `raw-material/extracted/` and `raw-material/frontier-sources/`. Zero numbers or citations are invented.

---

## 1. Academic Papers, Rating Agencies & Legal Research

| Source | Date | Lens | Core Verified Empirical Findings | Pinned Local File |
|---|---|---|---|---|
| **arXiv:2611.20242** (*Markets for Compute and Inference: Structure, Financing, and Risk*) | Nov 15, 2026 | Academia | Audits Silicon Data, Ornn (`OCPI`), and GPU Rental Prices: **143 of 172 (83.1%)** overlapping Ornn daily values revised by up to **5.6%**; GPU Rental Prices restated history on Oct 26, 2026 (**122.96 -> 109.72, -10.77%**). Proves posted-price indices allow zero-cost rate-card manipulation while thin transaction indices can be moved via small loss-making trades; prescribes volume thresholds, participant share caps, multi-day windows, and explicit revision rules. | `raw-material/frontier-sources/arxiv-2611-20242-markets-for-compute-and-inference.md` |
| **Harvard Business School** (*Meta: Accounting for AI Data Center Depreciation*) | Early 2026 | Academia | Meta CapEx climbing from **$72.2B (2025)** to projected **$135B (2026)**; extended server/network useful life from **4.0 to 5.5 years**, cutting 2025 depreciation expense by **$2.9B**. Frames core tension between physical reliability and 2–3 yr economic obsolescence. | `raw-material/frontier-sources/hbs-meta-ai-datacenter-depreciation-2026.md` |
| **KBRA** (*AI Compute Financings: Evaluating Re-Leasing Risk for GPUs and TPUs*) & **Saturn Funding Trust** | Jun & Nov 2026 | Rating Agency | Defines re-leasing risk as *"whether customers would continue using the capacity at an attractive price,"* not physical functionality. Assigned preliminary **A-** to **$29.6B** Saturn Funding Trust notes ($27.2B sr / $2.4B sub) on 5-yr triple-net **UCC § 2A-407 hell-or-high-water** Vera Rubin NVL72 lease to SpaceX (Reuters: ~8.259% yield on largest tranche). | `raw-material/extracted/04-kbra-on-gpu-re-leasing-risk.txt` |
| **Houlihan Lokey** (*Digital Infrastructure Industry Update Q1 2026*) | Q1 2026 | Investment Bank | Documents **625 bps** spread compression from CoreWeave's 2023 Blackstone TacOpps facility (**SOFR + 850 bps**) to its March 2026 MUFG-led **$8.5B** A-rated GPU facility (**SOFR + 225 bps**); tracks ~$15B Q1 2026 HoldCo/ABS digital infra issuance. | `raw-material/frontier-sources/houlihan-lokey-digital-infra-q1-2026.md` |
| **Quinn Emanuel** (*Emerging Litigation Risks in Financing AI Data Centers Boom*) | Mar 13, 2026 | Legal | Identifies key 2026 litigation vectors: CoreWeave's May 2024 $7.5B (~11% variable) facility began repayments in Jan 2026 as collateral values fell; missed delivery dates triggering offtake termination; Chapter 11 adequate protection vs. delay; colocation priority disputes. | `raw-material/frontier-sources/quinn-emanuel-ai-datacenter-litigation-2026.md` |
| **State of AI Report Compute Index** (*GPU Lifetime and Economics*) | Oct 31, 2026 | Industrial Lab Benchmark | Tracks hyperscaler/neocloud depreciation extensions (CoreWeave 6-yr useful life) vs. physical failure rates and inference-tier migration. | `raw-material/frontier-sources/state-of-ai-gpu-lifetime-2026.md` |
| **ModulEdge** (*How the GPU Cloud Business Works*) | Jun–Nov 2026 | Industry Production | Documents H100 rental compression (**>$8/hr in 2023 -> $2.85–$3.50/hr in early 2026, -64% to -75%**), **~70% utilization breakeven**, and **-$330k/mo vs +$340k/mo** swing on a 1,024-GPU cluster (55% vs 85% util). | `raw-material/frontier-sources/moduledge-neocloud-unit-economics-2026.md` |
| **New Market Pitch** (*How Much Debt Is Funding the AI Boom?*) | Nov 1, 2026 | Industry Macro | CoreWeave Q2 2026 revenue **$2.58B**, net loss **-$626M** on **$640M net interest**; ~$104B backlog; tracked CoreWeave corporate bonds at **14.04% median yield** (+9.3% over UST) on Oct 29, 2026; IMF circular-deal warning & Moody's Oct 2026 warning of **2027–2029 private-credit refinancing wave**. | `raw-material/frontier-sources/newmarketpitch-ai-infrastructure-debt-boom-2026.md` |

---

## 2. Primary Industry Datasets & Crash-Course Dossiers (`amcompute.com`)

| Dataset / Dossier | Scale / Empirical Sample | Core Verified Findings | Pinned Local File |
|---|---|---|---|
| **GPU Residual Value Report 2026** | **76,7

## Source: `research/papers-and-findings/THEME-SUBTHEME-TAXONOMY.md`

# Theme, Subtheme & First-Principles Taxonomy

> **Purpose:** Maps all **8 Themes -> 32 Subthemes -> 5 Fundamental Limits -> 8 Quantitative Labs -> 5 Platform North Star Modules** so every product feature traces directly to a verified physical, legal, or economic constraint.

---

## Complete Hierarchical Map

### Theme 1: SPV Debt Stack, Private Credit vs ABS, and Compute Offtake Underwriting
- **Fundamental Limit:** `incentive_or_proxy_gap`
- **Lab:** [`lab01_spv_debt_stack.py`](../../labs/lab01_spv_debt_stack.py) (`625 bps` compression; DSCR `1.29x -> 0.58x` on cancellation)
- **Subthemes:**
  1. **Bankruptcy-Remote SPV Ring-Fencing:** Isolating contracted receivables (`SOFR+225` A3/Baa1) vs. parent structural subordination (`14.04%` corporate bond yields).
  2. **The "Missing Middle" Capital Gap:** 174 mid-sized GPU-native operators ($10M–$99M equity) locked out of rated term loans.
  3. **Offtake Two-Layer Architecture (MSA vs. Order Form):** No-offset clauses, 120-day stale-invoice waivers, 3-tier liability caps, and asymmetric termination remedies.
  4. **Short-Offtake RVI Loans vs. Hell-or-High-Water Leases:** 9-mo offtake / 18-mo RVI loans vs. UCC § 2A-407 irrevocable finance leases (SpaceX/Saturn `$29.6B`).
- **Platform Module:** *Module 1 — Deal & Clause Underwriter ("Credit Copilot")*

### Theme 2: GPU Depreciation, Useful Life vs Economic Obsolescence, and Residual Value Risk
- **Fundamental Limit:** `boundary_constraint`
- **Lab:** [`lab02_gpu_depreciation_ltv.py`](../../labs/lab02_gpu_depreciation_ltv.py) (70% LTV climbs to `93.5%` mid-life LTV; `$1.99M` book-vs-market gap)
- **Subthemes:**
  1. **Two Competing Clocks:** 4–6 yr GAAP straight-line depreciation (Meta `$2.9B` earnings lift) vs. 18–24 mo architectural obsolescence (`-30% to -60%` resale drops).
  2. **Stakeholder Asymmetry:** Why the same residual number is optional upside for Equity (`20% -> 35%` IRR), a default floor for Lenders, and existential solvency for FMV Lessors.
  3. **Historical & Structural Shocks:** 1979 IBM 4300 (`-69%` price cut, Itel/Lloyd's crash) + 5 ranked 2026 events (NVIDIA margin compression, 5% Cast AI enterprise util, bullwhip, hyperscaler refresh).
  4. **Power-Wall Moat & Eight Modeling Traps:** Why 40 kW -> 120 kW -> 600 kW cooling walls temporarily buoyed H100 resale, technology age vs. asset age, and RVI floor structuring.
- **Platform Module:** *Module 2 — Actuarial Residual Band & Collateral Engine*

### Theme 3: Neocloud Business Models, Utilization Breakeven, and Own-vs-Rent TCO
- **Fundamental Limit:** `waiting_or_movement`
- **Lab:** [`lab03_neocloud_utilization_cliff.py`](../../labs/lab03_neocloud_utilization_cliff.py) (`69.79%` breakeven; `55% -> 85%` swings monthly cash by `$672,768`)
- **Subthemes:**
  1. **536-Operator Market Structure:** 399 GPU-native (`53% <=50` staff) vs. 137 incumbents, 91 sovereign AI clouds, and `$192B` miner-to-AI power leases.
  2. **Contract vs. Spot Pricing Dispersion:** CoreWeave (`$6.16/hr`) vs. Lambda (`$3.44/hr`) vs. P2P marketplaces (`$1.35–$1.60/hr`) and AWS 45% P5 price cuts.
  3. **EBITDA vs. Cash Interest Divergence:** CoreWeave FY25 `60.3%` Adj. EBITDA (`$3.09B`) vs. `-$1.17B` net loss on `$1.23B` interest (`$640M/qtr` in Q2 2026).
  4. **Perishability & Hybrid Own-vs-Rent TCO:** 256-GPU B200 3-yr TCO (`$28.0M` at 15% residual vs. `$31.0M` at 0%) and hybrid baseline-own / peak-rent optimization.
- **Platform Module:** *Module 3 — Live Credit Radar & Schedule Telemetry*

### Theme 4: Loan Defaults, Bankruptcy Automatic Stay, and Lender Recovery Mechanics
- **Fundamental Limit:** `feedback_or_delay`
- **Lab:** [`lab04_bankruptcy_stay_recovery.py`](../../labs/lab04_bankruptcy_stay_recovery.py) (15-mo stay cuts recovery `88.0% -> 56.6%`, `+$9.41M` extra loss)
- **Subthemes:**
  1. **Automatic Stay & Missing Section 1110:** 11 U.S.C. § 362 freeze, *Timbers* § 361 decline-not-delay rule, and 6–18 mo Chapter 11 lag (Core Scientific 15 mos).
  2. **Empirical Recovery Hierarchy:** Keeping energized (`80%–100%`) vs. machine handbacks/cashouts (`37%–65%`) vs. telecom glut (`16–16.5¢`).
  3. **72-Hour Default Playbook & Pre-Wired Guards:** Landlord waivers, 30-day Backup Operators with escrowed credentials, Compute Default Protection, and 7 early-warning signals.
  4. **UCC Article 9 Liquidation Protocol:** 10-day notice, NIST SP 800-88 sanitization, 2.25-hr DCGM diagnostics, BIS export red flags, and RVI shortfall claims.
- **Platform Module:** *Module 4 — 72-Hour Default 
