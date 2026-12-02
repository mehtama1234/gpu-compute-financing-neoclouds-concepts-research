# Codex Build Handoff & Visionary Endgame Playbook

> **Audience:** Engineering agents (Codex) tasked with implementing **ComputeCredit OS**, and founders/architects steering the long-term capital-markets endgame.

---

## Part I — Deterministic Codex Handoff Specification

When handing this repository to Codex to build the production application (`apps/web`, `apps/api`, `packages/quant_kernel`), enforce these **non-negotiable engineering rules**:

### 1. Golden Mathematical Invariants (Zero Drift Allowed)
Codex MUST port [`labs/lab01..lab08`](../../labs/run_all_labs.py) directly into `packages/quant_kernel/` and ship `tests/test_quant_golden.py` verifying exact numerical parity against [`data/exports/lab-verification-results.json`](../../data/exports/lab-verification-results.json):
- **`spv_cashflow.py` (`lab01`):** `625 bps` SPV spread compression (`$11.25M` saved per `$100M`); delivery cancellation drops DSCR from `1.29x` to `0.58x`.
- **`residual_bands.py` (`lab02`):** `70%` initial LTV on 5-yr linear loan climbs to `93.5%` economic LTV mid-life; year-3 book (`$5.00M`) vs. market (`$3.01M`) gap = `$1.99M`.
- **`utilization_tco.py` (`lab03`):** `1,024` H100 cluster breaks even at `69.79%` utilization; `55%` vs `85%` swings monthly net cash by `$672,768` (`-$331,592` to `+$341,176`).
- **`stay_recovery.py` (`lab04`):** `15-month` automatic stay cuts net recovery from `88.0%` (2-mo step-in) to `56.6%` (`+$9.41M` delay loss).
- **`schedule_carry.py` (`lab05`):** `45-day` substation slip pushes RFS from `120` to `165` days (breaching `150-day` cutoff) with `+$1,566,986` extra pre-revenue burn.
- **`vendor_vs_rvi.py` (`lab06`):** EDP & vendor capacity backstops pay `$0.0M` on market resale crash; `$4.5M` RVI floor cuts lender loss from `$1.20M` to `$0.05M`.
- **`bom_oem.py` (`lab07`):** `12.5%` BOM overcharge lifts true day-1 LTV from `70.0%` to `78.7%`; Tier-1 OEM yields `+$3.05M` year-2 resale edge.
- **`index_governance.py` (`lab08`):** Uncapped thin 1-hr window allows `$480` trade to lift VWAP `5.71%`; `10%` participant share cap bounds lift to `2.0%`.

### 2. Phased Codex Build Milestones

| Milestone | Scope & Deliverables | Acceptance Gate (CI Must Pass) |
|---|---|---|
| **M0: Repo & Quant Kernel** | Scaffold `computecredit-os` monorepo, Docker Compose (Postgres 16 + pgvector + TimescaleDB + Redis), and `packages/quant_kernel/`. | `pytest tests/test_quant_golden.py` passes 8/8 exact parity checks. |
| **M1: Module 1 & 2 Backend + UI** | Implement `deals`, `offtake_contracts`, `colocation_licenses`, `bom_items` schema, 44-rule Clause Parser, Residual Band Engine, and Next.js `/deals/[id]` + `/collateral` views. | Upload sample MSA + BOM -> flags missing no-offset, 3-mo cap, UCC Art. 9 surplus retention, and renders 3-band LTV chart. |
| **M2: Module 3 Live Radar** | Add TimescaleDB `cluster_telemetry` + `ar_invoice_ledger`, Pre-RFS Gantt API, WebSocket stream, and 7-signal alert engine (`/radar`). | Simulated 45-day substation slip + 2-mo days-to-pay drift triggers real-time WS `BLOCKER` alert. |
| **M3: Module 4 Recovery OS** | Integrate Temporal workflows, KMS envelope-encrypted credential vault, 72-hr checklist, UCC Art. 9 notice generator, and BIS export screening (`/recovery`). | End-to-end state-machine test executes T+0h -> T+72h -> Art. 9 + NIST 800-88 + DCGM + RVI claim with immutable audit log. |
| **M4: Module 5 Compute Oracle** | Build `compute_index_ticks` with first-print locking, 10% share caps, rental-vs-resale split, and RVI/CDP quote packager (`/oracle`). | `pytest tests/test_index_manipulation.py` proves retroactive edits are blocked and thin-window lift <= 2.0%. |

### 3. Strict Guardrails for Codex
- **Never** conflate `asset_age` (purchase date) with `technology_age` (first commercial shipment date).
- **Never** allow a rental-rate index (`rental_dscr`) to be used as a substitute for arm's-length hardware resale (`resale_ltv`).
- **Never** store plaintext BMC/K8s credentials; require KMS envelope encryption + dual-custody approval logging.
- **Never** invent benchmark numbers in UI copy or seed data—seed exclusively from [`research/papers-and-findings/PAPERS-AND-FILINGS-LEDGER.md`](../research/papers-and-findings/PAPERS-AND-FILINGS-LEDGER.md).

---

## Part II — Visionary Endgame: The Capital Markets Layer for AI Compute

Look 3–5 years beyond initial SaaS workflows. Every physical infrastructure boom in modern history—railroads, commercial aviation, shipping containers, solar—only scaled to **trillions of dollars of low-cost institutional capital** once four pieces of market plumbing snapped together:

1. **Standardized Legal Rails** (Aviation: *Cape Town Convention* -> Compute: *ComputeCredit OS Tri-Party Collateral Access & 30-Day Backup Operator Standard*).
2. **Independent Valuation Books** (Aviation: *ISTAT* / Autos: *Manheim & KBB* -> Compute: *ComputeCredit OS Arm's-Length HGX/NVL72 Clearing Book*).
3. **Rated Securitization Wrappers** (Aviation: *EETCs* with 0%–3.6% 30-yr loss -> Compute: *Standardized GPU ABS* pooling `$10M–$100M` mid-market neoclouds with 20%–25% RVI-floored super-senior tranches).
4. **Settlement-Grade Derivatives & Insurance** (Energy: *Henry Hub* -> Compute: *First-Print-Locked, 10%-Capped Compute Indices* powering parametric RVI, Compute Default Protection, and forward compute swaps).

### The Ultimate North Star
**ComputeCredit OS becomes the indispensable clearinghouse between physical silicon and global capital markets:**
- **For the 174+ Emerging Neoclouds:** A standardized "FICO + Moody's + Escrow" passport that compresses borrowing costs from 14%–15% private credit toward investment-grade `SOFR + 225–300 bps` ABS pools—even on 9-month offtake contracts.
- **For Private Credit, Banks & Insurers:** Continuous, serial-level visibility from TSMC/OEM factory gate (Transit) -> Substation Energization (RFS) -> Live Cluster Utilization -> Orderly Step-In or Liquidation—turning opaque, fast-depreciating chips into an underwritable, insurable, liquid fixed-income asset class.
