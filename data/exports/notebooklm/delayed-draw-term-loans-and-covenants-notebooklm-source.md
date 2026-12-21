# gpu-compute-financing-neoclouds-concepts-research — Why do GPU lenders release money rack by rack instead of handing over the full loan on day one?

# Deep Survey: Delayed-Draw Term Loans (staged draw loans), outside inspector Gates, and Loan rules in GPU Facilities

- **Primary Local Sources:**
  - `raw-material/frontier-sources/amcompute-ddtl-covenants-lta-2026-12.md`
  - `raw-material/frontier-sources/amcompute-gpu-loan-syndication-2026-12.md`
  - `raw-material/frontier-sources/amcompute-gpu-debt-pricing-2026-12.md`
- **Fundamental Limit:** `feedback_or_delay`
- **Review Status:** `draft_awaiting_meaning_review` (`claims_allowed: false`)

## 1. Why GPU Facilities Use Delayed-Draw Term Loans (staged draw loans)
GPU clusters are not delivered in one lump sum: racks arrive in staged OEM slices tied to colocation power energization and liquid-cooling commissioning. A staged draw loan lets the separate company box draw debt slice-by-slice over an availability period instead of paying full interest on idle cash before servers arrive (`amcompute-ddtl-covenants-lta-2026-12.md`).
- **Commitment / undrawn fees:** Borrowers pay an unused commitment fee while slices await delivery—e.g., **0.20% rising to 0.40% after 6 months** on DigitalOcean's Sep 2026 $725M facility, and **0.25%–0.50%** across CoreWeave staged draw loans (`amcompute-gpu-loan-syndication-2026-12.md`).
- **Bridge step-ups:** Short-term staged draw loan bridges enforce takeout discipline through scheduled margin step-ups—e.g., Core Scientific's Nov 2026 $1.1B staged draw loan (Term SOFR + 3.50% with step-ups from day 90) and Nebius's Oct 2026 $3.5B bridge (Term SOFR + 2.75%, stepping up 0.25% every 90 days to a 3.50% cap) (`amcompute-gpu-debt-pricing-2026-12.md`).

## 2. The Feedback & Delay Trap: Quote-Based Draws vs. Serial-Gated Draws
Over one-third of 110 data center projects due in 2025 missed their target dates, and GPUs represent roughly **77% of a cluster's bill of materials (parts bill)** (`amcompute-ddtl-covenants-lta-2026-12.md`). Because BOMs can change right up to delivery—and building-only independent engineer reports often ignore server pricing (one reviewed quote priced GPU boards at 2.8x market)—releasing a staged draw loan draw against a pre-delivery quote creates an immediate feedback failure:
- Cash leaves the syndicate before verified financed servers exists on site.
- If energization or burn-in slips past the customer's ready-for-service **30–45 day cure window**, the customer can terminate the contract, stranding already-drawn debt.

**Lender's Technical Advisor (outside inspector) Draw Controls:**
1. **Pre-close:** Written energization schedule uniting hardware allocation, colo power date, and customer ready-for-service date; hardware priced separately from non-financed servers freight/support/installation.
2. **Per-slice draw gate:** Release cash only against servers physically received and installed, matched by serial number to OEM invoices and the UCC-1 schedule.
3. **Witnessed acceptance:** Sustained full-load burn-in (**24–72 hours**) listing tested serials, witnessed and signed by a named independent party and aligned to the customer's acceptance test.

## 3. Financial & Use-of-Proceeds Loan rules
- **Strict hardware-only use of proceeds:** Loan rules prohibit using loan proceeds for opex (salaries, admin, insurance, software) because opex creates no seizable financed servers. In American Compute's 1,024-GPU B200 model ($79M capex, 70% loan share of hardware value), hardware equity + 3% origination + $2.5M colo/storage/closing requires **$27.8M at close** plus **~$10M operating-loss equity buffer** (~$38M total equity).
- **cash coming in vs. debt due & DSRA:** Minimum cash coming in vs. debt due commonly **1.15x–1.25x**, paired with a closing Debt Service Reserve Account (DSRA) covering ~3 months of debt service.
- **Post-close loan share of hardware value & lien monitoring:** Quarterly equipment appraisals against the loan share of hardware value loan rule (ASIC prices dropped 85% in 2022, putting 70% loan share of hardware value mining loans underwater within months), serial-to-UCC-1 reconciliation, SLA uptime checks, and confirmation of zero unpaid power/colo invoices.

