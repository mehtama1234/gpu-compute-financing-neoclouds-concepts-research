# Incident Response, Retention, and Deletion Playbook

## Status

This is a repository-prepared operating procedure for institutional review. It does not declare an incident response team, contractual notification clock, legal retention period, deletion right, or production control acceptance. A deployment must name the owners, escalation paths, applicable legal requirements, time limits, approved evidence store, and backup expiry before this playbook is used. Keep the corresponding production-control gates **OPEN** until those choices and an exercise are reviewed and accepted.

Do not put real incident records, personal data, credentials, private keys, source documents, raw logs, customer identifiers, or provider records in this repository or CI. The template below is for an institution-controlled evidence system; this file contains only procedure and blank fields.

## Roles and activation

Each institution must name these roles and backups before deployment:

| Role | Responsibility |
|---|---|
| Incident lead | Declare severity, coordinate decisions, maintain the timeline and action owners |
| Security/identity owner | Contain sessions and grants, preserve identity and gateway evidence, coordinate key response |
| Database/platform owner | Isolate affected services, preserve database and provider evidence, coordinate recovery |
| Privacy/legal owner | Apply legal hold, data-rights, contractual notice, regulator, and retention requirements |
| Business/control owner | Decide customer impact, credit-workflow suspension, approved fallback, and reopening |
| Independent reviewer | Verify scope, chronology, evidence references, control decisions, and closure findings |

The deploying institution owns activation and external communication. The repository team must not contact lenders, site operators, counterparties, regulators, or customers, and must not transmit incident or customer data unless separately authorized. Escalate possible compromise, unauthorized disclosure, cross-workspace exposure, loss of decision/audit integrity, loss of signing trust, or backup/restore failure using the institution's approved incident channel. The institution determines severity and notification obligations under its own agreements and applicable law; this playbook invents no deadlines.

## Response sequence

### 1. Declare and preserve

Open a restricted incident record with a unique incident ID. Record who declared it, when, affected workspace/environment references, observed symptoms, known time range, and initial severity. Assign the incident lead and reviewer. Preserve provider job references, relevant audit pages, identity gateway/key status, deployment revision, configuration version, database state, backup references, and external service telemetry in the approved evidence store. Record SHA-256 digests and custodian/collection time where the evidence system supports it. Do not copy payloads or secrets into this repository.

Do not restart, roll back, purge, rotate, or destroy affected state before the incident lead and evidence custodian have captured what is needed, unless immediate containment requires it. If containment must precede collection, document the reason, decision maker, exact action, and evidence lost or changed.

### 2. Contain using the authorized control owner

Choose narrowly scoped, reversible containment with the owner of each control. Candidate actions include disabling the affected identity/session, revoking a resource grant, suspending a signing key, blocking an egress/ingress path, isolating a workspace deployment, stopping exports, or suspending credit/recovery actions. Preserve unrelated workspaces and avoid destructive database changes. Do not disable production controls using a repository operator credential or shared account. Record every command/change reference and the before/after state in the approved evidence system.

If a signing key or KMS key is suspected, the authorized key owner controls suspension, replacement, and trust-bundle distribution. Never export private key material into an incident packet. Treat historical signatures and signer authority separately; do not retroactively declare artifacts trusted or untrusted without the institution's key incident decision.

### 3. Scope impact and preserve provenance

Build a timeline from independently retained sources: workspace access attempts, outcomes, request/resource links, identity gateway, database, KMS, backup provider, audit sink, and operator actions. The application's access export is one input only: outcome writes are committed before HTTP acknowledgement, but a failed audit commit or unhandled crash before a response can leave an outcome without an event/status; an audit-write failure returns an indeterminate 503 and the operation may already have committed. In-database immutability does not prove delivery or integrity outside the database. Record the exact query/export window, filters, reviewer, and gaps. Distinguish confirmed facts, operator reports, hypotheses, and synthetic tests. Identify affected workspaces, principals, decisions, files, vault records, exports, and copies without placing sensitive identifiers in this source checkout.

If a decision or ledger value may be affected, mark the impacted workflow as under review in the institution's control process. Do not amend a sealed artifact or overwrite the original decision. Preserve the original, issue a new versioned correction or superseding decision only through the authorized workflow, and link the incident record in the institution-approved evidence system.

### 4. Determine obligations and retention holds

