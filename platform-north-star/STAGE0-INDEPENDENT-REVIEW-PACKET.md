# Stage 0 independent review packet

## Purpose and boundary

This packet lets a second operator reproduce the local synthetic lifecycle dossier without relying on the author's verification report. The current archive carries one synthetic servicing repayment through receipt review and an ABS remittance, with a byte-matched cross-component link. Review the supplied archive and record whether its mechanics and limitations are represented correctly. This is a software evidence exercise, not a credit decision, source-authenticity review, cash confirmation, or institutional approval.

The archive contains only fictional and explicitly synthetic material. The source snapshots are included so their CSV bytes and every included/excluded row mapping can be replayed. A matching digest proves byte correspondence, not who created the snapshot or whether a transaction settled. Signatures can be cryptographically checked, but their signer trust is not established by embedded keys.

## Artifact under review

- Archive: [`synthetic-lifecycle-dossier-stage0-v4.zip`](../computecredit-os/fixtures/synthetic-lifecycle-dossier-stage0-v4.zip)
- Archive file SHA-256: `304427f615ea0629326bcca392f5ea6b93b9209f8520d76c072f5d1eedbaad79`
- Internal dossier manifest SHA-256: `ce7311b1abf7b3cf604a373cb3c799174a21a79d7cc58df5c2e52b6eb8586a7c`
- Separate synthetic receipt bytes: [`synthetic-stage0-repayment-receipt.bin`](../computecredit-os/fixtures/synthetic-stage0-repayment-receipt.bin), SHA-256 `efad42c5dbc0c75bd3ea3f36cfc824b371fe7c3c4215596edebdf85fd27f8306`
- Format: `computecredit-lifecycle-dossier/2`
- Scope: two fictional facilities, synthetic servicing statements and source snapshots, one reviewed synthetic repayment linked by facility ID, posting reference, integer cents, receipt digest and status to an ABS remittance, synthetic ABS package, synthetic `resale_ltv/H100` oracle bundle, and one signed synthetic Aster Draw 04 replay bound to its exact facility draw. Facility postings total 44,000,000 cents; the ABS remittance collects 40,000,000 cents from the linked Aster posting. Both values are synthetic ledger claims and do not prove source authority, cash settlement, or custody. The nested replay trust pin is `9a56e6ebc6bc5b761a3a30aa6d463b8c124c051c283b83235dff4327ad5ab7a6`; the checked-in pin sidecar is for reproducibility only, so obtain the expected digest independently when conducting a review.

Do not use the checked-in verification report as an input to your review. Keep your own captured output and acceptance record separate from the source checkout.

## What this packet can and cannot close

The archive contains sealed facility exports, including recorded draw and authorization outcomes, plus a post-review signed synthetic Aster replay. The replay confirms offline signatures, comparison mechanics, and exact linkage to the saved Aster Draw 04; its `reviewer_matches_preparer` result is true, and `reviewer_independence` is `NOT_ESTABLISHED`. Both response keys are synthetic fixture keys. Therefore this archive is **not** a blind human credit-decision replay. A reviewer can see the saved outcomes while inspecting it. Passing this packet closes only the dossier-reproduction subgate, after an independent operator reproduces and accepts the result.

The source-only draw input is [`synthetic-blind-draw-challenge-v1.json`](../computecredit-os/fixtures/synthetic-blind-draw-challenge-v1.json), constrained by [`blind-draw-challenge.schema.json`](../computecredit-os/contracts/blind-draw-challenge.schema.json). It contains a fictional Cobalt request and synthetic source excerpts, but no saved call, exposure result, authorization, reviewer output, or answer key. The offline comparator binds responses to the raw challenge digest and checks calls, cents, actions, citations, and rationale. Responses can be Ed25519 signed and checked against a separately pinned trust bundle; a signature proves control of a private key over the response contents, not the named person's identity, authority, or independence. Before this can count as a replay, a separate preparer must record a synthetic original result in a controlled workspace and ensure the reviewer cannot read it. Give the reviewer only the challenge JSON, lock their calls, exposure, cited sources, required actions, and rationale, then compare with that separately saved result. The local demo workspace permits open seeded walkthrough access and cannot enforce this blind boundary; do not use it to claim an independently blinded replay. The previously published Aster outcome is not a blind challenge. No independent reviewer has completed either exercise. Keep Stage 0 open until both the dossier-reproduction subgate and the blinded decision-replay gate are independently accepted.

## Reproduction procedure

1. Obtain the archive from the link above. Verify its SHA-256 independently before opening it. A mismatch means stop and record `REJECTED`.
2. Obtain the separately listed synthetic receipt artifact and verify its digest independently. It is deliberately not embedded in the dossier. Use a clean Python 3.12 environment, not the author's working directory or database. From the `computecredit-os` directory, install the pinned dependencies and run the verifier:

   ```sh
   python -m venv /tmp/computecredit-stage0-review
   . /tmp/computecredit-stage0-review/bin/activate
   python -m pip install --require-hashes -r requirements-review.lock
   python -m tools.review_stage0_packet > /tmp/stage0-review-report.json
   ```