## 4. Evidence Boundaries
Specific loan rule thresholds (1.15x–1.25x cash coming in vs. debt due, 3-month DSRA, 24–72h burn-in) reflect market norms documented by American Compute rather than a single universal legal standard; individual SEC-filed credit agreements vary by sponsor and customer strength.

---

# Why do GPU lenders release money rack by rack instead of handing over the full loan on day one?

> **Status:** `draft_awaiting_meaning_review` · `claims_allowed: false` · **Everyday words:** batch, delay, proof, fee, cutoff

## Layer 1 — Everyday Puzzle & Plain Answer
**Puzzle:** Why does a lender pay a small fee to hold money back until servers arrive and pass a stress test, rather than wiring the whole loan at signing?

A lender releases cash one batch at a time because power hookups and server builds often face a delay. Holding money back until there is signed proof that each rack runs under load stops cash from vanishing into empty rooms. The borrower pays a small waiting fee on unused funds. The answer changes if a delay pushes past the buyer's cutoff and cancels the contract.

## 5-Rung Why-Ladder (Fundamental Limit: `feedback_or_delay`)
1. **What changed:** Lenders replaced lump-sum equipment disbursements with Delayed-Draw Term Loans (DDTLs) gated by a Lender's Technical Advisor (LTA) who checks physical serial receipt, OEM invoices, UCC-1 matching, and 24–72 hour witnessed burn-in before releasing each tranche.
2. **Why it helps:** Gating each disbursement to physical delivery and witnessed full-load testing prevents loan proceeds from funding pre-delivery quotes whose bill of materials changes or funding non-collateral operating expenses while sites wait on power.
3. **Why that matters:** It directly bounds feedback and delay risk—over one-third of 110 data center projects due in 2025 missed target dates, and releasing cash ahead of verified energization strands debt if the offtaker exercises its 30–45 day missed-delivery termination right.
4. **Simple picture:** Imagine hiring a builder to put up five greenhouses; instead of paying the full bill on day one, you pay a small hold fee and release each check only after the glass is standing, the water pipes work, and an inspector signs off.
5. **What would disprove it:** Compare loss severity between GPU DDTL tranches disbursed against pre-delivery quotes versus tranches gated by witnessed serial-matched burn-in across delayed sites; if quote-funded tranches show no higher stranded-cash or BOM-overpayment losses, the gated-draw mechanism is falsified.

## Layer 2 — Familiar Example, Break Point & Transfer Check
- **Familiar situation:** A construction loan releases funds in stage draws only after a site inspector verifies the foundation, framing, and roof are actually built.
- **Where the analogy breaks:** In a GPU DDTL, servers represent ~77% of the bill of materials and depreciate rapidly, so a missed ready-for-service date can let the anchor customer walk away entirely rather than merely delaying move-in.
- **Boundary / counterexample:** DDTL draw gates prevent funding non-existent hardware, but they cannot eliminate commitment-fee drag or rescue a project whose power energization slips past the offtaker's termination cutoff.
- **Transfer puzzle:** A solar-battery developer signs a $200M equipment facility to deploy four battery blocks over 12 months under a utility contract with a 45-day late-delivery cancellation clause. To move fast, the lender releases the first $100M against the vendor's price quote before the utility substation is energized. *Which two failure modes did releasing cash on the quote create, and what exact pre-draw proof should the lender have required?*
  - *Strong answer:* Identifies that quote-based disbursement risks paying for a bill of materials that changes or overprices hardware before delivery, and strands $100M of debt if substation delays exceed the 45-day utility cancellation cutoff; specifies requiring written substation energization alignment, serial-matched delivery invoices, and witnessed full-load acceptance testing before release.
  - *Common misconception:* Assumes the lender is protected because the vendor's quote was legally binding and the battery blocks will eventually be delivered.

## Layer 3 — Technical Names & Provenance
- **Technical names:** **Delayed-Draw Term Loan (DDTL)** (a loan released batch by batch as servers arrive instead of all at closing), **Lender's Technical Advisor (LTA)** (the independent inspector who signs off on serial proof and burn-in tests before each draw), **Debt Service Coverage Ratio (DSCR) & DSRA** (the cash-cushion rule (1.15x–1.25x) and 3-month reserve protecting loan payments)
- **Source:** `research/deep-surveys/delayed-draw-term-loans-and-covenants.md` (SHA-256: `6422efe762692608…`)
- **What proof does not establish:** Market-norm figures (0.20%–0.50% undrawn fees, 24–72h burn-in, 1.15x–1.25x DSCR) summarize observed American Compute deal benchmarks and do not substitute for reading a specific facility's executed credit agreement.
