# ComputeCredit OS — Institutional Compute Finance Clearinghouse

## Purpose

Build the trusted operating record that lets an institutional lender follow the same compute facility, contract, rack, and dollar from underwriting through draw, servicing, intervention, and recovery. The first product is not a market index: it is a credit decision another officer can reproduce from dated evidence before a funding deadline. The long-range ambition is a permissioned clearing layer for financing and valuing compute infrastructure, earned through reliable workflow use and independently reviewable outcomes.

This charter is the execution reference for the active end-to-end goal. It combines the product thesis, repository review, implementation order, evidence gates, and conditions for calling the mission complete. The current repo and strategy references are [North Star Vision](NORTH-STAR-VISION.md), [Evidence-Gated Roadmap](BUILD-ROADMAP-AND-MOATS.md), [Product Suite Architecture](PRODUCT-SUITE-ARCHITECTURE.md), [System Design](FULL-STACK-SYSTEM-DESIGN.md), [Production Access and Signing Controls](PRODUCTION-ACCESS-AND-SIGNING-CONTROLS.md), and [Lender Pilot and Recovery Tabletop](LENDER-PILOT-AND-RECOVERY-TABLETOP.md).

## Repository review

The repository combines a substantial research and deterministic simulation base with a prototype application in `computecredit-os/`. The application has code paths for deal underwriting, document evidence, rack-level draw decisions, servicing/reconciliation, collateral and stress scenarios, covenant monitoring, recovery, ABS cashflows, signing ceremonies, and oracle bundles with offline verification. The frontend exposes several credit and institutional workbenches. Python, TypeScript, build, browser smoke, SQLite, and PostgreSQL checks provide useful engineering feedback.

That breadth is not yet institutional proof. Tests and seed records are synthetic. The repo does not demonstrate lender adoption, a live servicing connection, independently observed recoveries, permission to retain or aggregate sale data, an institution-reviewed production deployment, or a paid/repeated workflow. Some strategic documents describe ambitious market plumbing and numerical outcomes more confidently than the present evidence warrants. Treat those outcomes as scenario assumptions unless the underlying source and applicable permissions are identified. The evidence-gated roadmap and this charter govern prioritization and claims.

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

Recent repo work closes a specific evidence-chain gap in ABS cashflows: recovery proceeds, modeled RVI claims, and servicing repayments do not count as cash until receipt evidence is verified; callers cannot directly post arbitrary remittance cash; source receipt manifests are bound into the hash chain; and the offline verifier separates package integrity, signature validity, and trusted-signer status. Production co-signers are now checked against their authenticated principal, requested specialist role, and prior signers. The signed ABS investor-package export now requires settlement/admin, matching its signing behavior and the documented trust boundary. Signed gateway grants now scope facility-file list/seal/read/cosign and ABS investor-package export/cosign to exact deal, file, or pool IDs. These are limited prototype controls pending institution review; most application resources still use coarse workspace roles. The access journal persists an immutable attempt before production API dispatch and blocks the request if that write fails. Draw evidence, draw reviews, servicing postings, statement imports/dispositions, and recovery triggers, approvals, vault operations, dispositions, and step advances link back to the attempt within their business transaction. A separate outcome event remains best-effort after the response; access outcomes are not fully transactionally coupled to every mutation, so this is not the final institutional audit trail.

At commit `439c005`, the ABS investor-package access test was corrected to reflect its separate role policy from oracle signed-bundle reads. Its PR workflow completed successfully: both Python suites, TypeScript typecheck, Next.js production build, and Chromium smoke passed. The attempt-journal increment at `9bcb263` also passed all 101 local Python tests and the full PR workflow. The initial request-resource-link increment at `1544b1e` passed all 101 local Python tests and the full PR workflow including browser smoke. The lifecycle extension at `584f2c9` carries the same links through statement and recovery writes; all 101 local Python tests and the full PR workflow passed. The exact resource-grant increment passes all 104 local Python tests, including malformed-token, wrong-resource and wrong-action denials; its PR workflow remains pending. CI verifies prototype behavior; it does not satisfy institution-reviewed production-control evidence.

The next repo-side priorities are: (1) make one complete lender decision packet and its servicing/recovery links easy to reproduce end to end; (2) close production identity gaps with resource-scoped grants, tenant-bound query enforcement, revocation behavior, and an institution-reviewed audit delivery design; (3) preserve an evidence-level distinction between claims, assertions, receipts, and independently validated facts in every cash path; and (4) continue verifier and database-parity coverage without using synthetic fixtures as external evidence. Defer syndication, market expansion, and new telemetry breadth until a named pilot workflow requires them. Keep the institutional gates visible and use only authorized partner records when a real pilot path is available.
