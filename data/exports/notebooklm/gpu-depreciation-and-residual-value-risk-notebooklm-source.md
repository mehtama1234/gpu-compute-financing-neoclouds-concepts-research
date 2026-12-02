# gpu-compute-financing-neoclouds-concepts-research — Why can a working server lose half its resale price before its loan is paid off?

# GPU Depreciation, Useful Life vs Economic Obsolescence, and Residual Value Risk

## Provenance & Pinned Local Sources
- `raw-material/extracted/05-gpu-residual-value-report-2026.txt` (American Compute, GPU Residual Value Report 2026)
- `raw-material/extracted/14-residual-value-insurance-primer.txt` (American Compute, Residual Value Insurance Primer)
- `raw-material/extracted/20-gpus-as-loan-collateral.txt` (American Compute, GPUs as Loan Collateral)
- `raw-material/extracted/21-gpu-depreciation-vs-resale-data.txt` (American Compute, GPU Depreciation vs Resale Data)
- `raw-material/frontier-sources/state-of-ai-gpu-lifetime-2026.md` (State of AI Report Compute Index, Oct 2026)
- `raw-material/frontier-sources/hbs-meta-ai-datacenter-depreciation-2026.md` (Harvard Business School Case on Meta AI Data Center Depreciation, 2026)
- `raw-material/frontier-sources/moduledge-neocloud-unit-economics-2026.md` (ModulEdge, How the GPU Cloud Business Works, 2026)
- `raw-material/frontier-sources/quinn-emanuel-ai-datacenter-litigation-2026.md` (Quinn Emanuel Client Alert, Mar 2026)

---

## 1. First-Principles Mechanism: Physical Life vs Economic Life
A data-center building shell can operate for 20–30 years, and an NVIDIA GPU's silicon can physically power on and execute matrix multiplications for 5–6+ years. Yet **economic useful life** ends the day a newer GPU generation delivers the same tokens-per-second using so much less electricity and rack space that the older chip can no longer earn more than its hosting, power, and maintenance costs.

This creates a hard **boundary constraint** between two clocks:
1. **The Silicon / Accounting Clock:** Major operators and hyperscalers have extended accounting depreciation schedules to 4–6 years (`16-the-neocloud-business-model.txt`, `hbs-meta-ai-datacenter-depreciation-2026.md`):
   - CoreWeave: **6 years** straight-line (`state-of-ai-gpu-lifetime-2026.md`)
   - Meta Platforms: extended from **4 years to 5.5 years**, reducing 2025 depreciation expense by **$2.9 billion** (`hbs-meta-ai-datacenter-depreciation-2026.md`)
   - Lambda: **5 years**; Nebius: **4 years** (`16-the-neocloud-business-model.txt`)
2. **The Market / Obsolescence Clock:** Every 18–24 months, a new architecture (Ampere -> Hopper -> Blackwell) shifts frontier training demand upward and compresses rental pricing on prior-generation hardware.

## 2. Empirical Price Compression & Residual Bands
Verified market data across our pinned sources quantifies how sharply rental yields and resale bands move:
- **Rental Compression:** H100 rentals peaked above **$8.00/hour** in 2023 and fell to **$2.85–$3.50/hour** by early 2026—a **64–75% decline** (`moduledge-neocloud-unit-economics-2026.md`).
- **Wide Year-3 Residual Spread:** A fleet of H100 servers worth **$10M** at purchase can plausibly resell for anywhere between **$3M and $7M** after three years depending on NVIDIA's product cadence, AI demand, export controls, and AMD/custom-ASIC competition (`14-residual-value-insurance-primer.txt`).
- **TCO Sensitivity to Residual Value:** On a 256-GPU B200 cluster ($20M hardware, 3-year horizon), assuming 15% year-3 residual value ($2.957M) yields a $28.0M 3-year TCO; dropping residual value to 0% pushes TCO up by $3.0M to $31.0M (`27-owning-vs-renting-gpu-clusters.txt`).
- **Repayment Collision:** `quinn-emanuel-ai-datacenter-litigation-2026.md` notes that principal repayments on 2024 GPU-collateralized facilities began in January 2026 just as secondary-market collateral values were declining steeply.

