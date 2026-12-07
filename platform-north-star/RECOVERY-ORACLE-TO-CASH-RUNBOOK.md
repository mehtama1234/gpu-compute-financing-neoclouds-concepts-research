# Recovery oracle to ABS cash replay runbook

Use this runbook when an authorized reviewer needs to replay a recovery sale witness through the exact facility disposition and ABS cash exception. The offline command reads packages and referenced evidence bytes. It does not contact the oracle, move money, authenticate a bank settlement, or grant authority to use a sale for credit decisions.

## Required inputs

Collect these through the institution's approved export and evidence-custody path:

- The signed oracle index bundle and the custodian-only recovery witness for one print.
- The facility package containing the recovery disposition and selected sale observations.
- The ABS investor package and the append-only cash exception follow-up export that binds that exception to the facility disposition.
- Pinned trust bundles for facility/oracle signers, sale permission grantors, and servicing receipt reviewers.
- The exact permission document, sale source records, recovery proceeds receipt, referenced ABS cash receipts, payout receipts, and trustee statements.
- Servicing source snapshots and receipt records required by the included facility packages.

Keep private witness exports, permission documents, receipts, and sale records in approved restricted storage. The CLI accepts file paths; it does not copy or retain the source bytes. Record who authorized access, who retrieved each file, the purpose, and the approved retention or deletion date in the institution's access and custody systems.

## Replay

Run from the repository root. Repeat `--facility-package`, `--servicing-source`, `--receipt-record`, `--recovery-receipt`, `--permission-record`, `--permission-revocation`, `--sale-record`, `--cash-receipt`, `--distribution-receipt`, and `--distribution-statement` for each referenced file.

Permission withdrawals use the same pinned grantor trust bundle as permission attestations. Supply each signed withdrawal claim as `--permission-revocation SHA256=PATH`. The replay verifies its bytes, signature, grantor/key binding, permission digest, scope, and effective date, then reports whether the claim is currently effective. This status is an append-only current-state view: it does not alter the sealed print or establish the signer's legal authority or the withdrawal's legal effect. Preserve both the historic witness result and the separately reported current withdrawal state.

```sh
python -m packages.reviewer.verify_oracle_witness \
  signed-oracle-bundle.json recovery-witness.json \
  --trust-bundle signer-trust.json \
  --trust-bundle-sha256 <signer-trust-sha256> \
  --permission-trust-bundle permission-grantor-trust.json \
  --permission-trust-bundle-sha256 <permission-trust-sha256> \
  --servicing-receipt-trust-bundle receipt-reviewer-trust.json \
  --servicing-receipt-trust-bundle-sha256 <receipt-trust-sha256> \
  --facility-package facility-package.json \
  --abs-package abs-package.json \
  --cash-exception-followups cash-exception-followups.json \
  --tabletop-packet recovery-tabletop-v4.json \
  --tabletop-evidence-artifact <sha256>=<path> \
  --servicing-source <sha256>=<path> \
  --receipt-record <sha256>=<path> \
  --recovery-receipt <sha256>=<path> \
  --permission-record <sha256>=<path> \
  --sale-record <sha256>=<path> \
  --cash-receipt <sha256>=<path> \
  --distribution-receipt <sha256>=<path> \
  --distribution-statement <sha256>=<path>
```

For a reusable local replay record, add `--report-output replay-record.json`. The file is created with owner-only permissions and the command refuses to overwrite an existing path. It contains the report, a path-free role/digest list for every supplied input byte stream, a report digest, and an overall record digest. Preserve the output in the institution's approved evidence store; the local file is not write-once storage or a durable access audit.

An independent operator should repeat the command against the same approved inputs, write to a new output path, and add `--expect-report-sha256 <first-report-digest>`. A mismatch fails the command. Compare both input digest lists and record digests, then record each operator and custody event in the institution's access audit. The verifier records `independent_reproduction: PENDING`; a matching digest alone does not authenticate the operators or their independence.

After the second operator has reviewed the record, an authorized key holder may create a separate signed decision. Keep the private key in institution-approved protected storage and pin the public trust bundle through a separate trusted channel:

```sh
python -m packages.reviewer.recovery_replay_review sign \
  replay-record.json <reviewer-reference> <reviewer-private-key> review-attestation.json \
  --decision confirmed --rationale "Reproduced the report and input digest list."

python -m packages.reviewer.recovery_replay_review verify \
  replay-record.json review-attestation.json reviewer-trust.json <trust-bundle-sha256>
```

