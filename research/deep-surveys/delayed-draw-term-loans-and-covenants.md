# Deep Survey: Delayed-Draw Term Loans (DDTLs), LTA Gates, and Covenants in GPU Facilities

- **Primary Local Sources:**
  - `raw-material/frontier-sources/amcompute-ddtl-covenants-lta-2026-12.md`
  - `raw-material/frontier-sources/amcompute-gpu-loan-syndication-2026-12.md`
  - `raw-material/frontier-sources/amcompute-gpu-debt-pricing-2026-12.md`
- **Fundamental Limit:** `feedback_or_delay`
- **Review Status:** `draft_awaiting_meaning_review` (`claims_allowed: false`)

## 1. Why GPU Facilities Use Delayed-Draw Term Loans (DDTLs)
GPU clusters are not delivered in one lump sum: racks arrive in staged OEM tranches tied to colocation power energization and liquid-cooling commissioning. A DDTL lets the SPV draw debt tranche-by-tranche over an availability period instead of paying full interest on idle cash before servers arrive (`amcompute-ddtl-covenants-lta-2026-12.md`).
- **Commitment / undrawn fees:** Borrowers pay an unused commitment fee while tranches await delivery—e.g., **0.20% rising to 0.40% after 6 months** on DigitalOcean's Sep 2026 $725M facility, and **0.25%–0.50%** across CoreWeave DDTLs (`amcompute-gpu-loan-syndication-2026-12.md`).
- **Bridge step-ups:** Short-term DDTL bridges enforce takeout discipline through scheduled margin step-ups—e.g., Core Scientific's Nov 2026 $1.1B DDTL (Term SOFR + 3.50% with step-ups from day 90) and Nebius's Oct 2026 $3.5B bridge (Term SOFR + 2.75%, stepping up 0.25% every 90 days to a 3.50% cap) (`amcompute-gpu-debt-pricing-2026-12.md`).

## 2. The Feedback & Delay Trap: Quote-Based Draws vs. Serial-Gated Draws
Over one-third of 110 data center projects due in 2025 missed their target dates, and GPUs represent roughly **77% of a cluster's bill of materials (BOM)** (`amcompute-ddtl-covenants-lta-2026-12.md`). Because BOMs can change right up to delivery—and building-only independent engineer reports often ignore server pricing (one reviewed quote priced GPU boards at 2.8x market)—releasing a DDTL draw against a pre-delivery quote creates an immediate feedback failure:
- Cash leaves the syndicate before verified collateral exists on site.
- If energization or burn-in slips past the offtaker's ready-for-service **30–45 day cure window**, the offtaker can terminate the contract, stranding already-drawn debt.

**Lender's Technical Advisor (LTA) Draw Controls:**
1. **Pre-close:** Written energization schedule uniting hardware allocation, colo power date, and offtaker ready-for-service date; hardware priced separately from non-collateral freight/support/installation.
2. **Per-tranche draw gate:** Release cash only against servers physically received and installed, matched by serial number to OEM invoices and the UCC-1 schedule.
3. **Witnessed acceptance:** Sustained full-load burn-in (**24–72 hours**) listing tested serials, witnessed and signed by a named independent party and aligned to the offtaker's acceptance test.

## 3. Financial & Use-of-Proceeds Covenants
- **Strict hardware-only use of proceeds:** Covenants prohibit using loan proceeds for opex (salaries, admin, insurance, software) because opex creates no seizable collateral. In American Compute's 1,024-GPU B200 model ($79M capex, 70% LTV), hardware equity + 3% origination + $2.5M colo/storage/closing requires **$27.8M at close** plus **~$10M operating-loss equity buffer** (~$38M total equity).
- **DSCR & DSRA:** Minimum DSCR commonly **1.15x–1.25x**, paired with a closing Debt Service Reserve Account (DSRA) covering ~3 months of debt service.
- **Post-close LTV & lien monitoring:** Quarterly equipment appraisals against the LTV covenant (ASIC prices dropped 85% in 2022, putting 70% LTV mining loans underwater within months), serial-to-UCC-1 reconciliation, SLA uptime checks, and confirmation of zero unpaid power/colo invoices.

## 4. Evidence Boundaries
Specific covenant thresholds (1.15x–1.25x DSCR, 3-month DSRA, 24–72h burn-in) reflect market norms documented by American Compute rather than a single universal legal standard; individual SEC-filed credit agreements vary by sponsor and offtaker strength.
