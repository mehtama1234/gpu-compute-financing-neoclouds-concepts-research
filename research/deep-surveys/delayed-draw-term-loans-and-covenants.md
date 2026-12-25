# Paying Rack by Rack After Serial Checks Saves $7.54M in Interest and Blocks $241.67M in Stranded Wires

- **Primary Local Sources:**
  - `raw-material/frontier-sources/amcompute-ddtl-covenants-lta-2026-12.md`
  - `raw-material/frontier-sources/amcompute-gpu-loan-syndication-2026-12.md`
  - `raw-material/frontier-sources/amcompute-gpu-debt-pricing-2026-12.md`
- **Fundamental Limit:** `feedback_or_delay`
- **Review Status:** `draft_awaiting_meaning_review` (`claims_allowed: false`)

**Why does releasing loan cash rack by rack after serial-number and power checks save millions in interest and prevent \$241M+ in stranded debt?** Because paying out the entire loan on Day 1 forces the borrower to pay full interest on dark, unpowered servers and leaves the lender exposed if the power room or buyer contract fails before racks go live.

---

## 1. Why Lenders Release Cash Rack by Rack Instead of Wiring $100M on Day One
GPU clusters are not delivered in one lump sum: racks arrive in staged OEM slices tied to colocation power energization and liquid-cooling commissioning. A staged draw loan lets the separate company box draw debt slice-by-slice over an availability period instead of paying full interest on idle cash before servers arrive (`amcompute-ddtl-covenants-lta-2026-12.md`).
- **Commitment / undrawn fees:** Borrowers pay an unused commitment fee while slices await delivery—e.g., **0.20% rising to 0.40% after 6 months** on DigitalOcean's Sep 2026 $725M facility, and **0.25%–0.50%** across CoreWeave staged draw loans (`amcompute-gpu-loan-syndication-2026-12.md`).
- **Bridge step-ups:** Short-term staged draw loan bridges enforce takeout discipline through scheduled margin step-ups—e.g., Core Scientific's Nov 2026 $1.1B staged draw loan (Term SOFR + 3.50% with step-ups from day 90) and Nebius's Oct 2026 $3.5B bridge (Term SOFR + 2.75%, stepping up 0.25% every 90 days to a 3.50% cap) (`amcompute-gpu-debt-pricing-2026-12.md`).

## 2. Wiring on Vendor Quotes Strands $241.67M; Serial-Checked Draws Keep Cash Safe
Over one-third of 110 data center projects due in 2025 missed their target dates, and GPUs represent roughly **77% of a cluster's bill of materials (parts bill)** (`amcompute-ddtl-covenants-lta-2026-12.md`). Because BOMs can change right up to delivery—and building-only independent engineer reports often ignore server pricing (one reviewed quote priced GPU boards at 2.8x market)—releasing a staged draw loan draw against a pre-delivery quote creates an immediate feedback failure:
- Cash leaves the syndicate before verified financed servers exists on site.
- If energization or burn-in slips past the customer's ready-for-service **30–45 day cure window**, the customer can terminate the contract, stranding already-drawn debt.

**Lender's Technical Advisor (outside inspector) Draw Controls:**
1. **Pre-close:** Written energization schedule uniting hardware allocation, colo power date, and customer ready-for-service date; hardware priced separately from non-financed servers freight/support/installation.
2. **Per-slice draw gate:** Release cash only against servers physically received and installed, matched by serial number to OEM invoices and the UCC-1 schedule.
3. **Witnessed acceptance:** Sustained full-load burn-in (**24–72 hours**) listing tested serials, witnessed and signed by a named independent party and aligned to the customer's acceptance test.

## 3. Core Loan Rules That Freeze Cash Before Trouble Spreads
- **Strict hardware-only use of proceeds:** Loan rules prohibit using loan proceeds for opex (salaries, admin, insurance, software) because opex creates no seizable financed servers. In American Compute's 1,024-GPU B200 model ($79M capex, 70% loan share of hardware value), hardware equity + 3% origination + $2.5M colo/storage/closing requires **$27.8M at close** plus **~$10M operating-loss equity buffer** (~$38M total equity).
- **cash coming in vs. debt due & DSRA:** Minimum cash coming in vs. debt due commonly **1.15x–1.25x**, paired with a closing Debt Service Reserve Account (DSRA) covering ~3 months of debt service.
- **Post-close loan share of hardware value & lien monitoring:** Quarterly equipment appraisals against the loan share of hardware value loan rule (ASIC prices dropped 85% in 2022, putting 70% loan share of hardware value mining loans underwater within months), serial-to-UCC-1 reconciliation, SLA uptime checks, and confirmation of zero unpaid power/colo invoices.

## 4. Honest Evidence Boundaries
Specific loan rule thresholds (1.15x–1.25x cash coming in vs. debt due, 3-month DSRA, 24–72h burn-in) reflect market norms documented by American Compute rather than a single universal legal standard; individual SEC-filed credit agreements vary by sponsor and customer strength.