The signed reviewer reference must differ from the operator reference stored in the replay record. The tool checks the Ed25519 signature against the pinned key and preserves confirmed or disputed decisions. Key-to-person identity, reviewer independence, access audit, retention enforcement, source authority, and institutional acceptance still require institution-controlled controls and evidence.

To register the review against a recovery case in a configured ComputeCredit workspace, submit the record/report/reviewer-attestation/trust-bundle digests to `POST /api/v1/recovery/{case_id}/replay-review` with the disposition ID and digest. The authenticated reviewer must match the reviewer reference and differ from the recorded operator and disposition officer. The API appends the claim to the case's recovery audit history and links the write to the request audit; facility package exports carry the claim, disposition join, and production audit linkage for offline verification. The API records the offline attestation digest but does not verify the offline Ed25519 signature; run the offline verifier with the separately pinned reviewer trust bundle. Production API signatures bind the authenticated workspace actor to the registered claim. Development/test records are labeled synthetic and unsigned.

Do not pass any `--allow-missing-*` option for a complete replay. Those options produce an inspection report with missing evidence explicitly surfaced; they never make the evidence complete. The command rejects modified bytes, a stale package digest, an unpinned permission trust bundle, a rejected or invalid review, an observation/disposition mismatch, or a witness that does not match exactly one ABS recovery exception. Preserve the original exports and unresolved ledger amounts when a check fails.

## Interpret the report

The `recovery_to_cash_trace` object binds the ABS package digest, oracle bundle and tick digests, selected observation IDs, facility disposition join, exact cash-exception row and receipt artifact status, correction applications in the same remittance period, and period payout context. Same-period correction evidence is explicitly period context only; it does not prove causation or allocate correction cents to an investor. For a complete custody-to-cash composition, pass a fully evidenced tabletop `/4` packet and every byte reference from that packet. The CLI independently replays its signed API registration claim, case-bound facility disposition review, two distinct audit trails, and retention copy before requiring its facility/case/disposition tuple to match the oracle-to-ABS trace. Without `/4`, the combined trace is marked incomplete and inspection-only. Its `report_sha256` covers the composed trace summary.

- `RECOVERY_ORACLE_TO_ABS_CASH_TRACE_REPLAYED; INSTITUTIONAL_USE_NOT_ESTABLISHED` with `MATCHED_UNVERIFIED` means referenced bytes matched their declared digests and the links replayed. It does not prove source truth, legal permission scope, arm's-length status, actual settlement, or partner acceptance.
- A missing artifact yields an `INSPECTION_ONLY` or `INCOMPLETE` outcome. Supply the original authorized bytes and rerun; never substitute a newly created assertion for a missing source record.
- A disputed cash exception remains `DISPUTED`; a rejected cash evidence row remains `REJECTED`. A rejected sale review cannot be used in an oracle witness. Keep the rejected bytes and decision visible, and route follow-up under the institution's correction and dispute procedures.
- Multiple observations contributing to a pooled cash period do not identify which investor received a particular dollar. Do not infer one-to-one investor attribution from period payout context.

Have a second authorized reviewer check the trace hash, input package digests, review roles, cash exception status, payout period, access audit, and retention record. If that reviewer cannot reproduce the same report from the same bytes and pins, preserve both reports and escalate the discrepancy; do not close the exception based on a partial trace.

This is operator guidance for the repository verifier. It is not institutional approval, legal advice, settlement confirmation, or a production retention policy.

## Recovery tabletop replay custody

For a `/3` tabletop packet, provide each custody artifact with its declared SHA-256 using repeated `--evidence-artifact <sha256>=<path>` arguments. When runtime and retention manifest bytes are both present, the tabletop runner reconciles their institution, deployment, review date, evidence kind, lifecycle domains, copy references, and retention decisions. It also checks that `retention_copy_reference` resolves to an inventoried copy. A mismatch keeps the report incomplete even when both files individually match their packet digests. Treat a reconciled synthetic or open review as a manifest consistency check only: it does not establish authoritative inventory coverage, actual custody, or accepted retention controls. Run the replay-record signature, facility-package, access-audit, and sale/cash verifiers with their own pinned trust and original evidence inputs; the tabletop digests do not replace those checks.

