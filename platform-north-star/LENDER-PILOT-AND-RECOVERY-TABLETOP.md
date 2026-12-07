# Lender Pilot and Recovery Tabletop

Use this pack to evaluate whether ComputeCredit OS improves a real GPU credit decision and whether the lender and its partners can execute a documented recovery. Complete one copy per institution. Do not enter borrower information or transaction evidence unless the institution has authorized its use and the storage location is approved.

## Pilot agreement

| Field | Entry |
|---|---|
| Institution and business unit | |
| Pilot sponsor and credit owner | |
| Analyst and independent reviewer | |
| Data and security contact | |
| Pilot start and end dates | |
| Approved facilities and records | |
| Purpose, transfer, access, retention, deletion, reuse, and sharing | |
| Existing servicing and document systems | |
| Decision deadline and escalation contact | |

Before receiving records, agree the approved transfer path, access list, retention period, deletion procedure, and whether results can be cited outside the pilot. Use synthetic or redacted records until that agreement is in place.

## Authorization gate before transfer

Complete this gate separately for each institution and each material scope change. It records what the institution approved; it does not itself grant permission or validate an approver's authority. Keep approval documents, signatures, contact details, and confidential references in the institution-approved protected location. Do not put those records in this repository.

| Approval item | Institution-approved value or evidence reference | Status / owner |
|---|---|---|
| Institution, business unit, and authorized decision cohort | | |
| Specific facilities, decision dates, documents, fields, and servicing rows in scope | | |
| Purpose: historical replay, live shadow, servicing reconciliation, or another named purpose | | |
| Approved transfer channel, sender, and transfer date/window | | |
| Approved destination workspace, storage location, and data-residency boundary | | |
| Named roles allowed to prepare, access, review, export, and administer the records | | |
| Blinding and reviewer-separation procedure; who may see original calls and when | | |
| Primary analysis uses allowed by the institution | | |
| Secondary reuse allowed: product improvement, research, benchmarking, index use, publication, or none; specify each separately | | |
| Retention end date or event, including backup and log treatment | | |
| Deletion procedure, accountable owner, and evidence the institution expects | | |
| Permitted outputs, recipients, citation language, and disclosure restrictions | | |
| Institution approver roles and protected approval-record references | | |
| Effective date, expiry/review date, revocation contact, and scope-change procedure | | |
| Gate result: `NOT_REQUESTED`, `PENDING`, `APPROVED`, `DENIED`, `EXPIRED`, or `SCOPE_CHANGED` | | |

Do not transfer real records while any required scope, purpose, transfer channel, access, retention/deletion, or reuse item is missing, pending, ambiguous, expired, or denied. Treat any new facility, field, recipient, analysis use, deployment location, or output as a scope change until the institution confirms it. An approval for a replay does not imply approval for live shadow, product training, cross-institution aggregation, price-index use, publication, or broader clearinghouse activity.

## Minimum authorized intake packet

Use this as an internal request checklist; it is not permission to collect or transfer data. The institution must approve each field, source, and storage location before any real record is received. Prefer pseudonymous facility, rack, document, and actor IDs. Keep direct borrower, employee, buyer, and site contact identifiers out unless a named workflow requires them and the institution has approved their use.

| Packet item | Minimum fields for replay | Required evidence boundary |
|---|---|---|
| Decision scope | Pseudonymous facility and review IDs; review type; decision date and deadline; decision owner and blinded reviewer roles | Institution identifies the in-scope record and authorizes the reviewer workflow |
| Frozen source set | Each approved source file or excerpt; pseudonymous source ID; source type; reported availability timestamp; decision-date snapshot; governing clause/page/span | Preserve what the original decision maker could see at decision time; record source hashes after approved transfer; treat availability as operator-asserted until tied to an institution-approved receipt or access record |
| Facility and collateral | Approved facility terms; rack IDs or approved pseudonyms; SKU/model, quantity, requested amount, currency, schedule and relevant encumbrance status | Include serial-level linkage only if needed for the decision and expressly approved |
| Original decision | Rack-level calls, approved/held exposure, required action, rationale, conditions, decision timestamp and approval roles | Keep the original recommendation hidden from the independent reviewer until submission |
| Ordinary-process baseline | Packet receipt time, decision time, analyst hours, evidence requests and resubmissions, exceptions, and any funding-condition changes | Source each measure to the institution's approved process records; include missing observations in the denominator |
| Minimum servicing slice | For the selected facility only: draw/repayment reference, action, amount, currency, effective and received timestamps, status, and any approved receipt evidence | Treat statements or operator assertions as unverified until the institution identifies an authoritative source and review process |

