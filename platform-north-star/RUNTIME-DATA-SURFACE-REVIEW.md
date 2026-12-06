# Runtime Data Surface Deployment Review

## Status and handling

This is a blank deployment-specific review worksheet for an institution and its deployment owners. The repository-derived inventory identifies source-code call sites only; it does not say which resources are deployed, where they run, which replicas exist, or which providers retain copies. Keep this worksheet blank in the repository. Complete it in the institution's approved restricted evidence system using opaque references, not credentials, customer names, source records, key material, raw logs, or provider URLs.

The production-control gate `retention_deletion_review` remains **OPEN** until named owners inventory the actual deployment copies, resolve retention and hold requirements, exercise approved disposal or expiry verification, and obtain independent/institutional acceptance. A source marker, static packet hash, repository rehearsal, or filled declaration does not authenticate deployment settings or close the gate.

## Code-derived surfaces to reconcile with the deployment

Use `runtime-data-surface-inventory.json` in the generated control packet to identify the current source locations and known data domains. For every row, record whether it is deployed, not deployed, or out of scope, with a dated supporting reference. If deployed, list each primary, temporary, backup, replica, log, KMS, export, and recipient copy separately.

The packet now includes `runtime-data-surface-deployment-review.schema.json`, a strict JSON intake shape for these determinations. It requires every source surface, each mapped lifecycle domain, and each declared deployment-specific provider/recipient surface to be inventoried. Mark each domain present, not present, or out of scope; present domains must link to at least one copy, while absent/out-of-scope domains need dated supporting evidence and cannot link to a copy. The surface's deployed/not-deployed/out-of-scope status must agree with its domain findings. Each copy carries opaque references for its inventory, owner, access boundary, purpose, retention policy and trigger, lifecycle procedure, hold status, and next review date. Use the synthetic example at `computecredit-os/fixtures/synthetic-runtime-data-surface-deployment-review.json` and run `make verify-runtime-deployment-review` from `computecredit-os` to rehearse validation. Keep institution-specific files in the approved restricted evidence system, not in this repository.

Run `make verify-runtime-retention-bundle` with the deployment manifest and its retention/disposition manifest to verify that every present domain's inventory references match exactly, absent/out-of-scope evidence links across both files, deployment-specific surface references agree, legal holds match, and retain/hold review dates match. Both manifests must identify the same institution, deployment, review date, evidence kind, and decision. This cross-check catches mismatched declarations but does not authenticate either source or prove completeness.

| Source surface | Repository-observed behavior | Deployment owner must identify |
| --- | --- | --- |
| Application database | PostgreSQL is required by production preflight. Local development defaults to file-backed SQLite. Business, decision, access, and vault tables are mapped by the repository inventory. | Actual database/service and region references; workspace boundary; runtime and migration identities; primary, replica, WAL/PITR, snapshots, backup schedules and expiry; restore destinations; log and audit sinks. |
| Uploaded document ingest | The route reads up to 4 MB into process memory, parses the source, and persists digest, extracted text, and findings. It does not persist the original uploaded byte stream. | Browser/API gateway/body buffers; worker and crash-dump copies; database copies of extracted text/findings; source-transfer rights; access scope; retention, hold, correction, deletion, backup expiry, and verification evidence. |
| Screening snapshot/feed | The refresh command fetches the government feed and atomically writes the configured `CSL_SNAPSHOT` file. Checks require a nonempty snapshot no older than 24 hours. | Actual path, volume, file owner/mode, scheduler identity, source/update evidence, previous snapshot copies, host/container backup behavior, access/logging, expiry, and cleanup evidence. |
| AWS KMS | KMS signs attestation records and wraps/unlocks recovery-vault data keys. Recovery ciphertext and wrapped keys are stored in the application database. | Account and region references; workload identity and role policy; key owners and grants; key lifecycle, rotation, disable/deletion and compromise handling; CloudTrail destinations, access, retention, and backup/restore dependencies. Never put key IDs or secrets here; point to the restricted evidence record. |
| Access response spool and logging | API responses are buffered and may spill to the host temporary filesystem. The middleware closes the spool after request completion and logs audit persistence failures with a request ID and exception trace. | Actual temp directory, storage medium, permissions, crash/restart cleanup, host/container lifecycle, log provider and destination, captured fields, redaction, access review, retention, backup copies, and deletion/expiry verification. |
| Browser idempotency storage | The web client keeps the opaque idempotency key in `localStorage`, indexed by a hash of the API path, so uncertain writes can be retried with the same key after reload. Normal completion or an explicit operator clear removes it. | Browser profile/shared-device access, profile sync or backup, retention and expiry behavior, key clearance after an unresolved write is reconciled, and institution approval of the client retry window. A generic TTL could discard the duplicate-write guard before reconciliation, so an expiry policy must be reviewed with the write-status workflow. |
| Provider-managed and recipient copies | These copies are not knowable from application source alone. | Database snapshots/WAL, cloud audit logs, container/platform logs, evidence exports, operator workstations, recipient systems, offline reviewer bundles, replicas and downstream backups. Assign an owner and evidence reference for each. |

## Per-copy register

Create one row per actual copy in the institution-controlled evidence system. Do not use one row to combine a primary database, snapshot, audit log, KMS record, and recipient export. When a copy does not exist, record the scope determination and its supporting evidence.

| Field | Required value or opaque evidence reference |
| --- | --- |
| Inventory ID, surface, and data domains | |
| Deployment, provider/service, account, region, and resource reference | |
| Copy type and system/data owner | |
| Classification and access boundary | |
| Approved purpose, source rights, retention policy, and start trigger | |
| Retention period/expiry rule, legal hold behavior, and review date | |
| Backup, replica, WAL/PITR, log, export, recipient, and downstream-copy links | |
| Deletion/minimization method and authorized approver/operator | |
| Post-action verifier and dated evidence; residual copies or exceptions | |
| Access review, audit destination, and incident/restore dependency | |
| Preparer, independent reviewer, findings, decision, and acceptance reference | |

## Review completion criteria

1. Reconcile all nine repository-known lifecycle domains in the reference-only [retention/disposition manifest](../computecredit-os/fixtures/synthetic-retention-disposition-review.json) and add deployment-specific domains.
2. Reconcile each source-code surface above with the actual service configuration and every managed copy. Identify resources outside the application repository, including provider logs, backup services, KMS, temporary storage, and recipients.
3. Record institution-approved retention triggers, durations, legal basis, holds, backup expiry, approved disposal methods, and reviewer authority. Do not infer or adopt a duration from the synthetic fixture.
4. Exercise the approved hold/deletion/expiry procedure in a safe authorized environment, with distinct approver, operator, and verifier; retain evidence and bounded exceptions in the restricted system.
5. Record the named institution control owner's written decision and independent review after all prerequisite actions and evidence. Until then, keep the gate open.

The validator reports a declared inventory and review decision only. It does not prove copy completeness, authenticate the references, inspect the actual deployment, execute deletion, or represent institutional acceptance. Synthetic work cannot declare acceptance; institutional declarations still require external validation.
