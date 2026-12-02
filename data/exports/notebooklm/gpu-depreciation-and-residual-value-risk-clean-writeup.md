# Why can a working server lose half its resale price before its loan is paid off? — Clean Companion Writeup

> **Domain:** `gpu-compute-financing-neoclouds-concepts-research` · **Fundamental Limit:** `boundary_constraint` · **Status:** `draft_awaiting_meaning_review`

## 1. Plain-Language Takeaway
**Puzzle:** Why can a healthy, working machine still leave a lender underwater halfway through a five-year loan?

A machine runs on two clocks: how long it works and how long it beats newer gear. Even when older gear still runs, a newer chip cuts power costs per job and pushes resale prices down. The answer changes only if the loan finishes paying off before rental rates hit the power floor.

## 2. 5-Rung Why-Ladder
1. **What changed:** Operators extended accounting depreciation lives to 5-6 years while semiconductor vendors kept shipping major architecture leaps every 18-24 months.
2. **Why it helps:** Distinguishing physical lifespan from economic lifespan forces lenders to size loan tenor and amortization against the faster obsolescence curve rather than accounting schedules.
3. **Why that matters:** Once newer chips lower energy and rack cost per unit of output below an older chip's operating floor, market rental prices drop sharply regardless of how long the older silicon can physically power on.
4. **Simple picture:** Think of a five-year-old delivery van whose engine still starts every morning, yet a new electric model hauls twice the load on half the fuel so nobody will rent the old van above fuel cost.
5. **What would disprove it:** Track secondary-market resale prices and spot hourly rentals of H100 clusters over 36 months after Blackwell deployment; if H100 resale stays near straight-line 6-year book value and rental rates do not compress by more than 40%, the obsolescence boundary claim is falsified.

## 3. Analogy & Where It Breaks
- **Familiar example:** A smartphone still makes calls after five years, yet its trade-in price drops more than half in two years once newer models double battery life and camera speed.
- **Where it breaks:** A consumer phone has negligible daily electricity and rent overhead, whereas a data-center server burns continuous power and colocation fees that create a hard cash-cost shutoff floor.

## 4. Active-Recall Transfer Check
- **Scenario:** A solar-battery leasing firm finances five-year loans on industrial battery packs assuming straight-line 10-year depreciation. After 24 months, a new chemistry cuts per-kilowatt-hour cost by 50%, and used pack resale prices drop 60% even though the older packs still hold 92% charge.
- **Question:** *Why does the lender face principal loss in year 3 despite 92% battery health, and how should loan amortization be structured?*
- **Strong answer:** Explains that physical battery health (durability clock) does not protect resale value once newer chemistry resets market pricing (obsolescence clock), and recommends front-loaded amortization or shorter tenor matching economic life.
- **Common misconception:** Assumes 92% physical battery health guarantees the collateral is still worth close to its original purchase price.
