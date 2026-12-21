# gpu-compute-financing-neoclouds-concepts-research — Why do identical GPU servers borrow at 6% for one customer and 9% to 12% for another?

# Deep Survey: GPU Loan Spread Compression, Customer Ratings, and Rated ABS/Private Credit

- **Primary Local Sources:**
  - `raw-material/frontier-sources/amcompute-gpu-debt-pricing-2026-12.md`
  - `raw-material/frontier-sources/amcompute-gpu-loan-syndication-2026-12.md`
- **Fundamental Limit:** `information`
- **Review Status:** `draft_awaiting_meaning_review` (`claims_allowed: false`)

## 1. The 7.37 percentage points Spread Compression (2023–2026)
Across 13 floating-rate GPU loans (14 priced slices) since August 2023 (`amcompute-gpu-debt-pricing-2026-12.md`), margins over SOFR compressed dramatically as bank syndicates and rating agencies learned to check and price contracted hyperscaler cash flows separately from bare-metal neocloud risk:
- **Aug 2023 (CoreWeave staged draw loan 1.0, $2.3B):** SOFR + **9.62%** (14.92% all-in on day).
- **May 2024 (CoreWeave staged draw loan 2.0, $7.5B):** Split pricing inside one facility—SOFR + **6.00%** on investment-grade (IG) contracts vs. SOFR + **13.00%** on non-IG contracts.
- **Jul 2025 (CoreWeave staged draw loan 3.0, $2.6B, OpenAI):** SOFR + **4.00%**.
- **Mar–Aug 2026 (IG-backed bank syndicates):** CoreWeave staged draw loan 4.0 ($8.5B, Meta take-or-pay, Moody's A3 / DBRS A low) at SOFR + **2.25%** (5.90% fixed slice); IREN Microsoft staged draw loan ($1.54B, Fitch A / DBRS A low) at SOFR + **2.25%**; Nscale Ward County staged draw loan ($1.85B, Moody's Baa1) at SOFR + **2.375%**; Lambda TLB ($926M, Moody's Baa2) at SOFR + **3.00%**.

## 2. Customer Credit Quality Dominates Hardware Pricing
With FRBNY SOFR at **3.98%** (Nov 27, 2026), observed market medians separate cleanly by customer credit quality (`amcompute-gpu-debt-pricing-2026-12.md`):
- **IG-backed floating GPU loans (5 deals):** Range SOFR + 2.25–3.00%, median **SOFR + 2.375%** (**6.36% all-in**).
- **IG-backed fixed GPU loans (3 deals):** Range 5.90–6.78%, median **5.96%**.
- **Other-customer floating GPU loans (6 deals):** Range SOFR + 4.00–5.50%, median **SOFR + 4.75%** (**8.73% all-in**)—a **237.5 basis points (0.01%)** spread penalty for identical server financed servers.
- **No-IG fixed facilities / leases / vendor finance (6 deals):** Range 9.00–10.00%, median **9.505%**.
- **Onchain GPU loans (USD.AI, 17 deals, $0.2M–$98M):** Range 6.50–15.00%, median **12.00%**.

**Rating-through-the-customer:** CoreWeave staged draw loan 4.0 earned **Moody's A3**, six notches above CoreWeave's own **Ba3** corporate rating, because the separate company box isolates Meta's take-or-pay payments. Conversely, CoreWeave's own May/Aug 2026 staged draw loan 5.0/5.5 backed by non-IG customers rated **Ba2 / BB+** and priced at SOFR + 4.50%–5.50%.

## 3. Basel Slotting Advance Rates & Concentration Risk
Under American Compute's Customer Credit Score bands (`amcompute-gpu-debt-pricing-2026-12.md`):
- **BBB- / Baa3+ (Strong, <=0.15% 1-yr PD):** **75–80%** advance rate.
- **BB+ to BB (Good, 0.3–0.6% PD):** **65–75%** advance rate.
- **BB- to B+ (Satisfactory, 0.6–3% PD):** **55–65%** advance rate.
- **B to B- (Weak, 3–8% PD):** Up to **50%** advance rate; **CCC+ or below** is generally unbankable.

**Concentration caveat:** In October 2026 Offtake Tracker data, just three buyers—**Anthropic, Microsoft, and Meta**—accounted for roughly **three-quarters of disclosed GPU contract value**. Meanwhile, Stability AI's cloud suppliers forgave ~$100M in 2024 without repossessing hardware, underscoring that weak customers collapse contract value faster than hardware can be redeployed.

## 4. Evidence Boundaries
Observed 2026 pricing bands exclude upfront fees, OID (e.g., 98.5–99.5), and undrawn commitment fees, and represent public deal prints rather than executable lender quotes.

---

# Why do identical GPU servers borrow at 6% for one customer and 9% to 12% for another?

> **Status:** `draft_awaiting_meaning_review` · `claims_allowed: false` · **Everyday words:** buyer, track, gap, rate, cushion

## Layer 1 — Everyday Puzzle & Plain Answer
**Puzzle:** Why can the exact same servers carry a low loan rate when rented to a giant tech buyer, yet pay a much steeper rate with a smaller buyer?

Lenders price a server loan mainly on the buyer who signs the rent check, not the metal itself. A giant buyer with a long payment track lets banks lend a bigger cushion at a lower rate. A smaller or unrated buyer leaves an information gap, so lenders charge a steeper rate. The answer changes if a few giant buyers cut spending at the same time.

## 5-Rung Why-Ladder (Fundamental Limit: `information`)
1. **What changed:** Between August 2023 and late 2026, GPU debt pricing split sharply by offtaker credit quality and agency ratings: investment-grade-backed floating GPU loans compressed to SOFR + 2.25%–3.00% (6.36% all-in median), while non-IG customer loans priced at SOFR + 4.00%–5.50% (8.73% all-in) and fixed facilities without IG customers priced at 9.00%–10.00%.
2. **Why it helps:** Rating agencies and banks look through the neocloud operator to the creditworthiness of the take-or-pay offtaker, allowing a Moody's A3 rating on CoreWeave DDTL 4.0—six notches above CoreWeave's own Ba3 rating—and unlocking 75%–80% advance rates under Basel strong slotting.
3. **Why that matters:** It resolves an information limit about cash-flow repayment certainty: when the offtaker's balance sheet is publicly rated and legally bound by take-or-pay terms, lenders replace uncertain hardware resale guesses with observable investment-grade default probabilities (<=0.15% one-year PD).
4. **Simple picture:** Imagine two identical cargo trucks: one has a locked five-year route for the national postal service and gets a cheap bank loan, while the other hauls for an unrated startup and must pay a high private loan rate.
5. **What would disprove it:** Compare floating spreads of two GPU loans issued in the same quarter by the same neocloud—one backed by an A-rated hyperscaler take-or-pay contract and one backed by unrated customers; if their spreads converge without a change in offtaker credit, the offtaker-rating pricing mechanism is falsified.

## Layer 2 — Familiar Example, Break Point & Transfer Check
- **Familiar situation:** A small landlord gets a much cheaper mortgage on a strip mall leased to a national pharmacy chain than on an identical building leased to an unrated new restaurant.
- **Where the analogy breaks:** In GPU finance, just three buyers—Anthropic, Microsoft, and Meta—accounted for about three-quarters of disclosed contract value in October 2026, creating extreme buyer concentration that ordinary commercial real estate rarely faces.
- **Boundary / counterexample:** Rating-through-the-offtaker holds only while the take-or-pay contract has no easy termination-for-convenience exit and hyperscaler demand remains uncorrelated with collateral resale drops.
- **Transfer puzzle:** A new medical-imaging operator wants to finance $100M of identical MRI scanners across two SPVs: SPV-A has a five-year fixed-payment contract with an AA-rated hospital network, while SPV-B rents hourly to unrated local clinics. *How should the lender differentiate the advance rate and interest spread between SPV-A and SPV-B, and what hidden risk remains even inside SPV-A?*
  - *Strong answer:* Assigns SPV-A a higher advance rate (75%–80%) and tight IG spread because repayment tracks the AA-rated hospital's low default probability, while capping SPV-B at <=50%–65% advance and a much wider spread; notes SPV-A still carries single-buyer concentration and SLA/termination-clause risk.
  - *Common misconception:* Prices both SPVs at the exact same spread and 80% advance rate because the underlying MRI scanners have identical manufacturer list prices.

## Layer 3 — Technical Names & Provenance
- **Technical names:** **Rating-Through-the-Offtaker (Notch Uplift)** (rating a fenced server loan higher than its operator based on the buyer's credit track), **Basel Slotting Advance Rate** (the maximum share of server cost a bank will lend for each buyer credit tier), **SOFR Spread Compression** (the narrowing of extra interest charged above benchmark rates from +9.62% in 2023 to +2.25% in 2026)
- **Source:** `research/deep-surveys/gpu-loan-spread-compression-and-rated-abs.md` (SHA-256: `e271f0f9029fefe1…`)
- **What proof does not establish:** Observed 2023–2026 public prints exclude upfront fees, OID, and undrawn fees, and do not prove that 2026 spreads will survive a simultaneous pullback by the top three hyperscaler buyers.
