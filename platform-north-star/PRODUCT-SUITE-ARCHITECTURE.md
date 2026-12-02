# Product Suite Architecture: 5 Interoperable Modules

> **Architectural Rule:** Every module consumes verified primary data (contracts, BOMs, telemetry, secondary clearing prices) and outputs deterministic, auditable risk objects—extending the exact First-Principles & Zero-GPU simulation logic already proven in [`labs/`](../../labs/run_all_labs.py).

---

## System Dataflow Overview

```
[Offtake MSA + Order Form] ──┐
[Colocation MSA + COPE]     ──┼──▶ [1. Deal & Clause Underwriter] ──▶ Standardized Credit & SPV Package
[OEM BOM + PO Quote]        ──┘                                              │
                                                                             ▼
[76k+ Arm's-Length Comps]   ──────▶ [2. Actuarial Residual Band Engine] ◀────┤
[Thermal / OEM / Tech Age]                                                   │
                                                                             ▼
[Substation / RFS Milestones] ────▶ [3. Live Credit Radar & Telemetry] ◀─────┤
[DCGM / Util / Days-to-Pay]                                                  │
                                                                             ▼
[UCC-1 Serials + Escrowed Creds] ─▶ [4. 72-Hr Recovery & Step-In OS] ◀──────┤
[BIS / NIST / Backup Operators]                                              │
                                                                             ▼
[Cleared Spot + Resale Prints] ───▶ [5. Settlement-Grade Compute Oracle & Risk-Transfer Hub]
```

---

## Module 1: Deal & Clause Underwriter ("Credit Copilot")
- **Fundamental Limit Solved:** `incentive_or_proxy_gap`
- **Grounded In:** Themes 1, 5, 6, 7 (`lab01_spv_debt_stack.py`, `lab07_bom_oem_haircut.py`)
- **Inputs:** Offtake MSA & Order Form, Colocation MSA & Service Order Form, OEM/VAR BOM & 30-day PO quote, borrower/offtaker financials.
- **State-of-the-Art Capabilities:**
  1. **Clause Red-Flag Engine:** Automatically scores 32 colocation clauses and 12 offtake clauses against our SEC/MSA benchmark corpus—flagging missing *no-offset* clauses, hardware-specific vs. credit SLAs, 6-month SLA MAC triggers, 3-month colo liability caps, upward-only 5-minute power ratchets, UCC Art. 9 colo surplus-retention clauses, and missing *Collateral Access / Landlord Waivers*.
  2. **BOM & Day-1 LTV Auditor:** Decomposes GPU (~75%) vs. DRAM/InfiniBand/storage against live OEM benchmarks (Dell, Supermicro, HPE, Lenovo), flagging >5% invoice markups, non-transferable warranties, and Supermicro-style governance/export-control exposures.
  3. **Capital-Structure Optimizer:** Simulates SPV Term Loan vs. FMV Operating Lease vs. **9-mo Offtake + 18-mo RVI Loan** vs. **UCC § 2A-407 Hell-or-High-Water Lease**, modeling DSCR sensitivity to delivery cancellation and spot fallback.

---

## Module 2: Actuarial Residual Band & Collateral Engine
- **Fundamental Limit Solved:** `boundary_constraint`
- **Grounded In:** Themes 2, 6, 7 (`lab02_gpu_depreciation_ltv.py`, `lab06_vendor_backstop_vs_rvi.py`)
- **Inputs:** Exact GPU SKU & socket (SXM vs. PCIe), **first-shipment technology age** (not purchase date), OEM brand, cooling envelope (`40 kW` air vs. `120–600 kW` liquid), U.S. vs. non-U.S. jurisdiction, and loan amortization curve.
- **State-of-the-Art Capabilities:**
  1. **3-Band Distribution Engine (No Curve-Fitting):** Generates Conservative, Moderate, and Dangerous probability bands from arm's-length secondary sales—delivering separate outputs for **Lessors** (most conservative), **Lenders** (default floor), and **Equity** (exit upside).
  2. **5-Shock Stress Simulator:** Runs deterministic stress scenarios for (a) NVIDIA gross-margin compression (`75% -> 65%` = `-29%` residuals), (b) AI demand pop (5% enterprise utilization), (c) bullwhip phantom-order unwind, (d) synchronized hyperscaler refresh, and (e) liquid-cooled facility catch-up eroding Hopper's legacy air-cooled moat.
  3. **Mid-Life LTV Inversion & RVI Floor Sizer:** Pinpoints the exact quarter where loan balance crosses conservative resale value and sizes RVI attachment points (balloon-amortized loans or 20–25% super-senior ABS tranches) while stripping out fake index-lapse exclusions.