The neutral JSON handoff shape is defined in [`computecredit-os/contracts/servicing-feed.schema.json`](../computecredit-os/contracts/servicing-feed.schema.json). Format `/1` is synthetic-only; `/3` remains a legacy unsigned partner envelope and the API rejects it for new partner imports. New `/4` partner feeds carry the digest of a separately supplied authorization artifact, scoped claims, and an Ed25519 attestation over those claims, the source snapshot digest, and exact output statement. The API verifies the signature against a source-scoped, exact-digest-pinned trust bundle; offline review repeats verification with the same bundle. A valid signature proves key control over attested bytes, not human identity, legal authority, underlying instrument truth, or cash settlement. The artifact still requires source and legal review. [`synthetic-minimum-servicing-feed.json`](../computecredit-os/fixtures/synthetic-minimum-servicing-feed.json) and [`synthetic-servicer-source.csv`](../computecredit-os/fixtures/synthetic-servicer-source.csv) are a fictional advance/repayment feed and its source snapshot. The offline [`convert_feed` tool](../computecredit-os/packages/servicing/convert_feed.py) requires both files and exact source status strings. It checks the snapshot byte digest, requires the documented UTF-8 CSV columns, matches every mapped feed field to a source row, and verifies each row hash over canonical CSV serialization before writing the existing statement CSV shape and a provenance sidecar with mode `0600`. From `computecredit-os/`, a local dry run can use `python -m packages.servicing.convert_feed fixtures/synthetic-minimum-servicing-feed.json --source-snapshot fixtures/synthetic-servicer-source.csv --output-base /tmp/computecredit-servicing-demo --statement-reference SYNTHETIC-STATEMENT-001 --period-start 2026-10-01 --period-end 2026-10-31 --include-status posted`. For a `/4` partner feed, also supply `--authorization-record PATH`; the converter hashes this file itself and checks it against `authorization_sha256` in the feed. The API additionally requires `SERVICING_AUTHORIZATION_TRUST_BUNDLE_PATH` and its exact SHA-256 pin, and rejects missing or invalid signatures. Offline verification requires `--servicing-authorization-trust-bundle PATH` and `--servicing-authorization-trust-bundle-sha256 SHA256`. Supply it to the sealed-file verifier as `--authorization-record SHA256=PATH` to recheck the same bytes offline. These checks do not authenticate authority or establish cash settlement. The separate approval record must be reviewed before any transfer or ingestion. Outputs contain facility and transaction references; choose a protected output directory for authorized partner data. The statement import binds the manifest to the target facility, statement, period, CSV bytes and rows. There is no direct feed-ingestion or servicing-system integration. `source_status` is preserved as reported; do not map a lender's status to an application state until that institution approves the mapping. Receipt artifact references and digests identify cited evidence but cannot establish cash settlement or reviewer approval.

Before starting a replay, confirm that the approved packet includes the original decision-date source set, source-availability timestamps, an ordinary-process baseline, and a separately identified reviewer. If any item is missing, record the gap and continue only as an explicitly incomplete replay; do not silently fill it with current documents, synthetic values, or reconstructed recollection. Keep real servicing fields out of the pilot if the institution has not approved their transfer.

## Historical replay set

Select three completed decisions from the same lender workflow: a clean draw, a delayed deployment, and a waiver. Include cases with missing or conflicting evidence when available. Freeze the source packet to what was available on the original decision date.

