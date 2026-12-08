# Why do identical GPU servers borrow at 6% for one customer and 9% to 12% for another? — Clean Companion Writeup

> **Domain:** `gpu-compute-financing-neoclouds-concepts-research` · **Fundamental Limit:** `information` · **Status:** `draft_awaiting_meaning_review`

## 1. Plain-Language Takeaway
**Puzzle:** Why can the exact same servers carry a low loan rate when rented to a giant tech buyer, yet pay a much steeper rate with a smaller buyer?

Lenders price a server loan mainly on the buyer who signs the rent check, not the metal itself. A giant buyer with a long payment track lets banks lend a bigger cushion at a lower rate. A smaller or unrated buyer leaves an information gap, so lenders charge a steeper rate. The answer changes if a few giant buyers cut spending at the same time.

## 2. 5-Rung Why-Ladder
1. **What changed:** Between August 2023 and late 2026, GPU debt pricing split sharply by offtaker credit quality and agency ratings: investment-grade-backed floating GPU loans compressed to SOFR + 2.25%–3.00% (6.36% all-in median), while non-IG customer loans priced at SOFR + 4.00%–5.50% (8.73% all-in) and fixed facilities without IG customers priced at 9.00%–10.00%.
2. **Why it helps:** Rating agencies and banks look through the neocloud operator to the creditworthiness of the take-or-pay offtaker, allowing a Moody's A3 rating on CoreWeave DDTL 4.0—six notches above CoreWeave's own Ba3 rating—and unlocking 75%–80% advance rates under Basel strong slotting.
3. **Why that matters:** It resolves an information limit about cash-flow repayment certainty: when the offtaker's balance sheet is publicly rated and legally bound by take-or-pay terms, lenders replace uncertain hardware resale guesses with observable investment-grade default probabilities (<=0.15% one-year PD).
4. **Simple picture:** Imagine two identical cargo trucks: one has a locked five-year route for the national postal service and gets a cheap bank loan, while the other hauls for an unrated startup and must pay a high private loan rate.
5. **What would disprove it:** Compare floating spreads of two GPU loans issued in the same quarter by the same neocloud—one backed by an A-rated hyperscaler take-or-pay contract and one backed by unrated customers; if their spreads converge without a change in offtaker credit, the offtaker-rating pricing mechanism is falsified.

## 3. Analogy & Where It Breaks
- **Familiar example:** A small landlord gets a much cheaper mortgage on a strip mall leased to a national pharmacy chain than on an identical building leased to an unrated new restaurant.
- **Where it breaks:** In GPU finance, just three buyers—Anthropic, Microsoft, and Meta—accounted for about three-quarters of disclosed contract value in October 2026, creating extreme buyer concentration that ordinary commercial real estate rarely faces.

## 4. Active-Recall Transfer Check
- **Scenario:** A new medical-imaging operator wants to finance $100M of identical MRI scanners across two SPVs: SPV-A has a five-year fixed-payment contract with an AA-rated hospital network, while SPV-B rents hourly to unrated local clinics.
- **Question:** *How should the lender differentiate the advance rate and interest spread between SPV-A and SPV-B, and what hidden risk remains even inside SPV-A?*
- **Strong answer:** Assigns SPV-A a higher advance rate (75%–80%) and tight IG spread because repayment tracks the AA-rated hospital's low default probability, while capping SPV-B at <=50%–65% advance and a much wider spread; notes SPV-A still carries single-buyer concentration and SLA/termination-clause risk.
- **Common misconception:** Prices both SPVs at the exact same spread and 80% advance rate because the underlying MRI scanners have identical manufacturer list prices.
