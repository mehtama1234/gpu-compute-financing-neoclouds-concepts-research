# Why do GPU lenders release money rack by rack instead of handing over the full loan on day one? — Clean Companion Writeup

> **Domain:** `gpu-compute-financing-neoclouds-concepts-research` · **Fundamental Limit:** `feedback_or_delay` · **Status:** `draft_awaiting_meaning_review`

## 1. Plain-Language Takeaway
**Puzzle:** Why does a lender pay a small fee to hold money back until servers arrive and pass a stress test, rather than wiring the whole loan at signing?

A lender releases cash one batch at a time because power hookups and server builds often face a delay. Holding money back until there is signed proof that each rack runs under load stops cash from vanishing into empty rooms. The borrower pays a small waiting fee on unused funds. The answer changes if a delay pushes past the buyer's cutoff and cancels the contract.

## 2. 5-Rung Why-Ladder
1. **What changed:** Lenders replaced lump-sum equipment disbursements with Delayed-Draw Term Loans (DDTLs) gated by a Lender's Technical Advisor (LTA) who checks physical serial receipt, OEM invoices, UCC-1 matching, and 24–72 hour witnessed burn-in before releasing each tranche.
2. **Why it helps:** Gating each disbursement to physical delivery and witnessed full-load testing prevents loan proceeds from funding pre-delivery quotes whose bill of materials changes or funding non-collateral operating expenses while sites wait on power.
3. **Why that matters:** It directly bounds feedback and delay risk—over one-third of 110 data center projects due in 2025 missed target dates, and releasing cash ahead of verified energization strands debt if the offtaker exercises its 30–45 day missed-delivery termination right.
4. **Simple picture:** Imagine hiring a builder to put up five greenhouses; instead of paying the full bill on day one, you pay a small hold fee and release each check only after the glass is standing, the water pipes work, and an inspector signs off.
5. **What would disprove it:** Compare loss severity between GPU DDTL tranches disbursed against pre-delivery quotes versus tranches gated by witnessed serial-matched burn-in across delayed sites; if quote-funded tranches show no higher stranded-cash or BOM-overpayment losses, the gated-draw mechanism is falsified.

## 3. Analogy & Where It Breaks
- **Familiar example:** A construction loan releases funds in stage draws only after a site inspector verifies the foundation, framing, and roof are actually built.
- **Where it breaks:** In a GPU DDTL, servers represent ~77% of the bill of materials and depreciate rapidly, so a missed ready-for-service date can let the anchor customer walk away entirely rather than merely delaying move-in.

## 4. Active-Recall Transfer Check
- **Scenario:** A solar-battery developer signs a $200M equipment facility to deploy four battery blocks over 12 months under a utility contract with a 45-day late-delivery cancellation clause. To move fast, the lender releases the first $100M against the vendor's price quote before the utility substation is energized.
- **Question:** *Which two failure modes did releasing cash on the quote create, and what exact pre-draw proof should the lender have required?*
- **Strong answer:** Identifies that quote-based disbursement risks paying for a bill of materials that changes or overprices hardware before delivery, and strands $100M of debt if substation delays exceed the 45-day utility cancellation cutoff; specifies requiring written substation energization alignment, serial-matched delivery invoices, and witnessed full-load acceptance testing before release.
- **Common misconception:** Assumes the lender is protected because the vendor's quote was legally binding and the battery blocks will eventually be delivered.