---

## Module 3: Live Credit Radar & Schedule Telemetry
- **Fundamental Limit Solved:** `waiting_or_movement`
- **Grounded In:** Themes 3, 5 (`lab03_neocloud_utilization_cliff.py`, `lab05_colocation_schedule_delay.py`)
- **Inputs:** Utility substation & cooling milestones, cluster orchestration telemetry (Kubernetes/Slurm utilization), invoicing/AR ledger, and UCC-1 filing feeds.
- **State-of-the-Art Capabilities:**
  1. **Pre-RFS Critical-Path Tracker:** Monitors `Substation -> Liquid Cooling -> OEM Delivery -> Burn-In -> RFS` against offtake outside cancellation cutoffs, quantifying daily negative interest carry (`$34.8k/day` on `$80M` drawn debt).
  2. **Utilization-Cliff & DSCR Monitor:** Tracks live cluster occupancy against the **~70% debt-financed breakeven cliff** and alerts when EBITDA-to-interest coverage narrows.
  3. **7-Signal Early-Warning Engine:** Triggers automated covenant alerts on: (1) 2-month days-to-pay drift, (2) offtaker cash runway <12 mos, (3) delivery-deferral requests, (4) gross profit converging on debt service, (5) quarterly LTV breach, (6) colocation host utility arrears, and (7) competing UCC-1 filings or serial-number drift.

---

## Module 4: 72-Hour Default & Step-In Orchestrator ("Recovery OS")
- **Fundamental Limit Solved:** `feedback_or_delay`
- **Grounded In:** Theme 4 (`lab04_bankruptcy_stay_recovery.py`)
- **Inputs:** Pre-closed Collateral Access Agreement, escrowed BMC/network/orchestration credentials, UCC-1 serial schedule, insurance loss-payee certificates, and pre-contracted Backup Operator SLA.
- **State-of-the-Art Capabilities:**
  1. **Pre-Default Exposure Map & Re-Mark Plan:** Maps overlapping lenders/offtakers across public UCC/SEC dockets so lenders know who else is liquidating identical GPUs during sector stress.
  2. **Automated 72-Hour Playbook Execution:** Splits cleanly into three workflows—*Hardware Damage* (OEM RMA + All-Risk EDP / Equipment Breakdown claim), *Borrower Default* (colo invoice cure + **30-day Backup Operator takeover** using escrowed credentials to preserve `80–100%` energized recovery), and *Offtaker Default* (30–45 day cure notice + Compute Default Protection claim + spot re-marketing).
  3. **Chapter 11 & UCC Article 9 Liquidation Engine:** Auto-orders petition-date appraisal (*Timbers* adequate protection), generates **10-day Article 9 notices** (UCC §§ 9-610/9-612), orchestrates **NIST SP 800-88 Rev. 2** drive sanitization + **2.25-hr NVIDIA DCGM diagnostics**, screens buyers against **BIS May 2025 export red flags**, and packages RVI shortfall claims.

---

## Module 5: Settlement-Grade Compute Oracle & Risk-Transfer Hub
- **Fundamental Limit Solved:** `information`
- **Grounded In:** Themes 6, 8 (`lab08_compute_index_manipulation.py`)
- **Inputs:** Verified arm's-length secondary hardware sales, cleared multi-provider spot/reserved rental prints, and EDP/RVI/CDP insurer capacity.
- **State-of-the-Art Capabilities:**
  1. **Dual-Track Immutable Indices:** Strictly separates **Hourly Rental Indices (DSCR)** from **Arm's-Length Hardware Resale Indices (LTV)**—eliminating the 12-month divergence trap.
  2. **Anti-Manipulation Governance (`arXiv:2611.20242` Compliant):** Enforces **first-print settlement locking** (preventing Ornn-style 83% retroactive revisions), **10% per-participant volume caps**, minimum liquidity thresholds, and multi-day VWAP windows (cutting `$480` thin-window manipulation from `5.71%` to `<=2.0%`).
  3. **Independent Risk-Transfer Marketplace:** Connects verified deals from Modules 1–3 directly to rated **RVI**, **Compute Default Protection (12-mo offtaker interruption)**, **All-Risk EDP (w/ 80% coinsurance & TRIA)**, and **Shipper's Interest Transit** capacity—eliminating correlated vendor wrong-way risk.
