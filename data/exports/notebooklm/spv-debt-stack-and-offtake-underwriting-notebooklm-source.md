# gpu-compute-financing-neoclouds-concepts-research — Why can one company borrow cheaply inside a box while its main bonds pay high rates?

# SPV Debt Stack, Private Credit vs ABS, and Compute Offtake Underwriting

## Provenance & Pinned Local Sources
- `raw-material/extracted/03-gpu-financing-101.txt` (American Compute, GPU Financing 101)
- `raw-material/extracted/11-compute-offtake-agreement.txt` (American Compute, Compute Offtake Agreements)
- `raw-material/extracted/12-resource-12-clipped-title.txt` (American Compute, GPU Financing Requirements)
- `raw-material/extracted/15-how-to-finance-a-gpu-cluster.txt` (American Compute, How to Finance a GPU Cluster)
- `raw-material/extracted/18-private-credit-and-abs-for-gpus.txt` (American Compute, Private Credit and ABS for GPUs)
- `raw-material/extracted/19-how-to-underwrite-ai-infrastructure.txt` (American Compute, How to Underwrite AI Infrastructure)
- `raw-material/frontier-sources/houlihan-lokey-digital-infra-q1-2026.md` (Houlihan Lokey Q1 2026 Digital Infrastructure Update)
- `raw-material/frontier-sources/peony-neocloud-capital-raise-2026.md` (Peony 2026 Neocloud Capital Raise)
- `raw-material/frontier-sources/newmarketpitch-ai-infrastructure-debt-boom-2026.md` (New Market Pitch, Nov 2026)

---

## 1. First-Principles Mechanism: Why Bare Metal Cannot Carry Cheap Debt
A single 8-GPU H100 server costs $200,000–$400,000, and a 576-GPU training cluster runs $35–$36 million (`18-private-credit-and-abs-for-gpus.txt`). Unlike real estate, GPUs depreciate rapidly as new silicon generations ship. Consequently, institutional lenders do **not** underwrite GPU loans primarily against the secondary resale value of bare metal. They underwrite the **contracted cash flow** of a **compute offtake agreement** held inside a bankruptcy-remote Special Purpose Vehicle (SPV).

Every compute offtake agreement splits into two legal layers (`11-compute-offtake-agreement.txt`):
1. **Master Services Agreement (MSA):** Sets structural rules—liability caps, termination rights, SLA credit remedies, and force majeure.
2. **Order Form:** Sets the cash-flow engine—GPU model and count, hourly or monthly rate, fixed term (typically 3–5 years), payment schedule, and upfront prepayments (e.g., IREN's Microsoft deal requiring 20% tranche prepayments before delivery).

Traditional GPU loans require a **3-year take-or-pay offtake contract** (`03-gpu-financing-101.txt`) because the customer's unconditional payment obligation—not spot market demand—amortizes the principal before the hardware loses commercial relevance.

## 2. The Capital-Stack Progression & Spread Compression (2023–2026)
Verified deal history across `houlihan-lokey-digital-infra-q1-2026.md` and `peony-neocloud-capital-raise-2026.md` documents how ring-fenced SPVs with investment-grade offtakers compressed borrowing costs by over 600 basis points in three years:

| Borrower | Structure / Milestone | Date | Pricing / Rating | Pinned Source |
|---|---|---|---|---|
| CoreWeave | First GPU-backed facility (Blackstone TacOpps) | 2023 | SOFR + 850 bps | `houlihan-lokey-digital-infra-q1-2026.md` |
| Lambda | First dedicated SPV GPU facility (Macquarie) | Apr 2024 | $500M SPV | `peony-neocloud-capital-raise-2026.md` |
| CoreWeave | $7.5B GPU + contract secured facility | May 2024 | ~11% avg variable | `quinn-emanuel-ai-datacenter-litigation-2026.md` |
| xAI | $5.4B compute SPV (Apollo) | Jan 2026 | SPV structure | `18-private-credit-and-abs-for-gpus.txt` |
| Nscale | $1.4B Delayed Draw Term Loan | Feb 2026 | GPU-backed DDTL | `18-private-credit-and-abs-for-gpus.txt` |
| CoreWeave | $8.5B Investment-Grade DDTL (MUFG-led) | Mar 31, 2026 | Moody's A3 / DBRS A (low), SOFR + 225 bps (fixed ~5.9%), matures Mar 2032 | `peony-neocloud-capital-raise-2026.md`, `houlihan-lokey-digital-infra-q1-2026.md` |
| Lambda | Syndicated senior secured facility (J.P. Morgan) | May 2026 | $1B (upsized from $275M) | `peony-neocloud-capital-raise-2026.md` |
| Nebius | Senior secured facility | 2026 | $775M, SOFR + 250 bps, matures Oct 2030 | `peony-neocloud-capital-raise-2026.md` |

## 3. Where the Incentive & Proxy Gap Hides
Despite CoreWeave's senior SPV pricing at SOFR + 225 bps, tracked corporate-level CoreWeave bonds traded at a median yield of **14.04%** (~9.3 percentage points over Treasuries) on October 29, 2026 (`newmarketpitch-ai-infrastructure-debt-boom-2026.md`), even with a ~$104 billion revenue backlog.

Why does a single borrower simultaneously command investment-grade spreads at the SPV level and near-distressed yields at the parent level?
- **Structural subordination:** SPVs lock up the highest-credit customer receivables (hyperscalers) and first-lien hardware pledges for senior lenders, leaving parent-level creditors exposed to residual tail risk, construction delays, and non-contracted capacity.
- **Contract-clause fragility:** Offtake contracts are only as strong as their **delivery dates, cure periods, and termination clauses** (`11-compute-offtake-agreement.txt`). If power or OEM delays cause the operator to miss a delivery milestone past the cure window, the investment-grade offtaker can walk away—instantly collapsing a "take-or-pay" loan back into bare-metal collateral risk.
- **Buyer concentration:** When 70%+ of backlog sits with two or three mega-buyers, an idiosyncratic renegotiation or strategy pivot by one buyer breaks portfolio diversification assumptions.

## 4. Fundamental Limit
**`incentive_or_proxy_gap`**: Lenders use ring-fenced SPVs and take-or-pay offtake agreements as proxies for riskless principal repayment, but borrowers retain asymmetric incentives to accept aggressive delivery deadlines, thin equity cushions, and concentrated customer rosters that leave parent creditors and junior tranches exposed whenever execution slips.

---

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
- **Source:** `research/deep-surveys/spv-debt-stack-and-offtake-underwriting.md` (SHA-256: `c6ace7746bd7a2ff…`)
- **What proof does not establish:** Observed spread compression from SOFR+850 to SOFR+225 reflects 2023-2026 hyperscaler demand and does not prove SPV structures will hold investment-grade ratings through a broad AI capex downturn.
