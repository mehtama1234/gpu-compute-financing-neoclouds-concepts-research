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
