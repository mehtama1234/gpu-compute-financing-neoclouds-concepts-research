# ComputeCredit OS Product Strategy and Execution Plan

ComputeCredit OS should become the trusted operating record for GPU-backed credit, beginning with the draw and waiver decisions lenders already make. The product earns the right to become a recovery network, an asset valuation reference, and eventually capital-markets infrastructure by proving that a second officer can reproduce each decision and trace its cash and collateral outcomes.

This strategy reconciles the current repository, the north-star vision, the product suite architecture, the full-stack design, and the build roadmap. It treats market size, willingness to pay, legal enforceability, recovery performance, and benchmark integrity as hypotheses until validated with customers and primary evidence.

## Product thesis

The entry product is a lender's decision and evidence system for equipment-backed GPU facilities. Its core object is a dated, append-only facility record connecting borrower, contracts, rack serials, requested dollars, evidence, policy checks, approvals, servicing events, exceptions, recovery actions, and realized proceeds.

The initial buyer hypothesis is a private-credit or equipment-finance team that regularly reviews GPU deployment draws, waivers, and servicing exceptions. The likely working users are analysts and credit officers; validate both roles in discovery. Borrowers, trustees, collateral agents, counsel, backup operators, insurers, rating agencies, and investors should enter through scoped workflows only when an authorized transaction requires them.

The proposed value is narrower than the endgame: explain which racks qualify, what remains held, why, what evidence would change the decision, and how the decision affects capacity. Test this with lenders; do not present it as a demonstrated customer outcome. Every output must be dated, attributable, replayable, and reviewable by another officer.

## What the repository supports today

The repository already implements unusually broad transaction mechanics: deterministic draw decisions and hold plans, opening-balance reconciliation, servicing and statement comparison, append-only recovery dispositions, serial-based collateral, step-in readiness checks, Ed25519 attestations and co-signing, covenant cures and defaults, portfolio stress calculations, first-print-locked oracle windows, multi-facility ABS waterfalls and remittances, and offline verification packages. The current pull request also makes co-signature quorum state visible after reload and expands the production-browser institutional-flow checks.

The golden quant kernel and research ledger provide reproducible scenarios and traceable source material. The north-star metric is already sound: the share of material draw and waiver reviews for which a second officer reproduces rack calls, exposure, and required action before the deadline.

The main gap is commercial and operational validation, not another collection of modules. The repo demonstrates simulated paths and local workflow behavior. It does not yet demonstrate a paid lender pilot, production identity and tenant isolation, external signing-key custody, durable partner telemetry, verified arm's-length resale observations, insurer or rating-agency adoption, or repeatable operating economics for step-in. Current APIs, seed data, and cryptographic defaults must be evaluated as prototype behavior before production use.

## Strategic sequence

### 1. Prove the decision record with lenders

Recruit two GPU lenders and replay one clean draw, one delayed deployment, and one waiver using only records available on the historical decision date. Shadow a live review and have a second officer work from the sealed packet. Measure independent reproducibility, review time, analyst hours, missed exceptions, false holds, condition changes, and borrower evidence burden. Include missing-document reviews in the denominator.

The pilot succeeds when a second officer can reproduce rack-level decisions and exact exposure before the decision deadline, and a lender chooses to use the record on a second facility or pays for continued use. If lenders will not use the workflow, investigate whether the blocker is integration, evidence collection, trust, or insufficient review frequency before adding market infrastructure.

### 2. Make the lifecycle record dependable

Close gaps in identity, authorization, audit history, and operational integration. Establish workspace and role boundaries for lender, trustee, backup operator, insurer, and read-only reviewer. Make every cross-party read and write attributable. Integrate the lender's statement and servicing exports before proposing a system-of-record replacement.

Treat telemetry as evidence with a source, signer, event time, receipt time, schema version, and replay policy. Begin with signed batch imports or webhooks for power, PUE, utilization, and serial heartbeat data. Add streaming only when pilot users need timely intervention and the source can be authenticated. Define freshness and outage behavior for each covenant so stale data cannot silently become a clean signal.

Build recovery around documented authority and verified dependencies. Keep legal documents, custody approvals, operator response, site access, buyer screening, disposition, and cash posting as explicit steps. Recovery simulation is not a substitute for a completed real-world tabletop with partners.

### 3. Turn realized outcomes into a permissioned evidence loop

Extend recovery dispositions into outcome observations only when the transaction establishes the sale date, SKU and quantity, gross and net proceeds, costs, buyer independence, evidence provenance, and explicit rights to retain, anonymize, index, and use the data in credit decisions. Preserve a private link to serial-level source records while publishing only the minimum anonymized observation needed for an index.

Deduplicate observations, preserve participant identities in a restricted governance store, enforce the participant cap against stable identities, and retain immutable first-print behavior. Keep rental cash-flow measures separate from resale collateral values. Provide offline verification for published bundles and explicit correction procedures that append a new record without rewriting a locked print.

