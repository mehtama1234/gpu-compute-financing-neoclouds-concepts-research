# Why can two lenders fund the exact same server loan yet have completely different voting power?

> **Status:** `draft_awaiting_meaning_review` · `claims_allowed: false` · **Everyday words:** lead, slice, vote, rules, record

## Layer 1 — Everyday Puzzle & Plain Answer
**Puzzle:** Why can a smaller bank that buys a slice of a big server loan lose its vote when the borrower asks to bend the rules?

When one lead bank splits a giant loan, each buyer can sign the main contract directly or only buy a quiet slice from the lead. A buyer on the main record keeps a direct vote on rule changes. A quiet slice buyer depends on the lead bank's choice. The answer changes if the slice contract gives the buyer a veto before the lead can change the rules.

## 5-Rung Why-Ladder (Fundamental Limit: `incentive_or_proxy_gap`)
1. **What changed:** Large GPU financings above $1B shifted from single-lender or small private-credit clubs to multi-bank syndicates and sub-participations, where banks hold 105 lead seats and 70 participant seats while 32 of 73 named lenders only take participant tickets.
2. **Why it helps:** Syndicating a single SPV facility lets lead arrangers share multi-billion-dollar exposure across banks, asset managers, and insurers without forcing the borrower to negotiate separate liens and collection accounts with every funder.
3. **Why that matters:** It exposes an incentive and proxy gap: lead arrangers earn upfront structuring fees and manage ongoing borrower relationships, while minority syndicate members or sub-participants can be outvoted on covenant waivers or lack direct borrower privity when collateral values drop.
4. **Simple picture:** Imagine ten neighbors splitting the cost of a shared delivery van; if nine sign the title and one only hands cash to the organizer on a side note, the side-note payer has no seat at the table when the organizer lets the driver skip oil changes.
5. **What would disprove it:** Track recovery outcomes and waiver votes across direct syndicate lenders versus sub-participants in distressed equipment loans; if sub-participants exercise identical blocking rights and suffer zero incremental loss when lead banks grant maturity extensions, the voting-asymmetry mechanism is falsified.

## Layer 2 — Familiar Example, Break Point & Transfer Check
- **Familiar situation:** Buying a direct share of a neighborhood apartment building gives you a seat at owner meetings, whereas lending money privately to one of the owners gives you a claim only against that person.
- **Where the analogy breaks:** In a syndicated GPU loan, even direct lenders of record share one collateral agent and can be bound by a majority waiver vote unless the change touches a unanimous sacred right.
- **Boundary / counterexample:** Syndication distributes balance-sheet concentration cleanly only when participants receive full lead-level data room access, independent collateral appraisals, and explicit pass-through voting on material waivers.
- **Transfer puzzle:** A regional pension fund buys a 10% sub-participation from a lead bank inside a $600M cold-storage warehouse loan, relying on a two-page summary instead of the engineer's refrigeration report. Six months later, the warehouse misses a cooling milestone and the lead bank grants a 90-day waiver without asking the pension fund. *Why could the lead bank grant the waiver without the pension fund's consent, and which two checks before closing would have protected the pension fund?*
  - *Strong answer:* Explains that a sub-participation creates privity only with the selling bank rather than the borrower, leaving voting control with the lead; identifies demanding full lead data-room access (the independent engineering report) and explicit voting pass-through or direct lender-of-record status as the two missing protections.
  - *Common misconception:* Assumes the pension fund can directly seize 10% of the warehouse or sue the borrower to reverse the lead bank's waiver.

## Layer 3 — Technical Names & Provenance
- **Technical names:** **Lender of Record (Syndication)** (a lender signed directly onto the main borrower record with its own vote), **Loan Participation** (a quiet slice bought from an existing lender with no direct contract with the borrower), **Collateral Agent & Administrative Agent** (the shared keeper of the hardware liens and the router of borrower payments for all lenders)
- **Source:** `research/deep-surveys/gpu-loan-syndication-and-participations.md` (SHA-256: `578cf24c479c455f…`)
- **What proof does not establish:** Public deal tables name lead and participant banks across 88 GPU financings, but individual dollar ticket allocations and private sub-participation agreements are not publicly disclosed.
