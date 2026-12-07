# ComputeCredit OS Engineering Handoff

> **Status:** This handoff supersedes the original M0–M4 build checklist. Those milestones describe an earlier proposed scaffold and must not be read as a verified implementation plan or as proof that production controls exist. The current work is governed by the [end-to-end charter](END-TO-END-COMPUTECREDIT-CHARTER.md), [product strategy](COMPUTECREDIT-OS-STRATEGY.md), and [target product architecture](PRODUCT-SUITE-ARCHITECTURE.md).

## Mission

Advance the repository toward a lender decision record that can be reproduced from underwriting through draw, servicing, intervention, and recovery. Then earn the right to become a permissioned compute-finance clearinghouse through institution-reviewed controls, partner operations, lawful market observations, offline verification, and actual institutional use.

When partner evidence is unavailable, continue with repository work and clearly labeled synthetic scenarios. Do not present simulations as customer outcomes or market observations.

## Current baseline

The repository contains broad prototype workflows spanning draw decisions, servicing reconciliation, recovery dispositions, collateral, attestations, covenant handling, portfolio stress, oracle windows, ABS cashflows, and offline verification. Tests establish behavior only within their fixtures and modeled assumptions. The [strategy's repository assessment](COMPUTECREDIT-OS-STRATEGY.md) and the current code/tests are the references for implemented scope; this document does not freeze a feature inventory.

Before changing any subsystem, inspect its implementation, migrations, tests, and the current PR/CI state. Report the precise checks run and their result. Avoid claims such as “production ready,” “immutable,” “real-time,” “verified market data,” or “institutional grade” unless the corresponding control or external evidence has been independently reviewed.

## Engineering invariants

- Preserve dated evidence snapshots and decision versions so a second reviewer can replay a past decision.
- Keep money in integer minor units where the domain requires exact conservation; test reconciliations and cash conservation.
- Distinguish a servicing repayment posting from cash settlement. A text claim, ledger event, or uploaded statement alone does not prove receipt; ABS cash requires a unique receipt reference matched to the posting, settled amount and date, source identity and authority, retained source digest, and independently reviewed verification. Keep unmatched, stale, self-reported, and legacy events unverified.
- Keep rental cash flows separate from resale collateral values.
- Keep hardware purchase age separate from technology age.
- Preserve serial-level provenance privately and apply explicit permission and privacy rules to derived data.
- Treat cryptographic signatures as integrity evidence for a digest, not proof of signer authority or truth of source facts.
- Require explicit production design and review for tenant isolation, identity lifecycle, authorization, audit coverage, key custody, rotation, and revocation.
- Represent unavailable, stale, and conflicting evidence distinctly; fail closed where the policy requires it.
- Treat all lab outputs and seeded scenarios as synthetic unless a specific primary source and data right are documented.

## Execution order

1. Keep tightening the end-to-end record and its replayability using repository tests and clearly labeled scenarios.
2. Close the minimum evidence-intake, export, servicing reconciliation, and access-control gaps required for an institution-scoped pilot.
3. With authorized partner material, replay historical decisions at two institutions or shadow a live review; measure second-officer reproducibility and review outcomes.
4. Obtain institution review of production access and signing controls, and complete a partner recovery tabletop with documented dependencies and handoffs.
5. Define and implement a permissioned observation path only after provenance, counterpart independence, net proceeds, privacy, and retention rights are established.
6. Produce offline-verifiable oracle evidence and document an institution's actual use in an underwriting, insurance, servicing, or capital-markets decision.

Do not claim the end goal is complete until the charter's repeat-use or payment, reviewed production controls, completed recovery exercise, and institution-used permissioned oracle evidence are all demonstrated.

## Research values and market hypotheses

The lab figures in [`lab-verification-results.json`](../data/exports/lab-verification-results.json) are deterministic outputs for stated synthetic assumptions. They can support regression checks and scenario exploration, but do not establish achievable loan spreads, recovery rates, market liquidity, asset prices, ratings, or customer savings. Market size, neocloud counts, proposed pricing, risk-transfer terms, and target borrowing costs remain hypotheses unless independently supported by current primary sources or partner evidence. Cite the source, date, scope, and limitations wherever a numeric claim is retained.
