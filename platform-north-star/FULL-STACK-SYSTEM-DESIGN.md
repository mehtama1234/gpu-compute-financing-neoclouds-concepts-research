# ComputeCredit OS — System Design and Evidence Boundaries

> **Status:** This document describes a target architecture and a prototype boundary. It is not a production deployment specification or a claim that every module, integration, control, or data source below exists. The [end-to-end charter](END-TO-END-COMPUTECREDIT-CHARTER.md) governs current execution; inspect the code and tests for implemented behavior, and use the [production access review](PRODUCTION-ACCESS-AND-SIGNING-CONTROLS.md) for current limitations.

## Product boundary

The first product is a lender's reproducible facility decision record: preserve the evidence available at a decision date, the policy and calculation versions applied, the reviewer and rationale, rack-level dollars approved or held, and later servicing and recovery events. The long-term clearinghouse depends on repeated institutional use, operational partner participation, permissioned outcomes, and actual institutional use of verified oracle evidence.

The repository currently contains a broad application prototype, deterministic research calculations, tests, and browser workflows. Code paths exist for underwriting and document evidence, draw decisions, servicing reconciliation, collateral and stress calculations, covenant handling, recovery, ABS cashflows, signing, and oracle bundles. Local fixtures and green CI establish behavior in those contexts; they do not establish a production service, external integrations, institutional adoption, legal enforceability, realized recoveries, or permissioned market observations.

## Target architecture

Treat these as logical capabilities that may evolve with pilot requirements, rather than a required microservice topology:

```
Institution evidence -> Facility decision record -> Draw and servicing ledger
                                |                           |
                                v                           v
                         Reviewer replay              Intervention case
                                                            |
                                                            v
                                               Recovery and disposition evidence
                                                            |
                                                            v
                                             Permissioned observation -> Oracle
```

Keep the facility, rack, document, decision, posting, and exception identities connected across the lifecycle. Begin with the smallest integration that helps a named lender. Add streaming, orchestration, external market services, or capital-markets interfaces only when an institution's workflow and operating boundary require them.

## Capability map

| Capability | Target responsibility | Current evidence and boundary |
|---|---|---|
| Evidence and underwriting | Ingest versioned contracts, quotes, and operational evidence; cite the source for each derived fact and expose conflicts | Prototype deal, document, clause, and scenario paths exist. Extraction and classifications require human review; no external document-system integration is established here. |
| Draw decision record | Apply explicit policy to each rack and amount; preserve request, holds, approvals, evidence snapshot, policy version, and second-review result | Prototype draw, hold, opening-release, and redecision flows exist with synthetic fixtures. A lender replay or accepted decision record is not evidenced by repository tests. |
| Servicing continuity | Reconcile lender postings, reservations, advances, releases, repayments, and exceptions using stable references and integer cents | Prototype ledger and statement comparison paths exist. Repayment postings are labeled unverified, and ABS collection excludes them until an independent receipt is verified and attached. No live lender servicing feed or receipt verification is established. |
| Monitoring and intervention | Record source, event time, receipt time, freshness, and exception handling; link confirmed issues to facility and collateral | Prototype telemetry, covenant, and alert paths exist. Durable authenticated partner telemetry and live operating response are not established. |
| Recovery operations | Track authority, site access, power, custody, operator handoffs, notices, disposition, costs, and cash posting | Prototype cases, readiness checks, and dispositions exist. New disposition entries default to synthetic. A separate second-custodian receipt attestation can bind a real disposition to source identifiers, amount, settlement time, and artifact digest for trustee collection; the application does not receive or authenticate that artifact. Modeled RVI claims are labeled as calculated, not received; recovery and RVI cash require a receipt record before ABS collection. These paths do not establish partner capability, legal authority, institution-approved receipt standards, or a completed recovery tabletop. |
| Oracle and capital markets | Admit only permissioned, provenance-backed observations; publish bounded, signed records with offline-verifiable trust material | Prototype observation, print, signature, ABS, and verifier paths exist. Observation intake currently records submitted participant identity, independence and permission claims, an evidence reference, and a digest; it does not ingest or independently verify the underlying sale record, counterparty identity, or data-rights evidence. Two application reviews do not supply that missing proof. There is no evidence here of qualifying arm's-length sale observations or institution use. |

## Data and replay contracts

For each decision, preserve a stable facility and asset identity; request and posting amounts in integer cents; source issuer, source date, receipt date, digest, and relevant extracted passage; policy and calculation version; reviewer identity and action; and explicit missing, stale, conflicting, or superseded states. Corrections append new evidence and link to the prior record. A replay must state which historical inputs and software versions it used.

A servicing repayment posting is a ledger assertion, not proof of cash settlement. Before admitting it as ABS cash, require a unique receipt reference linked to the posting, exact settled amount and date, source identity and authority, a retained digest of the source record, and independent verification. Bind the source manifest into the remittance hash chain and verify that its amounts sum to collected cash. Preserve unmatched, stale, self-reported, and legacy events as unverified. The current prototype has no source integration or review workflow that can meet this contract, so its collector must continue excluding those repayments.