For replay-custody `/3`, the tabletop verifier also checks the replay-record/report binding and the Ed25519 reviewer attestation against the supplied pinned reviewer trust bundle. It requires the reviewer, operator, report digest, and decision in those signed bytes to match the tabletop claim. This verifies byte-level signature and declared-role consistency only; key ownership and actual human independence remain unproven. Then verify the facility package with its own pinned signer trust. The facility verifier checks the case-bound replay-review registration and access-audit attempt/link/outcome; use the separately supplied access-audit export to compare the selected event bytes. Do not treat successful tabletop checks as a substitute for those facility and audit checks.

The `/3` tabletop verifier can replay the complete facility link directly. Supply the facility export, its pinned signer trust, the canonical access-audit event export, signed recovery replay record, reviewer attestation, and pinned reviewer trust. The verifier runs the facility offline verifier, selects the facility and case references, recomputes the disposition digest, checks the replay report's deal/case/disposition tuple, compares the package's replay-review event to the reviewer hashes and decision, and calls the recovery replay audit verifier. The standalone audit export must match the package event exactly. Any mismatch yields `FACILITY_ACCESS_LINK_INVALID` and keeps the packet incomplete. This verifies the supplied bytes and declared identities under pinned keys; it does not establish the institution's identity assignments, permissions, partner acceptance, settlement, or retention performance.

The `/3` retention link now binds the selected copy bytes as well: `retention_copy_artifact` must use the exact declared opaque copy reference, its bytes must hash to the replay-record artifact digest, and exactly one retention-manifest inventory entry must carry that reference and digest. This closes the gap where a manifest could name a copy without proving that the supplied retained bytes are the replay record. A passing check establishes byte equality and inventory consistency only. It does not establish that an institution actually retained the bytes, has authority over them, or accepted the retention controls.

To create a local composite tabletop replay record, pass `--report-output` and an operator reference claim to the tabletop verifier. Repeat the same packet and evidence arguments from a separately controlled checkout for independent reproduction, and require the first report digest with `--expect-report-sha256`:

```sh
python -m packages.reviewer.recovery_tabletop tabletop.json \
  --evidence-artifact <sha256>=<path> \
  --report-output tabletop-replay.json \
  --operator-reference <operator-reference>

python -m packages.reviewer.recovery_tabletop tabletop.json \
  --evidence-artifact <sha256>=<path> \
  --report-output tabletop-replay-independent.json \
  --operator-reference <independent-operator-reference> \
  --expect-report-sha256 <first-replay-report-sha256>
```

The record binds the exact tabletop packet bytes, supplied evidence digests and references, report digest, and declared operator reference; it omits local evidence paths and refuses to overwrite an existing file. A matching report digest only confirms reproducibility from the supplied bytes. The record is not WORM storage, an access audit, proof of operator identity or independence, authority, settlement, institutional retention, or acceptance. Store it through the institution's approved custody process and use a partner-authorized evidence path for real exercises.

To verify a saved composite replay record from its original packet and evidence bytes, repeat every recorded `--evidence-artifact` argument and pass `--verify-record`:

```sh
python -m packages.reviewer.recovery_tabletop tabletop.json \
  --evidence-artifact <sha256>=<path> \
  --verify-record tabletop-replay.json
```

The command validates the record and report digests, checks the exact packet hash, rebuilds the recorded role/reference/digest inventory, and recomputes the report. Missing or changed input bytes fail verification. The record is self-hashed, not signed; a matching hash does not prove who created it or prevent a party from replacing the record and recomputing its hash. Use institution-controlled signatures, access audit, and retention for provenance and accountability.

A composite tabletop replay record can also receive a separate reviewer attestation through the same pinned-key review utility used for oracle replay records. Keep the reviewer private key owner-only, use a reviewer reference that differs from the recorded operator reference, and pin the trust bundle from a separate approved channel:

```sh
python -m packages.reviewer.recovery_replay_review sign \
  tabletop-replay.json <reviewer-reference> <reviewer-private-key> tabletop-review.json \
  --decision confirmed --rationale "Reproduced the tabletop report and evidence digest list."

python -m packages.reviewer.recovery_replay_review verify \
  tabletop-replay.json tabletop-review.json reviewer-trust.json <trust-bundle-sha256>
```

