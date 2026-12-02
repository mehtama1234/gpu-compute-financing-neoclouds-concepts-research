# ComputeCredit OS — Full-Stack System Design & Engineering Specification

> **Purpose:** Production-grade Backend, Frontend, Quant Kernel, Data Schema, and Security architecture for **ComputeCredit OS**, designed for direct engineering handoff. Every mathematical invariant in the Quant Kernel maps 1-to-1 to the verified deterministic models in [`labs/`](../../labs/run_all_labs.py).

---

## 1. High-Level System Topology

```
┌──────────────────────────────────────────────────────────────────────────────────────┐
│                        FRONTEND (Next.js 15 App Router + TypeScript)                 │
│  ┌───────────────┐ ┌───────────────┐ ┌───────────────┐ ┌─────────────┐ ┌──────────┐ │
│  │ Deal & Clause │ │ Residual Band │ │ Live Credit   │ │ 72-Hr       │ │ Compute  │ │
│  │ Copilot (UI)  │ │ Workbench     │ │ Radar (WS)    │ │ Recovery OS │ │ Oracle   │ │
│  └───────┬───────┘ └───────┬───────┘ └───────┬───────┘ └──────┬──────┘ └────┬─────┘ │
└──────────┼─────────────────┼─────────────────┼────────────────┼─────────────┼───────┘
           │ REST / JSON     │ REST / JSON     │ WSS + REST     │ REST + SSE  │ REST
┌──────────▼─────────────────▼─────────────────▼────────────────▼─────────────▼───────┐
│                     API GATEWAY & AUTH (FastAPI + OIDC/RBAC + Tenant Isolation)      │
└────┬──────────────────┬──────────────────┬──────────────────┬──────────────────┬────┘
     │                  │                  │                  │                  │
┌────▼──────┐    ┌──────▼──────┐    ┌──────▼──────┐    ┌──────▼──────┐    ┌──────▼──────┐
│ Clause &  │    │ Quant & RVI │    │ Telemetry & │    │ Recovery &  │    │ Oracle &    │
│ BOM AI    │    │ Simulation  │    │ Critical-   │    │ Step-In     │    │ Risk-Hub    │
│ Parser    │    │ Kernel      │    │ Path Engine │    │ Orchestrator│    │ Engine      │
│ (pgvector │    │ (Pure Python│    │ (Timescale  │    │ (Temporal   │    │ (First-Print│
│  + Rules) │    │  / NumPy)   │    │  + Alerts)  │    │  Workflows) │    │  VWAP Sign) │
└────┬──────┘    └──────┬──────┘    └──────┬──────┘    └──────┬──────┘    └──────┬──────┘
     │                  │                  │                  │                  │
┌────▼──────────────────▼──────────────────▼──────────────────▼──────────────────▼────┐
│                              PERSISTENCE & SECURITY PLANE                            │
│  PostgreSQL 16 + pgvector (Deals, Clauses, UCC-1 Serials, Audit Log)                 │
│  TimescaleDB (5-min Power, GPU Util, DCGM Health, Index Ticks)                       │
│  S3 + SHA-256 Content-Addressed Vault (MSAs, BOMs, NIST Certs, Appraisals)           │
│  AWS KMS / HashiCorp Vault (Envelope-Encrypted Escrowed BMC/K8s Credentials)         │
└──────────────────────────────────────────────────────────────────────────────────────┘
```

---

## 2. Recommended Target Monorepo Layout (For Codex)

```text
computecredit-os/
├── apps/
│   ├── web/                          # Next.js 15 (App Router, Tailwind, shadcn/ui, Recharts/ECharts)
│   │   ├── app/(auth)/               # OIDC login, org/SPV switcher
│   │   ├── app/deals/[dealId]/       # Module 1: Clause Redliner, BOM Auditor, Capital Stack
│   │   ├── app/collateral/           # Module 2: Residual Bands, 5-Shock Stress, RVI Sizer
│   │   ├── app/radar/                # Module 3: Pre-RFS Gantt, 70% Util Cliff, 7-Signal Alerts
│   │   ├── app/recovery/[caseId]/    # Module 4: 72-Hr Playbook, Escrow Vault, Art. 9 / BIS
│   │   └── app/oracle/               # Module 5: Dual Indices (Rental vs Resale) & RVI Quotes
│   └── api/                          # FastAPI + Pydantic v2 + SQLAlchemy 2.0 + Alembic
│       ├── routers/                  # deals.py, clauses.py, residuals.py, radar.py, recovery.py, oracle.py
│       ├── services/                 # parser_service.py, quant_service.py, temporal_workflows.py
│       └── security/                 # kms_escrow.py, bis_screening.py, rbac.py
├── packages/
│   ├── quant_kernel/                 # Deterministic math engine (seeded directly from labs/lab01..lab08)
│   │   ├── spv_cashflow.py           # DSCR, spread compression, cancellation shock
│   │   ├── residual_bands.py         # 3-band distributions, tech-age clock, mid-life LTV
│   │   ├── utilization_tco.py        # 70% cliff, 256-B200 TCO, hybrid split
│   │   ├── stay_recovery.py          # Automatic stay decay, Timbers adequate protection
│   │   ├── schedule_carry.py         # Serial RFS critical path, negative interest carry
│   │   └── index_governance.py       # 10%-capped VWAP, first-print lock, anti-manipulation
│   └── clause_rules/                 # Deterministic + LLM-assisted 32 Colo + 12 Offtake rules
└── tests/
    ├── test_quant_golden.py          # Asserts exact parity with labs/lab01..lab08 outputs
    ├── test_index_manipulation.py    # Proves 10% cap bounds thin-window manipulation <= 2.0%
    └── test_escrow_audit.py          # Proves KMS dual-custody access & immutable audit trail
```

