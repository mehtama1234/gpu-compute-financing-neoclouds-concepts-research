# ComputeCredit OS — Institutional Compute Finance Clearinghouse

## Purpose

Build the trusted operating record that lets an institutional lender follow the same compute facility, contract, rack, and dollar from underwriting through draw, servicing, intervention, and recovery. The first product is not a market index: it is a credit decision another officer can reproduce from dated evidence before a funding deadline. The long-range ambition is a permissioned clearing layer for financing and valuing compute infrastructure, earned through reliable workflow use and independently reviewable outcomes.

This charter is the execution reference for the active end-to-end goal. It combines the product thesis, repository review, implementation order, evidence gates, and conditions for calling the mission complete. The current repo and strategy references are [North Star Vision](NORTH-STAR-VISION.md), [Evidence-Gated Roadmap](BUILD-ROADMAP-AND-MOATS.md), [Product Suite Architecture](PRODUCT-SUITE-ARCHITECTURE.md), [System Design](FULL-STACK-SYSTEM-DESIGN.md), [Production Access and Signing Controls](PRODUCTION-ACCESS-AND-SIGNING-CONTROLS.md), and [Lender Pilot and Recovery Tabletop](LENDER-PILOT-AND-RECOVERY-TABLETOP.md).

## Repository review

The repository combines a substantial research and deterministic simulation base with a prototype application in `computecredit-os/`. The application has code paths for deal underwriting, document evidence, rack-level draw decisions, servicing/reconciliation, collateral and stress scenarios, covenant monitoring, recovery, ABS cashflows, signing ceremonies, and oracle bundles with offline verification. The frontend exposes several credit and institutional workbenches. Python, TypeScript, build, browser smoke, SQLite, and PostgreSQL checks provide useful engineering feedback.

That breadth is not yet institutional proof. Tests and seed records are synthetic. The repo does not demonstrate lender adoption, a live servicing connection, independently observed recoveries, permission to retain or aggregate sale data, an institution-reviewed production deployment, or a paid/repeated workflow. Some strategic documents describe ambitious market plumbing and numerical outcomes more confidently than the present evidence warrants. Treat those outcomes as scenario assumptions unless the underlying source and applicable permissions are identified. The evidence-gated roadmap and this charter govern prioritization and claims.

### Repository review by lifecycle

| Workstream | Repository evidence | What that evidence establishes | Highest-value open gap |
| --- | --- | --- | --- |
| Research and quantitative models | `research/`, `mml/`, `labs/`, `computecredit-os/packages/quant_kernel/` | Pinned source research and deterministic, assumption-bound scenarios | Keep every product-facing number tied to an inspected source or labeled synthetic; validate decision inputs with lenders |
| Underwriting and draw | `computecredit-os/apps/api/deals.py`, `draws.py`, `facility.py`, `holds.py`, `computecredit-os/packages/draw_policy/`, `computecredit-os/tests/test_facility_review.py` | Prototype source conflict handling, rack-level eligibility, hold plans, draw authorization, and replayable decision mechanics | Show a second institutional officer reproducing actual decision-date files and exposure before the lender deadline |
| Servicing and reconciliation | `computecredit-os/apps/api/servicing.py`, `reconciliation.py`, `computecredit-os/tests/test_draws.py` | Prototype postings, statements, variances, reservations, repayments, and evidence-gated receipt collection | Connect the minimum lender feed and measure reconciliation completeness against the institution's ordinary process |
| Monitoring and intervention | `computecredit-os/apps/api/radar.py`, `covenant_breach.py`, `draw_gate.py`, `computecredit-os/tests/test_telemetry.py`, `test_covenant_breach.py` | Synthetic telemetry, covenant state transitions, and draw-gate behavior | Authenticate a named source, define freshness/outage handling, and demonstrate operator response in shadow |
| Recovery and collateral | `computecredit-os/apps/api/recovery.py`, `collateral_lifecycle.py`, `step_in_readiness.py`, `computecredit-os/tests/test_recovery_branches.py` | Synthetic recovery cases, custody/step-in checks, disposition and modeled collateral outcomes | Complete a partner tabletop with named parties, timed handoffs, authority and evidence for each dependency |
| ABS and signatures | `computecredit-os/apps/api/abs_trustee.py`, `securitization.py`, `security/attestation.py`, `computecredit-os/tests/test_abs_trustee.py`, `test_cosigning_quorum.py` | Prototype integer-cent waterfalls, sealed packages, receipt-linked collection, and distinct-principal signing checks | Institutional trustee workflow acceptance, external key custody, and transaction-level servicing evidence |
| Oracle and offline review | `computecredit-os/apps/api/oracle.py`, `computecredit-os/packages/reviewer/`, `computecredit-os/tests/test_recovery_oracle.py`, `test_index_manipulation.py` | Bounded synthetic windows, signed bundles, and local integrity/signature verification | Permissioned, independently checked arm's-length sale records plus documented institutional use of a resulting print |
| Identity, access, and audit | `computecredit-os/apps/api/security/`, `computecredit-os/tests/test_access.py`, `test_escrow_audit.py` | Deny-by-default route policies, short-lived signed assertions, immutable attempt journaling, and exact grants for selected deal, recovery-case, facility-file, ABS-pool, and oracle actions | Remaining resource grants beyond selected workflows, row-level tenant boundaries, revocation, audit delivery/retention, and independent institutional control review |
| Operator experience and delivery | `computecredit-os/apps/web/`, `computecredit-os/tests/browser_smoke.py`, `.github/workflows/` | A working prototype workbench and CI checks for Python, TypeScript, build, and browser flows | Test the lender's real document and servicing handoff; CI is not customer acceptance |