The signature binds the record hash, report hash, decision, and declared operator/reviewer references. The pinned key identifies only a trust-bundle entry; person-to-key assignment, independence, institution authorization, access audit, and retention must be supplied by institution-controlled evidence. A reviewer may sign a `SYNTHETIC_ONLY` or incomplete report for review; that does not upgrade its evidence class or status.

## Signed tabletop review request audit and custody envelope

For a full tabletop replay use packet format `/4`. It adds the signed API registration claim, pinned workspace signer trust, and the API registration request's own access-audit export to the existing `/3` case-bound facility review and retained-copy chain. The `/4` tabletop verifier checks both API request linkage and facility case linkage independently; the two audit records answer different questions and must not be substituted for one another.

After signing and offline-verifying the tabletop replay record, an authenticated reviewer can register its hashes with `POST /api/v1/recovery/tabletop-replay-reviews`:

```json
{
  "replay_record_sha256": "<record-sha256>",
  "replay_report_sha256": "<report-sha256>",
  "review_attestation_sha256": "<review-attestation-sha256>",
  "reviewer_trust_bundle_sha256": "<reviewer-trust-bundle-sha256>",
  "operator_reference": "<operator-reference>",
  "reviewer_reference": "<authenticated-reviewer-reference>",
  "decision": "confirmed",
  "rationale": "Reproduced the tabletop report and evidence digest list."
}
```

The API requires the reviewer claim to match the authenticated custodian and differ from the declared operator. It links the request audit to a resource ID formed from `<record-sha256>:<review-attestation-sha256>` and returns a workspace-signed API claim in production. The API does not inspect the offline signature or the tabletop input bytes; run the offline review verifier first. The API route records an access link, not a business acceptance decision.

Export the workspace access audit containing the returned `access_request_id`, and export `/api/v1/attestations/public-keys` to create a `computecredit-signing-trust-bundle/1` pinned through an independent trusted channel. Prepare a `computecredit-recovery-tabletop-custody/1` envelope that references the replay record, signed offline attestation and pinned reviewer trust bundle, saved API registration claim and pinned API signer trust bundle, access-audit export, reconciled runtime and retention manifests, and retained replay bytes. Set the retained copy reference to the manifest inventory reference and require its `artifact_sha256` to match the replay-record file digest. Then verify the envelope:

```sh
python -m packages.reviewer.recovery_tabletop_custody tabletop-custody.json \
  --evidence-artifact <record-sha256>=tabletop-replay.json \
  --evidence-artifact <packet-sha256>=tabletop.json \
  --evidence-artifact <review-sha256>=tabletop-review.json \
  --evidence-artifact <trust-sha256>=reviewer-trust.json \
  --evidence-artifact <claim-sha256>=api-registration-claim.json \
  --evidence-artifact <api-trust-sha256>=api-signing-trust.json \
  --evidence-artifact <audit-sha256>=workspace-access-audit.json \
  --evidence-artifact <runtime-sha256>=runtime-manifest.json \
  --evidence-artifact <retention-sha256>=retention-manifest.json
```

If the retained replay copy is byte-for-byte identical to `tabletop-replay.json`, provide that digest/path once; the envelope may reference the same digest for both roles. Include each unique input artifact listed in the replay record as an additional `--evidence-artifact` and in `supporting_artifacts`. The verifier replays the report from the original tabletop packet and those evidence bytes before checking both signatures, the API claim's match to the offline review and request ID, unique request/outcome/resource link, retention inventory, runtime/retention reconciliation, and retained copy. The API signature proves only that a trusted workspace signer attested to the registration claim; it does not prove key-to-person assignment, human independence, actual storage immutability, source authority, institutional performance, or acceptance. Use synthetic envelopes for CI; keep the production and partner evidence gates open until the institution supplies and accepts the authorized evidence.

## Embed a recovery-to-cash replay in a lifecycle dossier

When the same facility, ABS, oracle witness, and tabletop `/4` inputs are part of a lifecycle dossier, embed the existing oracle witness replay record and exact bytes named in its `input_artifacts` inventory. Repeat `--recovery-cash-replay-input ROLE=PATH` for every role/digest entry; creation rejects missing, extra, or digest-mismatched inputs.

