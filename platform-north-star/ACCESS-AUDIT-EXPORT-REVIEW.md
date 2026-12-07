# Access-audit export review

## Purpose and boundary

The production API exposes a workspace-admin-only, paginated access-audit export at `GET /api/v1/security/access-audit`. Each page includes its input `cursor`, `records`, and `next_cursor`. Records join an access attempt to its response outcome when present and carry request-to-resource links from business transactions.

This offline verifier checks the captured page sequence and record structure. It can detect a missing continuation page, a disconnected/reordered cursor, duplicate request IDs, workspace mixing, malformed or partial outcomes, chronology errors, request/resource attribution mismatches, and differences between identity/policy fields repeated in the attempt and outcome rows. It checks that denied HTTP outcomes use the expected denial status codes. For each request with an idempotency reservation, it also derives `RECORDED`, `BUSINESS_LINK_COMMITTED`, or `INDETERMINATE` from the exported response outcome and business resource links, and lists linked resource references. This derivation mirrors the live caller-scoped write-status view. `BUSINESS_LINK_COMMITTED` establishes only that a business link was recorded with the transaction; it does not establish the intended business effect, correctness, or settlement. It cannot authenticate the endpoint or operator, prove the API returned every database row, detect deletion before export, establish an independently controlled collection time, or validate the truth of a business event. Keep those source and custody questions in the institution-controlled review record.

Do not put real exported audit pages in this repository or CI. Retain them only in the institution's approved restricted evidence store.

## Capture and verify

1. Use the institution-approved identity and API client to request the first page with the intended `limit` (maximum 200) and no cursor. Record the deployment/workspace reference, collector, collection time, approved query window, API version, and evidence-store reference outside this repository.
2. Save each returned page in order in a JSON object shaped as `{"pages": [PAGE_1, PAGE_2]}`. When a page has a non-null `next_cursor`, use both `before` and `before_request_id` from that object to request the next page. Confirm that the next response's `cursor` exactly corresponds to the prior page's `next_cursor`. Continue until `next_cursor` is null. Do not silently drop failed, repeated, or empty requests; preserve the issue in the review record.
3. In a clean checkout, run:

   ```sh
   python -m packages.reviewer.access_audit_export /protected/access-audit-export.json \
     --workspace-id EXPECTED_WORKSPACE_REFERENCE \
     > /protected/access-audit-review.json
   ```

   The report contains `input_sha256` and `input_bytes` for the exact raw JSON file. Record that digest with the report in the institution-controlled evidence record; it binds the report to those bytes but does not authenticate their source. A zero exit status means the supplied page structure is contiguous and complete according to its cursor chain, and cross-record checks passed. `STRUCTURE_VALID` means all included requests have outcomes. `STRUCTURE_VALID_WITH_SELF_EXPORT_PENDING` permits exactly the first record on the first page to lack an outcome when it is the allowed `GET /api/v1/security/access-audit` request itself; the endpoint captures its response outcome only after returning the page. This status reports `COMPLETE_EXCEPT_SELF_EXPORT` and does not imply the API request ultimately succeeded. `STRUCTURE_VALID_WITH_OPEN_OUTCOMES` identifies other attempts lacking outcomes and exits nonzero. `INVALID` indicates a broken export sequence, an improperly placed self-export marker, or another inconsistency. Keep the raw export and report together in the approved restricted evidence store.
4. Review `write_recovery_states` and `write_recovery_state_counts` against any caller's separately captured status result. Investigate `INDETERMINATE` rows through approved business records, and do not retry writes until the operator reconciles the original request. Review `BUSINESS_LINK_COMMITTED` rows against the linked business record. Have the institution's independent reviewer compare the report to the capture record, inspect any open outcomes, and record scope, limitations, findings, and acceptance in the institution's controlled system. Do not turn a structurally valid report into an authenticity or completeness claim.

## Review record template

| Field | Value or opaque evidence reference |
|---|---|
| Deployment/workspace and approved query scope | |
| Collector and authorized identity reference | |
| First/last page capture timestamps | |
| Raw page export evidence reference and retention expiry | |
| Verifier revision and report evidence reference | |
| Page/record count and outcome coverage | |
| Missing outcomes, failed requests, or collection gaps | |
| Source authenticity and omission limitations acknowledged | |
| Independent reviewer, date, findings, and acceptance reference | |
| Institution control-owner decision and date | |

A completed local report remains operator-supplied diagnostic evidence until a named institution reviewer accepts the collection and interpretation. It does not close the institution's audit-delivery, retention, or production-control gate by itself.