The review supports a focused sequence: first prove the decision record with real lender replays; then integrate the minimum servicing evidence; then exercise recovery with partners; then admit only permissioned outcome data into the oracle. Existing securitization and market breadth should remain prototype capability until those gates open.

## Product thesis and sequence

### 1. Lender decision record

Make one material draw or waiver review faster to inspect and easier to reproduce. Preserve the decision date, governing signed documents, source passages and provenance, each rack's serial/eligibility, requested and approved cents, policy version, unresolved conflicts, officer rationale, hold-clearing evidence, and the second reviewer's result. A positive recommendation remains subject to the lender's authority and approvals. A well-supported hold is a valid result.

### 2. Facility continuity

Trace approved capacity into reservations, booked advances, repayments, releases, statements, and exceptions. Preserve original postings and append evidenced dispositions; do not rewrite history. Add servicing integration only for the minimum feed needed by the pilot and reconcile on identifiers, rack, action, and integer cents.

### 3. Intervention and recovery operations

Link a confirmed exception to a case, exact collateral, lawful site access, power continuity, custody, backup operation, notice, sale process, fees, and posted proceeds. Model the playbook first, then run a partner tabletop with named parties and timed handoffs. A tabletop validates operational readiness; it is not evidence of a real recovery or proceeds.

### 4. Permissioned collateral evidence and oracle

Keep rental-rate observations separate from hardware resale observations. Record provenance, serial/quantity linkage, arm's-length status, gross and net proceeds, costs, dates, source independence, and explicit rights for retention and index use. Publish a bounded signed print only after quality and permission gates pass. A verifier must validate the package offline without trusting this service. Institutions must use the print in a real review before it counts as product evidence.

### 5. Clearinghouse and capital-markets layer

Only after repeat workflow use and outcome permissions exist should the product pursue shared collateral books, participation syndication, standardized ABS packages, insurance/RVI, or settlement-linked markets. Network effects, better recovery prediction, cheaper capital, and market liquidity are strategic hypotheses, not current moats. The clearinghouse earns trust through governance, data rights, reproducibility, and conflict controls before it earns liquidity.

## Architecture principles

- Keep money in integer USD cents, with explicit conservation checks through servicing and trustee waterfalls.
- Make every decision replayable against the source set and policy version available at that decision date.
- Keep observed, public-reference, and synthetic evidence distinguishable in storage, UI, exports, and signatures. Synthetic outputs must never masquerade as observed trades, lender outcomes, or partner evidence.
- Use append-only records for decisions, postings, attestations, audit events, corrections, and realized outcomes. Corrections add evidence and superseding decisions; they do not erase history.
- Default to deny. Resolve identity to a stable principal, then apply workspace, resource, action, and time-bounded grants. Keep tenant isolation in database query boundaries as well as middleware.
- Separate authorization from cryptographic integrity. A valid signature proves a key signed a digest; it does not prove the signer had authority or reviewed the source.
- Keep private signing keys behind managed KMS/HSM custody for production; ship enough public trust material for offline verification and key rotation.
- Keep lender decisions, legal enforceability, cash movement, collateral possession, and regulatory determinations with the relevant institutions and counsel.
- Do not ingest confidential partner records until purpose, transfer, access, retention, deletion, and reuse permissions are agreed and recorded.