| Replay | Facility reference | Decision date | Decision type | Source packet frozen | Missing or conflicting evidence noted |
|---|---|---|---|---|---|
| Clean draw | | | | | |
| Delayed deployment | | | | | |
| Waiver | | | | | |

For each replay, record the ordinary-process decision before the independent review. The independent reviewer should not see the original recommendation until submitting their own calls.

## Decision and reproducibility record

| Replay | Rack | Requested cents | Governing order and clause | Evidence available by decision date | Call: FUND, HOLD, or other | Exposure cents | Required next action | Reviewer result |
|---|---|---:|---|---|---|---:|---|---|
| | | | | | | | | |

A replay is reproducible only when the second reviewer reaches the same rack-level calls, dollar exposure, and required action from the dated evidence packet. Record citation gaps separately from a changed credit call or amount.

The prototype API supports a blinded draw replay: start the reviewer session, issue the `replay-packet` for the frozen draw, then record their calls through `independent-review`. A production workspace rejects packet access before session start and denies the original preparer access to the independent packet. A successful packet view is recorded as an append-only, request-linked resource event with the digest of the exact redacted packet; production submission requires that audited 200 response after the session start. The sealed facility export carries the access attempt, link and outcome, and the offline verifier reconstructs the packet and checks the digest and request attribution. The comparison records the first server session time and packet-view time, and when an operator supplies an institution-recorded deadline, whether submission preceded it; the deadline remains unverified by the application. Local demo access remains open for seeded walkthroughs. Use the packet's source classification to keep synthetic fixtures separate from unverified claims. The API does not record ordinary-process baseline or whole-process analyst time; enter those from the institution's approved records below. Do not count this capability as a completed partner replay.

## Pilot measures

Record baseline and pilot values using the same start and end points. Include every material review in scope, including incomplete files and holds.

| Measure | Baseline | Pilot | Definition and source |
|---|---:|---:|---|
| Material reviews in denominator | | | All in-scope draw and waiver reviews |
| Reviews independently reproduced before deadline | | | Matching rack calls, exposure, and next action |
| Reproducibility rate | | | Reproduced reviews divided by all reviews |
| Elapsed review time | | | Receipt of complete or incomplete packet to recorded decision |
| Analyst hours | | | Time spent collecting evidence, reconciling, and preparing review |
| False holds | | | Holds later determined unsupported by evidence available at decision time |
| Missed exceptions | | | Material exception not identified before the decision |
| Funding-condition changes | | | Conditions added, removed, or amended during review |
| Borrower evidence burden | | | Requests, resubmissions, and elapsed time to provide evidence |
| Reviewer citation gaps | | | Decision claims without a traceable source passage |

Record the source for each measure and identify who calculated it. Do not combine simulated values with observed customer results.

### Local, privacy-preserving measurement packet

For an authorized study, prepare one `computecredit-lender-pilot-measurement/1` JSON packet per institution. Use stable pseudonymous study, institution, and review references; include every in-scope material review, even if its packet was incomplete or the second-officer replay was not attempted. Link each row to the frozen draw packet digest and, if attempted, the independent replay artifact digest. Enter the baseline and pilot values using the same start/end definitions. Leave unavailable measurements null or omit them on rows marked `incomplete`; the verifier reports each metric's observed count and median, plus a paired pilot-minus-baseline median for reviews with both values, and never treats a missing value as zero. Mark a row `complete` only when every baseline and pilot metric is present and an independent replay was attempted with its artifact digest; an attempted replay may still fail to reproduce the decision and remains complete evidence of that outcome. Reproduction counts only when rack calls, exposure, required actions, citations, and deadline status all match. Track reviewer citation gaps separately from call or exposure differences.