```sh
python -m packages.reviewer.lifecycle_dossier create \
  --facility-file facility.json --abs-package abs-package.json \
  --oracle-bundle oracle-bundle.json --servicing-source servicing.csv \
  --output lifecycle-dossier.zip \
  --recovery-cash-replay-record replay-record.json \
  --recovery-cash-replay-input bundle=oracle-bundle.json \
  --recovery-cash-replay-input witness=oracle-witness.json \
  --recovery-cash-replay-input signer_trust_bundle=oracle-trust.json \
  --recovery-cash-replay-input abs_package=abs-package.json \
  --recovery-cash-replay-input tabletop_packet=tabletop.json
```

Supply every other role too, including repeated facility, receipt, sale, permission, cash, payout, and tabletop evidence artifacts as applicable. Offline dossier verification checks record and evidence digests, reruns the witness from archived bytes, and compares the exact replay report, report digest, custody status, and case/disposition/exception joins. It preserves absent, disputed, rejected, and incomplete observations. Dossier membership does not make synthetic tabletop or oracle evidence authoritative, establish sale truth or settlement, or attribute cash to an investor. Dossiers without this optional section retain their existing structure.

## Read current permission history

The Oracle workbench can inspect `GET /api/v1/oracle/permission-history/{permission_sha256}` for one exact digest. The caller needs the `credit_read` role and a matching `oracle_permission` resource grant with action `read_history`. The read is linked to the access audit. The response shows stored permission claims and their intake signature-verification result, their current declared effective/expiry state, associated observation review state and recovery case, any matching signed withdrawal claims and use scope, and the sealed prints that referenced those observations. The response reports an evaluation date and does not rewrite or re-sign any print. It does not establish grantor authority, legal effect, permission source truth, or institutional acceptance. A future withdrawal or grantor-mismatched withdrawal is kept distinct from an effective matching claim.

## Enforce permission again at credit decision time

A new collateral re-mark is a new credit-decision use of the selected resale print. The API reloads every source observation referenced by a real locked print and evaluates its exact signed permission claim at the current UTC decision date. It verifies the archived intake trust-bundle bytes and signature, checks that the evidence digest, permission digest, grantor, and declared `credit_decision` use match, then replays every stored withdrawal claim for that permission digest. Missing source rows, missing or invalid claim/trust bytes, a future or expired permission, a mismatched digest, or an effective credit-decision withdrawal returns a hold and creates no new re-mark. Synthetic prints are labeled `SYNTHETIC_NOT_APPLICABLE` and do not claim external permission.

A permitted re-mark carries the full `computecredit-credit-decision-permission/1` report—including exact structured claims, archived public trust-bundle bytes, withdrawal history, evaluation date, and report digest—inside the immutable remark. The facility file carries the remark and the locked print. Offline facility replay recomputes the report digest and declared permission state from those archived bytes. This records a reproducible declared-use gate; the signature proves key control only and does not establish grantor authority, legal effect, source truth, or underwriting approval. Existing historical marks without this report remain historical records and do not gain a retroactive permission determination.


## Carry draw permission into ABS servicing-cash replay

When an ABS package includes facility exports, `verify_abs_package` links every servicing-repayment cash source to its facility posting by facility, posting reference, amount, receipt digest, and review status. The cross-component report now also follows the posting's immutable `review_id` to the facility's draw authorization and any recorded funding instructions. It includes the draw permission status and report digest, plus each funding-instruction reference, instruction digest, permission status, and permission-report digest. The lifecycle dossier's `cash_evidence_summary.draw_permission_to_servicing_cash` aggregates these links.

A present permission report must pass its own digest check; a modified funding permission report or mismatched funding-report digest fails replay. Missing legacy permission lineage stays visible as an open or unrecorded item, and it does not get silently promoted to a complete chain. The replay preserves the permission snapshot from the draw/funding date; later withdrawal claims do not rewrite an earlier decision. This proves only package-integrity and internal digest/reference linkage. It does not establish grantor authority, payment source truth, settlement, or lender acceptance. Recovery proceeds and RVI payouts have distinct facility-event joins and are not represented as draw-specific repayment links.


## Join recovery permission history to collected proceeds

For ABS cash sources of type `recovery_proceeds`, the facility cross-component link includes the exact recovery case ID and disposition ID in addition to the facility, disposition reference, amount, receipt digest, and receipt status. The lifecycle dossier uses that tuple to join the collected proceeds to a separately archived recovery-oracle replay. When the replay includes `permission_history_link`, the dossier carries its report digest, evaluation date, history status, facility/case link status, and replay-report digest into `cash_evidence_summary.recovery_permission_to_abs_cash`.