3. Inspect the report. It includes the exact archive digest, component/source/replay counts, row-level source replay status, synthetic cash link and distinct totals/statuses, signer/source trust limitations, three archive tamper results, and a separate receipt-byte tamper rejection. Tampered copies are temporary and deleted automatically. A successful command alone is not acceptance.
4. Confirm the independent copy matches the packet's archive file SHA-256, which binds the exact ZIP bytes. The tool separately checks the internal dossier manifest SHA-256. It uses the checked-in replay trust digest as a reproducibility input; obtain and compare the expected digest independently for an actual review. Preserve your own captured output and environment details. The third archive mutation confirms the embedded signed draw replay is covered by the outer dossier manifest. Receipt byte matching confirms only byte integrity, not who produced the receipt or whether funds settled.

The review lock is compiled for Python 3.12 from the pinned direct dependencies in `requirements.txt`; it pins transitive versions and accepted package hashes. When direct dependencies change, regenerate it from `computecredit-os` with `uv pip compile --python-version 3.12 --generate-hashes requirements.txt -o requirements-review.lock`, review the dependency diff, and rerun the clean review workflow. `make verify-review` checks locally that every direct requirement has the same version in the lock and every locked package has at least one SHA-256 artifact hash. This pins Python package artifacts for the review environment, not the operating system, Python interpreter build, or verifier source checkout.
5. Complete the acceptance record below. State any difference from the expected behavior, any interpretation you reject, and whether you recommend accepting the dossier-reproduction subgate. Do not recommend closing full Stage 0 on the basis of this packet alone, and do not represent this exercise as institutional evidence.

## Blinded draw replay procedure

1. Before handoff, validate the challenge structure with `python -m packages.reviewer.verify_blind_draw_challenge fixtures/synthetic-blind-draw-challenge-v1.json`. This checks dates, rack/source scope, source excerpts, and synthetic labels; it does not evaluate a decision. Record the output digest.
2. Have a preparer record a synthetic initial call, exposure, rationale, and cited source indices in a response that follows [`blind-draw-response.schema.json`](../computecredit-os/contracts/blind-draw-response.schema.json), with role `PREPARER`. Sign that response with the preparer's key and create a private comparator:

   ```sh
   python -m packages.reviewer.blind_draw_review prepare \
     fixtures/synthetic-blind-draw-challenge-v1.json \
     --preparer-response /protected/preparer-response-signed.json \
     --answer-key /protected/stage0-answer-key.json \
     --trust-bundle /protected/review-trust.json \
     --trust-bundle-sha256 TRUST_BUNDLE_SHA256
   ```

   The command refuses to overwrite an existing answer key and creates it with mode `0600`. This is only a filesystem safeguard, not protection from the same user, an administrator, or a compromised machine. Use separate accounts and a controlled workspace; if the reviewer can read the answer key, the exercise is not blind.
3. Give the reviewer only [`synthetic-blind-draw-challenge-v1.json`](../computecredit-os/fixtures/synthetic-blind-draw-challenge-v1.json). Do not give the sealed lifecycle dossier, its verification report, prior calls, or any answer key before the reviewer submits.
4. Ask the reviewer to complete a separate response matching the schema with role `INDEPENDENT_REVIEWER` before revealing any saved outcome:

   | Rack | Requested cents | Call | Exposure cents | Required action | Cited source titles/excerpts | Rationale |
   |---|---:|---|---:|---|---|---|
   | C-01 | 98000000 | | | | | |
   | C-02 | 64000000 | | | | | |

   Also record the total funded and held cents, the policy version used, and any missing or conflicting evidence the reviewer identifies.
5. Lock and sign the response with the reviewer's own key, retaining its digest. The offline response timestamp and respondent reference are declared in the signed bytes, but the signature does not prove the actual time or a human identity. Only then reveal the separately saved Cobalt result and run:

   ```sh
   python -m packages.reviewer.blind_draw_review compare \
     fixtures/synthetic-blind-draw-challenge-v1.json \
     --answer-key /protected/stage0-answer-key.json \
     --answer-key-sha256 RECORDED_ANSWER_KEY_SHA256 \
     --reviewer-response /protected/reviewer-response.json \
     --report /protected/stage0-comparison.json \
     --trust-bundle /protected/review-trust.json \
     --trust-bundle-sha256 TRUST_BUNDLE_SHA256
   ```

   The comparison is also written with mode `0600`; it checks signatures against the pinned role/reference keys and compares calls, integer-cent exposure, required actions, source citations, and rationale against the challenge-bound preparer response. Record matches and disagreements separately; do not overwrite either response.
