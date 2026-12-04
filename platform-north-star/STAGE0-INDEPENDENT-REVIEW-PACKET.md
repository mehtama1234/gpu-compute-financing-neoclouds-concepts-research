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

The charter's full Stage 0 gate also requires an independent reviewer to derive the draw calls and each included transition from frozen decision-date source evidence without seeing the original recommendation first. That requires a separate reviewer challenge built from the frozen source packet, with the original decision withheld until the reviewer records their calls. This repository packet does not yet include such a blinded source-only challenge artifact, and no reviewer has completed one. Keep Stage 0 open until both the dossier-reproduction subgate and the blinded decision-replay gate are independently accepted.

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