## Repo-side execution while partner evidence is absent

Continue work that makes the prototype safer and easier to evaluate without manufacturing institutional proof:

1. Close route and role-policy gaps with deny-by-default inventories for reads, writes, exports, and streams.
2. Improve request attribution and append-only decision traces, while honestly documenting durability and completeness limitations.
3. Strengthen provenance labels and offline verification for synthetic scenarios and signed artifacts.
4. Exercise migrations against SQLite and PostgreSQL; keep tests deterministic and independent of real partner records.
5. Extend end-to-end browser coverage for existing operator workflows only when it checks a meaningful user decision or control.
6. Maintain a prioritized production gap list: resource grants and tenant isolation, audit delivery/export/retention, key custody, recovery operations, incident response, and data lifecycle controls.

Repo work can reduce technical uncertainty. It cannot substitute for the external evidence gates below.

## Institutional evidence gates

| Gate | Required evidence | Exit condition |
| --- | --- | --- |
| Historical replay | Authorized records from two institutions: clean draw, delay, waiver; decision-date evidence freeze; independent second-officer replay | Record all in-scope reviews, compare calls/exposure/action and baseline effort, and resolve or document material disagreement |
| Live shadow and use | Named institutional owner, live shadow decision, second officer review, minimum servicing feed, documented baseline | Institution adopts the record in its process and either reuses it on a second facility or pays to continue |
| Production control review | Institution-specific identity and resource grants; cross-tenant denial; key custody; audit and retention; incident and revocation behavior | Written production access review accepted by the institution, with tested operating boundary and named control owners |
| Recovery tabletop | Lender, site, collateral agent, backup operator, and relevant counsel/insurer; timed handoffs and evidence | Completed exercise with blockers, owners, closure dates, and verified evidence for authority, access, power, custody, notice, sale, and cash posting |
| Permissioned oracle | Independent arm's-length sales with serial/quantity linkage, net proceeds, provenance and documented rights | Quality-reviewed signed print, offline verification, and documented use by an institution in a real credit or collateral review |
| Mission completion | All the above plus actual repeat use or payment | Demonstrate repeat workflow use or payment, reviewed production controls, completed recovery exercise, and institution-used permissioned oracle evidence |

If any gate fails, retain the evidence and narrow the product to the workflow that remains useful. Do not infer willingness to pay from interest, simulate external participation, or count synthetic results toward a gate.

## North-star measurement

For every material draw and waiver review in scope, measure whether a blinded second officer reproduces the rack-level call, dollar exposure, required action, and key source citations before the deadline. Include incomplete packets in the denominator. Track elapsed time, analyst hours, false holds, missed exceptions, funding-condition changes, borrower evidence burden, and disagreement severity against the ordinary process. Report sample size and missing observations. Separate engineering checks, internal synthetic runs, partner tabletop results, live shadow decisions, and realized outcomes in every status report.

## Current status and next work

The repository is in prototype hardening. The architecture already spans the lifecycle, but its highest-value proof remains a second officer reproducing a dated draw or waiver record inside a lender's deadline. The breadth of recovery, ABS, and oracle code is useful for deterministic internal replays; it is not evidence that lenders adopted the workflow, that a recovery occurred, or that a market print is representative.

Recent repo work closes a specific evidence-chain gap in ABS cashflows: recovery proceeds, modeled RVI claims, and servicing repayments do not count as cash until receipt evidence is verified; callers cannot directly post arbitrary remittance cash; source receipt manifests are bound into the hash chain; and the offline verifier separates package integrity, signature validity, and trusted-signer status. Production co-signers are now checked against their authenticated principal, requested specialist role, and prior signers. The signed ABS investor-package export now requires settlement/admin, matching its signing behavior and the documented trust boundary. Signed gateway grants scope facility-file, ABS pool, deal-lifecycle, covenant, and recovery-case actions to exact resource IDs. These are limited prototype controls pending institution review; most application resources still use coarse workspace roles. The access journal persists an immutable attempt before production API dispatch and blocks the request if that write fails. Draw evidence, draw reviews, facility openings, draw authorizations, hold plans, opening releases, redecisions, servicing postings, sealed facility files and cosignatures, ABS pool creation and remittance collection, statement imports/dispositions, covenant telemetry/breaches/cures/default escalations, radar telemetry/invoices/critical-path changes, step-in operator/policy changes, collateral re-marks, and recovery triggers, approvals, vault operations, dispositions, and step advances link back to the attempt within their business transaction. ABS pool creation links the pool and each constituent facility; remittance collection links the remittance, pool, and member facilities. Collateral re-marks also require and link the exact source oracle index. A separate outcome event remains best-effort after the response; access outcomes are not fully transactionally coupled to every mutation, so this is not the final institutional audit trail.

