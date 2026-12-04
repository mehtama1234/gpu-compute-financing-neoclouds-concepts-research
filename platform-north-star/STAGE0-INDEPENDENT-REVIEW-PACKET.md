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
5. Complete the acceptance record below. State any difference from the expected behavior, any interpretation you reject, and whether you recommend closing Stage 0 mechanics. Do not represent this exercise as institutional evidence.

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
Recommendation for Stage 0 mechanics: ACCEPT / REJECT / INCONCLUSIVE
Reviewer signature or approved attestation reference:
```

## Gate rule

Stage 0 mechanics may be marked accepted only after a reviewer independent of the author reproduces the archive from a clean environment, both tamper attempts fail, and the reviewer confirms that hashes/signatures were not described as source authenticity, signer authority, or settled cash. Record the reviewer decision and evidence reference in the charter. An inconclusive or failed review leaves the gate open. Passing this gate does not satisfy lender, partner, production-control, recovery-tabletop, permissioned-sale, oracle-use, or repeat-payment milestones.
