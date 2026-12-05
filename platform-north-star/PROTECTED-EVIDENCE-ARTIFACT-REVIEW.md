# Protected Evidence Artifact Review

The end-to-end evidence register stores protected references and SHA-256 digests, not institutional evidence bytes. When authorized to inspect an artifact in its approved secure location, an operator can compare the file bytes to the digest without copying the file into this repository:

```sh
cd computecredit-os
python -m packages.reviewer.end_to_end_evidence \
  ../platform-north-star/END-TO-END-EVIDENCE-REGISTER.json \
  --artifact SHA256=AUTHORIZED_LOCAL_FILE
```

Repeat `--artifact` for each distinct digest. The tool rejects digests not referenced by the register, changed bytes, duplicate supplied digests, unreadable files, and files larger than 128 MiB. Its JSON report contains protected references, digests, gate IDs, and one of `ARTIFACT_BYTES_MATCHED_UNVERIFIED` or `ARTIFACT_NOT_SUPPLIED`; it does not print file paths or artifact contents.

A matching digest establishes byte equality with the declared digest only. It does not establish who created the artifact, authority to share or use it, completeness, accuracy, permission scope, settlement, or human acceptance. Keep source records and any working copies in the institution's approved secure environment, follow its retention/deletion controls, and never commit confidential material or replace pseudonymous protected references with names or contact details. Synthetic files verify the tool mechanics only and cannot close an institutional gate.
