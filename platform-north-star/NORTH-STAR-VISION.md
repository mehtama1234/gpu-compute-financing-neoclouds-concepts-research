# ComputeCredit OS north star

A credit officer should be able to take a proposed draw, show which physical racks qualify, put a dollar amount on each exception, and hand a second officer the same evidence. The second officer should be able to reproduce the recommendation before the funding deadline.

## The end-to-end vision

Give a lender one credit file that follows the same facility, order, rack and dollars from the first underwriting question to final collection or disposition. At any decision date a second officer should be able to say what was known, which evidence governed, what the lender did, how much capital was exposed, and what happened afterward.

| Decision | What the officer needs to establish | What the next officer inherits |
| --- | --- | --- |
| Underwrite | Which contract pays, when the customer can walk away, which assets secure the loan and who controls site access | Governing extracts, clauses, asset serials, insurance assumptions and open conditions |
| Fund | Which racks meet the signed milestone and fit inside available capacity | Dated evidence, exact amounts approved or held, officer rationale and remaining availability |
| Service | Which reservations became advances, which were released and which principal was repaid | Receipts linking each change to the rack and the before-and-after ledger |
| Reconcile | Whether the lender statement agrees on reference, rack, action and cents, including entries absent from either side | The original statement, the compared postings, the exception amount and an evidenced disposition |
| Intervene and recover | Whether a discrepancy has a documented explanation or an independently confirmed event warrants recovery | A monitoring signal, a linked case, collateral as recorded at escalation, and evidence of the recovery steps actually taken |
| Review and learn | Whether the decision can be reproduced and how collections or realized proceeds compare to the original assumptions | A sealed file, a replayable calculation and, with permission, observed outcomes for future underwriting |

The immediate product is a credit officer's decision record. The long-term advantage would come from permissioned outcomes across facilities: how often forecast acceptance became actual acceptance, how long capacity stayed tied up, what cash was collected, and what collateral realized after costs. A simulated recovery or an indicative index supplies no realized outcome. Distribution starts with lenders that already have a draw committee and a servicing process.

## The first financing decision

Start with the portfolio team at an equipment lender or private-credit manager that already finances GPU deployments. Its analyst owns a recurring decision with a named borrower, a deadline and money at stake. The operator gets a rack-specific list of documents that would release a held amount. The committee gets a dated recommendation it can challenge and retain.

A signed commitment can have conditions. A shipped rack can still lack power. Power can be available before the customer has accepted the cluster. The relevant question for the next draw is which of those events the signed order requires for **this rack**. This is why the first unit of review is a rack and its governing order. The longer-term unit of learning is the same rack's history through collections, re-leasing or sale.

**Illustrative decision.** Aster requests $2 million across two racks. The executed order permits a shipment-stage draw subject to a November 30 delivery cutoff. The OEM confirms both shipments. The site forecasts November 22 for A-01 and December 9 for A-02. The customer offers to discuss an extension. Recommend funding A-01's $1.25 million and holding A-02's $750,000. An officer should be able to open the exact source behind each date, see why the email leaves the cutoff intact, and rerun the review when an executed amendment arrives. These amounts and documents are fictional.

## What a decision must preserve

- The facility, physical rack, governing order, requested cents, decision date and applicable funding milestone.
- The issuer, issue date, date available, quoted passage and fingerprint of each source extract. An analyst owns the classification of a signed document and the facts transcribed from it.
- The policy version, each check and its result, the dollars attributed to each rack, and the evidence needed to clear a hold. Missing and conflicting records stay visible.
- The record as it was reviewed. Later information can produce a new packet. A historical packet must remain reproducible.
- The boundary of the recommendation. Rack eligibility is one input to committee approval. An officer reconciles an opening facility statement, outstanding advances and reservations, then records the whole racks to reserve or hold against remaining capacity. Preserve the before and after balances, rationale and eligibility packet. Trace the reservation into booked principal, released capacity and repayments, with the repayment terms determining whether capacity can be drawn again. The lender verifies each posting against its servicing statement and retains responsibility for waivers, enforceability and cash movement.

