# The Next Visionary Bend: Earn the Clearinghouse Through Evidence Continuity

**Written:** December 4, 2026  
**Status:** Strategic hypothesis grounded in repository review; not a partner-backed conclusion.

## The bend

ComputeCredit should stop treating the clearinghouse as the first product to prove. The next product is the evidence continuity layer a lender can use to carry one facility, its GPU inventory, the decision record, and the dollars from underwriting through draw, servicing, intervention, and recovery.

The clearinghouse remains the long-range destination. It becomes credible only after institutions can reproduce decisions and reconcile outcomes from records they were allowed to share. A larger index or ABS surface cannot substitute for that proof.

## Why this is the next move

The repository already contains prototype paths for underwriting, rack-level draw review, servicing reconciliation, recovery, ABS remittance, and offline oracle verification. The [repository review](REPOSITORY-NORTH-STAR-REVIEW.md) maps those paths and their limits. The [end-to-end charter](END-TO-END-COMPUTECREDIT-CHARTER.md) records the latest access-ordering work.

The available evidence is code, fixtures, tests, and CI. Synthetic scenarios exercise software behavior, but there is no authorized partner packet, institutional replay, live shadow, partner recovery exercise, or institution-used oracle print recorded here. That means the next uncertainty is workflow fit and institutional evidence, not whether the prototype can grow another module.

## Product promise to test

> For a lender's material compute-facility decision, produce a dated record that lets a second authorized officer reconstruct what was known, why each rack was held or funded, how exposure changed, and where the resulting cash was posted.

The record should preserve:

- source identity, date, provenance, rights, and evidence status;
- the decision-time facility and rack state, policy version, requested and authorized cents, unresolved conflicts, and officer rationale;
- holds, releases, postings, repayments, exceptions, recovery events, and their supporting receipts;
- separate labels for synthetic scenarios, reported but unverified claims, reviewer attestations, and independently verified evidence;
- signatures and enough public verification material for an offline reviewer to check integrity without trusting the live service.

Unknown or unauthorized evidence must remain visibly unknown. A matching digest proves byte equality only; it does not prove source authority, permission, settlement, or truth.

## Next proof sequence

1. **Validate the existing replay packet.** Review the [Lender Pilot and Recovery Tabletop](LENDER-PILOT-AND-RECOVERY-TABLETOP.md) authorization gate, intake fields, second-officer instructions, and comparison template with the first institution; add only institution-approved gaps. Keep the current synthetic dossier clearly labeled and use it only to test packet mechanics.
2. **Run two authorized institutional replays.** At each institution, replay a clean draw, a delay, and a waiver from frozen records. Compare against the ordinary workflow for elapsed time, missing evidence, exposure differences, missed exceptions, and officer reproduction. Record negative and incomplete results.
3. **Shadow one live workflow.** With the lender retaining all authority, observe one decision and reconcile only the minimum servicing feed the lender approves. Measure whether the evidence record survives their actual handoffs.
4. **Review the production boundary.** Have the institution review identity, access grants, tenant separation, signing-key custody, audit coverage, retention/deletion, incident response, database roles, and backup/restore in the actual proposed deployment.
5. **Only then return to recovery and market data.** Use a partner recovery exercise to test the operational chain. Admit sale observations to an oracle only when provenance, arm's-length status, rights, independent review, and institutional use are documented.

## What to defer

Defer broader risk scores, market-wide price claims, transaction syndication, automated credit recommendations, generalized telemetry, and liquidity ambitions until a lender confirms the workflow and data permissions. Continue quantitative research as research; do not let modeled values appear as observed collateral evidence.

## Falsifiable hypothesis

The core hypothesis is that a portable, evidence-linked facility record can make a real lender's decision easier to reproduce and service without taking decision authority away from the lender.

This hypothesis is weakened or disproved if authorized officers cannot reconstruct the decision from the record, if the record omits important evidence the lender needs, if the ordinary handoff is not measurably improved, if source permissions prevent necessary use, or if the servicing trail cannot reconcile booked amounts to approved cash evidence. A replay or shadow with no benefit is a result to preserve, not a reason to relabel the simulation.

## Persistent north-star goal

