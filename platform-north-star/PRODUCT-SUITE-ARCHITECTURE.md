# ComputeCredit OS Product Suite: Target Architecture

> **Status:** This is a north-star architecture, not a description of a production clearinghouse. The repository contains a broad prototype and deterministic research scenarios. It does not establish lender adoption, operational recovery performance, permissioned market data, insurance capacity, ratings, or capital-market outcomes. See the [end-to-end charter](END-TO-END-COMPUTECREDIT-CHARTER.md) for current execution gates and the [product strategy](COMPUTECREDIT-OS-STRATEGY.md) for the evidence boundary.

## Product thesis

ComputeCredit OS should become the trusted operating record for GPU-backed credit. Its entry point is a reproducible lender decision record connecting underwriting, draw conditions, servicing, intervention, and recovery. Each decision should preserve its evidence snapshot, policy and calculation versions, responsible reviewers, and subsequent cash and collateral outcomes.

The clearinghouse is an earned end state. It depends on repeat institutional use, reviewed production controls, partner-operated servicing and recovery, permissioned arm's-length observations, and an offline-verifiable oracle used in an actual institutional decision.

## Target lifecycle

```
Evidence intake -> Underwriting -> Draw / hold decision -> Servicing -> Intervention
      ^                                                               |
      |                                                               v
      +------ corrections and provenance <- Recovery <- disposition / cash
                                                   |
                                                   v
                              permissioned sale observations -> oracle print
```

Every arrow represents a target integration. A code path or synthetic test does not prove an external source, partner integration, or operational capability.

## Product areas

| Area | Target capability | Evidence required before claiming institutional readiness |
|---|---|---|
| Facility decision record | Versioned underwriting, rack-level eligibility, draw and hold plans, approvals, and replayable rationale | Two-institution historical replays or live shadow; second-officer reproducibility measured against source records |
| Collateral and valuation | Separate contractual cash-flow measures from resale collateral evidence; model uncertainty and stress | Permissioned, provenance-backed sale observations with independent buyer and net-proceeds checks |
| Servicing and monitoring | Reconcile lender statements, covenants, telemetry, exceptions, and capacity changes | Minimum servicing integration tested with an institution; source freshness and outage behavior reviewed |
| Intervention and recovery | Record legal authority, custody, operator handoffs, disposition, and cash posting | Institution-reviewed controls and a completed partner recovery tabletop; simulations alone do not qualify |
| Oracle and capital markets | Publish bounded, permissioned, offline-verifiable prints; support risk transfer and pool reporting | Eligible observations, independent verification, and documented institutional use; no ratings, spread, or loss claims from simulation |

## Research scenarios and numerical claims

The eight lab outputs in [`lab-verification-results.json`](../data/exports/lab-verification-results.json) are reproducible **synthetic scenarios**. Values such as modeled borrowing-cost differences, utilization thresholds, recovery percentages, resale values, and manipulation bounds describe their stated assumptions only. They are not observed customer outcomes, underwriting terms, market benchmarks, or forecasts. Use the research ledger for cited source material and its limitations; require primary evidence and explicit data rights before promoting any observation into an institutional decision or published index.

Market counts, target spreads, potential recovery rates, product pricing, insurance terms, and addressable market estimates elsewhere in vision material are hypotheses unless backed by a cited, current primary source or customer evidence. Keep them labeled as hypotheses or scenarios wherever repeated.

## Design rules

- Treat the facility lifecycle as the integration boundary; preserve stable facility, rack, evidence, and ledger identities.
- Preserve history with append-only events, versioned decisions, sealed evidence snapshots, and linked corrections.
- Keep rental cash-flow evidence distinct from arm's-length resale evidence.
- Keep physical asset age distinct from technology age; protect serial-level data.
- Treat signatures as evidence of a signed digest, not proof of authority or source truth. Production identity, authorization, tenant isolation, key custody, rotation, and revocation require institutional review.
- Make provenance, source time, receipt time, schema, policy version, calculation version, and freshness visible for derived decisions.
- Integrate with institution-owned servicing and document systems before proposing replacement.

## Decision gates

Advance from prototype to institutional product only as the gates in the [charter](END-TO-END-COMPUTECREDIT-CHARTER.md) are met. In particular, a successful scenario replay is not a partner replay; a local security check is not a production control review; a modeled recovery is not a tabletop; and an internally generated oracle package is not institutional use of permissioned market evidence.
