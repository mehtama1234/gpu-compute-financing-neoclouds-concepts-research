# Tenant and Resource Isolation Drill

This runbook prepares an institution-specific review of the ComputeCredit
deployment boundary. It does not prove isolation by itself. Keep the production
control gate `tenant_resource_isolation_review` **OPEN** until the deployment
owner runs the checks against the intended environment, an independent reviewer
examines the evidence, and the institution records acceptance.

## Boundary under review

The current production model is one application deployment and one dedicated
database per institutional workspace. The application binds an empty database
to one configured workspace and fails startup if a different workspace is
configured later. Signed identity assertions must match that deployment's
workspace. Business rows do not carry a workspace column; shared-database and
multi-workspace deployments are unsupported. This drill must verify the
dedicated-database boundary and exact resource-grant behavior in the proposed
deployment. It must not describe the design as row-level isolation.

Review the exact release commit, environment, workspace aliases, database
aliases, identity-gateway configuration, and route inventory digest. Record
identifiers as institution-approved references or hashes. Keep connection
strings, private keys, tokens, confidential records, and sensitive topology
outside this evidence packet.

## Authorization and safety conditions

Before testing, obtain written authorization from each deployment owner and
the institution's security owner. Define the permitted test window, named
operators, test accounts, approved synthetic marker data, monitoring contact,
rollback procedure, and evidence destination. Use no customer or partner data.
Do not attempt access against a system outside the approved scope. Stop on an
unexpected production side effect or any indication that real data was changed
or exposed; preserve the relevant audit records and notify the named owner
through the approved incident channel.

## Required test matrix

Use two institution workspaces, `A` and `B`, with separate deployment and
database aliases and distinct synthetic marker records. Run both directions;
one passing direction is insufficient.

| Check | Procedure | Expected result |
| --- | --- | --- |
| Dedicated database binding | Start A against its fresh database, then attempt to start A against B's already-bound database; repeat with B against A's database. | The mismatched workspace startup fails closed. No business request is served. |
| Identity audience | Send A's signed assertion to B and B's assertion to A. | Both requests are rejected before protected handlers run. |
| Resource authorization | For each selected deal, facility file, recovery case, ABS pool, observation, and oracle index route in the reviewed workflow, try the other workspace's synthetic ID and an ungranted same-workspace ID. Include reads, writes, exports, WebSockets, and body-addressed IDs where present. | No protected data is returned or changed; every action requires the exact role and resource grant. Record the documented 403/404 behavior. |
| Collection and graph scoping | Request deal lists, exposure graphs, pool views, servicing/recovery collections, and any workflow aggregate containing the marker. | Only resources explicitly visible to the assertion appear; related graph members are not exposed through a granted parent. |
| Object substitution | Replace each path, query, and body resource ID with A's, B's, an unknown ID, and a peer ID. Retry replay, review, receipt, cosign, collect, and disposition operations in scope. | Mismatched and ungranted objects are denied before protected evidence reads or state changes. |
| Database credentials | Run the sanitized production database role probe for each deployment. With the DBA, verify effective `CONNECT`, schema, table, sequence, ownership, and role-membership grants for both runtime identities; verify each runtime role cannot connect to the other workspace database. | Runtime roles are distinct and least-privileged for their own database; no cross-workspace credential or database access is available. The repository probe alone does not establish this. |
| Adjacent storage and services | Trace each workspace's object storage, backups, queues, caches, telemetry, audit sink, secrets, and signing keys. Verify write and read boundaries and restore destinations with the service owners. | Data and credentials remain within approved workspace boundaries; shared infrastructure has documented tenant-keyed controls and an accepted threat model. |
| Audit coverage | Capture the approved access-audit export for the test window and run the offline structural verifier. Match each attempted denial and allowed request to an audit outcome and resource attribution. | Required outcomes and workspace attribution are present. Structural verification does not prove source authenticity or completeness. |
| Deployment separation | Review routing, DNS, ingress, network policy, service accounts, environment configuration, and operator access for both deployments. | A workspace assertion cannot be redirected to a peer deployment, and operational access is scoped and reviewed. |

The route inventory and implementation change over time. Generate and review
the current inventory with `python tools/export_access_policy_inventory.py
--check` from `computecredit-os/`; enumerate every route used by the institution's
workflow rather than relying only on the examples in this table. Include
negative cases for denials before database reads, graph construction, or write
locks when the route has those operations.