**ComputeCredit OS — Earn the Lender-Grade Institutional Clearinghouse.** Keep the goal active through the complete product proof: carry a facility, contract, rack, evidence, decision, and dollars from underwriting to draw, servicing reconciliation, intervention, recovery, and final collection or disposition; let another authorized officer reproduce every dated decision; then prove workflow fit through six authorized historical draw/delay/waiver replays across two institutions, a live shadow and repeat use or payment, institution-accepted production controls, a completed partner recovery tabletop, and an institution-used offline-verifiable oracle backed only by permissioned, provenance-linked, independently reviewed arm's-length sales. Completion requires an evidence ledger showing every gate, not a green build or another internal milestone.

Repo-side work continues without waiting for institutions: remove technical gaps, run synthetic journeys, prepare deployment and review materials, and make each external handoff reproducible. External gates cannot be manufactured by code. They require named participants, approved data and transfer scope, real workflow observations, and written acceptance. Until those inputs are authorized and recorded, mark the affected gate open and keep advancing independent engineering. See [the execution goal and blocker ledger](EXECUTION-GOAL-AND-BLOCKER-LEDGER.md) for the current gate status and exact unlock conditions.

The authorized lender replay and live shadow remain external proof gates. They require named institutional owners, approved records and written transfer/use scope before execution. Until those inputs arrive, keep the lender-facing workflow synthetic and continue repository work whose evidence can be established in-house.

## Current implementation bend: make global allocation portable

**December 6, 2026 — repo-side progress, synthetic verification only.** The collector now prevents a facility receipt from being assigned to two ABS remittances in the database. The investor package now carries that invariant across the service boundary as a signer-bound, pseudonymous witness. An offline reviewer can check that each included receipt belongs to the exact remittance in the package and can validate the witness digest and facility scope. Other pools' receipt references and identifiers remain hidden. Legacy package `/1` remains readable; exports now use `/2`.

This is a long-horizon clearinghouse capability: a cash assertion should remain reviewable after leaving the application that recorded it. It makes the portable servicing-to-ABS trail more complete, but the witness is still a snapshot asserted by the exporter. A signature binds those bytes; it does not prove the database query was complete, authenticate the receipt source, establish settlement, or create institutional acceptance. Next repo-side work should continue from this boundary: provide an operator-verifiable export of the allocation query and reconciliation, then carry the same evidence boundary through servicing exceptions and final disposition. Keep the seven institutional gates open until their authorized evidence and acceptance are recorded.

**December 6, 2026 — continue through distributions.** The waterfall's output is an obligation schedule, not evidence that the servicing agent or investors received cash. The next product boundary is now implemented in the repo as a separate payout plan, per-remittance exact-cent reconciliation, independent receipt review, immutable revisions before review starts, and offline receipt-byte checking. Investor package `/3` binds this trail alongside the global input-allocation witness. It records claims about payout evidence and never initiates money movement. This narrows the gap from collected servicing cash to eventual tranche disposition while keeping receipt authority and settlement truth explicitly unverified absent institution-approved evidence.

**December 6, 2026 — make the distribution trail operable.** The ABS pool workbench now shows current plans, exact payable components and review status; lets a preparer assign beneficiary and payment references for every positive waterfall component; supports explicit superseding revisions before reviews begin; and gives a distinct officer a receipt-review form for each payment. The flow closes the loop from remittance screen to the same offline `/3` package, while keeping source authority and settlement truth labelled as attested claims. Synthetic browser coverage now exercises the operator path and package export. The next repo-side boundary is a first-class reconciliation between a package's immutable payout obligations and an independently supplied bank or trustee statement, with omissions and unmatched cash preserved as exceptions rather than silently accepted.

## Evidence boundary

This vision uses the repository's existing code, tests, and planning documents. It does not establish lender interest, a successful underwriting outcome, adoption, savings, permission to reuse data, an observed sale, or a clearinghouse moat. The [charter's evidence ledger](END-TO-END-COMPUTECREDIT-CHARTER.md) remains the operating record for implementation, CI, partner evidence, and limits.


**December 6, 2026 — carry payout receipts into lifecycle replay.** Stage 0 v6 now binds a separate payout receipt digest and a distinct declared reviewer ID to the exact waterfall payment and beneficiary, and replays the byte check from a restored evidence store. This is a portable, reproducible payout evidence path only; it does not prove settlement or human independence. The next repo-side boundary is to make the complete per-dollar journey available from the lender decision record through actual facility servicing and resolution without flattening source-specific evidence states. Keep external institutional proof and acceptance open.


