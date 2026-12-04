# Stage 0 independent review packet

## Purpose and boundary

This packet lets a second operator reproduce the local synthetic lifecycle dossier without relying on the author's verification report. Review the supplied archive and record whether its mechanics and limitations are represented correctly. This is a software evidence exercise, not a credit decision, source-authenticity review, cash confirmation, or institutional approval.

The archive contains only fictional and explicitly synthetic material. The source snapshots are included so their CSV bytes and every included/excluded row mapping can be replayed. A matching digest proves byte correspondence, not who created the snapshot or whether a transaction settled. Signatures can be cryptographically checked, but their signer trust is not established by embedded keys.

## Artifact under review

- Archive: [`synthetic-lifecycle-dossier-stage0-v2.zip`](../computecredit-os/fixtures/synthetic-lifecycle-dossier-stage0-v2.zip)
- SHA-256: `0c031cd83f49500e296a92c6b426a98dc67c20a884f4f7fef054d19bde2342e`
- Format: `computecredit-lifecycle-dossier/2`
- Scope: two fictional facilities, synthetic servicing statements and source snapshots, synthetic ABS package, and synthetic `resale_ltv/H100` oracle bundle.

Do not use the checked-in verification report as an input to your review. Keep your own captured output and acceptance record separate from the source checkout.

## What this packet can and cannot close

The archive contains sealed facility exports, including recorded draw and authorization outcomes. Therefore this procedure is an independent reproduction of dossier integrity, servicing source-row mapping, and component linkage; it is **not** a blind credit-decision replay. A reviewer can see the saved outcomes while inspecting the archive. Passing this packet closes only the dossier-reproduction subgate.

The source-only draw input is [`synthetic-blind-draw-challenge-v1.json`](../computecredit-os/fixtures/synthetic-blind-draw-challenge-v1.json), constrained by [`blind-draw-challenge.schema.json`](../computecredit-os/contracts/blind-draw-challenge.schema.json). It contains a new fictional Cobalt request and synthetic source excerpts, but no saved call, exposure result, authorization, reviewer output, or answer key. No comparator is checked into the repository; validating the challenge only proves that the input is complete and explicitly synthetic. The `blind_draw_review prepare` command can store a separate preparer response as a private answer key, and `compare` can compare a later response. Those files are not signed or identity-authenticated. Before this can count as a replay, a separate preparer must record a synthetic original result in a controlled workspace and ensure the reviewer cannot read it. Give the reviewer only the challenge JSON, lock their calls, exposure, cited sources, and required actions, then compare with that separately saved result. The local demo workspace permits open seeded walkthrough access and cannot enforce this blind boundary; do not use it to claim a blinded replay. The previously published Aster outcome is not a blind challenge. No independent reviewer has completed either exercise. Keep Stage 0 open until both the dossier-reproduction subgate and the blinded decision-replay gate are independently accepted.

## Reproduction procedure

1. Obtain the archive from the link above. Verify its SHA-256 independently before opening it. A mismatch means stop and record `REJECTED`.
2. Use a clean Python 3.12 environment, not the author's working directory or database. From the `computecredit-os` directory, install the pinned dependencies and run the verifier:

   ```sh
   python -m venv /tmp/computecredit-stage0-review
   . /tmp/computecredit-stage0-review/bin/activate
   python -m pip install -r requirements.txt
   python -m packages.reviewer.lifecycle_dossier verify fixtures/synthetic-lifecycle-dossier-stage0-v2.zip > /tmp/stage0-review-report.json
   ```

3. Inspect the report. Confirm that integrity is verified, there are four components and two servicing sources, and both source checks report `SNAPSHOT_AND_ALL_ROWS_MATCHED`. Confirm the report keeps `signer_trust` as `NOT_ESTABLISHED`, `source_authenticity` as `NOT_ESTABLISHED_BY_DOSSIER`, and scope as not institutional evidence. A successful command alone is not acceptance.
4. Test rejection independently. Make two separate copies of the archive. In the first copy, append a single space to `components/facility-01.json` inside the ZIP. In the second copy, append a line-feed byte to either `sources/servicing-<digest>.csv` entry. Do not update `manifest.json`. Run the verifier against each copy. Each must fail with a digest mismatch. Preserve the exact commands, outputs, and copy hashes with your review record.
5. Complete the acceptance record below. State any difference from the expected behavior, any interpretation you reject, and whether you recommend accepting the dossier-reproduction subgate. Do not recommend closing full Stage 0 on the basis of this packet alone, and do not represent this exercise as institutional evidence.