Keep source documents and the authorization record in the institution-approved location. Put only opaque `protected://` references and SHA-256 values in the packet. Do not add borrower names, officer identities, account numbers, source text, or copied confidential records. For an authorized packet, set `classification` to `AUTHORIZED_INSTITUTIONAL_RECORDS` and record the protected authorization artifact reference, approval/expiry/retention dates, approved study purpose and data categories, processing boundary, and pseudonymous participant references bound to the distinct `institution_owner`, `preparer`, and `independent_reviewer` roles. Source references must also use the protected namespace. The validator checks the declared scope covers decision metadata, baseline measures, pilot measures, and replay results, and that the capture date is within the authorization period. For a synthetic exercise use `SYNTHETIC_SCENARIO`, `ref:` placeholders, and no authorization claim. Run the per-institution validator with `python -m packages.reviewer.lender_pilot_measurement PACKET.json`; it prints aggregate coverage and declared scope metadata while keeping `institutional_acceptance` false. To compare at least two institutions, run `python -m packages.reviewer.lender_pilot_cohort STUDY-1.json STUDY-2.json`; it rejects duplicate institution references and mixed synthetic/authorized cohorts, reports institution-specific and pooled metrics, and breaks replay attempts and reproduced decisions out by clean draw, delay, and waiver at each institution. Cohort report `/2` sorts institutions deterministically, binds the exact input packet bytes by SHA-256, derives its latest capture date from study records rather than runtime clock, and includes a self-checking report digest. This exposes scenario gaps that pooled rates can hide; it does not declare study acceptance. Both [`synthetic-lender-pilot-measurement.json`](../computecredit-os/fixtures/synthetic-lender-pilot-measurement.json) and [`synthetic-lender-pilot-measurement-02.json`](../computecredit-os/fixtures/synthetic-lender-pilot-measurement-02.json) are fictional examples run by `make verify-pilot-cohort`. The tools check declared structure and arithmetic only: they do not authenticate authorization, source bytes, reviewers, or study results. Human reviewers must retain the output and acceptance decision in the institution-controlled record.

## Live shadow review

| Field | Entry |
|---|---|
| Facility reference and decision deadline | |
| Approved shadow scope and linked authorization-gate reference | |
| Shadow start/end window and observation cutoff | |
| Workflow, policy, and software version used | |
| Decision owner | |
| Independent reviewer | |
| Shadow operator and escalation contact | |
| Frozen evidence timestamp | |
| Ordinary process recommendation and time | |
| ComputeCredit OS recommendation and time | |
| Independent reviewer recommendation and time | |
| Rack-level differences and resolution | |
| Final lender decision | |
| Evidence or integration friction | |
| Pause/stop event, time, and accountable owner (if triggered) | |
| Data/evidence disposition at shadow close under the approved retention plan | |

The lender retains the credit decision and all required approvals. A shadow recommendation must not release funds, change a booking, send a borrower instruction, or trigger a servicing action. Before starting, name the operator authorized to pause the shadow and the escalation path for a material discrepancy, stale or missing input, unauthorized data, or unexpected system action. Preserve the trigger, time, and disposition for each pause. Record whether the system changed the decision, the evidence request, the exposure calculation, or only the time and documentation.

### Shadow servicing reconciliation

Complete this only for fields, rows, and evidence sources approved in the authorization gate. Keep source records and any row-level identifiers in the institution-approved workspace; this repository template is not a place to store partner evidence. Preserve signed amounts in integer minor units with the institution-approved currency and scale. Do not describe a reported feed row or matching hash as settled cash unless the institution's approved source and review process establishes that status.

| Reconciliation summary | Value / protected evidence reference |
|---|---|
| Institution, pseudonymous facility, approved scope, and period | |
| Opening booked balance and source record | |
| New authorized draws and source records | |
| Principal repayments in the approved feed and source records | |
| Cash receipts matched to the institution-approved evidence source | |
| Closing booked balance and source record | |
| Unmatched, pending, excluded, duplicate, or reversed row counts and amount totals | |
| Reconciliation denominator and completeness calculation | |
| Variances, affected pseudonymous references, and owner | |
| Reviewer, review date, and unresolved status | |