**December 6, 2026 — expose the joined payout record.** A shared verifier now joins each current plan payment to its declared receipt review and every linked trustee/bank statement observation. The operator view and offline package review display the same per-payment state and exception counts; repeated statement rows stay visible rather than collapsing into a single payout match. This improves evidence continuity and operator review but does not prove settlement or source authority. Continue the clearinghouse journey by making this joined outcome directly traceable from the facility decision and servicing record without implying more certainty than each source supports.


**December 6, 2026 — trace payout context back to facility cash.** Each payout evidence row now names its parent remittance and period, the remittance's collected total, and its servicing/recovery/RVI source receipts. Where a portable investor package includes the corresponding facility packages, the offline verifier attaches exact source-to-event link outcomes; where packages are absent, the gap remains explicit. The operator workbench displays the same source references and receipt/link states, while stating that remittance inputs are pooled period context and are not allocated one-to-one to each investor payout. This extends the review path across servicing, recovery, ABS remittance, and investor payout without overstating causal dollar tracing. Full local `make verify` passes (585 passed, 22 PostgreSQL-only skipped). Next, extend the same source-aware record across facility decision lineage and servicing exceptions, then preserve it through recovery and final disposition. No institutional gate closes from synthetic code or CI evidence.


**December 6, 2026 — carry statement exceptions through source rows into recovery.** The offline facility verifier now links each repayment to its reconciled statement line, CSV location, declared source-record mapping and snapshot replay status, preserving discrepancies and any recovery disposition/case reference. The lifecycle cash summary exposes those observations next to the ABS and payout evidence. Synthetic Stage 0 now shows the 100-cent Aster repayment mismatch, its mapped source row, all-row snapshot replay, and the linked recovery escalation without implying cash settlement. Full local verification passes (585 passed, 22 PostgreSQL-only skipped). Next, make this evidence trail usable in the facility operator workflow and connect draw decision lineage to funded rack and servicing events with explicit link limits. External institutional proof remains open.


**December 6, 2026 — make source-to-servicing lineage usable by operators.** The facility statement review now exposes the selected row's declared conversion-manifest mapping, source reference and digest, snapshot digest, and explicit missing/ambiguous status. It links a repayment to the precise draw review identified by the internal ledger event, with a label clarifying that this does not prove lender funding or cash settlement. Full verification passes (585 passed, 22 PostgreSQL-only skipped); the browser smoke assertion was syntax-checked but not run live. Continue by carrying authorized, second-officer replay outcomes into the same operator chain and connecting facility draw records to evidence of actual advance funding, without inferring funding from an internal ledger entry. Institutional gates remain open.


**December 6, 2026 — carry replayed draw decisions into servicing history.** Lifecycle review now joins each included signed draw replay to the exact facility draw by its facility and reference, then lists per-rack book, release, and repayment events carrying the same internal review ID. The summary preserves decision calls and holds, event sequence, references, amounts, and receipt-review state. Stage 0 keeps the funded A-01 path separate from held A-02 and makes the subsequent repayment exception navigable to source rows and recovery. Full local verification passes (585 passed, 22 PostgreSQL-only skipped). This is internal record continuity, not proof of lender disbursement or cash settlement. Next, design a permitted, provenance-linked disbursement evidence artifact and reconciliation flow that an authorized second officer can replay; keep it synthetic until an approved source and institution acceptance exist.


**December 6, 2026 — carry replayed draw decisions into servicing history.** Lifecycle review now joins each included signed draw replay to its exact facility draw and lists rack-specific book, release, and repayment events carrying the same review ID. It preserves decision calls and holds, event sequence, references, amounts, and receipt-review state. Ledger events for racks absent from the decision are surfaced as unmapped rather than dropped. Stage 0 keeps funded A-01 separate from held A-02 and connects repayment exceptions to source rows and recovery. Full local verification passes (585 passed, 22 PostgreSQL-only skipped). These are internal records, not proof of lender disbursement or settlement. Next, prepare a synthetic, independently replayable disbursement-evidence reconciliation and intake contract for an authorized bank/servicer source. External evidence and institutional gates remain open.