---

## 3. Core Backend Data Models (PostgreSQL + TimescaleDB)

### 3.1 Relational & Document Entities (PostgreSQL 16)
1. **`deals` & `spvs`:**
   - `deal_id (UUID PK)`, `borrower_id`, `spv_entity_name`, `structure_type (enum: spv_term_loan | fmv_lease | rvi_short_loan | ucc_2a_407_lease)`, `principal_usd`, `advance_ltv_pct`, `rate_bps_over_sofr`, `tenor_months`, `status`.
2. **`offtake_contracts`:**
   - `contract_id`, `deal_id (FK)`, `offtaker_name`, `offtaker_rating`, `commitment_model (reserved | bulk_credits | on_demand)`, `has_no_offset (bool)`, `sla_type (credit | hardware_specific)`, `sla_mac_months (int)`, `outside_delivery_cutoff_date (date)`, `cure_period_days (int)`, `force_majeure_regime (delayed_not_excused | terminate_30d | exempt)`, `prepayment_pct`, `lc_support_usd`.
3. **`colocation_licenses`:**
   - `colo_id`, `deal_id (FK)`, `provider_name`, `is_license_not_lease (bool)`, `relocation_notice_days (int)`, `liability_cap_months (int)`, `power_escalator (text)`, `has_5min_upward_ratchet (bool)`, `has_ucc_art9_colo_lien (bool)`, `colo_surplus_retention (bool)`, `landlord_waiver_signed (bool)`, `step_in_days (int)`, `auto_renewal_notice_days (int)`.
4. **`bom_items` & `gpu_assets`:**
   - `asset_id`, `deal_id (FK)`, `gpu_sku (H100 | H200 | B200 | B300 | R200)`, `socket_type (SXM | PCIe | NVL72)`, `oem_vendor`, `warranty_transferable (bool)`, `cooling_type (air | dlc_liquid)`, `rack_kw (numeric)`, `first_ship_tech_age_months (int)`, `invoice_unit_usd`, `fair_market_unit_usd`, `serial_number (UNIQUE)`, `ucc1_filing_id`, `ucc1_perfected_at`.
5. **`insurance_policies`:**
   - `policy_id`, `deal_id (FK)`, `policy_type (edp_all_risk | transit_shippers | equip_breakdown | rvi | compute_default_protection)`, `carrier_rating`, `is_surplus_lines (bool)`, `coinsurance_pct`, `tria_included (bool)`, `cat_deductible_pct`, `rvi_floor_usd`, `rvi_trigger_dates (jsonb)`, `has_index_lapse_exclusion (bool)`.
6. **`recovery_cases` & `escrow_vault`:**
   - `case_id`, `deal_id (FK)`, `trigger_type (hardware_damage | borrower_default | offtaker_default)`, `backup_operator_id`, `kms_encrypted_creds_blob (bytea)`, `petition_date`, `appraisal_value_usd`, `art9_notice_sent_at`, `nist_800_88_cert_sha256`, `dcgm_diag_passed (bool)`, `bis_screening_status`.

### 3.2 Time-Series Hypertables (TimescaleDB)
- **`cluster_telemetry`:** `(ts, spv_id, utilization_pct, power_draw_kw, active_nodes, thermal_throttles)` — drives the **70% utilization cliff** and **80% A/B feed** alerts.
- **`ar_invoice_ledger`:** `(ts, contract_id, invoiced_usd, paid_usd, days_past_due)` — drives the **2-month days-to-pay drift** early-warning signal.
- **`compute_index_ticks`:** `(ts, index_family [rental_dscr | resale_ltv], gpu_sku, print_value, cleared_volume_hours, max_participant_share_pct, is_first_print_locked, sha256_manifest)` — guarantees immutable first-print settlement.

---

## 4. Backend Service Architecture & API Surface

### Module 1 API (`/api/v1/deals`)
- `POST /deals/{id}/ingest-documents` — Uploads Offtake MSA/Order Form, Colo MSA, and OEM BOM PDFs -> hashes with SHA-256 -> runs rule-based + LLM-grounded extraction.
- `GET /deals/{id}/red-flags` — Returns structured risk scorecards across **32 Colo clauses + 12 Offtake clauses + BOM markup check** (exact citation span + severity `BLOCKER | WARN | PASS` + suggested redline).
- `POST /deals/{id}/simulate-structure` — Calls `quant_kernel/spv_cashflow.py` to compare SPV Loan vs. FMV Lease vs. 9-mo/18-mo RVI Loan under delivery-cancellation shocks.