A missing replay, missing permission-history link, or ambiguous case/disposition match remains open. A linked permission-history report describes the supplied claims at its recorded evaluation date; it does not establish claim-set completeness, legal authority, legal effect, arm's-length sale truth, or payment settlement. The ABS cash-source receipt and the recovery-sale permission history remain distinct evidence claims.

## Bind lifecycle dossier custody and retention

The custody reviewer verifies the dossier archive first, then matches its exact ZIP SHA-256 to one `external_evidence_exports` copy in the retention manifest and confirms that copy's inventory reference is present in the runtime deployment inventory. It also runs the runtime-retention bundle reconciliation. The custody report includes the dossier archive and manifest digests, component count, exact copy reference and digest, declared disposition, review decision, and a self-digest. Keep the report with the archive and the source retention manifests; it is an external sidecar, not embedded in the dossier.

```sh
python -m packages.reviewer.lifecycle_dossier_custody lifecycle-dossier.zip runtime-review.json retention-review.json \
  --decision-replay-trust-bundle-sha256 <replay-trust-bundle-sha256> \
  --facility-receipt <sha256>=<path> \
  --cash-receipt <sha256>=<path> \
  --distribution-receipt <sha256>=<path> \
  --distribution-statement <sha256>=<path> \
  --facility-recovery-receipt <sha256>=<path> \
  --cash-correction-evidence <sha256>=<path> \
  --cash-correction-authority-document <sha256>=<path> \
  --correction-scenario-cash-receipt <sha256>=<path> \
  --correction-scenario-distribution-receipt <sha256>=<path> \
  --correction-scenario-distribution-statement <sha256>=<path>
```

Repeat byte inputs for every referenced digest. Add pinned `--trust-bundle`, `--disbursement-authorization-trust-bundle`, and `--servicing-receipt-trust-bundle` pairs when independent signature checks are required. Missing or mismatched bytes, a missing/multiple exact archive-copy match, or an inventory-reference mismatch prevents a reconciled report. A declared `delete` or `minimize` decision is reported as requiring external action verification; this tool does not observe the storage provider, execute deletion, authenticate policy authority, establish a legal hold, or prove that a reviewer accepted the disposition. A synthetic or open retention review remains open.

When an approved provider can issue an independently observed custody or disposition receipt, preserve its exact JSON bytes separately. The statement schema is [`retention-action-attestation.schema.json`](../computecredit-os/contracts/retention-action-attestation.schema.json). It binds the action (`copy_custody`, `legal_hold_custody`, `delete`, or `minimize`) to the exact archive digest, runtime inventory reference, canonical retention-copy digest, institution/deployment references, provider/method/action identifiers, distinct actor and observer, asserted action and observation times, and provider signature. The provider trust bundle uses format `computecredit-retention-action-trust/1` and is described by [`retention-action-trust.schema.json`](../computecredit-os/contracts/retention-action-trust.schema.json); pin the exact bundle bytes independently and only admit a key whose provider/signer association is active in that pinned bundle.

Add these arguments to the custody command above:

```sh
  --external-action-attestation provider-action.json \
  --external-action-trust-bundle provider-action-trust.json \
  --external-action-trust-bundle-sha256 <independently-delivered-trust-bundle-sha256>
```

The sidecar reports the raw attestation-file digest, signed statement digest, action, provider/signer reference, asserted times, and pinned trust-bundle digest. A missing action statement remains `NOT_SUPPLIED`; a mismatched action, archive/copy digest, provider key, trust pin, signature, or chronology fails closed. Signature verification establishes key control under the configured trust bundle and verifies declared byte bindings. It does not authenticate provider identity, trusted time, storage truth, legal/policy authority, action completeness, deletion of all copies, or institutional acceptance. Synthetic provider signatures remain synthetic evidence.

## Bind an independent institution observation

An institution observation is a second signed artifact. It is required in addition to the provider statement and must bind the same archive, retention copy, action, inventory reference, institution/deployment, provider action ID, canonical provider statement digest, exact raw provider statement file digest, and the observer reference named in that provider statement. The institutional signing key must differ from the provider action signing key, and the observation timestamp must follow the provider's declared observation. This makes the two claims independently replayable; it does not establish that the signer is the named person, has institutional authority, had physical access to the storage, or accurately observed the outcome.