## 3. Why Accounting Depreciation Distorts Credit Safety
Extending server depreciation from 3 years to 5–6 years immediately boosts reported GAAP operating income (as shown by Meta's $2.9B depreciation reduction). However, for a **debt lender**, accounting schedules do not change cash liquidation value. If a 5-year loan amortizes linearly while the collateral's resale value decays exponentially (e.g., losing 55–70% of value by year 3), the loan's **Loan-to-Value (LTV)** ratio rises above 100% mid-life—leaving the lender structurally undercollateralized precisely when the borrower faces re-leasing risk.

## 4. Fundamental Limit
**`boundary_constraint`**: The physical energy-per-flop and memory-bandwidth frontier advances on a 18–24 month semiconductor cadence; once newer chips lower unit compute cost below an older chip's marginal power + colocation + debt-service floor, no accounting schedule can preserve the older hardware's economic collateral value.

---

# Why can a working server lose half its resale price before its loan is paid off?

> **Status:** `draft_awaiting_meaning_review` · `claims_allowed: false` · **Everyday words:** clock, power, newer, resale, floor

## Layer 1 — Everyday Puzzle & Plain Answer
**Puzzle:** Why can a healthy, working machine still leave a lender underwater halfway through a five-year loan?

A machine runs on two clocks: how long it works and how long it beats newer gear. Even when older gear still runs, a newer chip cuts power costs per job and pushes resale prices down. The answer changes only if the loan finishes paying off before rental rates hit the power floor.

## 5-Rung Why-Ladder (Fundamental Limit: `boundary_constraint`)
1. **What changed:** Operators extended accounting depreciation lives to 5-6 years while semiconductor vendors kept shipping major architecture leaps every 18-24 months.
2. **Why it helps:** Distinguishing physical lifespan from economic lifespan forces lenders to size loan tenor and amortization against the faster obsolescence curve rather than accounting schedules.
3. **Why that matters:** Once newer chips lower energy and rack cost per unit of output below an older chip's operating floor, market rental prices drop sharply regardless of how long the older silicon can physically power on.
4. **Simple picture:** Think of a five-year-old delivery van whose engine still starts every morning, yet a new electric model hauls twice the load on half the fuel so nobody will rent the old van above fuel cost.
5. **What would disprove it:** Track secondary-market resale prices and spot hourly rentals of H100 clusters over 36 months after Blackwell deployment; if H100 resale stays near straight-line 6-year book value and rental rates do not compress by more than 40%, the obsolescence boundary claim is falsified.

## Layer 2 — Familiar Example, Break Point & Transfer Check
- **Familiar situation:** A smartphone still makes calls after five years, yet its trade-in price drops more than half in two years once newer models double battery life and camera speed.
- **Where the analogy breaks:** A consumer phone has negligible daily electricity and rent overhead, whereas a data-center server burns continuous power and colocation fees that create a hard cash-cost shutoff floor.
- **Boundary / counterexample:** If software breakthroughs dramatically expand inference demand for older memory-rich chips or supply shortages halt next-generation deliveries, secondary resale prices can temporarily hold above historical decay curves.
- **Transfer puzzle:** A solar-battery leasing firm finances five-year loans on industrial battery packs assuming straight-line 10-year depreciation. After 24 months, a new chemistry cuts per-kilowatt-hour cost by 50%, and used pack resale prices drop 60% even though the older packs still hold 92% charge. *Why does the lender face principal loss in year 3 despite 92% battery health, and how should loan amortization be structured?*
  - *Strong answer:* Explains that physical battery health (durability clock) does not protect resale value once newer chemistry resets market pricing (obsolescence clock), and recommends front-loaded amortization or shorter tenor matching economic life.
  - *Common misconception:* Assumes 92% physical battery health guarantees the collateral is still worth close to its original purchase price.

## Layer 3 — Technical Names & Provenance
- **Technical names:** **Economic Useful Life vs Accounting Depreciation** (the gap between the market competitiveness clock and the bookkeeping lifespan clock), **Residual Value Risk** (the wide uncertainty in cash resale price at the end of a contract (e.g., $3M vs $7M on a $10M fleet)), **Mid-Life LTV Inversion** (when remaining loan balance rises above the used machine's actual resale value)
- **Source:** `research/deep-surveys/gpu-depreciation-and-residual-value-risk.md` (SHA-256: `0e985ef55d18ced0…`)
- **What proof does not establish:** Observed H100 price compression from 2023 to 2026 does not establish a single universal decay rate for Blackwell or future generations if supply constraints or inference workloads shift.