### Module 2 API (`/api/v1/collateral`)
- `POST /collateral/residual-bands` — Computes Conservative / Moderate / Dangerous bands keyed to **first-shipment technology age** (never purchase date), OEM tier (`Dell +18%`), and cooling wall (`40 kW` vs. `120–600 kW`).
- `POST /collateral/stress-test` — Applies the 5 ranked shocks (NVIDIA 75%->65% margin cut = `-29%`, Cast AI 5% enterprise util, bullwhip, hyperscaler refresh, liquid-cooling catch-up) and flags exact quarter of **Mid-Life LTV Inversion**.
- `POST /collateral/size-rvi` — Outputs optimal RVI floor attachment points, balloon amortization schedule, and super-senior 20–25% ABS tranche coverage.

### Module 3 API (`/api/v1/radar`)
- `GET /radar/{deal_id}/critical-path` — Tracks `Substation -> Cooling -> OEM -> Burn-In -> RFS` vs. `outside_delivery_cutoff_date`, computing real-time daily negative carry (`$/day`).
- `WS /radar/{deal_id}/stream` — Pushes live cluster utilization vs. `breakeven_utilization_pct` (~70%) and triggers the **7 Early-Warning Signals** (days-to-pay drift, `<12-mo` offtaker runway, deferral requests, DSCR compression, LTV breach, colo arrears, UCC-1 serial mismatch).

### Module 4 API (`/api/v1/recovery`) — Temporal Workflow Orchestrator
- `POST /recovery/{deal_id}/trigger` — Launches durable **Temporal** state machine for `hardware_damage`, `borrower_default`, or `offtaker_default` with a live **72-Hour Countdown SLA**:
  - *T+0h:* Reconcile serials to UCC-1; cure colocation invoice; lock exposure map.
  - *T+4h:* Dual-custody KMS release of escrowed BMC/K8s credentials to pre-contracted **Backup Operator** (30-day takeover SLA).
  - *T+24h:* Order petition-date appraisal (*Timbers* § 361) or issue 30–45 day offtaker cure notice + Compute Default Protection claim.
  - *Liquidation Branch:* Auto-generate 10-day **UCC §§ 9-610/9-612** notices, track **NIST SP 800-88 Rev. 2** drive wipe certs + **2.25-hr NVIDIA DCGM** logs, run **BIS May 2025 export-control red-flag screening**, and file RVI shortfall claim.

### Module 5 API (`/api/v1/oracle`)
- `GET /oracle/indices/{family}/{sku}` — Serves `rental_dscr` (volume-weighted, **10%-participant-capped**, multi-day VWAP) and `resale_ltv` (arm's-length secondary sales only) with **immutable `first_print` locking** and revision audit logs.
- `POST /oracle/risk-transfer/quote` — Packages verified deal telemetry from Modules 1–3 into an underwriting submission for RVI, Compute Default Protection (12-mo), and All-Risk EDP (w/ TRIA & 80% coinsurance check).

---

## 5. Frontend Architecture & UX Design (Next.js 15)

### Design Language: "Institutional Credit Terminal"
- **Visual System:** Dark-slate precision UI (`#0b0f17` canvas, `#121826` cards, tabular-nums monospace for all `$`, `bps`, `LTV%`, and `kW` figures), semantic status pills (`PASS` emerald, `WARN` amber, `BLOCKER` crimson).
- **Five Role-Adaptive Workspaces:**
  1. **Deal Room & Clause Redliner (`/deals/[id]`):** Split-pane PDF viewer on left (highlighted exact MSA/Order Form spans) + 44-point Clause & BOM Audit Matrix on right + one-click *"Generate Collateral Access Rider"* export.
  2. **Residual & Stress Workbench (`/collateral`):** Interactive fan-chart plotting Loan Amortization Curve vs. Conservative/Moderate/Dangerous Residual Bands, with toggleable 5-shock sliders and RVI Floor overlay.
  3. **Live Credit Radar (`/radar`):** Top row = Pre-RFS Critical-Path Gantt vs. Offtaker Cutoff Diamond; middle = Live Utilization Gauge (`55%` crimson -> `69.8%` breakeven line -> `85%` emerald); bottom = 7-Signal Early-Warning Feed.
  4. **72-Hour Recovery Command Center (`/recovery/[caseId]`):** Live 72-hour checklist timer, dual-custody KMS credential-release modal, UCC-1 serial reconciliation table, BIS buyer-screening gate, and RVI shortfall claim builder.
  5. **Compute Oracle & Risk Hub (`/oracle`):** Dual-chart view proving Rental (DSCR) vs. Resale (LTV) divergence, live `10%`-capped index governance health meter, and one-click RVI/CDP quote request.