The institution trust bundle has format `computecredit-institution-custody-observation-trust/1` and is pinned separately from the provider trust bundle. The strict statement and bundle schemas are [`retention-action-observation.schema.json`](../computecredit-os/contracts/retention-action-observation.schema.json) and [`retention-action-observation-trust.schema.json`](../computecredit-os/contracts/retention-action-observation-trust.schema.json). The signed outcome is one of `confirmed`, `not_confirmed`, or `inconclusive`; none is promoted into legal or retention-policy acceptance. The statement also binds the digest of separately held observation evidence. Supply the bytes when they are available to the authorized reviewer.

Add these arguments to the same custody command, alongside the provider action arguments:

```sh
  --institution-observation-attestation institution-observation.json \
  --institution-observation-trust-bundle institution-observation-trust.json \
  --institution-observation-trust-bundle-sha256 <independently-delivered-institution-trust-sha256> \
  --institution-observation-evidence <evidence-sha256>=<evidence-path>
```

The report records the raw institution statement file digest, signed statement digest, pinned institution trust digest, outcome, and whether evidence bytes matched the signed digest. Missing bytes are labeled `SIGNED_DIGEST_RECORDED_BYTES_NOT_SUPPLIED`; supplied mismatched bytes fail closed. An observation without a verified provider statement is rejected, as are provider digest substitution, unpinned/revoked keys, changed statement signatures, and an observation timestamp before the provider's declared observation. Synthetic institution observations remain synthetic, and even an institution-authorized label is only an input claim: key-to-person assignment, institutional authority, trusted time, storage truth, legal effect, and actual deletion remain open.

## Portable offline custody evidence bundle

Use a portable bundle when another reviewer needs the exact lifecycle archive, runtime/retention manifests, provider statement, institutional observation, pinned public trust bytes, and separate observation/receipt evidence together. Create a local `computecredit-lifecycle-custody-evidence-bundle-input/1` JSON spec (schema: [`lifecycle-dossier-custody-evidence-bundle-input.schema.json`](../computecredit-os/contracts/lifecycle-dossier-custody-evidence-bundle-input.schema.json)) with this shape:

```json
{
  "format": "computecredit-lifecycle-custody-evidence-bundle-input/1",
  "custody_inputs": {
    "dossier": "lifecycle-dossier.zip",
    "runtime_manifest": "runtime-review.json",
    "retention_manifest": "retention-review.json",
    "external_action_attestation": "provider-action.json",
    "external_action_trust_bundle": "provider-trust.json",
    "institution_observation_attestation": "institution-observation.json",
    "institution_observation_trust_bundle": "institution-trust.json",
    "institution_observation_evidence": "inspection-evidence.bin"
  },
  "verification_inputs": {
    "pins": {
      "decision_replay_trust_bundle_sha256": "<64-character digest>",
      "external_action_trust_bundle_sha256": "<64-character digest>",
      "institution_observation_trust_bundle_sha256": "<64-character digest>"
    },
    "artifact_inputs": [
      {"option": "--facility-receipt", "reference": "<64-character digest>=repayment-receipt.bin"},
      {"option": "--cash-receipt", "reference": "<64-character digest>=repayment-receipt.bin"}
    ],
    "recovery_cash_replay_records": [],
    "recovery_cash_replay_inputs": []
  }
}
```

Add each required pinned trust bundle path under `verification_inputs` (for example `disbursement_authorization_trust_bundle` and `servicing_receipt_trust_bundle`) and its exact SHA-256 under `pins`. Repeat `artifact_inputs` for every receipt, statement, correction, and authority document referenced by the dossier. For recovery cash replay, add each record path and each `{ "role": "...", "path": "..." }` evidence input. The bundle builder reads the exact bytes, checks any `SHA256=PATH` input immediately, and does not include local source paths in its manifest.

```sh
python -m packages.reviewer.lifecycle_dossier_custody_bundle create custody-bundle-input.json custody-evidence.zip
python -m packages.reviewer.lifecycle_dossier_custody_bundle verify custody-evidence.zip
```

