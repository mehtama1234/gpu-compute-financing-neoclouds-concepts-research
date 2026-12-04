# ComputeCredit OS: Evidence-Gated Roadmap

This roadmap turns the north star into a sequence of decisions the team can prove. Dates are deliberately omitted: partner access, review capacity, and measured value determine pace. A working prototype is not a customer outcome. Synthetic scenarios can prove mechanics and expose product gaps, but never count as lender, recovery, market, or payment evidence.

## Product thesis

Start with one expensive, recurring lender job: deciding whether a GPU facility draw is supported by evidence available at the decision date. Preserve the source, decision, reviewer, and resulting exposure in a record another officer can reproduce. Extend into servicing and recovery only where the same lender workflow needs the continuity. Build market indices only after permissioned, independently reviewable observations exist.

The long-term opportunity is a trusted record and workflow connecting underwriting, servicing, recovery, and realized collateral outcomes. Network effects, lower diligence cost, better loss prediction, and market liquidity are hypotheses until external users demonstrate them.

## Roadmap and exit gates

| Stage | Build and operate | Evidence required to exit | If the gate fails |
|---|---|---|---|
| 0. Internal proof | Maintain deterministic facility files, dated evidence, clear synthetic labels, offline replay, and tamper detection. Use the local-only lifecycle dossier builder to link frozen draw evidence, subsequent servicing and an exception, a recovery case, sealed-file replay, an ABS package and synthetic oracle print. Provide a source-only challenge to the blind draw reviewer; keep the sealed outcome hidden until their response is locked. Keep ABS collection and oracle evidence separately typed. | An independent reviewer first submits the draw calls from the source-only challenge, then reproduces every included transition from frozen sources; component and source tampering are rejected; operators distinguish simulation, reviewer-attested receipts, signature trust, and observed evidence. No synthetic transition can be promoted to settled cash, real recovery, or permissioned market evidence. | Fix reproducibility, provenance, and operator comprehension before inviting sensitive data. |
| 1. Historical lender replay | With two institutions and authorized records, replay one clean draw, one delay, and one waiver per institution. Freeze what was available on each decision date. Blind a second officer to the original call. | Record all in-scope reviews, including incomplete packets; compare rack calls, exposure, required action, elapsed time, analyst hours, false holds, missed exceptions, condition changes, and evidence burden against baseline. | Identify whether the limiting factor is data access, workflow fit, evidence collection, trust, or insufficient review frequency. Do not claim time savings without measured comparison. |
| 2. Live shadow and repeat use | Shadow a live decision without taking the lender's authority. Integrate the minimum servicing feed needed to reconcile balances and exceptions. | Named lender owner accepts the record in its process; a second officer can replay it before deadline; the lender chooses a second facility or pays for continued use. | Narrow to the workflow the lender values, or stop expanding modules until value is clear. |
| 3. Recovery operations | Run a partner tabletop with lender, site, collateral agent, backup operator, and relevant counsel/insurer. Track lawful authority, site access, power, custody, notice, sale, fees, and cash posting. | Completed exercise has named participants, elapsed times, evidence for each handoff, blockers, owners, and closure dates. Separately, any real recovery result has source records and explicit reuse permissions. | Close the operational dependency before marketing step-in readiness or recovery performance. A tabletop is not a real recovery. |
| 4. Permissioned oracle | Collect arm's-length sale observations only with source provenance, counterparty independence review, serial/quantity linkage, net proceeds, and explicit retention/index permissions. Sign and publish a bounded print with offline-verifiable trust material. | An institution uses the print in a real review or contract; an independent verifier validates the package offline; all included observations have current permission and pass the documented quality rules. | Keep the index in synthetic or research mode. Do not infer market prices from asking prices, simulations, or unauthorized records. |
| 5. Production controls and expansion | Complete institution-specific identity, resource grants, tenant isolation, key custody, audit, retention/deletion, incident response, and recovery controls before production use. Expand the product only against observed repeat use. | Production access review is documented and accepted by the institution; recovery exercise is complete; at least one customer demonstrates repeat use or payment; permissioned oracle evidence is institution-used and offline-verifiable. | Keep the scope in reviewed pilot status and state limitations plainly. |

