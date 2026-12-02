# Why can a published rental price index still mislead lenders trying to value used servers?

> **Status:** `draft_awaiting_meaning_review` · `claims_allowed: false` · **Everyday words:** chart, menu, trade, rewrite, thin

## Layer 1 — Everyday Puzzle & Plain Answer
**Puzzle:** Why can't lenders safely settle hedges or trigger loan margin calls using today's public GPU rental price charts?

A rental chart built from menu prices can be nudged without a single real trade, while a trade chart in a thin market can be shifted by one small loss-making deal. Worse, live charts still rewrite past numbers after printing. The answer changes only with deep, locked volume rules.

## 5-Rung Why-Ladder (Fundamental Limit: `information`)
1. **What changed:** Empirical market-structure researchers audited live GPU rental indices (Silicon Data, Ornn, GPU Rental Prices) for retroactive revisions, formula drift, and manipulation cost.
2. **Why it helps:** Separating posted rate-card indices from thin transaction indices exposes the exact rules—volume thresholds, participant share caps, multi-day windows, and revision policies—needed before tying financial contracts to a benchmark.
3. **Why that matters:** Without an immutable, manipulation-resistant price signal, lenders lack reliable market information to price re-leasing risk, mark collateral to market, or settle compute derivatives.
4. **Simple picture:** Imagine pricing every house loan in a town off a local website where listings can be edited for free without selling, only two houses actually sell each week, and the site quietly rewrites last month's average.
5. **What would disprove it:** Audit daily captures of public GPU rental indices over 60 days; if past daily values never revise by more than 0.1% and moving the settlement print requires more capital than the derivative payoff, the thin-index claim is falsified.

## Layer 2 — Familiar Example, Break Point & Transfer Check
- **Familiar situation:** A thinly traded regional commodity benchmark where a single trader can move the closing price with one small off-market trade right before a large futures contract settles.
- **Where the analogy breaks:** Physical commodities like wheat or copper are fungible across warehouses, whereas GPU rentals vary across interconnect speed, storage, uptime SLAs, and cluster size, making normalization far harder.
- **Boundary / counterexample:** Once standardized spot compute exchanges achieve deep daily cleared volume with immutable settlement governance (comparable to mature energy hubs), index-linked hedges and dynamic LTV covenants become viable.
- **Transfer puzzle:** A shipping lender ties loan margin calls to a new boutique container-rate index calculated from a 1-hour window of spot bookings on a lightly used port route, with no cap on one broker's share and no rule on historical revisions. *How could a borrower or trader distort a margin-call date, and which two index governance rules would block that distortion?*
  - *Strong answer:* Explains that in a thin 1-hour window, a participant can book a small loss-making shipment to push the print above the margin-call trigger (or suffer disputes if the index later rewrites history); names multi-day settlement windows, per-participant volume caps, or minimum volume thresholds as the required guards.
  - *Common misconception:* Assumes any index built from real executed bookings cannot be manipulated.

## Layer 3 — Technical Names & Provenance
- **Technical names:** **Re-Leasing Risk** (the exposure a lender faces when an initial contract ends and aging hardware must rent at market rates), **Posted-Price vs Transaction-Index Manipulation** (nudging a menu chart for free versus moving a thin trade chart with a small loss-making deal), **Retroactive Index Restatement** (rewriting previously printed daily benchmark numbers after contracts referenced them)
- **Source:** `research/deep-surveys/compute-price-indices-and-market-risk.md` (SHA-256: `92f12f7709a96253…`)
- **What proof does not establish:** Findings from Sept-Nov 2026 index captures (arXiv:2611.20242) document current benchmark immaturity and do not prove compute indices cannot become settlement-grade once transaction volume deepens.
