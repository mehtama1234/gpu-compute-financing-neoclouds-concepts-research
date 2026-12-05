# ComputeCredit OS repository review and persistent plan

**Reviewed:** December 5, 2026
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

## Current status update — December 5, 2026

The latest reviewed branch head is `294cb19` (`Verify north star docs in CI`); hosted CI run [47566521410](https://github.com/mehtama1234/gpu-compute-financing-neoclouds-concepts-research/actions/runs/47566521410) passed the database, lifecycle, policy-inventory, web-build, and browser-smoke checks. The workflow now runs a local Markdown path/heading-fragment check and triggers for `platform-north-star/**` changes, so control-review material receives CI coverage as well as application code.

The production review packet now contains separate [identity lifecycle and revocation](IDENTITY-LIFECYCLE-REVIEW.md) and [tenant/resource isolation](TENANT-RESOURCE-ISOLATION-DRILL.md) procedures. They reflect the actual prototype boundary: offline assertions last at most five minutes without a live revocation lookup, and each institutional workspace uses a dedicated database rather than row-level tenant filters. These procedures prepare deployment review; neither establishes tested identity-provider behavior, cross-workspace deployment isolation, or institutional acceptance.

The machine-checkable end-to-end register still reports **seven open gates and zero evidence records**. Internal replay tests and CI remain engineering evidence. No authorized historical lender packets, live-shadow records, accepted control review, named partner tabletop, institution-used oracle print, or repeat paid workflow has been added. Continue closing repository-side gaps while keeping all institution-facing gates open until their evidence and independent acceptance are recorded.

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

The graph-scope work is published on PR #2 at commit `4b50d6c`. The first PR workflow [47412975935](https://github.com/mehtama1234/gpu-compute-financing-neoclouds-concepts-research/actions/runs/47412975935) failed at FastAPI request startup: a clean environment selected OpenTelemetry API 1.46.0, which is incompatible with FastAPI 0.165.0's telemetry logger call. The application tests reported 59 failures, 151 passes, and 9 skips before later workflow steps were skipped. Pinning OpenTelemetry API to 1.45.3, which satisfies FastAPI's declared lower bound and matches the passing local environment, fixed the issue. Follow-up workflow [47413971094](https://github.com/mehtama1234/gpu-compute-financing-neoclouds-concepts-research/actions/runs/47413971094) passed the complete Python/database, synthetic dossier, web typecheck, production build, and browser smoke checks.

The latest local Python suite passed **210 tests**, with **9 PostgreSQL-only tests skipped** and three existing warnings. It includes a SQLite-backed graph query and route tests that deny an absent peer grant before graph construction. A UI review found explicit synthetic, reported-unverified, and receipt-attestation labels in the recovery flow. These are software behavior checks, not production authorization review, tenant isolation, source authentication, settled cash, or institutional outcomes. The next strategic bend and active replay/shadow goal are documented in [VISIONARY-BEND-NEXT.md](VISIONARY-BEND-NEXT.md).

There is still no authorized partner packet, two-institution replay, live shadow, institution-reviewed production-control acceptance, completed partner recovery tabletop, verified permissioned arm's-length sale set, or institution-used oracle print evidenced in this repository. These are external evidence gates, not TODOs that synthetic fixtures can satisfy.