The privacy/legal owner determines data-subject, contractual, lender, regulatory, litigation, and transaction-record obligations. Record applicable retention clocks and any legal hold before cleanup. Notify only the recipients, within the timing, and through the channel determined by the institution. Keep notification evidence and recipient data in the restricted evidence system. The repository does not define a universal retention duration or reporting deadline.

### 5. Recover and validate

Use the approved [Backup and Restore Drill](BACKUP-RESTORE-DRILL.md) when database, volume, or trust material recovery is needed. Restore only to an authorized isolated target. Validate workspace isolation, migration head, identity and KMS dependencies, audit continuity, sealed artifact integrity, and the expected RPO/RTO. The business/control owner decides whether credit, draw, recovery, and settlement actions may resume. Keep the affected workflow suspended until the authorized owner records a decision.

### 6. Remediate and close

Record root cause, contributing controls, affected data/workflows, containment, recovery, notifications, residual risk, owners/due dates, and recurrence checks. The independent reviewer verifies evidence references and open actions. The institution's control owner accepts or rejects closure in its controlled system. Any open issue affecting integrity, isolation, authorized use, or recoverability keeps the control finding open.

## Data inventory and lifecycle decisions

Before production use, the deployment owner must complete an inventory for each actual system and copy. The table below describes implementation surfaces visible in this repository; it is not a complete deployment inventory and assigns no retention durations.

| Data class and repository surface | Sensitivity / integrity characteristic | Required institutional lifecycle decision |
|---|---|---|
| Business and decision records in application tables (deals, facility openings, draw reviews/authorizations, statements, servicing, covenant, recovery, ABS, oracle) | Financial and operational records; several are immutable or signed; related evidence may have external references | Purpose, owner, retention trigger/period, legal hold, correction/supersession, archive, deletion authority, and copy/backup expiry |
| Access attempts, response outcomes, resource links, idempotency reservations, and assertion revocations (`workspace_access_attempts`, `workspace_access_audit`, `workspace_access_resource_links`, `workspace_access_idempotency`, `workspace_assertion_revocations`) | Principal, workspace, route/resource, decision and timestamps; the idempotency table stores a caller-scoped digest and retry guard; revocation rows store assertion digests and approval references. Attempts are pre-dispatch, resource links share covered business transactions, and outcomes commit before response acknowledgement but remain separate from business transactions. | Approved audit retention and export destination, access review, completeness monitoring, hold behavior, archive integrity, and approved end-of-life procedure. Keep each idempotency reservation through the approved client retry and uncertain-write review window; expiring one removes the server-side duplicate-write guard for that key. Define a separate revocation retention trigger that covers assertion validity and required incident/audit review. These tables are append-only in the current database schema, so any approved expiry/deletion design needs a separately reviewed auditable archive or deletion method. |
| Browser retry state (`localStorage` in `apps/web/components/api.ts`) | An opaque idempotency key is kept in the browser profile to reuse after reload; the storage key is a hash of the API path. A pending key can outlive a browser session when the server outcome is uncertain. | Review shared-device/browser-profile access, normal completion and operator-clear behavior, profile retention, backup/sync copies, and a safe expiry policy that does not drop a key while its write is still uncertain. The deployment review must identify who can clear a profile and how unresolved writes are reconciled first. |
| Recovery vault ciphertext and wrapped data keys (`escrow_vault`) | Sensitive operational credentials, encrypted with KMS-backed data keys | Authorized key access, rotation/suspension, incident response, retention trigger, legal hold, crypto-erasure criteria, ciphertext/backup expiry, and release audit |
| Custodian assertion-use rows | Subject and token identifier until expiry; expired rows are purged during later checks | Confirm the implementation cleanup window and whether identity/audit copies require a separate retention period |
| Source manifests, servicing snapshots, uploaded documents, signed files, and reviewer bundles | May contain confidential lender, facility, participant, serial, or transaction evidence; storage may be in DB, local volume, or external systems | Inventory actual bytes and replicas; source rights, data minimization, approved channel, versioning, retention/hold, export restrictions, and secure deletion |
| Screening-list snapshot (`CSL_SNAPSHOT`) and logs/telemetry | External screening reference and operational metadata; production paths may have separate provider retention | Identify each deployment's file/log sink, classification, refresh/retention, restricted access, incident collection, deletion, and backup policy |
| PostgreSQL backups, WAL/PITR, persistent volumes, provider snapshots, and restore copies | Full copies inherit the most restrictive data classification inside them | Workspace isolation, encryption/key custody, access, immutability, backup schedule, recovery point, retention/expiry, legal hold, restore access, deletion, and observed RPO/RTO |
| Signing and identity trust material; application configuration and secret-manager values | Private keys and credentials are secrets; public trust material and revisions needed for offline verification | Secret/key owner, rotation/revocation, independent trust distribution, audit, backup/escrow, incident response, and historical verification support |
| Evidence exported to institutions, counterparties, or external audit sinks | Copies can outlive source records and cross system boundaries | Recipient, purpose, authorization, transport, downstream retention/deletion obligations, receipts, and legal hold propagation |