The generated ZIP contains `bundle.json` and one content-addressed file per distinct byte sequence. Its manifest binds every role to its member and digest. The offline verifier rejects duplicate member names, symlinks, unsafe paths, missing or unreferenced files, byte-count/hash mismatch, excess compressed or expanded size, and a changed self-digest. It materializes members only inside a temporary directory and replays the existing lifecycle dossier custody verifier from those bytes; a portable bundle cannot replace the verifier or upgrade an evidence label. The bundle ZIP digest, manifest digest, custody report, and replay report digest are printed so an operator can retain or transmit the result separately.

Keep private keys out of the bundle. Trust inputs are public verification material and their pins must still come from a separate trusted channel. A successful replay proves consistency of this exact archive and its supplied inputs only. It does not authenticate the signers as people, establish policy authority or legal effect, prove provider storage/deletion truth or completeness, or close an institutional acceptance gate.

## Independently review and retain a portable custody replay

The bundle replay report is a machine result, not a reviewer decision. Keep the replay separate and have an independent reviewer sign a decision using `computecredit-lifecycle-custody-bundle-review/1`. The signer re-runs the bundle verifier and refuses to sign a report whose canonical digest or replay result differs. It binds the raw ZIP SHA-256, manifest digest, custody report digest, replay report digest, operator and reviewer references, decision, rationale, timestamp, and Ed25519 key ID. The exact reviewer trust file is supplied again as a digest pin during verification.

```sh
python -m packages.reviewer.lifecycle_dossier_custody_bundle verify custody-evidence.zip > custody-replay.json
python -m packages.reviewer.lifecycle_custody_bundle_review sign \
  custody-evidence.zip custody-replay.json reviewer:independent operator:preparer \
  /secure/reviewer-ed25519.key custody-review.json \
  --decision confirmed --rationale "Reviewed the replayed bundle and its component evidence limits."
python -m packages.reviewer.lifecycle_custody_bundle_review verify \
  custody-evidence.zip custody-replay.json custody-review.json reviewer-trust.json \
  <independently-obtained-reviewer-trust-sha256>
```

Do not include reviewer private keys in the evidence handoff. A synthetic key and declared reviewer name test the byte protocol only; they do not establish a person's identity, independence, or authority. A `disputed` decision is preserved as a negative review result and must not be rewritten as confirmation.

After offline verification, an authenticated officer can register the decision with `POST /api/v1/recovery/lifecycle-custody-bundle-reviews`. Submit the bundle digest, canonical replay report digest, manifest and custody report digests, raw review-attestation and reviewer-trust digests, declared operator/reviewer references, decision, and rationale. Production workspace authorization and custodian identity apply. The API appends a resource link keyed by `<bundle-sha256>:<review-attestation-file-sha256>` to the request's access-audit event and signs its registration claim. It records supplied digests; it does not verify the offline signature, independently replay the bundle, observe storage, or validate that the retention declaration is true.

The offline envelope verifier closes those byte-level seams. Prepare a strict `computecredit-lifecycle-custody-bundle-review-custody/1` packet matching [`lifecycle-custody-bundle-review-custody.schema.json`](../computecredit-os/contracts/lifecycle-custody-bundle-review-custody.schema.json). It references the bundle, replay report, offline reviewer attestation and trust file, API registration claim and API signer trust bundle, access-audit export, runtime and retention manifests, and exact retained review copy. Supply every distinct artifact as `--artifact SHA256=PATH`:

```sh
python -m packages.reviewer.lifecycle_custody_bundle_review_custody review-custody.json \
  --artifact <bundle-file-sha256>=custody-evidence.zip \
  --artifact <report-file-sha256>=custody-replay.json \
  --artifact <review-file-sha256>=custody-review.json \
  --artifact <remaining-declared-sha256>=<evidence-path>
```

The verifier independently replays the archive, validates the reviewer signature against the pinned trust bundle, verifies the API registration signature and route role, requires the unique allowed POST/outcome and resource link for the exact reviewer/bundle/review digests, and reconciles runtime and retention declarations with a byte-identical retained review copy. It reports retention as declared evidence only; a successful report does not prove a storage provider retained the bytes or that retention policy is institutionally approved. See [`lifecycle-custody-bundle-review.schema.json`](../computecredit-os/contracts/lifecycle-custody-bundle-review.schema.json) and [`lifecycle-custody-bundle-review-trust.schema.json`](../computecredit-os/contracts/lifecycle-custody-bundle-review-trust.schema.json) for the strict review and trust shapes.