| Pseudonymous booking reference | Feed reference | Amount / currency / scale | Effective / received time | Approved cash-evidence reference | Match status | Exception or disposition |
|---|---|---|---|---|---|---|
| | | | | | `MATCHED`, `UNMATCHED`, `PENDING`, `EXCLUDED`, `DUPLICATE`, or `REVERSED` | |

Include every approved row in the denominator, including incomplete, excluded, and unmatched items. Document the institution-approved status mapping before import; retain unknown statuses as unknown and report their impact. The ledger may support comparison, but it does not move cash or replace the lender's books.

## Repeat-use decision

| Question | Answer and evidence |
|---|---|
| Will the team use this on another facility? | |
| Who approves the next use and budget? | |
| What workflow must integrate first? | |
| What data or security issue remains open? | |
| What result would justify payment or expanded scope? | |
| Decision date and accountable owner | |

## Proposed deployment control review

Complete with each institution's security, technology, and control owners before using the workflow in that institution's environment. This record captures review and findings; it does not certify that prototype controls are production-ready. Keep detailed security evidence in the approved protected location and reference it here without copying secrets or sensitive configurations.

| Control area | Institution reviewer / role | Evidence reviewed (protected reference) | Finding, limitation, or required change | Status / date |
|---|---|---|---|---|
| Identity provisioning, authentication, and account lifecycle | | | | `NOT_REVIEWED` / `IN_REVIEW` / `ACCEPTED` / `REJECTED` |
| Grant creation, least privilege, expiry, and revocation | | | | |
| Tenant boundaries and cross-tenant denial tests | | | | |
| Signing key custody, rotation, revocation, and compromise handling | | | | |
| Audit coverage, integrity, access, and retention | | | | |
| Data retention, backup/log treatment, and verified deletion | | | | |
| Incident response, notification path, and containment authority | | | | |
| Database roles, service identities, migrations, and privileged access | | | | |
| Backup scope, encryption, restore procedure, and restore test evidence | | | | |
| Open findings, accountable owners, and closure evidence | | | | |

An `ACCEPTED` entry requires a named institutional reviewer, dated evidence reference, and recorded scope. Unreviewed areas, unresolved critical findings, or synthetic-only checks remain open gates for that institution. Review acceptance does not transfer decision authority from the lender.

## Recovery tabletop

Run this with the lender, colocation representative, collateral agent, backup operator, counsel, and insurer when relevant. Use a fictional or explicitly authorized case. The tabletop tests decisions, authority, evidence, and handoffs. It does not establish that a real site can be accessed or assets can be sold.

For a repo-only walkthrough before partner participation, see the [synthetic recovery tabletop rehearsal](SYNTHETIC-RECOVERY-TABLETOP-REHEARSAL.md). It is explicitly a fictional facilitator aid and does not count as an exercise or recovery outcome.

| Exercise role | Participant | Authority and contact path |
|---|---|---|
| Lender incident lead | | |
| Colocation site representative | | |
| Collateral agent | | |
| Backup operator | | |
| Counsel | | |
| Insurer or claims contact | | |
| Recorder | | |

### Scenario timeline

| Time or event | Decision and accountable role | Evidence required | Actual elapsed time | Blocker or unresolved dependency |
|---|---|---|---:|---|
| Event detected and authenticated | | | | |
| Facility exposure and affected serials reconciled | | | | |
| Site access and power continuity confirmed | | | | |
| Contractual notices and cure steps authorized | | | | |
| Escrow custody and operator access approved | | | | |
| Backup operator accepts or declines takeover | | | | |
| Insurance and buyer-screening requirements confirmed | | | | |
| Collateral appraisal or disposition authorized | | | | |
| Sale proceeds, fees, and net recovery evidenced | | | | |
| Cash posting and facility balances reconciled | | | | |
| Trustee or investor reporting completed | | | | |

### Tabletop findings

| Finding | Severity | Owner | Due date | Evidence of closure |
|---|---|---|---|---|
| | | | | |

