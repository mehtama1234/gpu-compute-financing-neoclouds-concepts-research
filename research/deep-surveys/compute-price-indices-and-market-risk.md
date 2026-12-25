# Thin Rental Price Lists Rewrite 83.1% of Days and Shift 5.71% on Just $480

> **Dossier Depth:** Institutional First-Principles Masterclass · Synthesized exclusively from SHA-256 pinned local sources (`raw-material/extracted/04`, `05`, `13`, `17`; `raw-material/frontier-sources/arxiv-2611-20242-markets-for-compute-and-inference.md`).
> **Review Status:** `draft_awaiting_meaning_review` (`claims_allowed: false`)

**Why can a tiny \$480 order move a published GPU rental index by 5.71% and force lenders to doubt their own collateral marks?** Because spot GPU rental markets are thin and fragmented across custom hardware setups, meaning a few small trades or late data cleanups can rewrite most past daily prices.

---

## 1. When a Long Contract Ends, Lenders Face Thin Rental Lists With No Verified Resale Feed
Every GPU-backed loan or ABS faces a structural cliff the day its initial 2–5 year take-or-pay offtake expires or terminates early: **re-leasing risk** (`04-kbra-on-gpu-re-leasing-risk.txt`). As **KBRA's June 2026 research** (*AI Compute Financings: Evaluating Re-Leasing Risk for GPUs and TPUs*) defines it, the decisive credit question is *"not simply whether GPUs or TPUs remain physically functional,"* but *"whether customers would continue using the capacity at an attractive price."*

Even in the landmark **$29.6B Saturn Funding Trust** (SpaceX Vera Rubin NVL72 5-year triple-net hell-or-high-water finance lease, preliminary KBRA A-, Nov 16, 2026), KBRA emphasized that while lease payments are irrevocable under UCC § 2A-407 during the term, ratings must still weigh *"technological newer-chip price drops and uncertainty surrounding the realizable value of the GPU equipment"* once the contract ends.

To model re-leasing discounts, enforce dynamic Loan-to-Value (loan share of hardware value) margin calls, or settle compute-price hedges, lenders require a **clean, immutable, manipulation-resistant market price signal**. As of late 2026, that signal does not yet exist in settlement-grade form.

---

## 2. Live Audit of Public GPU Rental Lists Shows Heavy Rewriting and Thin Volume
The November 2026 academic study *Markets for Compute and Inference: Structure, Financing, and Risk* (`arxiv-2611-20242-markets-for-compute-and-inference.md`) audited the three leading public/commercial GPU rental benchmarks alongside spot volatility tracked in `17-state-of-the-neoclouds-2026.md`:

| Benchmark Index | Methodology & Data Source | Live 2026 Readings & Volatility | Verified Structural Weaknesses (`arXiv:2611.20242`) |
|---|---|---|---|
| **Silicon Data** | Daily normalized rental offers across on-demand, interruptible, and reserved tiers | Tracks H100 compression from >$8/hr (2023) to $2.85–$3.50/hr (early 2026) | Normalization described **only in words** (no auditable formula); closed subscription data. |
| **Ornn (`OCPI`)** | Volume-weighted trimmed mean of **executed running rentals** over rolling 1-hour windows (excludes quotes/reserved); also publishes 4-lab output-unit price index | `OCPI-B200` surged from **$2.31/hr** (early Mar 2026) to **$8.14/hr** (Sep 29, 2026) -> **$7.46/hr** (Oct 9, 2026); `H100` $2.79, `H200` $5.70 | **Severe retroactive revisions:** Between captures on Sep 23 and Nov 10, 2026, **143 of 172 overlapping daily values (83.1%) changed** by up to **5.6%**; the output-unit index publishes no methodology. |
| **GPU Rental Prices** | Free, chain-linked index covering **posted rate cards** only | Base 100.0 (Jul 5, 2026) -> 111.4 (Nov 12, 2026) | **Retroactive formula restatement:** On **Oct 26, 2026**, restated entire history after arithmetic mean of family medians drifted upward on round-trip moves—dropping that day's level from **122.96 to 109.72 (-10.77%)**. |
| **American Compute Rack Report (Resale)** | Arm's-length secondary-market **hardware sales** (76,775 transactions, 622,098 units; 1H 2025 = 100) | Stood at **75** in Aug 2026 (-12.3% MoM, -22.1% YoY); used H200 at $348.5k vs $340k new | Hardware resale and hourly rental **diverge for 12+ months** (`05-gpu-residual-value-report-2026.txt`, Ex. 15). |

---

## 3. How Two Opposite Tricks Skew Uncapped Rental Lists Up or Down
Financial contracts settling on an immature index fail via two opposite attack surfaces:
1. **Posted-Price (Rate-Card) Manipulation (Zero Cost):** A provider can shift a posted-price index **without executing a single transaction**, simply by editing rate cards on capacity it barely sells. Defending against rate-card noise requires **volume weighting** and strict **staleness filters**.
2. **Thin-Market Transaction Manipulation (Asymmetric Payoff):** A transaction-only index (like Ornn's 1-hour rolling window) requires real trades to move—yet in a **thin spot market**, executing a small loss-making rental trade (e.g., overpaying $0.60/hr across 800 GPU-hours = **$480 total cost**) can lift a 2,000-GPU-hour settlement window by **5.71%**, generating millions in avoided loan share of hardware value margin calls or derivative payouts.

### Four Rules Required Before Any Loan Uses a Compute Price List for Cash Payouts
Any loan loan rule, resale-price insurance exclusion clause, or compute derivative referencing a published index MUST explicitly specify:
1. **Revision & Formula-Change Governance:** Lock settlement to the **first-published print** (or defined fallback) so retroactive 5.6%–10.8% restatements do not trigger litigation.
2. **Minimum Volume Thresholds:** Suppress or roll settlement windows when cleared GPU-hours drop below a available cash floor.
3. **Per-Participant Share Caps:** Cap any single provider or buyer (e.g., at **10% of window volume**), cutting the same $480 manipulation lift from **5.71% down to 2.0%**.
4. **Multi-Day Settlement Windows:** Replace 1-hour windows with multi-day hourly average rent price windows so moving the settlement price becomes prohibitively expensive.

---

## 4. Why Hourly Rent Lists Never Measure Used-Server Resale Value
Backtesting across 2025–2026 (`05-gpu-residual-value-report-2026.txt`, Exhibit 15) demonstrates a crucial checking and pricing boundary: **rental rates govern the borrower's cash flow (cash coming in vs. debt due), whereas arm's-length hardware transactions govern the lender's recovery (loan share of hardware value)**—and the two can move in opposite directions for a full year. When H100 spot rentals collapsed from >$8/hr toward $2–$3/hr, H100 secondary resale prices simultaneously rose because air-cooled data centers could not yet host liquid-cooled Blackwells.

Equally dangerous: some market-linked residual protection products embed **hidden index-lapse exclusions** that void coverage if a public GPU index falls past a set threshold—canceling protection in the exact downturn the lender insured against (`05-gpu-residual-value-report-2026.txt`).

### Hard Information Boundary: Thin Quotes Cannot Substitute for Signed Arm's-Length Sales
Because GPU rental and secondary hardware markets remain fragmented, heterogeneous across interconnects/SLAs, and thinly traded, published benchmarks suffer from retroactive revisions, rate-card noise, and low-cost manipulation—leaving lenders without a trustworthy, settlement-grade price oracle for dynamic financed servers valuation or re-leasing hedges.
