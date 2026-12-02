# Why does a chipmaker promise to rent unsold machines still fail to protect used resale prices?

> **Status:** `draft_awaiting_meaning_review` · `claims_allowed: false` · **Everyday words:** maker, rent, fire, resale, linked

## Layer 1 — Everyday Puzzle & Plain Answer
**Puzzle:** Why can a supplier's promise to buy unused hours still leave lenders exposed to falling used-equipment prices?

A chip maker may promise to rent unsold hours, while property policies cover fire or theft, yet neither sets a floor on used resale value. Because the maker's own sales are linked to the same boom, both weaken together in a slump. The answer changes only with an independent resale floor.

## 5-Rung Why-Ladder (Fundamental Limit: `incentive_or_proxy_gap`)
1. **What changed:** Underwriters separated vendor capacity backstops, physical property insurance, and third-party Residual Value Insurance (RVI) instead of treating vendor involvement as a blanket principal guarantee.
2. **Why it helps:** Mapping each contract to the exact trigger event it actually pays on prevents lenders from mistaking demand support or fire coverage for a legally binding year-4 liquidation floor.
3. **Why that matters:** A chipmaker's primary incentive is selling new-generation silicon; relying on vendor promises tied to the same demand cycle substitutes correlated wrong-way risk for independent collateral protection.
4. **Simple picture:** Imagine a carmaker promising to rent unsold sedans from a rental agency during slow months while the agency also carries crash insurance—neither contract pays the bank if used sedan prices plunge in year four when the carmaker launches a cheaper model.
5. **What would disprove it:** Inspect NVIDIA SEC filings (Form 10-Q Aug 2026 and Form 8-K Sept 2025) alongside standard EDP property policies; if signed capacity backstops legally obligate the vendor to buy back used year-4 servers at fixed prices regardless of market value, the gap claim is falsified.

## Layer 2 — Familiar Example, Break Point & Transfer Check
- **Familiar situation:** A commercial aircraft maker provides financing support and spare-parts guarantees to help a startup airline buy new jets, while the airline buys hull insurance against crashes.
- **Where the analogy breaks:** Aircraft makers ship new airframes on 15-year cycles, whereas AI chipmakers release new architectures every 18-24 months that directly obsolete the prior generation they previously helped finance.
- **Boundary / counterexample:** If an A-rated third-party insurer writes an unconditional residual value policy backed by diversified balance-sheet capital outside the AI hardware supply chain, wrong-way vendor correlation is broken.
- **Transfer puzzle:** A dominant wind-turbine maker invests equity in a power developer, promises to buy unsold electricity for four years, and requires storm-damage insurance on the turbines. Lenders assume their 7-year loan is protected against year-5 resale losses. *Which exact risk remains uncovered in year 5, and why is relying on the turbine maker dangerous during an energy downturn?*
  - *Strong answer:* Identifies that year-5 used-equipment resale and refinancing risk remain uncovered (storm insurance covers only physical damage and the 4-year power backstop expires before year 5), and explains wrong-way correlation because the turbine maker weakens in the same energy slump.
  - *Common misconception:* Assumes a combination of vendor support and full property insurance guarantees full loan principal recovery.

## Layer 3 — Technical Names & Provenance
- **Technical names:** **Capacity Backstop vs Residual Value Insurance (RVI)** (a maker's promise to rent unsold hours versus an independent contractual floor on used resale value), **All-Risk EDP / Inland Marine Insurance** (physical coverage for fire, water, and theft that pays nothing for market price drops), **Wrong-Way Circular Credit Risk** (linked risk where the backstop provider faces maximum stress in the exact same slump as the borrower)
- **Source:** `research/deep-surveys/nvidia-backstops-and-circular-financing.md` (SHA-256: `78ed95dd083de728…`)
- **What proof does not establish:** SEC filings through October 2026 show zero signed GPU resale guarantees, but do not rule out future insurer-backed programs if negotiations reported in September 2026 close.