The market-data milestone is met when independent counterparties contribute enough eligible observations across multiple windows to produce stable, auditable prints, and at least one lender, insurer, trustee, or valuation partner uses them in an actual decision. Until then, the oracle is an internal research and scenario tool.

### 4. Earn risk-transfer and securitization adoption

Use observed facility histories to test policy submission and asset-pool reporting with insurers, trustees, rating agencies, and structurers. Keep coverage eligibility, counterparty independence, policy language, claims experience, servicing history, and tranche performance tied to evidence. Do not make claims about ratings, funding spreads, lower losses, or capital relief from simulations.

Participation syndication, investor allocation, tax reporting, external audit portals, and KMS/HSM integration become priorities only against a named institution's workflow and concrete security or reporting requirements. Build these as governed extensions to the facility record rather than detached dashboards.

## Architecture principles

- Make the facility lifecycle the integration boundary. Underwriting, funding, monitoring, servicing, recovery, and investor reporting refer to the same stable facility, rack, evidence, and ledger identities.
- Preserve historical facts. Use append-only events, versioned decisions, immutable sealed records, and explicit correction links. A decision rerun creates a new decision with its evidence snapshot.
- Represent money as integer cents. Assert cash and loss conservation through servicing, recovery, and waterfall calculations.
- Separate contractual cash-flow evidence from asset resale evidence. Rental DSCR inputs never substitute for resale LTV evidence.
- Keep physical asset age distinct from technology age. Preserve serials privately and control any shared or published transformations.
- Treat cryptographic attestations as verifiable statements about a digest, not proof that the signer had authority or that source facts were true. Role authorization, identity lifecycle, hardware custody, key rotation, and revocation need explicit production design.
- Keep database parity across SQLite and PostgreSQL where both are supported. Test migrations from existing data and immutability constraints on both.
- Publish offline verification formats with stable canonicalization, key trust configuration, schema versions, and clear failure output.
- Preserve provenance from source to decision. Every derived result names its inputs, policy version, calculation version, and timestamp.
- Integrate before replacing. Export and reconcile with lender servicing systems, document stores, and partner operational systems.

## Evidence and decision gates

Use a small set of stage gates to prevent breadth from outrunning evidence.

| Gate | Evidence required | Decision |
|---|---|---|
| Pilot value | Historical replays, blinded second-officer review, shadowed live decision, measured time and error outcomes | Continue product investment, pivot to integration, or treat as diligence service |
| Lifecycle fit | Repeat facility use, servicing-system reconciliation, named operator and trustee participation, recovery tabletop results | Expand monitoring and recovery workflows |
| Data rights | Signed permission, sale provenance, independent buyer evidence, duplicate controls, privacy review | Admit observations into research and governed index windows |
| Market adoption | Repeat eligible observations and documented use by a lender, insurer, trustee, or valuation partner | Build external oracle and risk-transfer products |
| Capital-markets use | Auditable servicing history, pool eligibility rules, counterparty commitments, operational controls, third-party review | Pilot participation or ABS functions with actual institutions |

All target numbers in existing vision documents, including time-to-diligence, borrowing-cost compression, recovery percentages, rating outcomes, market counts, and liquidity claims, remain hypotheses or illustrative scenarios unless confirmed by customer evidence or primary sources.

## Execution backlog

1. Complete review and merge of the institutional workflow verification PR after maintainer approval.
2. Conduct lender discovery and historical replay with two institutions after they authorize the workflow and records. Capture the north-star metric and ordinary-process baseline costs; set timing from partner access and review capacity, not an arbitrary calendar target.
3. Fix the pilot's highest-friction evidence intake and export paths. Agree the first supported servicing integration with a lender.
4. Before a two-institution pilot, validate isolated per-workspace deployments end to end: separate database credentials, backup/restore, object storage, assertion audience/workspace binding, and cross-workspace ID denial. The prototype currently has deployment-level database binding, not row-level isolation. If the product moves to a shared database or multi-workspace process, add workspace IDs and database-enforced row filtering before that deployment.
5. Run a partner recovery tabletop and record operational timing, handoffs, and unresolved dependencies.
6. Specify the recovery-to-oracle observation contract, permissions, eligibility rules, participant identity controls, and append-only corrections before implementing ingestion.
7. Build the observation path and offline verifier, then test it against real, permissioned sale evidence.
8. Pursue risk transfer, participation, and ABS pilots only with named counterparties and transaction-level acceptance criteria.

This plan is complete when the lender pilot has produced a measured outcome and a repeat-use decision; production access and audit controls have passed an agreed review; recovery has been exercised with partners; permissioned sale observations support independently verified oracle prints; and a financial institution has used the resulting record or print in an actual underwriting, insurance, servicing, or capital-markets decision.