## December 6, 2026 — Close the draw-to-cash proof gap

The next repository-side bend is a portable, offline-verifiable funding evidence bundle that ties a particular authorized draw decision to lender funding instructions, actual disbursement evidence, rack-level servicing postings, and subsequent cash receipts. The new synthetic disbursement statement workflow is the first concrete link: it freezes source bytes, matches payment allocations to booked advances, carries the evidence in the facility package, and lets a second reviewer recompute the match offline.

Build the remaining chain as one auditable artifact with explicit trust inputs and status boundaries. A digest must mean only that bytes match. A declared source or signature without a validated trust root must not imply authority. A posted ledger entry must not imply that a bank transfer settled. Preserve unresolved and contradictory rows and support a reviewer who can reproduce the outcome without access to the live service. Rehearse the entire chain with synthetic evidence and tampering; publish an intake contract and institution review packet for authorized evidence later. The long-term goal stays the institutional clearinghouse, but the persistent product proof is a complete, explainable chain from decision to cash movement and independent acceptance.

Current local `make verify` passes (598 tests passed, 22 PostgreSQL-only skipped; policy/audit inventories, synthetic restore/isolation rehearsals, documentation checks, TypeScript, and production build pass). Institutional evidence and acceptance are still open; this checkpoint is repository implementation only.

## December 6, 2026 — Require source-scoped trust for draw evidence

The draw-to-cash chain now accepts an optional signed source authorization bound to the exact statement snapshot. The API stores it as unchecked. An offline reviewer verifies the signature only when given a separately pinned key bundle scoped to the source and statement; mismatched facility, source, statement, CSV bytes, signer, validity dates, or signature are rejected. This closes a repository-side provenance contract gap, while leaving cash movement and source authority independently unclaimed. The schemas and operator instructions make the required trust boundary concrete for a future authorized evidence review.

The next sustained implementation step is a second-officer review record tied to the offline replay digest and verified trust input, then carried through the full facility package so another reviewer can reproduce both the result and its attestation. That work should complete the draw funding evidence workflow from authorization through bank evidence and servicing, and must remain synthetic until a partner-approved trust root and review protocol exist.

The signed disbursement source contract now ships with the production-control review packet. A synthetic browser-smoke path connects operator intake with the offline verifier and a separately pinned source-key bundle; it is syntax-checked but not executed in a live browser here. Full local `make verify` passes (603 passed, 22 PostgreSQL-only skipped). The remaining next proof inside this funding chain is a second officer's signed reproduction of the offline result under the same pinned trust material.

**December 6, 2026 — bind a second officer's review to the frozen funding replay.** Draw disbursement statements now preserve the servicing booking snapshot present at import, so later postings cannot rewrite the historical reconciliation. The sealed facility package carries a replay commitment over that snapshot and reconciliation. A separate officer can append an immutable confirmed/disputed review, bound to the statement, draw, replay hashes, offline report digest, source-authorization status, and optional pinned source-trust digest; the offline verifier rechecks those bindings and requires separation from the importer and booking officers. Synthetic API rehearsals cover later postings, idempotency, tampering, trust mismatches, and package replay. Full local `make verify` passes, including documentation checks, access and retention inventories, TypeScript, and production build. The live browser smoke remains syntax-checked only. This creates an auditable second-officer workflow but does not prove institutional identity, source authority, report-byte custody, disbursement settlement, or partner acceptance. Next, carry the same provenance and independent-review boundary into a complete draw funding evidence chain and prepare its source-side intake review with explicit bank and servicer artifacts.

**December 6, 2026 — bind lender funding instructions to authorized rack amounts.** Rack Servicing can now record a source-signed funding instruction after a positive draw decision. The API rejects instructions whose facility, review, total, or rack allocations differ from the recorded authorization; immutable package export and offline replay recheck those bindings and optionally verify the source signature with the separately pinned source bundle. The production review packet carries the instruction schema, and synthetic API/signature tamper checks exercise the path. Full local `make verify` passes (604 passed, 22 skipped), including TypeScript and production build. This records the instruction claim, not transmission, acceptance, or payment. Next connect instruction lines to bank disbursements, then extend the independently reviewed evidence through servicing cash receipts and recovery/ABS disposition without collapsing source claims into settlement facts.