Have offline package verification report content integrity, signature validity, and signer trust separately. A self-declared public key can validate a signature mathematically but must not establish signer trust; trusted keys must come from an independent trust bundle.

Keep evidence classes distinct throughout storage, UI, API, and exports:

- **Observed and authorized:** partner or transaction evidence with documented purpose, access, retention, and reuse rights.
- **Public reference:** public filings or publications with source and retrieval context; not a substitute for transaction evidence.
- **Synthetic or simulated:** fixtures and deterministic scenarios, always labeled and never counted as customer, recovery, or market outcomes.

Keep rental cash-flow measures separate from resale collateral values, and physical asset age separate from technology age. Preserve serial-level evidence privately; do not expose or aggregate it without an approved purpose and data rights.

The outputs in [`lab-verification-results.json`](../data/exports/lab-verification-results.json) are deterministic research scenarios. Their spreads, utilization thresholds, resale values, recovery percentages, and index-manipulation bounds are assumption-dependent illustrations, not current quotes, observed market values, forecasts, or underwriting terms. Use the [research ledger](../research/papers-and-findings/PAPERS-AND-FILINGS-LEDGER.md) for source context and limitations.

## Application and service boundaries

The existing API, frontend, database models, and Python packages are the current implementation surfaces. Preserve a modular monolith until a named integration, reliability, or ownership constraint justifies a service boundary. Keep business rules in explicit versioned modules with deterministic inputs and outputs. Generated bundles must identify schema, canonicalization, calculation, policy, and key versions and must be verifiable without contacting the publishing service.

Potential infrastructure such as a time-series database, managed object store, durable workflow engine, external identity gateway, KMS/HSM, document extraction service, or partner telemetry connection is a deployment or integration decision—not an assumed repository capability. Select it with an institution against measured operational requirements, data classifications, failure behavior, and ownership. Do not describe an integration seam as an active integration.

## Security and operating boundary

The current access middleware has route-level workspace-role policies, a signed identity assertion seam, immutable access-event records, and signing-key configuration checks. A settlement-only route appends a separate second-person receipt review against the exact immutable servicing repayment before that amount can enter ABS collection; its reviewer-attestation label does not prove source authority or cash settlement. Access outcomes now commit before an HTTP response or WebSocket close is acknowledged; finite HTTP responses are buffered up to 64 MiB until handler dependencies finish. Failure withholds the response and reports an indeterminate result, while the event remains separate from the business transaction. The web client attaches one-use idempotency keys to POSTs; production stores only a workspace/principal-scoped key digest before dispatch and rejects reuse with the original request ID, preventing the web retry path from redispatching an unresolved write. Identity assertions do not resolve all resource-level grants; database binding is single-workspace rather than row-level tenant isolation. Production artifact signatures use a KMS-backed Ed25519 signing path, but deployment IAM/key policies, human signer grants, rotation decisions, and institution acceptance remain unverified. These are prototype safeguards, not a completed production access review.

Before institution production use, define and review identity lifecycle, resource grants, tenant boundaries, audit delivery and export, retention and deletion, signing-key custody and rotation, distinct-person approvals, incident response, and safe dependency outage behavior. The acceptance evidence and current limitations are maintained in [Production Access and Signing Controls](PRODUCTION-ACCESS-AND-SIGNING-CONTROLS.md). The [Backup and Restore Drill](BACKUP-RESTORE-DRILL.md) prepares the backup coverage, isolated restore, RPO/RTO measurement, cleanup, and reviewer evidence path. The [Incident, Retention, and Deletion Playbook](INCIDENT-RETENTION-DELETION-PLAYBOOK.md) prepares incident roles, preservation/containment, lifecycle decisions, deletion review, and exercise evidence. These procedures do not establish completed controls or institution acceptance.

## Evidence gates for expansion

| Proposed expansion | Required evidence |
|---|---|
| Lender decision workflow | Authorized historical replays at two institutions or live shadow; blinded second-officer reproducibility and measured baseline outcomes |
| Servicing and monitoring | Named institution, minimum reconciled servicing feed, source freshness rules, and operational exception ownership |
| Recovery workflow | Institution-reviewed controls and a completed tabletop with lender, site, collateral agent, backup operator, and relevant counsel/insurer |
| External oracle | Permissioned arm's-length sales, provenance and net proceeds, counterparty-independence review, append-only corrections, offline verification, and documented institutional use |
| Capital markets | Repeat facility use, governed pool eligibility, named counterparties, and third-party operational and control review |

Synthetic runs, internal demos, code coverage, and passing CI are useful engineering evidence; they do not satisfy these institutional gates. See the [charter](END-TO-END-COMPUTECREDIT-CHARTER.md) and [evidence-gated roadmap](BUILD-ROADMAP-AND-MOATS.md) for execution order and completion criteria.
