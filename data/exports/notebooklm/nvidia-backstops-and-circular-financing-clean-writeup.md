# Why does a chipmaker promise to rent unsold machines still fail to protect used resale prices? — Clean Companion Writeup

> **Domain:** `gpu-compute-financing-neoclouds-concepts-research` · **Fundamental Limit:** `incentive_or_proxy_gap` · **Status:** `draft_awaiting_meaning_review`

## 1. Plain-Language Takeaway
**Puzzle:** Why can a supplier's promise to buy unused hours still leave lenders exposed to falling used-equipment prices?

A chip maker may promise to rent unsold hours, while property policies cover fire or theft, yet neither sets a floor on used resale value. Because the maker's own sales are linked to the same boom, both weaken together in a slump. The answer changes only with an independent resale floor.

## 2. 5-Rung Why-Ladder
1. **What changed:** Underwriters separated vendor capacity backstops, physical property insurance, and third-party Residual Value Insurance (RVI) instead of treating vendor involvement as a blanket principal guarantee.
2. **Why it helps:** Mapping each contract to the exact trigger event it actually pays on prevents lenders from mistaking demand support or fire coverage for a legally binding year-4 liquidation floor.
3. **Why that matters:** A chipmaker's primary incentive is selling new-generation silicon; relying on vendor promises tied to the same demand cycle substitutes correlated wrong-way risk for independent collateral protection.
4. **Simple picture:** Imagine a carmaker promising to rent unsold sedans from a rental agency during slow months while the agency also carries crash insurance—neither contract pays the bank if used sedan prices plunge in year four when the carmaker launches a cheaper model.
5. **What would disprove it:** Inspect NVIDIA SEC filings (Form 10-Q Aug 2026 and Form 8-K Sept 2025) alongside standard EDP property policies; if signed capacity backstops legally obligate the vendor to buy back used year-4 servers at fixed prices regardless of market value, the gap claim is falsified.

## 3. Analogy & Where It Breaks
- **Familiar example:** A commercial aircraft maker provides financing support and spare-parts guarantees to help a startup airline buy new jets, while the airline buys hull insurance against crashes.
- **Where it breaks:** Aircraft makers ship new airframes on 15-year cycles, whereas AI chipmakers release new architectures every 18-24 months that directly obsolete the prior generation they previously helped finance.

## 4. Active-Recall Transfer Check
- **Scenario:** A dominant wind-turbine maker invests equity in a power developer, promises to buy unsold electricity for four years, and requires storm-damage insurance on the turbines. Lenders assume their 7-year loan is protected against year-5 resale losses.
- **Question:** *Which exact risk remains uncovered in year 5, and why is relying on the turbine maker dangerous during an energy downturn?*
- **Strong answer:** Identifies that year-5 used-equipment resale and refinancing risk remain uncovered (storm insurance covers only physical damage and the 4-year power backstop expires before year 5), and explains wrong-way correlation because the turbine maker weakens in the same energy slump.
- **Common misconception:** Assumes a combination of vendor support and full property insurance guarantees full loan principal recovery.
