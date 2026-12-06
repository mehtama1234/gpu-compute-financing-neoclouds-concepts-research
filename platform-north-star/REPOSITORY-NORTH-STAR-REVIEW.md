# ComputeCredit OS repository review and persistent plan

**Reviewed:** December 6, 2026
**Repository:** `gpu-compute-financing-neoclouds-concepts-research`  
**Working branch:** `feat/institutional-workflow-verification`  
**Evidence boundary:** Repository code, tests, fixtures, architecture documents, and recorded CI only. No partner data or institutional outcome was available for this review.

## North star

Build a lender's decision record that carries the same facility, order, rack, evidence, and dollars from underwriting through draw, servicing, intervention, and recovery. A second officer should be able to reconstruct what was known at the decision date, reproduce the rack calls and exposure, and see what happened to the funded amount. Only after that workflow earns institutional trust should permissioned recovery observations become a clearinghouse signal.

The product is complete only after repeat institutional use or payment, institution-reviewed production controls, a completed partner recovery exercise, and institution-used permissioned oracle evidence that can be verified offline. Green CI and synthetic scenarios are engineering evidence, not substitutes for those gates.

## Repository assessment

The codebase is a broad, unusually connected prototype rather than a narrow demo. The main implemented surfaces include:

| Pilot stage | Repository surface | What repository evidence establishes |
| --- | --- | --- |
| Underwrite and draw | `computecredit-os/apps/api/deals.py`, `draws.py`, `holds.py`, `facility.py`, policy packages, facility files | Deterministic decisions, hold/release records, source links, signed snapshots, and independent replay mechanics are exercised by repository tests and CI. They do not authenticate a lender's source documents or establish reviewer independence. |
| Service and reconcile | `servicing.py`, `reconciliation.py`, `packages/servicing/`, fixture feeds | Append-only postings, statement comparison, declared row mappings, status dispositions, and offline byte checks are implemented. Receipt/source claims remain unverified without authorized source and settlement evidence. |
| Intervene and recover | `radar.py`, `covenant_breach.py`, `recovery.py`, `step_in_readiness.py`, recovery tabletop docs | Prototype triggers, cure/default records, disposition workflow, and synthetic tabletop logic exist. A completed partner tabletop and real recovery are not evidenced. |
| Collateral and oracle | `collateral_lifecycle.py`, `oracle.py`, `packages/oracle/`, `packages/reviewer/verify_oracle.py` | Collateral marks, observation workflow, permission-artifact digest checks, settlement windows, and offline verification exist. Byte equality does not establish permission authority, arm's-length independence, market representativeness, or institutional use. |
| ABS and investor evidence | `securitization.py`, `abs_trustee.py`, `packages/reviewer/verify_abs.py` | Waterfall and package verification mechanics are exercised with modeled inputs. Cash receipt text or matching bytes do not prove cash settlement or trustee authority. |
| Access and signing | `apps/api/security/`, migrations, access-control tests, production-control review | Workspace authentication seams, exact resource grants, signatures, co-signing, audit links, and PostgreSQL runtime checks are present. They are not a complete institution-reviewed production boundary; isolation, identity lifecycle, key custody, grants, audit operations, and deployment configuration need owner review. |
| Workflow and evidence | `platform-north-star/END-TO-END-COMPUTECREDIT-CHARTER.md`, synthetic dossier and independent-review packet | Stage 0 has a reproducible fictional lifecycle dossier and source-only draw challenge. The repo records that separate review and blinded replay are still open. |

The dominant product gap is therefore **external proof and workflow fit**, not another broad module. The dominant technical gap is making the record operationally safe and useful at the seams where lender source evidence, servicing cash, access decisions, and disposition authority enter. Resist expanding into syndication, generalized telemetry, or price-index breadth until a pilot owner confirms those flows matter.

## Current status update — December 6, 2026

