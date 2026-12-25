# A Data-Center Contract Is a Revocable Permission, Not a Lease — So the Landlord Holds the Power Switch

- **Verified Local Sources:** `raw-material/extracted/02-data-center-power-and-schedule.txt`, `raw-material/extracted/06-gpu-loan-default-playbook.txt`, `raw-material/extracted/25-how-to-read-colocation-contracts.txt`, `raw-material/frontier-sources/quinn-emanuel-ai-datacenter-litigation-2026.md`
- **Review Status:** `draft_awaiting_meaning_review` (`claims_allowed: false`)

## Start From Scratch (30-Second Plain Picture)
Most outsiders assume renting space in a data center works like renting an office or warehouse. In the United States, it does not. Standard data-center contracts explicitly state there is **no landlord-tenant lease** — only a revocable service permission. That lets the building owner enter cages without tenant eviction courts, cut power quickly if bills go unpaid, and cap its own penalty for outages at just **3 months of room rent** (around **$0.9M**) even when a delay causes **$25M+** in lost AI customer contracts.

## Why Does a Data-Center Room Contract Work Differently From a Real-Estate Lease?
Data-center owners run shared high-voltage power plants and cooling loops serving dozens of customers at once. They write contracts as revocable permissions so they can protect shared power and avoid slow state eviction courts:
1. **Fast entry and relocation:** Standard room contracts let the building owner enter a cage at any time for maintenance and even relocate racks on **5 calendar days' notice** (or less) into similar space.
2. **Power dominates the monthly bill:** High-density AI racks pull **40–120+ kilowatts per rack** (versus 5–10 kilowatts for older office servers), making electricity roughly **55%** of the total room bill.
3. **Strict circuit caps:** Electrical safety rules cap continuous draw at **80%** of rated circuit capacity, and power-ratchet clauses can lock in higher monthly minimums permanently after a single spike.

## Why Does It Break in the Real World?
- **Construction slips cancel customer deals:** Over **one-third of 110 data-center projects** due in 2025 missed their target power dates. If power turns on **45 days late**, the AI customer can walk away under its cancellation clause, collapsing incoming cash from **$1.29** down to **$0.58** per **$1.00** owed.
- **Outage credits never cover the lender's loss:** Standard uptime credits cap the building owner's liability at roughly **3 months of fees** (~**$0.9M**), leaving a **$25M+** uncompensated hole if a power failure cancels a major customer contract.
- **Daily delay burn:** Every day racks sit ready without live power burns roughly **$34,800 per day** in idle interest and room fees on a large cluster.

## Why Is It Hard to Fix? (The Hard Time and Physical Power Wall)
Utility substations, high-voltage power converters, and liquid-cooling chillers take years to manufacture and permit. No contract clause can force a utility company to energize a attention-based model faster once construction slips.

## Direct Fix & What Would Prove This Wrong
- **Direct fix:** Align three dates in writing before closing — hardware delivery, confirmed utility power date, and the customer's cancellation deadline (leaving a wide safety buffer). Require a signed landlord access rule exception before wiring any loan cash.
- **What Would Prove This Wrong:** If data-center power schedules consistently hit Day-1 targets without delays, or if building owners began paying full downstream damages (above 3-month fee caps) when power turns on late.

## Honest Evidence Boundaries
- Contract terms, 80% circuit limits, 3-month liability caps, and 2025 project delay statistics come directly from the pinned local legal and market sources listed above.
- Real-world verification with named data-center landlords remains an open institutional check.
