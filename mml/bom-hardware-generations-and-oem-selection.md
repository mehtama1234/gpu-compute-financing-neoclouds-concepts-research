# Why can two rooms with the exact same chip count cost different amounts and resell differently?

> **Status:** `draft_awaiting_meaning_review` · `claims_allowed: false` · **Everyday words:** parts, pipes, heat, maker, warranty

## Layer 1 — Everyday Puzzle & Plain Answer
**Puzzle:** Why can two server rooms holding the exact same number of chips have very different purchase prices and resale values?

Raw chip count hides the supporting parts, fast data pipes, and heat removal needed to run real work. Overpaying on parts or picking a maker without a transferable warranty shrinks the pool of future buyers. The answer changes only when every part matches standard, widely hosted gear.

## 5-Rung Why-Ladder (Fundamental Limit: `boundary_constraint`)
1. **What changed:** Credit teams stopped underwriting loans by headline GPU count alone and began auditing line-item Bills of Materials (BOMs), interconnect tiers, cooling form factors, and OEM warranty transferability.
2. **Why it helps:** Verifying exact component pricing, networking fabric, thermal requirements, and OEM support rights prevents day-one loan overpayment and measures how many secondary buyers can physically host the servers.
3. **Why that matters:** Memory bandwidth, interconnect speed, and liquid-cooling envelopes set hard physical limits on usable speed and facility compatibility, directly bounding what a used cluster can fetch upon liquidation.
4. **Simple picture:** Think of buying two trucks with the exact same engine: one has standard parts, a transferable factory warranty, and fits normal garages, while the other has custom wiring and needs a special workshop to service.
5. **What would disprove it:** Compare secondary-market liquidation prices and time-to-sell for identical GPU counts across Tier-1 OEM standard air-cooled nodes versus custom liquid-cooled or non-transferable-warranty builds; if resale prices and liquidation speeds match, the BOM-boundary claim is falsified.

## Layer 2 — Familiar Example, Break Point & Transfer Check
- **Familiar situation:** Two identical commercial kitchens with the same ovens resell at very different prices if one uses standard replaceable ventilation and transferable manufacturer service plans while the other has custom plumbing.
- **Where the analogy breaks:** Kitchen gear changes slowly over decades, whereas AI servers jump thermal and networking standards every 18-24 months, making non-standard configurations obsolete far faster.
- **Boundary / counterexample:** Hyperscalers buying custom ODM racks at massive volume can ignore secondary-market resale liquidity because they self-fund and run hardware internally to end-of-life; debt-financed neoclouds cannot.
- **Transfer puzzle:** A medical lab borrows 70% to buy 40 gene-sequencing units from a low-cost custom builder whose service warranty voids upon resale and whose units require proprietary liquid-nitrogen lines, rather than a standard air-cooled Tier-1 brand. *Why will the lender's true collateral safety be much lower than 70% LTV even if the sequencing chips inside are identical?*
  - *Strong answer:* Explains that the voided warranty and proprietary cooling lines shrink the pool of secondary buyers who can host and maintain the machines, imposing a heavy liquidation haircut despite identical core chips.
  - *Common misconception:* Assumes identical core sequencing chips guarantee identical secondary-market resale prices.

## Layer 3 — Technical Names & Provenance
- **Technical names:** **Bill of Materials (BOM) Audit** (line-by-line inspection of all supporting parts, networking, and markups beyond raw chip count), **Memory & Interconnect Roofline (HBM / NVLink / InfiniBand)** (the data pipes that determine actual computing speed rather than peak advertised numbers), **OEM Warranty Transferability & Thermal Envelope** (whether a second-hand buyer can legally service and physically cool the used racks)
- **Source:** `research/deep-surveys/bom-hardware-generations-and-oem-selection.md` (SHA-256: `6d394fdc82b933d4…`)
- **What proof does not establish:** 2025 OEM revenue rankings (Dell $43.6B, Supermicro $21.3B, HPE $17.8B, Lenovo $14.5B) reflect total server/storage/networking sales and do not by themselves guarantee uniform resale premiums across every GPU SKU.