The overall north-star goal is complete only when the final gate is evidenced. Prototype completion, green CI, a signed synthetic bundle, or partner interest alone does not meet it.

## Defensibility hypotheses to test

| Hypothesis | Evidence that would support it | Evidence that would weaken it |
|---|---|---|
| Provenance and replay reduce review effort | Repeated, comparable baseline/pilot measurement across real reviews, including incomplete files | Review burden moves to data cleanup or the same record is already produced by existing systems |
| Continuity from draw through recovery improves lender control | Lenders reuse the linked record for servicing exceptions and recovery decisions | Workflows are too infrequent or teams prefer specialized existing systems |
| Permissioned observations improve collateral decisions | Institutions use verified net-sale observations and show a changed or better-supported decision | Too few sales, poor comparability, revocable rights, or no decision use |
| Shared infrastructure creates a network advantage | More authorized participants improve coverage without weakening confidentiality or independence | Data cannot lawfully or commercially be pooled, or a single lender's data is sufficient |

These are testable claims, not present-day moats. Do not describe switching costs as inevitable or market power as established.

## Operating rules

- Label every fixture, synthetic scenario, and simulated outcome at the source and in every exported artifact.
- Keep observed, institution-authorized evidence distinct from synthetic and public reference data.
- Capture the ordinary-process baseline before the pilot workflow; include every review in the denominator.
- Keep lender credit decisions and required approvals with the institution.
- Do not onboard confidential records until purpose, approved transfer, access, retention, deletion, and reuse terms are agreed.
- Do not publish or aggregate sale evidence without documented permission, provenance, and counterparty-independence review.
- Report security controls as prototype safeguards until an institution has reviewed the deployed configuration and operating boundary.

## Current repo position

The repository contains broad prototype workflows for underwriting, draw controls, servicing, recovery, ABS cashflows, and offline verification, plus synthetic tests and production-control seams. A local-only `lifecycle_dossier` CLI packages facility files, ABS packages, synthetic oracle bundles, and the original servicing source snapshots; it requires synthetic conversion manifests on every statement, replays all included/excluded source-row mappings offline, checks facility-to-ABS member IDs and contribution amounts against facility commitments, checks supported oracle families and SKU-to-collateral links, rejects ABS collections, and reruns the component offline verifiers. The checked-in [Stage 0 synthetic reference dossier](../computecredit-os/fixtures/synthetic-lifecycle-dossier-stage0-v2.zip) links two fictional facilities through servicing exceptions and recovery cases, then an ABS package and oracle print. Its report confirms `SNAPSHOT_AND_ALL_ROWS_MATCHED` for both source files; separate component and source-snapshot byte changes were rejected by offline verification. A new [source-only draw challenge](../computecredit-os/fixtures/synthetic-blind-draw-challenge-v1.json) contains the frozen Aster Draw 04 request and source excerpts without saved outcomes; its schema forbids outcome fields. The [review packet](STAGE0-INDEPENDENT-REVIEW-PACKET.md) defines blind handling and later comparison. No independent reviewer has completed either subgate. The dossier and challenge are synthetic and do not establish source authenticity, signer authority, lender adoption, partner recovery capability, production identity assurance, cross-institution isolation, permissioned arm's-length price coverage, or commercial value. The current pilot checklist is [`LENDER-PILOT-AND-RECOVERY-TABLETOP.md`](LENDER-PILOT-AND-RECOVERY-TABLETOP.md); production access limitations and required review are in [`PRODUCTION-ACCESS-AND-SIGNING-CONTROLS.md`](PRODUCTION-ACCESS-AND-SIGNING-CONTROLS.md).