Record the first dependency that prevents the next lawful and operational step. Assign an owner and due date. Close the tabletop with the participants' agreement on escalation contacts, evidence sources, and what cannot yet be demonstrated.

For a machine-checkable record, use [`computecredit-recovery-tabletop/1`](../computecredit-os/contracts/recovery-tabletop.schema.json) and validate it from `computecredit-os/` with `python -m packages.reviewer.recovery_tabletop PACKET.json`. Each packet links a pseudonymous facility and recovery case to a servicing-trigger reference, sealed facility snapshot, and affected collateral references. These links keep the recovery exercise on the same facility lifecycle without embedding borrower, balance, or asset files. The checked-in [`synthetic-recovery-tabletop.json`](../computecredit-os/fixtures/synthetic-recovery-tabletop.json) can be exercised with `make verify-recovery-tabletop`; it is a fictional CLI rehearsal only. For a partner-authorized packet, supply each referenced artifact for local digest checking by repeating `--evidence-artifact SHA256=PATH`. The verifier reads bytes in place and never copies them into the packet or report. The packet uses pseudonymous participant IDs and protected evidence references; keep source documents in the institution-approved location. Include an authority reference for each participant, explicit sender and receiving participant for every handoff, a receiver acknowledgement, a named accountable participant and decision timestamp for each gate, and independent closure evidence for each closed blocker. Format `/2` additionally binds every tested gate to one timed handoff for that same gate, requires the gate owner to be a sender or receiver, and requires the gate and handoff to share at least one evidence digest; untested downstream gates in a first-stop exercise must have no handoff link. Legacy `/1` packets remain readable but report `LEGACY_UNBOUND` and cannot claim the stronger linkage. The verifier reports elapsed seconds from each handoff to its acknowledgement. A packet reaches `READY_FOR_HUMAN_REVIEW` only when every declared evidence digest matches, all gates are confirmed, and blockers are closed. The verifier never authenticates authority or proves an institution accepted the exercise. Synthetic packets always remain `SYNTHETIC_ONLY`.

Format `/3` extends the same timed handoff structure with five replay-custody gates (`replay_intake`, `independent_reproduction`, `case_registration`, `access_audit`, and `retention_disposition`) and four separately identified roles for the replay operator, independent reviewer, evidence custodian, and retention reviewer. Its `replay_custody` block references the replay record, signed review, both trust bundles, facility package, access-audit export, runtime inventory, and retention disposition, along with the record/report/disposition hashes, access request ID, and retained-copy reference. The tabletop verifier replays the offline review signature, facility disposition and case-bound audit event, and runtime/retention copy link when those bytes are supplied.

Format `/4` adds a separate workspace-signed API registration claim, pinned API signer trust bundle, registration access-audit export, and API request ID. Offline replay verifies that signature, matches its decision and evidence hashes to the replay custody block, and verifies the registration request, outcome, reviewer, and exact record/review resource link. This API registration trail is distinct from the facility case-review event. The checked-in [`synthetic-recovery-replay-tabletop.json`](../computecredit-os/fixtures/synthetic-recovery-replay-tabletop.json) remains a `/3` compatibility rehearsal; [`synthetic-recovery-api-custody-tabletop.json`](../computecredit-os/fixtures/synthetic-recovery-api-custody-tabletop.json) exercises the `/4` incomplete-evidence state. A synthetic integration test composes valid signatures and request/audit links, then rejects claim tampering. Even a byte-complete packet is only `READY_FOR_HUMAN_REVIEW`; it does not establish trust authority, identity, legal permission, cash settlement, or institutional acceptance.

## Sharing and outcome permissions

Complete this section before retaining or reusing any real recovery or sale observation.

| Data item | Owner | Permission to retain | Permission to anonymize | Permission to use in research or index | Permission to use in credit decisions | Expiry or revocation terms |
|---|---|---|---|---|---|---|
| Facility and serial linkage | | | | | | |
| Sale date, SKU, and quantity | | | | | | |
| Gross proceeds, fees, and net proceeds | | | | | | |
| Buyer identity and independence evidence | | | | | | |
| Appraisal and sale documents | | | | | | |

