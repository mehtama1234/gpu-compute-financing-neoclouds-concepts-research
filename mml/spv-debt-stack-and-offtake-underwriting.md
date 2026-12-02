# Why can one company borrow cheaply inside a box while its main bonds pay high rates?

> **Status:** `draft_awaiting_meaning_review` · `claims_allowed: false` · **Everyday words:** fence, promise, buyer, rate, deadline

## Layer 1 — Everyday Puzzle & Plain Answer
**Puzzle:** Why does a lender charge a low interest rate on one fenced-off loan while charging a steep rate to the exact same parent company?

A lender charges a low rate only when a strong buyer signs a firm promise to pay inside a legal fence. That fence keeps the buyer payments away from the parent company's other bills. The answer changes if the builder misses a delivery deadline and the buyer cancels the promise.

## 5-Rung Why-Ladder (Fundamental Limit: `incentive_or_proxy_gap`)
1. **What changed:** Lenders moved from general corporate loans backed by bare computing hardware to ring-fenced Special Purpose Vehicles (SPVs) backed by multi-year take-or-pay compute offtake contracts from investment-grade buyers.
2. **Why it helps:** Separating the contracted buyer payments into a legally isolated entity prevents other creditors from claiming those cash flows and ties debt repayment directly to a creditworthy customer's signed payment schedule.
3. **Why that matters:** It narrows the incentive and proxy gap between a fast-growing operator and cautious credit investors, dropping senior spreads from SOFR+850 bps in 2023 to SOFR+225 bps in March 2026 while isolating risk away from parent-level debt.
4. **Simple picture:** Imagine a small delivery firm that puts one new truck and a signed three-year contract from a giant grocery chain inside a locked box so the bank gets paid straight from the grocery checks before anyone else touches the cash.
5. **What would disprove it:** Compare borrowing spreads on GPU-backed SPVs with investment-grade take-or-pay contracts against uncontracted bare-metal loans from the same borrower; if spreads do not compress or if parent bond yields fall to match SPV spreads without new collateral, the ring-fencing mechanism is falsified.

## Layer 2 — Familiar Example, Break Point & Transfer Check
- **Familiar situation:** A builder finances a single apartment building with a non-recourse mortgage backed by a five-year government master lease, paying far less interest than on its general corporate credit line.
- **Where the analogy breaks:** An apartment building keeps its value for decades if the tenant leaves, whereas AI server hardware loses commercial value rapidly if a delivery delay lets the offtaker walk away.
- **Boundary / counterexample:** Ring-fencing protects senior SPV lenders only if the buyer is creditworthy, delivery milestones are met inside cure windows, and customer concentration does not trigger a correlated renegotiation.
- **Transfer puzzle:** A regional airline buys ten new cargo jets inside a separate subsidiary backed by a five-year fixed-payment contract from a major parcel carrier, while its parent airline still pays 13% on unsecured notes. Halfway through setup, a parts shortage delays jet certification past the parcel carrier's 60-day cancellation cutoff. *What happens to the cheap subsidiary loan once the cancellation cutoff passes, and which single contract guard would have prevented the collapse?*
  - *Strong answer:* Predicts that the parcel carrier can cancel its payment promise, stripping away the cash-flow shield and turning the low-rate subsidiary loan into an exposed aircraft-collateral bet; identifies an extended cure window or milestone buffer aligned to certification lead times as the missing guard.
  - *Common misconception:* Assumes the lender is still completely safe because the ten new cargo jets are physically brand new and held inside a separate legal box.

## Layer 3 — Technical Names & Provenance
- **Technical names:** **Special Purpose Vehicle (SPV)** (the separate legal fence holding one cluster's machines and customer receivables), **Compute Offtake Agreement (MSA + Order Form)** (the customer's binding multi-year payment promise split into legal rules and payment schedules), **Structural Subordination** (leaving parent-level bondholders behind fenced-off senior lenders in the repayment line)
- **Source:** `research/deep-surveys/spv-debt-stack-and-offtake-underwriting.md` (SHA-256: `0fc0bff38fea63ff…`)
- **What proof does not establish:** Observed spread compression from SOFR+850 to SOFR+225 reflects 2023-2026 hyperscaler demand and does not prove SPV structures will hold investment-grade ratings through a broad AI capex downturn.