## Blinded draw replay procedure

1. Before handoff, validate the challenge structure with `python -m packages.reviewer.verify_blind_draw_challenge fixtures/synthetic-blind-draw-challenge-v1.json`. This checks dates, rack/source scope, source excerpts, and synthetic labels; it does not evaluate a decision. Record the output digest.
2. Have a preparer record a synthetic initial call, exposure, rationale, and cited source indices in a response that follows [`blind-draw-response.schema.json`](../computecredit-os/contracts/blind-draw-response.schema.json), with role `PREPARER`. Save it separately and create a private comparator:

   ```sh
   python -m packages.reviewer.blind_draw_review prepare \
     fixtures/synthetic-blind-draw-challenge-v1.json \
     --preparer-response /protected/preparer-response.json \
     --answer-key /protected/stage0-answer-key.json
   ```

   The command refuses to overwrite an existing answer key and creates it with mode `0600`. This is only a filesystem safeguard, not protection from the same user, an administrator, or a compromised machine. Use separate accounts and a controlled workspace; if the reviewer can read the answer key, the exercise is not blind.
3. Give the reviewer only [`synthetic-blind-draw-challenge-v1.json`](../computecredit-os/fixtures/synthetic-blind-draw-challenge-v1.json). Do not give the sealed lifecycle dossier, its verification report, prior calls, or any answer key before the reviewer submits.
4. Ask the reviewer to complete and sign or timestamp a separate response matching the schema with role `INDEPENDENT_REVIEWER` before revealing any saved outcome:

   | Rack | Requested cents | Call | Exposure cents | Required action | Cited source titles/excerpts | Rationale |
   |---|---:|---|---:|---|---|---|
   | C-01 | 98000000 | | | | | |
   | C-02 | 64000000 | | | | | |

   Also record the total funded and held cents, the policy version used, and any missing or conflicting evidence the reviewer identifies.
5. Lock the response with an approved reviewer attestation and retain its digest. The offline response timestamp and respondent reference are declarations unless separately authenticated. Only then reveal the separately saved Cobalt result and run:

   ```sh
   python -m packages.reviewer.blind_draw_review compare \
     fixtures/synthetic-blind-draw-challenge-v1.json \
     --answer-key /protected/stage0-answer-key.json \
     --answer-key-sha256 RECORDED_ANSWER_KEY_SHA256 \
     --reviewer-response /protected/reviewer-response.json \
     --report /protected/stage0-comparison.json
   ```

   The comparison is also written with mode `0600`; it checks calls, integer-cent exposure, required actions, and source citations against the challenge-bound preparer response. Record matches and disagreements separately; do not overwrite either response.
6. Have the same reviewer independently inspect the servicing snapshot replay, exception, recovery links, ABS membership, and oracle evidence in the dossier. Record whether each transition is supported by the included synthetic sources and whether the report's limits were interpreted correctly.

If the reviewer has already seen the sealed outcome, label the exercise `NOT_BLINDED` and do not count it toward the blind replay gate. This remains a synthetic software challenge, not a lender replay or partner outcome.

## Acceptance record template

Keep the completed record outside the repository unless the reviewer explicitly authorizes publication. Do not commit personal or confidential reviewer details here.

```text
Review date (UTC):
Reviewer organization / role:
Independence from dossier author (describe):
Archive SHA-256 observed:
Verifier version / source commit:
Operating system and Python version:
Verifier exit status:
Component count / servicing source count:
Source replay results:
Component tamper result:
Source snapshot tamper result:
Signer trust / source authenticity conclusions were correctly limited: yes / no
Evidence outputs retained at:
Exceptions or interpretation differences:
Recommendation for dossier-reproduction subgate: ACCEPT / REJECT / INCONCLUSIVE
Blinded decision replay independently completed: yes / no
Blinded decision replay evidence reference (if any):
Reviewer signature or approved attestation reference:
```

## Gate rule

The dossier-reproduction subgate may be marked accepted only after a reviewer independent of the author reproduces the archive from a clean environment, both tamper attempts fail, and the reviewer confirms that hashes/signatures were not described as source authenticity, signer authority, or settled cash. Full Stage 0 also requires the separate blinded decision replay described above. Record each reviewer decision and evidence reference in the charter. An inconclusive or failed review leaves the applicable gate open. Neither Stage 0 subgate satisfies lender, partner, production-control, recovery-tabletop, permissioned-sale, oracle-use, or repeat-payment milestones.
