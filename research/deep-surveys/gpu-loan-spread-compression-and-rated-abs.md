# Same Chips, Half the Interest: Why Strong Buyers Cut Loan Rates 7.37 Points (14%+ → 6.36%)

- **Primary Local Sources:**
  - `raw-material/frontier-sources/amcompute-gpu-debt-pricing-2026-12.md`
  - `raw-material/frontier-sources/amcompute-gpu-loan-syndication-2026-12.md`
- **Fundamental Limit:** `information`
- **Review Status:** `draft_awaiting_meaning_review` (`claims_allowed: false`)

**Why did borrowing rates on the exact same AI chips drop by more than half, from 14.92% in 2023 to 6.36% in 2026?** Because lenders stopped pricing loans against volatile spot GPU rentals and started isolating signed, long-term payment promises from investment-grade buyers inside bankruptcy-remote company boxes.

---

## 1. How Verified AI Loan Rates Fell 7.37 Percentage Points From 2023 to 2026
Across 13 floating-rate GPU loans (14 priced slices) since August 2023 (`amcompute-gpu-debt-pricing-2026-12.md`), margins over SOFR compressed dramatically as bank syndicates and rating agencies learned to check and price contracted hyperscaler cash flows separately from bare-metal neocloud risk:
- **Aug 2023 (CoreWeave staged draw loan 1.0, $2.3B):** SOFR + **9.62%** (14.92% all-in on day).
- **May 2024 (CoreWeave staged draw loan 2.0, $7.5B):** Split pricing inside one facility—SOFR + **6.00%** on investment-grade (IG) contracts vs. SOFR + **13.00%** on non-IG contracts.
- **Jul 2025 (CoreWeave staged draw loan 3.0, $2.6B, OpenAI):** SOFR + **4.00%**.
- **Mar–Aug 2026 (IG-backed bank syndicates):** CoreWeave staged draw loan 4.0 ($8.5B, Meta take-or-pay, Moody's A3 / DBRS A low) at SOFR + **2.25%** (5.90% fixed slice); IREN Microsoft staged draw loan ($1.54B, Fitch A / DBRS A low) at SOFR + **2.25%**; Nscale Ward County staged draw loan ($1.85B, Moody's Baa1) at SOFR + **2.375%**; Lambda TLB ($926M, Moody's Baa2) at SOFR + **3.00%**.

## 2. The Buyer Paying the Rent — Not the Chip Model — Sets the Interest Rate
With FRBNY SOFR at **3.98%** (Nov 27, 2026), observed market medians separate cleanly by customer credit quality (`amcompute-gpu-debt-pricing-2026-12.md`):
- **IG-backed floating GPU loans (5 deals):** Range SOFR + 2.25–3.00%, median **SOFR + 2.375%** (**6.36% all-in**).
- **IG-backed fixed GPU loans (3 deals):** Range 5.90–6.78%, median **5.96%**.
- **Other-customer floating GPU loans (6 deals):** Range SOFR + 4.00–5.50%, median **SOFR + 4.75%** (**8.73% all-in**)—a **237.5 basis points (0.01%)** spread penalty for identical server financed servers.
- **No-IG fixed facilities / leases / vendor finance (6 deals):** Range 9.00–10.00%, median **9.505%**.
- **Onchain GPU loans (USD.AI, 17 deals, $0.2M–$98M):** Range 6.50–15.00%, median **12.00%**.

**Rating-through-the-customer:** CoreWeave staged draw loan 4.0 earned **Moody's A3**, six notches above CoreWeave's own **Ba3** corporate rating, because the separate company box isolates Meta's take-or-pay payments. Conversely, CoreWeave's own May/Aug 2026 staged draw loan 5.0/5.5 backed by non-IG customers rated **Ba2 / BB+** and priced at SOFR + 4.50%–5.50%.

## 3. Bank Capital Rules Reward Strong Multi-Year Contracts and Penalize Single-Buyer Concentration
Under American Compute's Customer Credit Score bands (`amcompute-gpu-debt-pricing-2026-12.md`):
- **BBB- / Baa3+ (Strong, <=0.15% 1-yr PD):** **75–80%** advance rate.
- **BB+ to BB (Good, 0.3–0.6% PD):** **65–75%** advance rate.
- **BB- to B+ (Satisfactory, 0.6–3% PD):** **55–65%** advance rate.
- **B to B- (Weak, 3–8% PD):** Up to **50%** advance rate; **CCC+ or below** is generally unbankable.

**Concentration caveat:** In October 2026 Offtake Tracker data, just three buyers—**Anthropic, Microsoft, and Meta**—accounted for roughly **three-quarters of disclosed GPU contract value**. Meanwhile, Stability AI's cloud suppliers forgave ~$100M in 2024 without repossessing hardware, underscoring that weak customers collapse contract value faster than hardware can be redeployed.

## 4. Honest Evidence Boundaries
Observed 2026 pricing bands exclude upfront fees, OID (e.g., 98.5–99.5), and undrawn commitment fees, and represent public deal prints rather than executable lender quotes.
