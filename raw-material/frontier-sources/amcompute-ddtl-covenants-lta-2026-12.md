# Primary Source Extract: American Compute — DDTLs, LTA Draw Gates & Covenants (Dec 2026)

- **Source URLs:**
  - `https://www.amcompute.com/due-diligence/technical-advisor`
  - `https://www.amcompute.com/gpulenders/gpu-financing-101` (Dec 4, 2026)
  - `https://www.amcompute.com/blog/how-to-finance-a-gpu-cluster` (Apr 5, 2026)
  - `https://www.amcompute.com/glossary`
- **Publisher:** American Compute, Inc.
- **Inspected Date:** 2026-12-08
- **Inspection Scope:** `selected_sections_read`

## 1. Delayed-Draw Term Loan (DDTL) Mechanics
- A DDTL is a term loan drawn in tranches over an availability period as server batches arrive and pass installation/acceptance rather than all at closing.
- Undrawn commitments carry a commitment/unused fee (e.g., 0.20% rising to 0.40% after 6 months on DigitalOcean $725M; 0.25%–0.50% on CoreWeave DDTLs).
- Short-tenor bridge DDTLs often embed pricing step-ups if not taken out (e.g., Core Scientific $1.1B DDTL step-ups from day 90; Nebius $3.5B stepping up 0.25% every 90 days to 3.50% cap).

## 2. Lender's Technical Advisor (LTA) Drawdown & Acceptance Gates
- GPUs represent ~77% of a cluster's bill of materials (BOM). Building-only engineer reports miss server pricing (one reviewed quote priced GPU boards at 2.8x market).
- Over one-third of 110 data center projects due in 2025 missed delivery dates.
- **Before close:** Scope explicitly covers servers, network, and cooling; written energization schedule aligning hardware allocation, colo power date, and offtaker ready-for-service date; equipment priced separately from non-collateral installation, support, and freight.
- **At each draw:** Funds released only against servers received and installed, matched by serial number to OEM invoices and the UCC-1 schedule (never released against a pre-delivery quote because BOMs change before delivery).
- **Acceptance:** Sustained full-load burn-in (typically 24–72 hours) with tested serials listed, witnessed and signed by a named independent party; aligned to the offtaker's acceptance test (many offtake contracts grant only a 30–45 day cure for missed ready-for-service dates before termination).
- **After close:** Quarterly equipment appraisal against the LTV covenant (ASIC prices dropped 85% in 2022, putting 70% LTV loans underwater within months), serial/UCC-1 lien checks, SLA uptime checks, and verification of zero unpaid power/colocation bills.

## 3. Core Financial & Operational Covenants
- **Use-of-proceeds covenant:** Strictly prohibits spending loan proceeds on non-hardware operating expenses (salaries, admin, insurance, software) because opex produces no seizable collateral. Example 1,024-GPU B200 cluster ($79M capex at 70% LTV): ~$25M hardware equity + 3% origination fee + $2.5M colo/storage/closing = $27.8M at close, plus ~$10M equity buffer for operating losses (~$38M total equity).
- **DSCR covenant:** Minimum Debt Service Coverage Ratio commonly **1.15x–1.25x**.
- **DSRA:** Debt Service Reserve Account funded at closing, often ~3 months of debt service.
- **Advance rate:** Typically 50%–80% of equipment cost depending on offtaker credit quality (down payment 20%–30% at close).
- **Recourse:** Non-recourse to SPV with limited "bad-boy" carve-out guaranty (fraud, misappropriation).