The active branch now has a structured retention/disposition review contract and a repository persistence-domain drift check. Retention manifests must cover all nine known data domains, may declare additional deployment-specific domains, and require evidence for absent/out-of-scope declarations. Deletion and minimization require dated, distinct approver/operator/verifier references with verification after the action and before review. Synthetic manifests cannot declare acceptance; institutional declarations remain explicitly unverified. The production review packet includes the generated JSON Schema pinned by its packet file-integrity manifest.

`make verify-retention-inventory` maps all **41 ORM tables** and the one raw-migration-created `attestation_cosignatures` table to lifecycle domains, failing on missing, stale, or invalid repository mappings. Full local verification passes with **424 passed and 21 PostgreSQL-only tests skipped**. Hosted CI [47588606855](https://github.com/mehtama1234/gpu-compute-financing-neoclouds-concepts-research/actions/runs/47588606855) passed for `1e7cbae`, including PostgreSQL and isolation rehearsals and Chromium smoke. CI [47588976411](https://github.com/mehtama1234/gpu-compute-financing-neoclouds-concepts-research/actions/runs/47588976411) is running for `743b59b`.

These checks establish repository behavior and mapping coverage only. They identify the configured screening-snapshot call site, external KMS calls, upload parsing, local development database, response spool, and access audit-failure logging. The generated control packet carries both that source map and a blank deployment worksheet covering actual paths, providers, backups, logs, KMS, and recipients. Neither reveals actual external provider storage or supplies an institution's retention policy, deletion authority, or review acceptance. All seven north-star gates remain open; deployment owners must complete and accept the actual data-copy inventory.

The branch has since added a digest-pinned runtime deployment review schema and a local synthetic validator. It requires an explicit present, not-present, or out-of-scope decision for each lifecycle domain on every recognized source surface, links each present domain to one or more declared copies, and requires dated evidence for absent or excluded domains. This makes the intake shape machine-checkable and rejects internal omissions or contradictions. It remains a self-declared register: actual copy completeness, evidence authenticity, control execution, and institution acceptance remain open.

The runtime intake is now cross-checked against the retention/disposition manifest. The bundle verifier requires exact per-domain copy-reference coverage, aligned hold references and review dates, and a shared institution, deployment, and review date. This closes the repository-side linkage seam between inventory and lifecycle decisions; it still cannot establish that the underlying deployment inventory or declarations are true or complete.

The synthetic paired intake now includes a provider-managed backup and audit-log surface, plus a deployment-specific log domain, and reconciles 15 copy references across ten domains (the nine repository-known domains and one synthetic deployment-specific domain). Full local `make verify` passes with **446 passed and 21 PostgreSQL-only tests skipped**, including the bundle verifier, docs scan, typecheck, and production web build. Hosted CI [47592468989](https://github.com/mehtama1234/gpu-compute-financing-neoclouds-concepts-research/actions/runs/47592468989) passed for `9794524`, before this latest extension. Institutional retention evidence and all seven north-star gates remain open.

The production packet now also defines a machine-checkable identity-lifecycle review for all nine runbook cases. It captures the accepted revocation-delay target, measured results, dated case evidence, findings and closure proof, and distinct preparer/reviewer/acceptor references. Local `make verify` passes with **453 passed and 21 PostgreSQL-only tests skipped**. Hosted CI [47593935619](https://github.com/mehtama1234/gpu-compute-financing-neoclouds-concepts-research/actions/runs/47593935619) passed on `ba13687`, including PostgreSQL, workspace isolation, and Chromium smoke. Commit `b0cb30a` adds live application enforcement: every authenticated request hashes `jti` and checks the workspace-specific PostgreSQL revocation table; a missing record permits the request, an active matching record returns 401, and lookup failure returns 503 before handler dispatch. A separate operator tool accepts opaque approval references and writes through its dedicated database role; the runtime role is read-only. The revised synthetic SQLite isolation rehearsal passes eight checks, including revocation denial. Full local `make verify` passes with **465 passed and 22 PostgreSQL-only tests skipped**. Hosted CI [47595670038](https://github.com/mehtama1234/gpu-compute-financing-neoclouds-concepts-research/actions/runs/47595670038) passed on `6db5f60`, including PostgreSQL, workspace isolation, and Chromium smoke. Commit `508843c` extends the optional disposable PostgreSQL rehearsal to insert a revocation through the operator tool, check idempotency, and verify denial before handler dispatch; its SQLite rehearsal passes locally and hosted CI is pending. This does not authenticate the identity provider or operator approval, measure revocation latency, or establish institution acceptance; synthetic evidence cannot close the identity gate.

## Historical status — December 5, 2026

The working branch adds Stage 0 v4, a deterministically rebuilt synthetic lifecycle dossier that follows a 40,000,000-cent repayment claim through a separately held receipt artifact and an ABS remittance. Its report matches facility/posting identifiers, cents, digest, and status, while keeping this collection separate from the 44,000,000-cent total facility ledger postings. Receipt bytes remain outside the archive and altered bytes are rejected. Full local verification passes with **387 passed and 20 PostgreSQL-only tests skipped**; the synthetic restore exercise now copies and replays the dossier, trust pin, and receipt artifact together. This is still synthetic, unverified engineering evidence.

Commit `86c5256` (`Carry synthetic servicing cash through Stage 0`) completed hosted CI [47573134683](https://github.com/mehtama1234/gpu-compute-financing-neoclouds-concepts-research/actions/runs/47573134683), including PostgreSQL integration and Chromium browser smoke. The addition improves synthetic end-to-end reproducibility only; it does not close any institutional evidence gate.

The current branch head before this increment was `a6a68fa` (`Reject unsupported identity assertion headers`). Offline review inputs now share a strict JSON decoder that rejects duplicate object keys and non-standard numeric constants across lifecycle components, facility and ABS exports, signing trust, blind-draw challenges/responses, oracle witnesses, access-audit exports, and recovery-tabletop packets. The full local `make verify` passes with **386 passed and 20 PostgreSQL-only tests skipped**, including the synthetic Stage 0 replay, evidence register, docs, typecheck, and production build. The prior head's hosted CI run [47570715095](https://github.com/mehtama1234/gpu-compute-financing-neoclouds-concepts-research/actions/runs/47570715095) passed PostgreSQL and Chromium smoke. Strict decoding reduces parser ambiguity; it does not establish source authority or acceptance.

Commit `19e94d3` (`Reject ambiguous JSON across evidence review`) completed hosted CI [47571648328](https://github.com/mehtama1234/gpu-compute-financing-neoclouds-concepts-research/actions/runs/47571648328), including PostgreSQL integration and Chromium browser smoke. The branch remains the active engineering workstream; all seven institutional evidence gates remain open.

The shared Ed25519 JWT verifier now rejects JOSE headers containing fields it does not implement, including `crit`, `b64`, and remote key-location fields; only `alg`, `typ`, and a bounded `kid` are accepted. Regression coverage exercises these rejection cases. Local `PATH=.venv/bin:$PATH make verify` passes with **377 passed and 20 PostgreSQL-only tests skipped**, plus the Stage 0 synthetic replay, recovery tabletop, evidence-register and documentation checks, web typecheck, and production build. This is an internal parser-hardening result. Gateway-backed revocation, deployment identity-provider behavior, and institutional acceptance remain open.

At the prior checkpoint, `9c67b62` (`Reject ambiguous JSON in blind draw evidence`) had **374 passed and 20 PostgreSQL-only tests skipped** locally, and the corresponding hosted workflow [47569737200](https://github.com/mehtama1234/gpu-compute-financing-neoclouds-concepts-research/actions/runs/47569737200) passed. The preceding full PostgreSQL and Chromium run [47569233151](https://github.com/mehtama1234/gpu-compute-financing-neoclouds-concepts-research/actions/runs/47569233151) also passed.

Recent repository-side work tightened dated evidence ordering across internal reproduction, historical replay, live shadow, production controls, commercial use, recovery acceptance, and oracle review/print. Workspace and custodian assertions reject duplicate JSON keys; blind-draw responses and offline dossier members reject duplicate keys and non-standard numeric constants. These changes make declared evidence chains less ambiguous but do not authenticate the source, permission authority, partner actions, or human acceptance.

The production review packet contains separate [identity lifecycle and revocation](IDENTITY-LIFECYCLE-REVIEW.md) and [tenant/resource isolation](TENANT-RESOURCE-ISOLATION-DRILL.md) procedures. Workspace assertions now check a hashed-`jti` revocation table in the application database; an operator tool writes through a separate, narrowly granted database role. The implementation is rehearsed with synthetic SQLite records, but no identity provider, authorized operator feed, latency objective, or deployed role grant has been tested. Each institutional workspace still uses a dedicated database rather than row-level tenant filters. Repository checks do not establish deployment isolation or institutional acceptance.

The machine-checkable end-to-end register reports **seven open gates and zero evidence records**. Internal replay tests and CI remain engineering evidence. No authorized historical lender packets, live-shadow records, accepted control review, named partner tabletop, institution-used oracle print, or repeat paid workflow has been added. Continue repo-side improvements while keeping each institution-facing gate open until authorized, dated evidence and independent acceptance are recorded.

## Immediate code-review finding

The collateral remark POST has both a deal-level write grant in middleware and a body-resolved grant for `oracle_index:read`. The endpoint previously acquired the deal lock before checking the oracle grant. A caller missing the index grant could therefore cause lock contention before receiving the hidden-resource response. The endpoint now checks the exact `resale_ltv/{sku}` grant first. The handler still checks that the deal exists and that the requested resale print is locked before continuing. This is an authorization-ordering correction; it does not change grant policy or confer production approval.

The follow-up scan found the recovery observation POST similarly began SQLite's immediate write transaction or acquired a PostgreSQL row lock before checking the grant on its parent recovery case. The route now resolves the immutable disposition's parent case ID without a write lock, checks the exact case grant, and only then enters the existing serialized write path. After acquiring the lock it confirms the parent ID is unchanged. Regression coverage asserts that an unauthorized request receives the same hidden 404 without attempting SQLite's write lock. This is a prototype request-ordering safeguard, not an institutional access-control review.

The same scan moved recovery-print grants ahead of loading observations and the risk-transfer quote grant ahead of deal lookup. Their identifiers are present in the request body, so the route can reject a missing grant before querying those records. Regression coverage ensures each unauthorized path stops before the session lookup. These changes reduce unnecessary database access; they do not replace institution review of identity, grant issuance, or tenant boundaries.

ABS pool creation now checks the exact include grant for every requested deal ID before reading any deal rows. The existing ungranted-member test now asserts that no deal lookup happens. This preserves the existing per-member and related-exposure rules while failing closed earlier.

Single-facility exposure previously built the full cross-facility graph before checking grants for every peer returned by the graph. It now checks the target grant first, resolves only shared-host/offtaker peer IDs, checks those grants, and only then builds the full graph. It rechecks the final result before returning to cover relationship changes between preflight and graph construction. Before peer authorization, the preflight reads only the requested facility's relationship values and matching facility IDs; it does not load peers' full asset, telemetry, or recovery records.

The three body-resolved authorization-ordering changes and their denial-path regressions are in `fd171c4`. Local Python verification passed 205 tests with 9 PostgreSQL-only skips. CI run [47318992583](https://github.com/mehtama1234/gpu-compute-financing-neoclouds-concepts-research/actions/runs/47318992583) passed the full Python/database, synthetic dossier, typecheck, production build, and browser-smoke workflow. The PostgreSQL CI path validates the shared endpoint integration; this is not production authorization review.

## Evidence gates and execution order

1. **Internal reproducibility:** Preserve synthetic labels and dated snapshots; keep the dossier and blind-review instructions usable by an independent reviewer. Record any reviewer challenge, tampering, or interpretation as a separate result. No synthetic result advances a partner gate.
2. **Authorized historical replay:** Obtain approvals and frozen decision-date records from two institutions. Replay a clean draw, a delay, and a waiver at each institution. Measure the ordinary process and blinded second-officer reproduction, including incomplete files, exposure differences, elapsed time, missed exceptions, and evidence burden.
3. **Live shadow and minimum servicing:** Shadow a lender decision without taking its authority. Import only the servicing fields needed for statement reconciliation; agree status mappings and cash-evidence rules with that institution. Confirm a second use or payment before adding breadth.
4. **Recovery operations:** Run the tabletop with named lender, site, collateral agent, backup operator, and relevant counsel/insurer. Record authority, access, power, custody, notices, sale, costs, cash posting, owners, and unresolved blockers. Keep tabletop outcomes distinct from actual recoveries.
5. **Permissioned observations:** Accept arm's-length sale records only with serial/quantity provenance, net proceeds, counterparty independence review, and current explicit reuse/retention rights. Have an independent party verify the signed print offline and document the institution decision that used it.
6. **Production controls:** Before institution deployment, document and review identity provisioning/revocation, resource grants, tenant isolation, signing-key custody and rotation, audit coverage, retention/deletion, incident response, database/storage roles, backup, and restore paths. Treat current guards as prototype controls until the institution signs off on its actual environment.

## Persistent operating rules

- Keep a single evidence ledger in the end-to-end charter. Each increment names its exact commit, local checks, CI run, and scope limits.
- Keep the sequence narrow: close an observed end-to-end gap before adding adjacent product surface.
- Use clearly labeled synthetic cases while authorized partner evidence is unavailable. Preserve evidence status across APIs, exports, reports, and UI; never describe a simulation as an observed outcome.
- Report code behavior, CI behavior, source authenticity, cash settlement, institutional authority, and customer outcomes as separate claims.
- Do not ingest partner records until transfer purpose, scope, access, retention, deletion, and any reuse are approved and documented.
- Keep the lender responsible for credit decisions, waivers, legal conclusions, and cash movement.

## Current checkpoint

An isolated engineering rehearsal reproduced the Stage 0 package from clean checkout `5ff118bf675be009d232a8ab2ffddde94a4bf9a0`. A fresh CPython 3.12.14 environment installed the review dependency lock with `pip --require-hashes`; the lock check covered 14 direct requirements and 47 hashed packages. The runner reproduced four dossier components, matched both servicing snapshots, and rejected tampering in the facility component, servicing CSV, and signed draw replay. It recorded `source_worktree_clean: true` and `status: REPRODUCED_SYNTHETIC_ONLY`.

This rehearsal was run by the repository contributor and does not count as independent human review. The report explicitly returns `reviewer_independence: NOT_ESTABLISHED`, `human_independent_review: NOT_PERFORMED_BY_THIS_TOOL`, and `institutional_acceptance: false`. The next internal acceptance dependency is a permitted independent reviewer running and assessing the package, with the review record retained outside the source checkout; the internal reproducibility gate remains open until then.

External gates still require authorized partner data and approval, deployment-specific control review, named recovery participants, and institution decision use. The repo can prepare a bounded intake packet and keep strengthening offline/operator paths; it cannot close those gates with synthetic fixtures or CI.

### Current checkpoint — December 6, 2026

Stage 0 v5 now carries the synthetic ABS remittance into a distribution plan and statement. Its 185-byte payout statement is separately preserved and digest-checked; offline reconciliation matches 40,000,000 cents with zero exceptions, and the reviewer rejects altered bytes. The synthetic restore drill includes this artifact with the dossier, trust pin, and servicing receipt. These are deterministic repository rehearsals only. They establish neither source authority nor settlement, and they close no institutional gate. Focused lifecycle/ABS/Stage 0 verification: 13 passed. Full local `make verify`: 583 passed, 22 PostgreSQL-only skipped; access inventories, Stage 0 replay/tamper checks, recovery tabletop, synthetic restore and isolation rehearsals, documentation links, web typecheck, and production build passed. CI and external human/institution acceptance remain outstanding.

### Current checkpoint — December 6, 2026

Stage 0 v6 now includes a synthetic investor payout receipt and a separately attributed reviewer record bound to the exact plan payment. The offline dossier runner verifies the receipt bytes and rejects altered bytes. The synthetic restore drill carries and replays the payout receipt alongside the statement, servicing receipt, trust pin, and dossier. These code and fixture results remain synthetic; settlement, source authority, reviewer independence, and institutional acceptance are not established.

Focused v6 payout receipt verification passes (13 lifecycle/ABS/Stage 0 tests); `make verify-review verify-synthetic-restore verify-docs` passes with the new receipt artifact. Full local `make verify` passes (583 passed, 22 PostgreSQL-only skipped), including restore, tenant isolation, docs, web typecheck, and production build. Hosted CI and institutional evidence review are pending.


### Current checkpoint — December 6, 2026

A shared payout evidence summary now joins plan obligations, receipt reviews, and trustee/bank statement rows in both the operator API and offline investor-package verifier. The workbench shows the same per-payment state and top-level exceptions; duplicate statement observations remain explicit. Full local `make verify` passes (585 passed, 22 PostgreSQL-only skipped), focused payout/lifecycle tests pass (20), and the browser smoke test compiles with its new assertion for the roll-up. Actual settlement and all institutional evidence gates remain open.


### Current checkpoint — December 6, 2026

Per-payment ABS evidence now links back to the exact parent remittance and its cash-source receipts. When the portable package includes facility evidence, the offline result attaches each source's facility event match status; without it, the UI and verifier show that the facility package was not supplied. The operator display labels this as remittance-period context rather than a payout allocation. Focused tests: 11 passed. Full `make verify`: 585 passed, 22 PostgreSQL-only skipped; documentation/access inventories, synthetic restore and tenant-isolation rehearsals, TypeScript, and production build passed. These remain synthetic/internal claims; source authority, settlement, institutional acceptance, and independent review are not established.


### Current checkpoint — December 6, 2026

Repayment entries in the offline facility report now link to reconciled statement rows and the declared conversion-manifest source record. The record preserves CSV line, source/snapshot digests and match status, amount mismatch, affected cents, disposition, and recovery case. Stage 0 reproduces the synthetic 100-cent Aster servicing exception and confirms the source snapshot rows match while keeping authority and settlement unverified. Focused tests pass (11); full local `make verify` passes (585 passed, 22 PostgreSQL-only skipped), including synthetic restore/isolation, docs/access inventories, TypeScript, and production build. The feature improves reviewer navigation across servicing and recovery; it is not institutional evidence or acceptance.


### Current checkpoint — December 6, 2026

The facility operator can now inspect a selected statement line's declared manifest source row and open the draw review referenced by its ledger event. Missing and ambiguous source mappings remain explicit, and the draw link is labeled as internal ledger lineage rather than proof of lender funding. Full `make verify` passes (585 passed, 22 PostgreSQL-only skipped), including typecheck and production build. The browser smoke script's new assertions were syntax-checked but the UI flow was not run in a live browser for this checkpoint. All lender evidence and institutional acceptance remain open.


### Current checkpoint — December 6, 2026

The lifecycle dossier's cash summary now combines each pinned draw replay with its exact facility draw review and rack-level servicing event history, keyed by the internal draw review ID. Funding/hold decisions remain distinct by rack, and events retain references, ordering, amounts, and receipt-review states. Stage 0 verifies Aster A-01's book, release, and repayment against the replay-linked draw while A-02 remains held without events. The report explicitly does not treat ledger linkage as proof of lender disbursement or repayment settlement. Full `make verify` passes (585 passed, 22 PostgreSQL-only skipped). External evidence and acceptance remain open.


### Current checkpoint — December 6, 2026

Offline lifecycle review now joins a pinned draw replay to its facility draw review and rack-by-rack servicing events. It preserves decision amounts, order, references, and receipt-review states; events on racks absent from the draw are surfaced as unmapped. The Stage 0 Aster example confirms A-01's book/release/repayment trail and keeps held A-02 distinct. All relations are internal records, not proof of external disbursement or settlement. Full `make verify` passes (585 passed, 22 PostgreSQL-only skipped). Institutional evidence and acceptance remain open.
