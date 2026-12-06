# ComputeCredit Backup and Restore Drill

## Status and scope

This is a repository-prepared procedure for one dedicated workspace deployment. It is not evidence that a backup exists, that a restore succeeded, or that an institution accepted the control. Keep the production-control `backup_restore` gate **OPEN** until the actual deployment owner completes the drill, a second reviewer checks the evidence, and the institution accepts the result.

The current deployment can depend on more than PostgreSQL. Inventory and protect, at minimum:

- the workspace database and its point-in-time recovery/WAL chain;
- `/var/lib/computecredit` and any other persistent application or screening data volume;
- identity gateway configuration and the public-key set needed to validate assertions;
- KMS key identifiers, policies, and availability needed to access wrapped recovery material;
- signing-key custody and public trust material required for historical offline verification;
- external audit exports, if configured, and deployment configuration needed to identify the exact code and migration revision.

Do not put connection strings, passwords, private keys, personal data, source documents, or confidential provider records in this repository, this form, CI logs, or unapproved evidence channels. Store sensitive evidence at the institution-approved location and reference it by an opaque record identifier here.

## Entry criteria

The deployment owner and institution control owner must complete these decisions before the drill:

| Required decision | Recorded value or evidence reference |
|---|---|
| Workspace and environment under test | |
| Data owner and approval for backup access and restore copy | |
| Approved restore target account, region, network, and isolated workspace | |
| Named drill lead, database operator, application operator, observer, and independent reviewer | |
| Required recovery point objective (RPO) and recovery time objective (RTO) | |
| Backup schedule, retention, encryption key, immutability, and access policy | |
| Exact restore point/time and permitted data scope | |
| Runbook, escalation contact, rollback/abort conditions, and maintenance window | |
| Approved cleanup and deletion method for the restored copy | |

If authorization, scope, target isolation, RPO/RTO, or cleanup cannot be established, do not export or restore production data. Record the gap as an open blocker and use an approved synthetic deployment to rehearse mechanics; label that result synthetic and do not use it to close the institution gate.

## Drill procedure

### 1. Freeze the drill record

Create an institution-controlled change/drill record. Record the application revision, migration head, workspace/environment reference, start time, operators, reviewer, expected RPO/RTO, backup policy revision, and approved evidence location. Record references and identifiers only; do not copy confidential payloads into the record.

### 2. Verify backup coverage and isolation

The backup operator records evidence that the selected recovery point covers the database and every persistent dependency in the inventory above. Verify encryption at rest, key ownership and availability, access restrictions, retention lock/expiry, and separation from other workspace backups. Record backup age and the latest recoverable point. A backup job success alert alone is insufficient.

### 3. Restore to a disposable isolated target

Provision a new database and storage target in the approved isolated account/network. Give it a unique drill identifier and deny application traffic from production. Do not point the production deployment at the target. Restore the approved point-in-time snapshot and matching persistent volumes or provider objects. Keep production untouched. Capture operator commands or provider job references in the approved evidence system, with secrets redacted.

### 4. Validate application and evidence integrity

Record the following checks and their raw evidence references:

- restore job completed without errors, and actual restore time was recorded;
- restored database is at the expected Alembic head and `/health/ready` succeeds from the isolated application;
- workspace binding matches the isolated drill deployment and cannot be rebound to another workspace;
- representative record counts and referential-integrity checks match the pre-agreed tolerances without exposing row contents;
- audit attempt, outcome, and resource-link continuity is present for the selected time window, and the external audit sink is available if configured;
- selected sealed files, lifecycle dossier, and public trust bundle pass offline integrity/signature verification using independently retained trust material;
- KMS-backed data can be decrypted only by the isolated restore identity under the approved policy; signing operations do not require exporting private keys;
- identity outage and dependency failure behavior remains fail-closed, and no restored credentials can authenticate to production;
- any external object or volume checksums match their separately retained manifests.

An integrity check proves only the tested bytes/relations and trust inputs. It does not establish source authority, cash settlement, operator authorization, complete data coverage, or institutional acceptance.

### 5. Measure and review

Record the backup recovery point timestamp, measured data gap (RPO), time from declared restore start to each validation milestone, total restore time (RTO), failed checks, deviations, and any manual steps. The observer compares actual results with the entry criteria. The independent reviewer verifies evidence references, scope, timestamps, redaction, and that the target remained isolated.

Any missed RPO/RTO, missing data dependency, broken trust chain, unexplained audit gap, production connectivity, or unverified cleanup is a failed drill. Assign an owner and due date; repeat the affected drill after remediation. Do not convert an unresolved finding to accepted through a narrative exception in this repository.

### 6. Clean up and close the evidence record

The deployment owner removes the restored database, volumes, snapshots/copies, temporary credentials, and temporary access using the institution-approved deletion or cryptographic-erasure procedure. Record completion references and verify that the target is no longer reachable. Preserve only the approved drill report and necessary audit evidence under the institution's retention policy.

The independent reviewer and institution control owner record their decision, date, scope, findings, and acceptance reference in the institution's controlled evidence system. The north-star ledger can then link to that accepted record; this repository form itself is not an acceptance record.

## Drill record template

Use a copy in the approved evidence system. Blank fields are intentionally not evidence.

| Field | Value or opaque evidence reference |
|---|---|
| Drill record ID / workspace reference | |
| Classification and data owner approval reference | |
| Application revision / migration head | |
| Backup policy revision / backup reference | |
| Covered resources and excluded resources | |
| Approved recovery point / backup timestamp | |
| RPO target / measured RPO / result | |
| RTO target / measured RTO / result | |
| Isolated target account, region, and unique drill ID | |
| Database, volume, KMS, identity, audit, and trust-material checks | |
| Start, restore completion, validation completion, cleanup timestamps | |
| Deviations and findings with owner and due date | |
| Data cleanup / deletion evidence reference | |
| Drill lead / operator / observer references | |
| Independent reviewer / review date / findings | |
| Institution control owner / acceptance decision and date | |
| Evidence retention location and retention expiry | |

## Repository-side rehearsal boundary

The repository can check migrations, runtime database grants, synthetic lifecycle archives, and offline signatures in CI. Those checks are useful rehearsal evidence only. CI has no production backup credentials and must never receive a production dump. A synthetic restore can validate mechanics but cannot close backup coverage, deployed isolation, measured RPO/RTO, deletion, or institution acceptance.

Run `make verify-synthetic-restore` from the application directory for the isolated repository rehearsal. It migrates an empty temporary SQLite database to the current Alembic head, binds a synthetic workspace, seeds one synthetic facility, makes a SQLite online backup, restores it to a separate temporary database, and compares migration revision, table counts, integrity, foreign keys, and workspace binding. It copies the Stage 0 v3 lifecycle dossier and pinned replay digest to a temporary evidence directory, checks the file manifest after restore, and runs the offline dossier verifier against the restored copy. All temporary databases and evidence copies are removed automatically. The JSON report labels the run `SYNTHETIC_ONLY`, reports production RPO/RTO as `NOT_MEASURED`, and sets institutional acceptance to false. This rehearses local mechanics; it does not verify PostgreSQL/PITR, production backup coverage, encrypted volume restoration, KMS/identity/audit availability, or an institution's isolated restore process.