The application does not currently expose a general retention scheduler or deletion workflow for business or access-audit data. Access audit tables and numerous decision records are database-enforced append-only. Do not bypass those protections with direct `DELETE`, trigger removal, migration edits, or a database administrator script as a workaround. Before production, the institution and system owner must decide how legitimate deletion/retention requirements interact with append-only evidence, legal holds, backups, and signed artifacts. That decision may require a separately reviewed tombstone, archive, subject-key rotation/erasure, or database lifecycle design; none is implied by this playbook.

For review preparation, `computecredit-os/packages/reviewer/retention_disposition.py` validates an opaque-reference-only lifecycle manifest. It requires policy and owner references, a retention trigger, class-level hold decision, an inventory and disposition for every listed copy, and method/verification references for deletion or minimization. Those actions also need dated, distinct approver, operator, and verifier references; verification must follow the disposition and precede the review. Active or pending holds cannot be paired with deletion of an extant copy. The synthetic fixture and checks are run by `make verify-retention-disposition`; they are explicitly synthetic, perform no deletion, and cannot authenticate the referenced policy, inventory, authority, verification, or institutional acceptance. Deployment owners must produce their own manifest through the institution-approved restricted evidence system. Do not copy protected identifiers or evidence into this repository.

The production review packet also bundles the validator's generated `retention-disposition-review.schema.json` and pins its bytes in the packet manifest. This is the supported intake shape for review preparation. The validator's `REVIEW_OPEN` and `DECLARED_*_REQUIRES_EXTERNAL_VALIDATION` statuses distinguish an open review from an unverified declaration; even an institutional declaration is not accepted by this tool as authenticated proof.

The manifest must account for each repository-known domain: business/decision records, access audit, recovery vault, custodian assertion use, source manifests/uploads, screening snapshots/telemetry, database backups/WAL, signing/identity material, and external evidence exports. A domain reported not present or out of scope must have a supporting inventory reference and no listed copies. Additional deployment-specific domains may be added. This catches omissions against the repository's known surface; it cannot establish that an institution's external systems inventory is complete.

`make verify-retention-inventory` also checks that every SQLAlchemy ORM table and every raw `CREATE TABLE` statement in repository migrations has an explicit lifecycle-domain mapping. An unmapped, stale, or invalid mapping fails the check. It currently covers the 43 ORM tables and one migration-created signing co-signature table. It is a repository drift check; provider storage, logs, backups, deployed extensions, and external systems still require an authorized deployment inventory.

`make verify-runtime-surfaces` reports the recognized application boundaries outside the ORM table list: the file-backed development SQLite default, parsed uploads whose extracted content is stored in the database, the configured local screening-list snapshot fetched from the government feed, AWS KMS for attestation/vault operations, and response-body spooling plus audit-failure logs. The generated control packet carries a digest-pinned JSON report. This source-callsite check cannot see the actual `CSL_SNAPSHOT` path, container temp directory, log sink, KMS account/CloudTrail retention, database backups, or downstream copies. Those must be inventoried and reviewed for the actual deployment.

The reference manifest now links every repository-known lifecycle domain to one or more source inventory surface IDs. `make verify-retention-disposition` rejects missing or mismatched links, and a drift test compares the allowlist with the surface/domain map. Database backup/WAL and recipient export links describe lifecycle relationships of known database and response/export paths; they do not identify an actual provider copy, configured destination, or retention control. The manifest report preserves these links for deployment review. Deployment-specific domains must use opaque restricted-evidence references rather than placing resource identifiers in this repository.