No observation enters a shared index until the required permission, provenance, counterparty independence, and privacy review are documented.

## Signed disbursement evidence intake

The repository supports an optional source authorization manifest next to an immutable draw disbursement CSV. Use [`disbursement-authorization.schema.json`](../computecredit-os/contracts/disbursement-authorization.schema.json) and [`disbursement-authorization-trust.schema.json`](../computecredit-os/contracts/disbursement-authorization-trust.schema.json). The manifest binds the exact CSV digest, source system, statement reference, facility reference, authorization artifact digest, parties, effective dates, and the permitted use `draw_disbursement_reconciliation`. The source signer signs the canonical JSON authorization statement defined by `packages.servicing.disbursement_authorization`; the signature field itself is excluded from the signed statement.

Keep the public-key bundle separate from the facility package and pin its exact file digest through an independently authenticated channel. The bundle must associate each active key with its signer reference and source system. A self-presented public key, signature, or bundle does not create trust. For offline review, pass the pinned bundle and digest to `python -m packages.reviewer.verify FACILITY.json --disbursement-authorization-trust-bundle TRUST.json --disbursement-authorization-trust-bundle-sha256 <sha256>`. The report marks the source authorization signature as checked only after validating the source-scoped active key and exact facility, statement, and CSV bindings. That establishes a signature under the supplied trust input; it does not independently prove the authorization instrument's legal effect, that funds moved, settlement, or institutional acceptance.

Keep source files in the institution-approved location. Use pseudonymous references in review notes, share no confidential bank or borrower records in this repository, and do not label a packet institution-authorized until the institution has authorized the evidence, use, signer trust, and retention terms.

### Second-officer replay of a disbursement statement

For a synthetic rehearsal, import the statement against the servicing booking snapshot, seal a facility package, then run the offline verifier with the separately pinned source trust bundle. Record the verifier report's exact-byte SHA-256 together with the statement's `replay_basis_sha256` and `reconciliation_sha256`. A different authorized officer, distinct from the importer and every booking officer, reviews those values, the source authorization status, and any trust bundle pin, then records a confirmed or disputed outcome with rationale through the replay-review action in Rack Servicing. Export a fresh package and rerun offline verification; it checks the review's facility, draw, snapshot, reviewer separation, report digest format, source status, and trust pin against the package. Repeat from the same immutable booking snapshot if later servicing postings exist; later events must not silently change what the original statement reconciled.

The recorded report digest is a signed review claim; the API does not receive or retain the verifier report bytes. The second officer must preserve the actual report and review record in the approved evidence location. A verified signature only establishes the claim under the supplied application trust bundle; institutional identity, source authority, money movement, and settlement still require independent evidence and acceptance.

### Lender funding instruction intake

Before importing a payment statement, record the lender's signed funding instruction through Rack Servicing against the positive draw authorization. The source instruction schema requires the facility and draw references, exact authorized-decision SHA-256, issue time, currency, total cents, and per-rack allocations. API validation requires those rack amounts and total to equal the immutable draw decision, then stores the source payload immutably in the sealed facility package. The source signer signs the canonical JSON instruction with the `attestation` member omitted. Offline verification checks that signature only when supplied the separately pinned source trust bundle (the same `--disbursement-authorization-trust-bundle` input used for statement authorization). To connect payment lines, use the eight-column CSV header containing `instruction_reference`; the offline verifier totals each allocation against both the instruction rack amount and the servicing booking. A partial transfer remains explicitly `FUNDING_INSTRUCTION_PARTIALLY_RECONCILED_UNVERIFIED`; a missing or unknown instruction reference is an exception. The seven-column legacy CSV format remains replayable without an instruction link. A matching signature binds the source claim to the recorded decision and racks; it does not prove lender authority, that the instruction was transmitted or accepted, or that funds settled. Use synthetic keys and records for rehearsal only.

### Servicing receipt source attestation

