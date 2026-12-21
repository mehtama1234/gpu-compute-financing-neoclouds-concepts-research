# gpu-compute-financing-neoclouds-concepts-research — Why can two lenders fund the exact same server loan yet have completely different voting power?

# Deep Survey: GPU Loan Group lending, Club Deals, and Sub-Participations

- **Primary Local Sources:**
  - `raw-material/frontier-sources/amcompute-gpu-loan-syndication-2026-12.md`
  - `raw-material/frontier-sources/linkedin-brenden-23-link-reading-list-2026-12-07.md`
- **Fundamental Limit:** `incentive_or_proxy_gap`
- **Review Status:** `draft_awaiting_meaning_review` (`claims_allowed: false`)

## 1. Empirical Market Structure (88 Public GPU Financings)
Across 88 public GPU financings that name their lenders in American Compute's GPU Financing Tracker (`amcompute-gpu-loan-syndication-2026-12.md`):
- **Single-lender deals (<$250M dominance):** 49 deals ($52B headline) had one named lender; below $250M, 12 of 14 deals had a single lender.
- **Multi-lender clubs & syndicates (>$1B dominance):** 19 deals ($223B) had 2–4 named lenders, 16 deals ($88B) had 5–9 named lenders, and 4 deals ($4.79B) had 10+ lenders. Above $1B, 26 of 43 financings involved two or more named lenders.
- **Private credit opened the market; banks now lead:** CoreWeave's inaugural Aug 2023 $2.3B GPU club (Magnetar, Blackstone + 5 funds) priced at SOFR + 9.6196%. By 2026, commercial and investment banks hold **105 lead seats and 70 participant seats** (versus private credit at 19 lead / 8 participant, asset managers at 11 / 11, and insurers/pensions at **0 lead / 4 participant**).
- **Participant-only cohort:** 32 of 73 named lenders have only ever taken participant seats (e.g., Credit Agricole joined 8 GPU syndicates). Oversubscription has been sharp: Lambda's Aug 2026 $926M facility drew >$5B in orders, and GMI Cloud's $445M Taiwan syndicate drew 14 banks (~2.5x covered).

## 2. Structural Mechanics: Group lending vs. Club Deal vs. Participation
1. **Group lending (Direct Lender of Record):** The borrower mandates one or more lead arrangers who structure the separate company box, check and price a commitment, and sell down tickets. Every syndicate bank signs the credit agreement directly, shares one first-lien security package held by a financed servers agent, receives cash flows through an administrative agent, and votes directly on waivers (typically majority vote for operational waivers, unanimous for sacred rights like principal/maturity/lien release).
2. **Club Deal:** Two to four lenders negotiate and hold the loan together with no group lending sell-down; early private-credit GPU loans followed this model.
3. **Loan Participation (Indirect Exposure):** A lender of record sells an economic interest in its share to a sub-participant. The participant has a contract **only with the selling lender**, has no direct privity with the separate company box borrower, depends on the lead's data-room disclosures, and votes only through the selling lender—if at all.

## 3. Where the Incentive & Proxy Gap Bites
When a single separate company box facility scales from $225M to $8.5B+, lead arrangers earn upfront structuring/arrangement fees (1–3%) and syndicate risk down to passive ticket-takers. In stress:
- **Voting asymmetry:** Majority lenders (or the selling bank in a participation) can grant delivery-date extensions or loan rule waivers that protect an existing client relationship while leaving minority participants exposed to depreciating GPU financed servers.
- **Information asymmetry:** Participants who rely on summary teasers rather than inspecting the lead's full data room (customer MSA/Order Forms, serial-level BOM invoices, colo step-in rights, LTA burn-in reports, and DACA payment routing) inherit unpriced operational defects.

## 4. Six-Item Institutional Participant Checklist
Per `amcompute-gpu-loan-syndication-2026-12.md`, any ticket-taker must independently verify:
1. **Information:** Full access to the lead's data room and monthly post-close reporting.
2. **Appraisal:** Current and maturity server valuations.
3. **Security:** First-priority lien on servers, assignment of customer contract, and a lender-controlled collection account (DACA) held by the financed servers agent for all lenders.
4. **Insurance:** Property cover naming lenders as loss payee, plus compute default protection and resale-price insurance where applicable.
5. **Backup operator:** Named substitute operator pre-wired to keep the cluster earning on borrower failure.
6. **Votes:** Exact threshold separating majority waivers from unanimous sacred-right decisions, and whether a participation grants pass-through voting.

## 5. Evidence Boundaries
Individual lender dollar allocations are not publicly disclosed. Oversubscription figures (Lambda >$5B, GMI ~2.5x) come from press reporting cited by American Compute and do not measure secondary-market available cash in a credit downturn.

---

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