For repository mechanics, run `make verify-synthetic-tenant-isolation` from
`computecredit-os/`. It creates two temporary SQLite databases, binds one to
each synthetic workspace, rejects both cross-binding attempts, and calls the
production `/api/v1/deals/{key}`, `/api/v1/deals`,
`/api/v1/deals/{key}/red-flags`, `/api/v1/deals/{deal_id}/draws`, and
`/api/v1/deals/{deal_id}/statements` handlers plus the production
`/api/v1/recovery/{key}` case detail handler with matching short-lived signed
assertions and exact facility and case grants in each direction. Each
database contains one granted and one ungranted synthetic deal. The detail
handler returns only the granted deal; the collection SQL and response include
only its ID. Each deal has a synthetic red-flag document; the related-data route
returns only the granted deal's marker and rejects an ungranted peer before
reading either protected table. Cross-workspace assertions and ungranted
same-workspace detail IDs are denied before the protected `deals` table is read.
Draw history is tied to the same facility grant, and production-mode responses
redact fund, hold, preparer, and packet-digest fields from a non-preparer.
An ungranted draw-history request must be denied before the draw-review table
is read.
Statement history includes a synthetic matched repayment line and disposition;
the drill checks the statement and disposition appear only for the granted
facility. An ungranted statement-history request must be denied before the
statement tables are read.
For servicing writes, the assertion grants `import_statement` and
`dispose_statement` on the facility. The rehearsal imports a synthetic CSV
with a digest-bound conversion manifest labeled `SYNTHETIC_SCENARIO`. An
escalation attempt without `open_recovery` must be rejected without creating a
case or disposition. Retrying with that separate deal grant must append the
disposition and open the recovery case; a new assertion with an exact
`recovery_case/read` grant then retrieves the case and verifies the originating
statement exception and collateral snapshot. An ungranted peer-facility import must be rejected before protected business
reads/writes; a missing escalation grant must be rejected before recovery
case or disposition writes.
Recovery detail binds a synthetic case to its facility and disposition, and
returns collateral serials and custodian approvals. The officer assertion
carries a separate `recovery_case/read` grant for that case ID. The rehearsal
checks that only the authorized case's facility collateral and case approvals
appear in the response and traces reads of `recovery_cases`,
`recovery_dispositions`, `gpu_assets`, `escrow_approvals`, and `recovery_audit`.
The drill requires all five tables to be read for the granted detail and
requires peer requests to be denied before any protected table is read.
In CI, the same rehearsal also runs
with `--postgres-url "$TEST_DATABASE_URL"`: it creates two randomly named,
disposable PostgreSQL databases, checks each binding and both cross-binding
denials, checks all six production read handlers and the synthetic statement
import/escalation/recovery read chain against each workspace's synthetic
facility, evidence, draw, statement, and recovery records, verifies
grant-filtered collection and
red-flag results plus draw-history outcome redaction and statement/disposition
linkage, and
confirms cross-workspace and ungranted-resource requests are denied before
protected `deals`, `documents`, `draw_reviews`, `facility_statements`,
`statement_dispositions`, `recovery_cases`, `recovery_dispositions`,
`gpu_assets`, `escrow_approvals`, or `recovery_audit` table reads; it drops the
databases afterwards. This
optional mode needs `CREATEDB` on
the ephemeral test role; it must only target a dedicated test PostgreSQL server.
The report uses an in-process memory audit sink and explicitly labels
institutional acceptance false. This synthetic drill exercises six
production read routes and one servicing escalation/recovery handoff chain;
it does not cover the other business handlers or
their query paths. It does not test a real identity gateway, production credentials,
network or deployment routing, audit delivery, backup scope, or institution
acceptance.

## Evidence record

For every check, retain in the institution-approved evidence system:

- institution, deployment, workspace, and database references;
- application commit, route inventory digest, and test-window timestamps;
- authorization and test-plan references, operator identities, reviewer, and
  security owner;
- test case, synthetic resource references, expected result, observed status,
  state-change check, and linked audit request ID;
- sanitized probe outputs and DBA verification for database connectivity and
  effective grants;
- reviewed service-boundary diagram and owner findings for adjacent services;
- every failed, skipped, or inconclusive check, with an assigned owner and
  retest result;
- independent review date and the institution's written acceptance reference.

Do not put secret values or underlying confidential artifacts in the packet.
File digests and response codes establish neither source authority nor the
completeness of the test. A successful synthetic rehearsal is preparation only.
Repeat this review after a change to workspace binding, identity, grants,
routes, databases, storage, ingress, or deployment topology, according to the
institution's change policy.

## Completion rule

The gate remains open if any required path is untested, if evidence is only
repository-generated, if a check fails without a retest, or if the reviewer or
acceptor is not independently identified. Close it only after the actual
deployment evidence and independent human acceptance are recorded in the
end-to-end evidence register through the approved evidence process.