For repayment receipts, the second-person review can carry the separate source-signed object defined in [`servicing-receipt-attestation.schema.json`](../computecredit-os/contracts/servicing-receipt-attestation.schema.json). It binds one evidence digest and settlement-time claim to the exact facility, servicing posting, receipt reference, source system, source authority claim, currency, and amount. The source signer supplies the Ed25519 signature; the public key bundle is defined in [`servicing-receipt-trust.schema.json`](../computecredit-os/contracts/servicing-receipt-trust.schema.json) and must be pinned through an independently authenticated channel. Rack Servicing retains the statement alongside the separate second-officer claim. Offline verification can check the signature using `--servicing-receipt-trust-bundle TRUST.json --servicing-receipt-trust-bundle-sha256 SHA256`; the same attestation must flow unchanged into ABS cash collection and facility-to-ABS reconciliation.

The source signature establishes key control over the declared receipt facts under the supplied trust input. It does not prove legal authority, permission to use the evidence, actual cash settlement, or institutional acceptance. Keep receipt bytes and trust provenance in the approved evidence system, and preserve missing, disputed, stale, revoked-key, or mismatched evidence as an exception. The Stage 0 signed receipt and key are synthetic fixtures and must not be represented as partner evidence.

### Amended and disputed servicing receipts

After a second-officer receipt review, a separate custodian may append `dispute` or `amend` at `POST /api/v1/deals/{deal_id}/servicing/{posting_reference}/receipt-review-events`. A dispute must include a reason and may list affected fields; it does not delete or rewrite the prior review. An amendment must include a full replacement receipt statement and source-signed attestation bound to the original facility, repayment, amount, source, settlement-time claim, and evidence digest. Reviewers must be distinct from the posting officer, initial reviewer, and every prior event reviewer. The facility export preserves the complete ordered hash chain and signed review claims for offline replay.

The trustee collector excludes a currently disputed repayment and adds a hash-bound `RECEIPT_DISPUTED_NOT_COLLECTIBLE` exception to the remittance. A valid amendment clears the current dispute state for a new replay; it does not rewrite an already sealed remittance. Reconciliation against an earlier collected source reports a review-revision mismatch when the facility package has since changed. Duplicate source allocations remain exceptions. Keep missing evidence unreviewed, stale or revoked source keys untrusted under the pinned trust bundle, and reported settlement claims separate from source-signature checks and second-officer review. Record exception resolution as a new dated event or remittance that can be reproduced offline; never erase the source exception.

For the repo-only rehearsal, use only clearly synthetic receipts and keys, seal both facility and ABS packages, and run the facility and trustee offline verifiers with separately pinned trust bundles and receipt bytes. Preserve the original verifier reports and package digests. Synthetic results establish software replay only; they do not establish an authorized source, real settlement, trustee acceptance, or investor payout.

### Synthetic dispute-to-ABS rehearsal record

The repository regression `test_ledger_collected_abs_remittance_and_sealed_investor_package` includes a fictional facility pair. One receipt is reviewed, disputed by a third officer before the collection cut, and excluded from the remittance while the second facility's eligible receipt enters the waterfall. The next period repeats the unresolved dispute and exposes the prior allocation as a duplicate. An investor payment plan and independent receipt review cover only the eligible waterfall amount; offline package replay links the cash source to its facility event and retains the collection exceptions and unmatched statement payment. Run this test with the project test suite; all records, identities, receipts, and payment assertions are synthetic. The rehearsal does not establish bank settlement, source authority, trustee acceptance, or a real investor payout.

A real or partner-authorized review packet must add the approved source trust bundle and evidence references, retain the initial disputed receipt and every later review event, show the exact remittance cut and package hashes, reconcile payout statements line by line, and record who independently resolved each exception and when. A dispute is not closed merely because a later event exists: the reviewer should verify the amended source signature under the pinned trust material, replay the new facility and ABS packages, confirm the old remittance remains unchanged, and account for the amended receipt exactly once in a later collection and payout. Keep any missing, stale, revoked, or unresolved source state open and visible.