## How the five modules earn their place

| Module | Decision it supports |
| --- | --- |
| Underwriting | Which signed version and milestone govern the rack, and how much of this request depends on them? |
| Credit radar | Did shipping, site readiness, customer acceptance or payment change the original credit decision? |
| Collateral | What could an independently supported sale recover after costs and time to disposition? Keep that estimate separate from contracted collections and replacement-customer earnings. |
| Recovery | Before a default, can the parties demonstrate who can enter the site, keep power on, operate the rack and secure a paying customer? Record the first dependency the tabletop cannot clear. |
| Oracle and risk transfer | Which independent observations and permissions support an appraisal, policy submission or future benchmark? Build a settlement product when counterparties will reference it and the observations support it. |

Preserve the broader ambition of institutional GPU financing. Partner for appraisals, insurance and backup operation. Export the decision record into the lender's servicing system. A lender's willingness to pay for cross-party reconciliation, and each party's right to share the evidence, remain commercial hypotheses.

## Measure the decision before measuring the market

The initial north-star metric is **the fraction of material draw and waiver reviews for which a second officer independently reproduces the rack calls, dollar exposure and required action before the deadline**. Use all material reviews in the pilot as the denominator, including reviews with missing documents. A well-supported HOLD counts. Record elapsed time, analyst hours, false holds, missed exceptions, changes to funding conditions and borrower time spent supplying records.

Sequence this work by evidence gates rather than calendar dates. First, secure two institutions' authorization and replay a clean draw, a delay and a waiver from the records available on each historical decision date. Then shadow a live draw, compare it with the ordinary process and have a second officer review the file. Advance to repeat use, a recovery tabletop and retained outcomes only after the relevant owners authorize the workflow, data transfer and permissions. If a servicing platform already produces the same record at comparable effort, pursue an integration. If the customer values only a one-off memo, evaluate the business as a diligence service.

Over time, compare predictions with actual acceptance, collections, continuity costs and realized proceeds, with permission. Market spreads and historical recovery ranges describe context. Evidence of product impact must come from observed decisions and subsequent outcomes.

## From a hold to a booked advance

In the internal pilot, each held rack has an accountable owner, a release condition and a funding deadline. The officer follows the original draw to its next decision, identifies the document that cured or sustained the hold, and traces the reserved dollars into a booked advance. A secured party can release a specific rack from the opening restriction while the facility still lacks enough capacity to fund it. The deadline record must preserve both facts after subsequent evidence or repayments arrive.

Measure whether a blinded reviewer can reconstruct each rack call, the governing source, the booked and held amounts, and remaining availability by a preset deadline. Score a missed citation separately from a dollar or timing error.

The lender pilot must follow a confirmed exception through recovery. A statement variance should identify its source posting, trigger a case with exact collateral serials, require dual custody for a disposition, and show how verified proceeds change facility capacity. A reviewer should replay that chain from the sealed facility record without trusting the officer's narrative alone.

## Evidence behind the strategy

The delay and acceptance mechanism is described in [IREN's September 2026 quarterly filing](https://www.sec.gov/Archives/edgar/data/1878848/000187884826000066/iren-20260930.htm). Contract cancellability is discussed in [CoreWeave's September 2026 quarterly filing](https://www.sec.gov/Archives/edgar/data/1769628/000176962826000465/crwv-20260930.htm). The existing market includes [American Compute's GPU loan-sale services](https://www.amcompute.com/sell-gpu-loans) and [Solifi's asset-based lending software](https://www.solifi.com/asset-based-lending-software/). These sources motivate the pilot. They establish neither willingness to pay nor loss reduction.

The [research ledger](../research/papers-and-findings/PAPERS-AND-FILINGS-LEDGER.md) and [eight deterministic lab outputs](../data/exports/lab-verification-results.json) remain the reference for the broader suite. The lab scenarios are deterministic illustrations. They are not underwriting terms for an actual draw.