At commit `439c005`, the ABS investor-package access test was corrected to reflect its separate role policy from oracle signed-bundle reads. Its PR workflow completed successfully: both Python suites, TypeScript typecheck, Next.js production build, and Chromium smoke passed. The attempt-journal increment at `9bcb263` also passed all 101 local Python tests and the full PR workflow. The initial request-resource-link increment at `1544b1e` passed all 101 local Python tests and the full PR workflow including browser smoke. The lifecycle extension at `584f2c9` carries the same links through statement and recovery writes; all 101 local Python tests and the full PR workflow passed. At `41e976e`, exact grants covered facility-file and ABS investor-package operations; all 106 local Python tests passed, and PR workflow [47237592332](https://github.com/mehtama1234/gpu-compute-financing-neoclouds-concepts-research/actions/runs/47237592332) completed successfully. The latest increments extend exact resource/action grants to ABS pool reads, verification, remittance collection and export; deal-level draw evidence, draw review, facility opening, statements and covenant actions; case-scoped recovery operations; family/SKU or observation-ID scoped oracle reads and reviews; and deal-scoped underwriting, collateral, exposure, step-in and monitoring routes. Radar reads, writes and WebSocket streams are scoped to the deal, and body-addressed recovery observation recording/settlement and synthetic/recovery oracle publication now enforce grants after resolving their resources. Recovery observation writes normalize missing-grant and missing-resource outcomes to not-found, limiting ID-existence disclosure. The body-addressed risk-transfer quote now requires a deal-scoped read grant and applies the same not-found behavior. ABS pool creation now requires a grant for every constituent deal and for every deal disclosed in related contagion alerts, preventing an unauthorized loan or counterparty from entering the package. Global and per-deal exposure graph reads now require grants for every facility they disclose, and deal listing requires a grant for every returned record. Cross-facility asset-pledge conflicts disclose the other facility ID only with its `read_deal` grant. Covenant default escalation checks pool-read grants before creating recovery records, because its waterfall includes ABS tranche impacts. ABS pool collection and portfolio stress reads require exact grants for every underlying pool, deal, and oracle index used. Facility IDs and recovery-case IDs remain distinct in the grant map. Route-to-grant mappings, wrong actions, wrong resources, missing grants, and role denials are exercised. At `fecb309`, the full local suite passed 171 tests. The subsequent exact-grant increments through `2fd337a` passed full PR workflow [47244343912](https://github.com/mehtama1234/gpu-compute-financing-neoclouds-concepts-research/actions/runs/47244343912) on `2fd337a`, including Python suites, TypeScript typecheck, production build, and Chromium smoke. This validates prototype code behavior; it does not establish institution-reviewed production controls or pilot outcomes. CI verifies prototype behavior; it does not satisfy institution-reviewed production-control evidence.

The `3aa13de` facility lifecycle audit-link increment passed PR workflow [47246587030](https://github.com/mehtama1234/gpu-compute-financing-neoclouds-concepts-research/actions/runs/47246587030). The following ABS pool and remittance audit-link increment is not yet verified. Do not infer institution-reviewed controls or partner evidence from CI.

The next repo-side increment is to complete the route-to-resource authorization inventory and extend exact grants and existence-hiding not-found behavior to remaining resource-resolving endpoints and aggregate operations: enumerate every protected API read, write, stream, download, and export; mark the resource identity and action each requires; then extend exact grants and tests over the remaining body-addressed and facility lifecycle routes. In parallel, preserve claims/assertions/receipts/independently verified facts as separate evidence states and keep cross-database replay coverage. After that, make a single lender decision packet and its servicing/recovery links easy to reproduce end to end. Defer syndication, market expansion, and new telemetry breadth until a named pilot workflow requires them. Keep the institutional gates visible and use only authorized partner records when a real pilot path is available.