6. Have the same reviewer independently inspect the servicing snapshot replay, exception, recovery links, ABS membership, and oracle evidence in the dossier. Record whether each transition is supported by the included synthetic sources and whether the report's limits were interpreted correctly.

If the reviewer has already seen the sealed outcome, label the exercise `NOT_BLINDED` and do not count it toward the blind replay gate. This remains a synthetic software challenge, not a lender replay or partner outcome.

### Establish response keys and a pinned trust bundle

The `blind_draw_review keygen` command creates one Ed25519 key pair for each response role. Transfer the preparer and reviewer private keys separately and keep each with its operator. Create the public trust bundle only after verifying both public entries; the tool prints the bundle digest. Record that digest using a channel separate from the bundle and pass it to both `prepare` and `compare`.

```sh
python -m packages.reviewer.blind_draw_review keygen \
  --role PREPARER --respondent-reference preparer-01 \
  --private-key /protected/preparer.key --public-entry /protected/preparer-public.json
python -m packages.reviewer.blind_draw_review keygen \
  --role INDEPENDENT_REVIEWER --respondent-reference reviewer-02 \
  --private-key /protected/reviewer.key --public-entry /protected/reviewer-public.json
python -m packages.reviewer.blind_draw_review trust-bundle \
  --preparer-public /protected/preparer-public.json \
  --reviewer-public /protected/reviewer-public.json \
  --output /protected/review-trust.json
python -m packages.reviewer.blind_draw_review sign \
  /protected/preparer-response.json --private-key /protected/preparer.key \
  --output /protected/preparer-response-signed.json
```

Private keys and the answer key are created with filesystem mode `0600`, but that only limits access under the current operating system account model. A pinned key establishes attribution to that public key under the externally supplied trust decision. It does not establish who controlled the key, reviewer independence, institutional authorization, or accuracy of the declared timestamp. The unsigned comparator path is for mechanics testing only.

After the reviewer has locked and signed, create a portable archive and verify it in a clean environment. The archive includes the challenge, signed preparer and reviewer responses, disclosed answer key, public trust bundle, comparison, and a component manifest. Verification recomputes the comparison offline and requires the trust bundle digest from its separate channel:

```sh
python -m packages.reviewer.blind_draw_dossier package \
  fixtures/synthetic-blind-draw-challenge-v1.json \
  --answer-key /protected/stage0-answer-key.json \
  --answer-key-sha256 ANSWER_KEY_SHA256 \
  --reviewer-response /protected/reviewer-response-signed.json \
  --trust-bundle /protected/review-trust.json \
  --trust-bundle-sha256 TRUST_BUNDLE_SHA256 \
  --output /protected/stage0-signed-replay.zip

python -m packages.reviewer.blind_draw_dossier verify \
  /protected/stage0-signed-replay.zip \
  --trust-bundle-sha256 TRUST_BUNDLE_SHA256
```

The archive manifest detects component edits, and verification also checks both signatures and reruns the decision comparison. Transfer the archive digest separately if later byte-for-byte integrity is needed. A digest and valid key signatures do not establish synthetic-source truth or authority, human identity, reviewer independence, trusted time, or lender use.

## Acceptance record template

Keep the completed record outside the repository unless the reviewer explicitly authorizes publication. Do not commit personal or confidential reviewer details here.

```text
Review date (UTC):
Reviewer organization / role:
Independence from dossier author (describe):
Archive SHA-256 observed:
Verifier version / source commit:
Operating system and Python version:
Source worktree clean: yes / no / unavailable
Verifier source SHA-256:
Review runner SHA-256:
Requirements lock SHA-256:
Verifier exit status:
Component count / servicing source count:
Source replay results:
Component tamper result:
Source snapshot tamper result:
Signed draw replay tamper result:
Signer trust / source authenticity conclusions were correctly limited: yes / no
Evidence outputs retained at:
Exceptions or interpretation differences:
Recommendation for dossier-reproduction subgate: ACCEPT / REJECT / INCONCLUSIVE
Blinded decision replay independently completed: yes / no
Blinded decision replay evidence reference (if any):
Reviewer signature or approved attestation reference:
```

## Gate rule

The dossier-reproduction subgate may be marked accepted only after a reviewer independent of the author reproduces the archive from a clean environment, the component, source snapshot, signed draw replay, and external receipt-byte tamper attempts fail, and the reviewer confirms that hashes/signatures were not described as source authenticity, signer authority, or settled cash. Full Stage 0 also requires the separate blinded decision replay described above. Record each reviewer decision and evidence reference in the charter. An inconclusive or failed review leaves the applicable gate open. Neither Stage 0 subgate satisfies lender, partner, production-control, recovery-tabletop, permissioned-sale, oracle-use, or repeat-payment milestones.
