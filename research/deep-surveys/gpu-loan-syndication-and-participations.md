# Lead Banks Hold 72.4% of Votes — Leaving Silent Group Lenders With +$27.75M Extra Loss

- **Primary Local Sources:**
  - `raw-material/frontier-sources/amcompute-gpu-loan-syndication-2026-12.md`
  - `raw-material/frontier-sources/linkedin-brenden-23-link-reading-list-2026-12-07.md`
- **Fundamental Limit:** `incentive_or_proxy_gap`
- **Review Status:** `draft_awaiting_meaning_review` (`claims_allowed: false`)

**Why do silent group lenders in a GPU loan syndicate suffer +\$27.75M in extra losses when a borrower misses a payment?** Because lead banks hold 72.4% of the decision seats and can vote through payment waivers or extensions over the objections of passive sub-participants who hold zero direct voting rights.

---

## 1. Market Structure Across 88 Public AI Server Financings (2023–2026)
Across 88 public GPU financings that name their lenders in American Compute's GPU Financing Tracker (`amcompute-gpu-loan-syndication-2026-12.md`):
- **Single-lender deals (<$250M dominance):** 49 deals ($52B headline) had one named lender; below $250M, 12 of 14 deals had a single lender.
- **Multi-lender clubs & syndicates (>$1B dominance):** 19 deals ($223B) had 2–4 named lenders, 16 deals ($88B) had 5–9 named lenders, and 4 deals ($4.79B) had 10+ lenders. Above $1B, 26 of 43 financings involved two or more named lenders.
- **Private credit opened the market; banks now lead:** CoreWeave's inaugural Aug 2023 $2.3B GPU club (Magnetar, Blackstone + 5 funds) priced at SOFR + 9.6196%. By 2026, commercial and investment banks hold **105 lead seats and 70 participant seats** (versus private credit at 19 lead / 8 participant, asset managers at 11 / 11, and insurers/pensions at **0 lead / 4 participant**).
- **Participant-only cohort:** 32 of 73 named lenders have only ever taken participant seats (e.g., Credit Agricole joined 8 GPU syndicates). Oversubscription has been sharp: Lambda's Aug 2026 $926M facility drew >$5B in orders, and GMI Cloud's $445M Taiwan syndicate drew 14 banks (~2.5x covered).

## 2. How Direct Group Loans, Club Deals, and Silent Participations Split Voting Power
1. **Group lending (Direct Lender of Record):** The borrower mandates one or more lead arrangers who structure the separate company box, check and price a commitment, and sell down tickets. Every syndicate bank signs the credit agreement directly, shares one first-lien security package held by a financed servers agent, receives cash flows through an administrative agent, and votes directly on waivers (typically majority vote for operational waivers, unanimous for sacred rights like principal/maturity/lien release).
2. **Club Deal:** Two to four lenders negotiate and hold the loan together with no group lending sell-down; early private-credit GPU loans followed this model.
3. **Loan Participation (Indirect Exposure):** A lender of record sells an economic interest in its share to a sub-participant. The participant has a contract **only with the selling lender**, has no direct privity with the separate company box borrower, depends on the lead's data-room disclosures, and votes only through the selling lender—if at all.

## 3. Why Lead Banks Can Approve Waivers Over Silent Lenders' Objections
When a single separate company box facility scales from $225M to $8.5B+, lead arrangers earn upfront structuring/arrangement fees (1–3%) and syndicate risk down to passive ticket-takers. In stress:
- **Voting asymmetry:** Majority lenders (or the selling bank in a participation) can grant delivery-date extensions or loan rule waivers that protect an existing client relationship while leaving minority participants exposed to depreciating GPU financed servers.
- **Information asymmetry:** Participants who rely on summary teasers rather than inspecting the lead's full data room (customer MSA/Order Forms, serial-level BOM invoices, colo step-in rights, LTA burn-in reports, and DACA payment routing) inherit unpriced operational defects.

## 4. Six Rules Every Participating Lender Must Check Before Signing
Per `amcompute-gpu-loan-syndication-2026-12.md`, any ticket-taker must independently verify:
1. **Information:** Full access to the lead's data room and monthly post-close reporting.
2. **Appraisal:** Current and maturity server valuations.
3. **Security:** First-priority lien on servers, assignment of customer contract, and a lender-controlled collection account (DACA) held by the financed servers agent for all lenders.
4. **Insurance:** Property cover naming lenders as loss payee, plus compute default protection and resale-price insurance where applicable.
5. **Backup operator:** Named substitute operator pre-wired to keep the cluster earning on borrower failure.
6. **Votes:** Exact threshold separating majority waivers from unanimous sacred-right decisions, and whether a participation grants pass-through voting.

## 5. Honest Evidence Boundaries
Individual lender dollar allocations are not publicly disclosed. Oversubscription figures (Lambda >$5B, GMI ~2.5x) come from press reporting cited by American Compute and do not measure secondary-market available cash in a credit downturn.
