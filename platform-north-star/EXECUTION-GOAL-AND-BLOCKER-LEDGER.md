# ComputeCredit OS: North-Star Goal and Blocker Ledger

**Persistent goal:** Earn the lender-grade institutional clearinghouse by carrying the same facility, rack, evidence, decision, and dollars from underwriting through servicing, intervention, recovery, and realized disposition; prove the workflow with real authorized use; then publish only permissioned outcome evidence that an institution has independently used.

This is the finish line. Repository milestones, synthetic journeys, passing CI, signed files, and partner interest are intermediate evidence. The goal remains active until each applicable gate below has dated evidence and a reviewer records its acceptance in the end-to-end charter.

## Acceptance gates

| Gate | Evidence required to close it | Current state | What unlocks it |
|---|---|---|---|
| Internal reproducibility | A reviewer independent of the author reproduces the Stage 0 lifecycle dossier and signed blind draw replay from a clean environment; component and source tampering fail; interpretations preserve the source, cash, key-trust, and identity limits. | **Open.** The repository now supports signed synthetic draw responses, pinned role keys, a portable draw replay archive, source digests, and offline comparison. No independent review acceptance is recorded. | An independent reviewer follows `STAGE0-INDEPENDENT-REVIEW-PACKET.md` and retains the results outside the source checkout. |
| Historical lender replay | Two institutions each authorize a frozen decision-date packet covering a clean draw, delay, and waiver; a blinded second officer reproduces each call; baseline effort, deadline, exposure, exceptions, and evidence burden are measured and retained, including incomplete packets. | **Open.** No authorized institutional records or completed replays are evidenced in this repository. | Named lender owners approve the records, purpose, transfer, access, retention, and review participants for both institutions. |
| Live shadow and repeat use | A lender-authorized live decision is shadowed without taking lender authority; a second officer reproduces it before the deadline; minimum servicing evidence is reconciled; the institution adopts a second facility or pays to continue. | **Open.** No live shadow, accepted record, repeat use, or payment is evidenced here. | A named lender owner authorizes the workflow, data scope, shadow timing, baseline, and reviewer. |
| Institution-accepted production controls | The institution reviews and accepts its deployed identity lifecycle, resource/tenant boundaries, signing-key custody and rotation, audit delivery and retention, deletion, incident response, database/storage roles, backup, and restore. | **Open.** Prototype controls and review materials exist; no institution-specific deployment review or acceptance is recorded. | A target institution, deployment owner, and control reviewers provide the actual operating boundary and signed review findings. |
| Recovery operations | A partner tabletop includes the lender, site, collateral agent, backup operator, and relevant counsel/insurer; timed handoffs cover authority, access, power, custody, notice, sale, fees, and cash posting; blockers have owners and closure evidence. | **Open.** Synthetic recovery mechanics and tabletop materials exist; no partner exercise with named participants is recorded. | Named parties authorize an exercise and supply their actual authority and operating procedures. |
| Permissioned oracle and outcome evidence | Arm's-length sale records have provenance, serial/quantity linkage, net proceeds, independence review, and current explicit rights; an offline verifier checks the bounded signed print; an institution uses it in a real credit/collateral decision. | **Open.** Synthetic and legacy-unverified oracle paths exist; no permissioned sale set or institutional use is evidenced. | Authorized sale records, review rights, independent reviewer, separate trust material, and a named institution decision owner. |
| Repeat commercial use | At least one institution demonstrates repeat workflow use or payment, with the actual scope and outcome recorded. | **Open.** No customer repeat use or payment is evidenced. | The institution chooses and records continued use or payment after a real workflow. |

## Repository progress that is already available

- The platform links underwriting, draw authorization, servicing, reconciliation, covenant response, recovery, ABS cashflow, and oracle workflows in synthetic tests and exports.
- The Stage 0 lifecycle dossier verifies frozen servicing source snapshots and row mappings, component links, and tamper rejection. Its limits are explicit: hashes and signatures do not prove source authority, settled cash, human identity, or institutional use.
- The independent draw replay now has signed response support, a role/reference-bound Ed25519 trust bundle pinned by digest, and a portable dossier that checks source-record digests and reruns comparison offline. This is still synthetic engineering evidence.
- Commits `fc88852` and `4a459e9` are on `feat/institutional-workflow-verification`. Full CI run `47474236136` passed on `4a459e9`; local Python suite passed 233 tests with 9 PostgreSQL-only skips.
- Operator materials are in `STAGE0-INDEPENDENT-REVIEW-PACKET.md`, `LENDER-PILOT-AND-RECOVERY-TABLETOP.md`, and `PRODUCTION-ACCESS-AND-SIGNING-CONTROLS.md`.

## Work that continues without partner access

1. Unify the signed independent draw replay with the full synthetic lifecycle dossier so the same challenge, facility, servicing, recovery, ABS, and oracle lineage can be independently reproduced in one portable record.
2. Keep closing repository-side cash and evidence semantics: preserve source snapshots, row-level mappings, statement exceptions, receipt status, and integer-cent postings through offline replay; make unsupported or mismatched cash unable to appear as verified settlement.
3. Turn the institution-specific production review into runnable deployment checks and a concrete evidence packet, while preserving the boundary between code tests and institutional acceptance.
4. Maintain clean-checkout commands and full SQLite/PostgreSQL/web CI for each meaningful increment. Record results here only after the workflow actually passes.

## External boundaries

The historical replay, live shadow, production acceptance, partner recovery exercise, permissioned sale evidence, institutional oracle use, and repeat commercial use cannot be truthfully generated from this repository. They require authorized records and decisions by the institutions and counterparties involved. Do not substitute synthetic data, contact parties, ingest confidential material, or mark a gate complete without the relevant authorization and evidence. While those gates are open, keep this north-star goal active and continue the independent repo work above.
