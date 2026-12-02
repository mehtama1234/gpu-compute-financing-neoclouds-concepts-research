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
- **Platform Module:** *Module 4 — 72-Hour Default & Step-In Orchestrator ("Recovery OS")*

### Theme 5: Colocation Contracts, Power Delivery, and Deployment Schedule Risk
- **Fundamental Limit:** `waiting_or_movement`
- **Lab:** [`lab05_colocation_schedule_delay.py`](../../labs/lab05_colocation_schedule_delay.py) (45-day substation slip breaches 150-day cutoff, `+$1.57M` pre-revenue burn)
- **Subthemes:**
  1. **Licensee vs. Tenant Legal Asymmetry:** Zero-notice/5-day rack relocation, no statutory eviction protection, and SLA-only dispute remedies.
  2. **Power Ratchets & Escalators:** `CPI + 2%`, utility pass-throughs, 5-min peak auto-ratchets, and 80% A/B redundant feed caps.
  3. **3-Month Liability Caps & UCC Art. 9 Seizure:** `$900k` cap vs. `$25M` hardware, 3-week colo lockouts, and predatory surplus-retention clauses.
  4. **Serial Critical-Path Commissioning:** Substation -> liquid cooling -> OEM delivery -> burn-in -> RFS vs. offtake cancellation cutoffs.
- **Platform Modules:** *Module 1 (Colo MSA Red-Flag Parser) + Module 3 (Pre-RFS Critical-Path Radar)*

### Theme 6: NVIDIA Financing Backstops, Residual Value Insurance, and Circular Credit Risk
- **Fundamental Limit:** `incentive_or_proxy_gap`
- **Lab:** [`lab06_vendor_backstop_vs_rvi.py`](../../labs/lab06_vendor_backstop_vs_rvi.py) (EDP & vendor backstops pay `$0` on resale crash; RVI cuts loss `$1.2M -> $0.05M`)
- **Subthemes:**
  1. **Five SEC-Filed Vendor Mechanisms:** `$36B` capacity backstops, `$3.5B` lease guarantees, `$105B` PORTS campus guaranty—zero signed used-GPU resale floors.
  2. **Four-Layer Physical & Residual Insurance Stack:** All-risk EDP (surplus lines / crypto-mining class, 80% coinsurance, TRIA 4%), Transit (4–6x daily risk, FOB origin), OEM RMA, and RVI.
  3. **Geographic Catastrophe Deductibles:** FL 2–5% hurricane (`$720k–$1.8M` on `$36M`) vs. CA 10–15% earthquake (`$3.6M–$5.4M`) vs. Ashburn.
  4. **Circular Financing & Wrong-Way Risk:** IMF circularity warnings and Moody's 2027–2029 private-credit refinancing wall.
- **Platform Modules:** *Module 2 (RVI Structuring) + Module 5 (Independent Risk-Transfer Hub)*

### Theme 7: Reading the BOM, Ampere-to-Blackwell Economics, and OEM/ODM Supply Chains
- **Fundamental Limit:** `boundary_constraint`
- **Lab:** [`lab07_bom_oem_haircut.py`](../../labs/lab07_bom_oem_haircut.py) (12.5% BOM inflation lifts day-1 LTV `70.0% -> 78.7%`; Tier-1 OEM resale edge `$3.05M`)
- **Subthemes:**
  1. **BOM Decomposition & LTV Integrity:** GPUs (~75% of BOM) vs. HBM/DRAM/InfiniBand/storage; preventing day-1 invoice inflation and 30-day PO quote drift.
  2. **7-Generation Architectural Roofline:** V100 -> Rubin R200 (BF16/FP8/FP4, 22 TB/s HBM4, NVLink 6, MIG) and training vs. KV-cache inference bottlenecks.
  3. **SXM Lock-In & Thermal Density Walls:** End of PCIe data-center upgrades; 10 kW air-cooled -> 13 kW B200 -> 120–600 kW liquid-cooled NVL72 buyer-pool shrinkage.
  4. **OEM/ODM Governance & Resale Liquidity:** Dell (`+18%` resale), HPE, Lenovo vs. ODMs (Foxconn/Quanta) and Supermicro's DOJ/SEC governance red flags.
- **Platform Modules:** *Module 1 (BOM Auditor) + Module 2 (OEM & Thermal Liquidity Haircuts)*

### Theme 8: Compute Price Indices, Re-Leasing Risk, and Thin-Market Settlement
- **Fundamental Limit:** `information`
- **Lab:** [`lab08_compute_index_manipulation.py`](../../labs/lab08_compute_index_manipulation.py) (`$480` trade lifts uncapped thin index `5.71%` vs. `2.0%` under 10% cap)
- **Subthemes:**
  1. **Re-Leasing Risk & Post-Contract Haircuts:** KBRA's core obsolescence question after initial 3–5 yr take-or-pay terms expire.
  2. **Empirical Index Instability:** Ornn 83.1% daily revision rate (up to 5.6%) and GPU Rental Prices `-10.77%` formula restatement.
  3. **Two Manipulation Vectors:** Zero-cost rate-card edits vs. low-cost loss-making trades in thin 1-hour windows.
  4. **Rental vs. Resale Decoupling:** Why hourly spot indices cannot price collateral LTV and why index-lapse RVI exclusions are fatal.
- **Platform Module:** *Module 5 — Settlement-Grade Compute Oracle & Risk-Transfer Hub*