Use the blank [Runtime Data Surface Deployment Review](RUNTIME-DATA-SURFACE-REVIEW.md) with the source-derived inventory to record actual resources and every primary, temporary, backup, log, KMS, export, and recipient copy in the institution's restricted evidence system. It identifies the operator questions but supplies no deployment values and remains a review-preparation aid.

The production packet also includes `runtime-data-surface-deployment-review.schema.json`. Its validator and synthetic fixture run with `make verify-runtime-deployment-review`. It requires an explicit present/not-present/out-of-scope decision for every domain on every known runtime surface and every deployment-specific provider/recipient surface. Present domains link to declared copies, and absent or excluded domains require dated scope evidence. This machine check can catch omissions and inconsistent declarations inside a submitted manifest; it cannot prove the inventory itself is complete or authenticate an institution's references.

`make verify-runtime-retention-bundle` joins that runtime inventory to the retention/disposition manifest. It checks exact per-domain inventory-reference coverage, aligned absent/out-of-scope evidence, deployment-specific surface references, hold decisions and references, review dates, and shared institution/deployment/review identity. This is a consistency check over declarations, not source authentication, provider inspection, or institutional acceptance.

## Retention and deletion procedure

For each record class, use an institution-approved policy that specifies the start event, duration, legal basis/owner, legal hold handling, backup expiry, and approved deletion method. A requested deletion is not sufficient authority by itself. The authorized data owner and privacy/legal owner confirm identity, scope, related copies, contractual or regulatory preservation duties, and any hold before action.

For each approved deletion:

1. Create a restricted request record with authority, scope, requester, approver, affected record/copy references, retention policy, and hold result.
2. Map all locations: primary database, WAL/PITR, snapshots, persistent volumes, exports, local caches, logs, screening files, object storage, KMS dependencies, recipients, and offline evidence copies.
3. Decide whether source data must be deleted, minimized, pseudonymized, retained under hold, or kept as a non-sensitive audit reference. A digest can remain identifying or sensitive and must not automatically be treated as anonymous.
4. Execute only the approved method through the responsible system owner. Database-enforced immutable records remain protected unless a separately reviewed design explicitly defines a lawful, auditable archive/deletion mechanism.
5. Apply deletion/hold decisions to replicas and downstream recipients as required. Document when backup retention makes immediate physical deletion impossible and how expiry/crypto-erasure is enforced and evidenced.
6. Verify the requested scope is no longer accessible by authorized queries and applications, verify any exception/hold is bounded and owned, and preserve only the minimal deletion record required by policy.
7. Record completion time, operator, reviewer, method, affected copies, verification evidence reference, residual copies/expiry, and any exceptions in the approved evidence system.

Do not infer deletion from an API response, row count, revoked credential, expired token, KMS key rotation, or removal of one database row. Do not claim deletion from backups until the backup provider and downstream copy owners verify expiry or approved cryptographic erasure.

## Exercise and evidence record

Run a tabletop that includes the named institution incident lead, identity/key owner, database/platform owner, privacy/legal owner, business/control owner, and independent reviewer. Include at least: compromised operator credential; suspected cross-workspace access; missing or failed access-audit outcome; compromised signing key; unauthorized export/source-rights concern; database corruption/restore; retention expiry during legal hold; and a deletion request that intersects with immutable decision and backup records.

For each scenario, record detection, first decision, containment owner, evidence preserved, notification decision/authority, system recovery, retention/hold decision, cleanup, elapsed times, open blocker owner, and participant review. A tabletop validates discussion and handoffs only; it does not prove live technical controls or institutional acceptance.

| Exercise field | Value or opaque evidence reference |
|---|---|
| Incident/tabletop ID and date | |
| Workspace/environment scope | |
| Named lead, operators, owners, observer, and reviewer | |
| Scenario and data classes | |
| Approved response/notification/retention policy references | |
| Timeline and containment decisions | |
| Evidence store references and collection hashes | |
| Legal hold and deletion/backup-copy decisions | |
| Restore, integrity, and access-control outcomes | |
| Findings, owners, due dates, and retest evidence | |
| Institution control-owner decision, date, and acceptance reference | |

Store the completed exercise and incident records only in the institution's approved restricted system. Keep blank template fields blank until an authorized operator supplies dated evidence and a reviewer accepts it.
