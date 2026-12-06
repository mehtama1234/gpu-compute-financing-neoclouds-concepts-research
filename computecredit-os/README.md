# ComputeCredit OS

An institutional credit terminal for GPU-backed financing. Its five product workspaces share deal identifiers, source-document hashes, collateral records and recovery cases. The research labs have deterministic scenario outputs tracked in [`lab-verification-results.json`](../data/exports/lab-verification-results.json); these are synthetic research artifacts, not lender outcomes or market observations.

## Start with Docker

Run these commands from `computecredit-os/` in the research checkout. The Compose profile uses PostgreSQL 16, Redis, an async FastAPI service and Next.js 15. Generate a URL-safe database password once and keep it in the checkout-local, ignored `.env`.

```sh
# First launch in a fresh checkout
python -c "from pathlib import Path; import secrets; p=Path('.env'); p.open('x').write('POSTGRES_PASSWORD='+secrets.token_hex(32)+'\n')"
docker compose up -d --build
docker compose exec api python -m apps.api.seed
```

Open **http://localhost:3000** for the terminal and **http://localhost:8000/docs** for OpenAPI. `/health` is a liveness check; wait for `/health/ready` to return 200 before seeding or routing traffic because it also verifies that the application database is at the current migration head. If the API container is still migrating when the seed command runs, repeat the seed after readiness succeeds. The seed reuses stable deal IDs. `make dev` and `make seed` wrap the Compose commands.

This Compose stack is for a local demo: by default the API runs migrations and application requests with the same database role, and the services are bound to loopback. Do not use it as the production isolation boundary. Set `NEXT_PUBLIC_API_URL` before building the web image and `WEB_ORIGINS` for browser origins. Production deployments must use separate migration/application database roles, a fresh database and isolated storage per workspace, a trusted identity gateway and TLS ingress. In production, set `APPLICATION_DATABASE_URL` for runtime requests and `MIGRATION_DATABASE_URL` for Alembic; startup requires both, rejects matching database usernames, and checks the PostgreSQL runtime role for superuser, `BYPASSRLS`, CREATE, application-object ownership, required table DML/sequence grants, unneeded table privileges, and runtime execution of only the approved security-definer cleanup routine. This checks the documented grant baseline, not table-by-table least privilege or an institution's deployment acceptance. The local stack leaves these variables empty and uses its demo URL. Production Compose must also receive the three role-specific KMS key ARNs and use a workload identity with only the signing permissions; do not inject or commit signing private keys.

## Local startup

Use Python 3.12, Node 22 and npm. From this directory, create and activate a virtual environment, then run the following commands. On Windows activate with `.venv\Scripts\Activate.ps1`. On macOS or Linux use `source .venv/bin/activate`.

```sh
python -m venv .venv
# Activate the environment before the next command
python -m pip install -r requirements.txt
python -m alembic upgrade head
python -m apps.api.seed
python -m uvicorn apps.api.main:app --host 127.0.0.1 --port 8000
```

In a second terminal at the same project root:

```sh
npm --prefix apps/web ci
npm --prefix apps/web run build
npm --prefix apps/web start
```

The local default is a SQLite file. To run PostgreSQL locally, set `DATABASE_URL=postgresql+asyncpg://USER:PASSWORD@HOST:5432/DATABASE` before migration, seeding and API startup. `WEB_ORIGINS` is a comma-separated list of permitted web origins. Set `NEXT_PUBLIC_API_URL` before building the browser bundle if the API origin changes. The optional TimescaleDB conversion script is in `migrations/optional_timescale.sql`. Production uses a fresh, dedicated database per workspace. First startup refuses to bind a database that already contains application records; after binding, the immutable workspace row rejects a different workspace ID pointed at that database. This is a single-workspace deployment boundary and does not provide row-level tenant isolation.

`make verify-synthetic-tenant-isolation` exercises workspace binding with temporary SQLite databases and signed synthetic requests that read a synthetic facility row. CI also creates and drops two disposable PostgreSQL databases and checks the matching read plus cross-workspace and ungranted denials before query. The PostgreSQL rehearsal requires a local test URL whose database name ends in `_test`, never runs when `COMPUTECREDIT_MODE=production`, and does not prove deployed cross-institution isolation or institutional acceptance.

## Workspaces

| Workspace | How to exercise it |
| --- | --- |
| Deal room | Select a deal, upload an offtake or colocation text file or text PDF, then click a finding to highlight its evidence. The absence of a required clause produces an empty span. Upload a BOM as a JSON array or delimited table with item, invoice, fair and warranty_transferable fields. Recalculate five capital structures under a cancellation scenario. |
| Collateral | Choose SKU, OEM tier, rack kW and first shipment date. Change technology age to move along the curve. Import a JSON array with sku, oem_tier, rack_kw, technology_months, cleared_usd and source for each comparable. The three bands use the inclusive quartiles of matched sales. Fewer than three comparable observations leaves a gap. |
| Radar | Select Cinder to see a 45-day substation slip and days-to-pay drift. The WebSocket sends the latest committed reading. An authenticated collector can POST fresh readings to the deal's telemetry endpoint. |
| Recovery | Select a seeded case or trigger one through the API. Advance using the expected current step and an evidence reference. Two distinct custodians approve the borrower-default release. A separate designated operator receives the one-time release. The branches produce draft equipment-damage, default-protection or liquidation claim packets. |
| Oracle | Compare hourly rental and hardware resale series, normalized to their own first observation. Submit a three-day trade window for one family and SKU. Ten independent participants, at least 100 volume units and trades on at least two dates are application policy defaults. Each final VWAP weight is capped at 10%. PostgreSQL and SQLite reject updates and deletes of locked prints. |

Recovery dispositions can be linked to SKU-level resale evidence through `POST /api/v1/oracle/recovery-observations`. Multiple SKU observations collectively reconcile all disposition serials and net proceeds before any linked observation can settle. `unit_proceeds_cents` is net proceeds; records with a permission claim, and all production observed records, must also provide `unit_gross_proceeds_cents` and `unit_costs_cents`, with the API checking gross less costs equals net. Offline witness verification recomputes the same relation. Legacy records without the pair remain explicitly `LEGACY_NET_ONLY`; they do not establish cost completeness. Each observation also includes independent-buyer and sharing-permission assertions, an evidence reference, and an evidence SHA-256. New real-sale permission claims must include a grantor signature over the claim, which the API verifies using the configured `ORACLE_PERMISSION_TRUST_BUNDLE_PATH` and `ORACLE_PERMISSION_TRUST_BUNDLE_SHA256`. The signature is checked again when settling a print. It proves control of a key configured for that grantor reference, not legal authority or the meaning of the permission document. Custodians can inspect a private review packet at `GET /api/v1/oracle/recovery-observations/{observation_id}`. Non-synthetic observations require two distinct custodian reviews through `POST /api/v1/oracle/recovery-observations/{observation_id}/review` before `POST /api/v1/oracle/recovery-ticks` can include them. Each review binds to a canonical SHA-256 of the complete observation packet. The public print retains observation IDs, review IDs, evidence references, packet hashes, and an explicit `synthetic` flag while excluding serials and participant IDs. Its signed index verifier checks the two distinct acceptances and matching packet hashes for every observation. A custodian can retrieve a private calculation witness from `GET /api/v1/oracle/indices/resale_ltv/{sku}/recovery-witness/{day}`; it contains serial and participant data and must only be transferred through an approved private channel. With the signed bundle, witness, platform trust bundle, and grantor permission trust bundle saved locally, run `python -m packages.reviewer.verify_oracle_witness BUNDLE.json WITNESS.json --trust-bundle PLATFORM-TRUST.json --trust-bundle-sha256 PLATFORM-DIGEST --permission-trust-bundle GRANTOR-TRUST.json --permission-trust-bundle-sha256 GRANTOR-DIGEST`. To compare separately held permission-document bytes with a claim in the witness, repeat `--permission-record SHA256=PATH`; a matching digest does not establish legal authority, approved scope, source truth, or institutional acceptance. The witness remains private and should only be transferred through an approved private channel. This adapter records asserted evidence metadata; it does not authenticate buyer identity or turn synthetic observations into market evidence.

When a recovery sale must also be joined to an exact facility disposition and collateral record, pass each private facility package through `--facility-package FACILITY.json`. This mode requires a separately obtained, digest-pinned role trust bundle using `--trust-bundle TRUST.json --trust-bundle-sha256 DIGEST`; it verifies the facility package replay and signer role/key trust before emitting the linkage report. The report carries recovery-receipt review signature statuses forward from each verified facility package, so trustee reviewers can distinguish a signed review claim from a legacy unsigned review. Supply referenced servicing snapshots as `--servicing-source SHA256=PATH`, servicing receipt bytes as `--receipt-record SHA256=PATH`, and recovery proceeds receipt bytes as `--recovery-receipt SHA256=PATH`. Receipt bytes referenced by reviewed facility entries must be supplied and digest-matched by default. `--allow-missing-facility-receipt-records` is inspection-only and reports incomplete servicing or recovery receipt-byte coverage. Recovery receipt bytes are reported as `ARTIFACT_DIGEST_MATCHED_UNVERIFIED`; the report never treats those bytes as verified cash settlement. Signer trust establishes the key’s configured role/status in that pinned bundle, not the signer’s real-world authority; byte matches do not prove source authenticity or cash settlement.

## Data and operating assumptions

The ledger at `../research/papers-and-findings/PAPERS-AND-FILINGS-LEDGER.md` supplies the benchmark references shown for each deal. The three borrowers are fictional scenarios. Seeded invoices, serials, telemetry and cleared trades are simulations. Use a fresh, dedicated database per institutional workspace in live operations; never point two workspace deployments at the same database. The initial collateral chart uses the lab02 decay scenario with explicitly simulated dispersion. Import arm's-length observations to value a real portfolio. The application does not include the underlying 76,775-transaction commercial dataset. The ordinary `POST /api/v1/oracle/ticks` path requires `synthetic: true`, carries that label into the locked print and signed bundle, and rejects unreviewed observed trade windows. Use the separate recovery observation workflow for permissioned resale evidence; rental trade observations still need a reviewed ingestion path.

The clause catalog implements 32 colocation and 12 offtake deterministic review checks grounded in the repository's contract materials. PDF spans are offsets into extracted Unicode text. Scanned image-only PDFs require OCR upstream. Credit structures and RVI floors are scenario calculations. Quotes are underwriting submissions with supporting records. The recovery state machine uses database transactions, expected-step checks and an append-only event log. The live radar reads committed database observations on a two-second interval.

## Authenticated deployment

Set `COMPUTECREDIT_MODE=production`, `COMPUTECREDIT_WORKSPACE_ID`, `IDENTITY_ASSERTION_ISSUER` and `IDENTITY_ASSERTION_PUBLIC_KEYS` (a JSON map of key IDs to raw Ed25519 public-key hex). Give each institutional workspace a fresh, dedicated database and deployment. First startup checks the runtime PostgreSQL role, then binds an empty database to that workspace; a privileged role, populated unbound database, or workspace mismatch fails closed. A trusted gateway must validate the user's OIDC session and MFA, then mint a short-lived EdDSA JWT with `sub`, one allowed `role`, `workspace_id`, unique `jti`, `amr` containing `mfa`, configured `iss`, audience `computecredit-workspace`, and `iat`/`exp` no more than five minutes apart. Send it in `X-Workspace-Assertion` for API requests; WebSocket requests send it as the `credit.<assertion>` subprotocol. Static `WORKSPACE_TOKEN_HASHES` credentials are not accepted for production requests.

The gateway may include an exact `resource_grants` claim. Grants contain `resource_type`, exact `resource_id`, and allowed `actions`; wildcard IDs and unknown resource/action pairs are rejected. Current grant enforcement covers selected facility-file, ABS pool, deal lifecycle, statement, draw, recovery-case, recovery-observation, oracle, radar, step-in, and portfolio aggregate operations. The route/action inventory is generated from OpenAPI and WebSocket route declarations, exact grant policy, workspace capabilities, and explicit root-route scope classifications. Review [API-ACCESS-POLICY-INVENTORY.json](../platform-north-star/API-ACCESS-POLICY-INVENTORY.json), `apps/api/security/access.py`, and [PRODUCTION-ACCESS-AND-SIGNING-CONTROLS.md](../platform-north-star/PRODUCTION-ACCESS-AND-SIGNING-CONTROLS.md). Regenerate it with `python tools/export_access_policy_inventory.py`; CI can check it for drift with `python tools/export_access_policy_inventory.py --check`. Every API GET/HEAD/POST and WebSocket must have a scope classification; parameterized routes must resolve an exact grant, and missing classifications fail generation. These are prototype controls pending independent institutional review, and exact grants are not a general per-row tenant filter. The stable, opaque subject is recorded as the actor on workflow records. Keep production traffic behind TLS and use separate database roles for migrations and application traffic.

Production signing uses three distinct AWS KMS Ed25519 asymmetric keys. Set `ATTESTATION_KMS_KEY_ID_CREDIT_OFFICER`, `ATTESTATION_KMS_KEY_ID_COLLATERAL_AGENT` and `ATTESTATION_KMS_KEY_ID_TRUSTEE` to immutable full KMS key ARNs for keys with `KeySpec=ECC_NIST_EDWARDS25519` and `KeyUsage=SIGN_VERIFY`. The application obtains each public key at startup and signs through KMS `Sign` using `ED25519_SHA_512`; private key material is never loaded into the application. Grant the deployment workload identity only `kms:GetPublicKey` and `kms:Sign` on those three keys. Keep key creation, policy administration, rotation/revocation approval, and independent trust-bundle distribution with separate authorized operators. Startup rejects missing/duplicate key ARNs, invalid KMS key types, duplicate public keys, and any application signing private-key environment variables. The static preflight checks ARN shape and distinctness only; it does not connect to KMS or review IAM/key policies. Nonproduction demo/tests may continue to use local Ed25519 keys.

Before a controlled deployment review, run `python tools/production_preflight.py --env-file /path/to/production.env` from this directory. The input file is a simple `KEY=VALUE` file and is read without shell evaluation. The command checks required production mode/workspace, database URL role separation, identity assertion key shape, disabled static custodian credentials, distinct immutable KMS signing-key ARNs, absence of application private signing keys, and explicit non-local web origins. It never prints database URLs or key values. A passing result means `CONFIGURATION_READY_FOR_CONTROL_REVIEW`; it is not production approval. The report keeps database privilege evidence, deployed tenant-isolation review, identity provider controls, key policy/custody, audit and retention, backup/restore, incident response, and institution acceptance open as manual gates. Run `python tools/export_access_policy_inventory.py --check` separately to check route policy inventory drift.

For retention/deletion review preparation, see the [incident and retention playbook](../platform-north-star/INCIDENT-RETENTION-DELETION-PLAYBOOK.md) and run `make verify-retention-disposition`. The checker validates a synthetic reference-only manifest and never executes deletion; production policies and evidence must stay in the institution's approved evidence system.

For deployment-copy intake, the generated production review packet includes `runtime-data-surface-deployment-review.schema.json`. Run `make verify-runtime-deployment-review` to rehearse the synthetic manifest. It checks that every known source surface, mapped domain, and deployment-specific provider/recipient surface has a present/not-present/out-of-scope disposition; present domains link to declared copies; absent or out-of-scope declarations carry dated references. It does not authenticate inventory completeness or acceptance; institution-specific records belong in the approved restricted evidence system.

Run `make verify-runtime-retention-bundle` to check that runtime inventory copy references, legal holds, and next review dates reconcile with the retention/disposition manifest for the same deployment. The bundled synthetic fixtures exercise the complete reference matching path; their outputs remain synthetic and do not establish external acceptance.

For identity controls, the generated packet includes `identity-lifecycle-review.schema.json`; run `make verify-identity-lifecycle` to rehearse coverage of the nine runbook cases, revocation targets, dated evidence, findings, and separated acceptance roles. The synthetic review stays open and cannot authenticate a deployed gateway or close the institution's identity gate.

`make verify-retention-inventory` checks that application ORM tables and raw migration-created tables map to one of the lifecycle domains. Add a reviewed mapping whenever a persistent table is introduced; this repository check does not enumerate provider-managed or external data copies.

`make verify-runtime-surfaces` checks and reports the currently known API runtime call sites for database configuration, upload parsing, the local screening snapshot and feed, AWS KMS, and access-response temporary spooling/logging. The generated production review packet includes this source-derived report with a digest. It is not a provider or deployment inventory.

To prepare those inputs for a named institution's review, run `python tools/create_production_review_packet.py --env-file /path/to/production.env --output-dir /secure/path/computecredit-control-review`. It creates a private local directory containing the sanitized preflight report, exact API route inventory and SHA-256, backup/restore and incident/retention/deletion procedures, packet metadata, and an eight-gate checklist with evidence/owner fields left empty and every gate marked `OPEN`. The directory is created with owner-only permissions and is never overwritten. The packet contains no supplied credentials or private keys. Its hashes cover file bytes only; they do not authenticate the operator, reviewers, deployment, evidence sources, or acceptance. Keep real control evidence in the institution's approved evidence system.

For backup/restore, use the [Backup and Restore Drill](../platform-north-star/BACKUP-RESTORE-DRILL.md). For incident response, audit retention, and deletion, use the [Incident, Retention, and Deletion Playbook](../platform-north-star/INCIDENT-RETENTION-DELETION-PLAYBOOK.md). These procedures do not set institution-specific legal timelines or close a control gate. Do not restore production data into a local demo or CI. A synthetic rehearsal is preparation only and does not close the control gate.

`make verify-synthetic-restore` runs the repository rehearsal: fresh migrations, a synthetic workspace binding, SQLite backup/restore, database integrity and row-count comparison, evidence-file digest checks, restored binding enforcement, and offline verification of the copied Stage 0 dossier. It uses only disposable synthetic data and reports production RPO/RTO as unmeasured. `make verify` includes this rehearsal; it does not exercise a production backup provider or satisfy institution review.

Escrow requires a configured AWS KMS symmetric key in `KMS_KEY_ID` and a workload identity with `kms:GenerateDataKey` and `kms:Decrypt` permissions scoped to that key. `CUSTODIANS` static bearer credentials are limited to development and tests; production startup rejects them. Use the same `IDENTITY_ASSERTION_ISSUER` and `IDENTITY_ASSERTION_PUBLIC_KEYS` for custodian assertions. The gateway sends a short-lived EdDSA JWT in `X-Custodian-Assertion` carrying the stable human subject, configured `workspace_id`, unique `jti`, `custodian` role, `mfa` authentication method, configured issuer, `computecredit-custodian` audience, and a lifetime no longer than five minutes. The API records each `jti` until expiry, rejects reuse, and purges expired IDs during later assertion checks. Keep signing private keys at the gateway; the application stores only public keys and supports overlapping key IDs for rotation. This binds assertions to a single-workspace deployment, but does not add row-level tenant isolation within one database. The assertion-validation seam is not an OIDC gateway or a completed production identity review. Production privileged requests carry both workspace and custodian assertions. Provision each vault item via `POST /api/v1/recovery/{deal_id}/vault` with a designated operator. The application stores a wrapped data key and AES-GCM ciphertext bound to the deal. The one-time release is recorded transactionally and delivered with `Cache-Control: no-store`.

For buyer screening, set `CSL_SNAPSHOT` to a protected file path and run `python -m apps.api.security.screening_list` to fetch the official ITA feed. Refresh within 24 hours. Missing, invalid or stale snapshots and name or alias matches put the case on hold. Document review of the buyer, destination, authorization and end use. The generated commercial disposition notice contains a proposed date and fields for secured-party review before service. Sanitization and DCGM artifacts are checklists that require operator evidence. [ITA Consolidated Screening List](https://www.trade.gov/consolidated-screening-list) · [NIST SP 800-88 Rev. 2](https://csrc.nist.gov/pubs/sp/800/88/r2/final)

## Verification

```sh
make verify
```

`make verify` runs the SQLite Python suite, checks the generated API access inventory, replays the checked-in synthetic lifecycle dossier, and typechecks/builds the web app. To run the same full sequence as CI, also set `TEST_DATABASE_URL` to an **empty, dedicated PostgreSQL test database** and run `make verify-postgres`; this runs the Python suite against PostgreSQL. The escrow tests use an isolated key-service double and real AES-GCM. Browser acceptance checks use a running seeded stack:

```sh
python -m pip install playwright
python -m playwright install chromium
python tests/browser_smoke.py
```

Use `BROWSER_EXECUTABLE` for an existing Chromium-family browser. `CREDIT_WEB` and `CREDIT_API` override the smoke-test origins.

### Recorded verification on December 2, 2026

| Check | Result |
| --- | --- |
| Golden lab outputs | All 8 complete result objects matched the pinned JSON export exactly. |
| Requested golden, index and escrow test files | 12 passed. |
| Full API and model suite | 21 passed on SQLite and 21 passed on PostgreSQL 16.16. Each run reported one upstream Starlette test-client deprecation warning. |
| Browser smoke | The portfolio and all five module pages rendered. The smoke exercised a live WebSocket, clause-room simulation, the escrow dialog and a risk-transfer submission. |
| Official screening feed | Downloaded all 26,337 records reported by the ITA snapshot and exercised the buyer-name check. |
| Compose | Configuration validated. Docker Desktop failed to start on the verification host. The live test used native PostgreSQL, Uvicorn and Next.js. |

The checked-in GitHub Actions workflow uses these same named Make targets, then runs the browser smoke on Linux. These checks show repository reproducibility on synthetic and test data; they do not establish institutional acceptance.
## Rack draw review

Open **Aster → Draw review** in the seeded workspace. Draw 04 requests $2 million. Rack A-01 qualifies for $1.25 million under its shipment milestone. Rack A-02 accounts for the $750,000 hold because its site forecast misses the executed cutoff. Select a rack and expand a source to inspect the issuer, dates and highlighted passage. **Export evidence packet** downloads the decision and its supporting extracts as JSON.

Use **New draw** to enter a draw reference, decision date and requested USD per rack and order. **Add evidence** records an analyst-attested extract, its issuer, document type, issue and availability dates, and the relevant milestone or cutoff date. The source hash covers the submitted UTF-8 text. The system relies on the analyst to verify authenticity and the recorded facts against the original document.

Choose **Re-evaluate these racks** after new evidence arrives. The decision uses only evidence recorded for the same deal, rack and order with a reported availability date on or before the selected date. That date is operator-entered and is not authenticated by the application; the replay screen labels it unverified, and the offline verifier reports its status separately from source-text integrity. Each saved packet pins the policy version, reviewer identity and evidence used. Prior packets remain accessible through **Saved review**. FUND and HOLD are whole-rack policy recommendations. A credit officer retains approval authority and disbursement takes place outside this workflow.

An independent officer can replay a saved decision through `GET /api/v1/deals/{deal_id}/draws/{review_id}/replay-packet`, which returns frozen inputs and cited sources without the original calls or exposure. In production, the original preparer cannot use this endpoint. The second officer must first request `POST /api/v1/deals/{deal_id}/draws/{review_id}/replay-session`; the server records the principal's first session time. Packet access before that session is rejected. A successful packet response writes an append-only, request-linked access record containing the digest of the exact redacted packet. A production comparison is rejected unless that successful audited packet view occurred after session start. New comparison records check whether the reviewer cited the same source IDs used by the original decision checks, alongside rack calls, required actions and cents; the offline verifier reconstructs the packet digest and validates the GET attempt, resource link, and 200 outcome. Production comparison version 5 also carries a KMS Ed25519 attestation over the full replay statement, including the frozen packet digest, institution workspace, authenticated reviewer role, and a hash of the gateway-authenticated reviewer subject. The offline verifier checks that signature, requires the statement workspace to match the enclosing facility package, and rejects a reviewer role that is not authorized for the independent-review route. Version 5 verification requires `--trust-bundle` and `--trust-bundle-sha256`; the offline verifier rejects missing, unknown, or revoked signing keys and checks the key's role/status against the exact pinned bundle. Versions 1–4 remain compatible with their historical verification rules. The attestation binds a configured service key to a subject reference and does not independently prove human identity, role authority, reviewer independence, or trusted time. Version 4 records packet-view time and digest; version 3 retains prior per-rack rationale checks, and versions 1 and 2 keep their prior verification rules. The rationale records the second officer's reasoning; it is not compared byte-for-byte to the original rule explanation. The result records server elapsed time and whether it preceded the supplied decision deadline. Enter only an institution-recorded deadline; if it is unknown, leave it blank. The application labels the deadline as operator-supplied and unverified. In production, non-preparers' draw history and detail stay redacted. `GET` on the `independent-review` and `replay-session` paths returns only that principal's records. Local demo access remains open for seeded walkthrough compatibility. The saved comparison is append-only. Evidence marked synthetic stays labeled; an unmarked source is still unverified. This records a prototype replay, not a lender outcome. The feature does not measure ordinary-process baseline or whole-process analyst time; capture those separately in the pilot scorecard.

The API exposes `POST /api/v1/deals/{id}/draw-evidence`, `GET|POST /api/v1/deals/{id}/draws` and `GET /api/v1/deals/{id}/draws/{review_id}`. API amounts are integer USD cents.

### Portable offline blind-review rehearsal

The checked-in Cobalt challenge is a source-only synthetic input with no original calls or exposure outputs. Validate it with:

```sh
python -m packages.reviewer.verify_blind_draw_challenge fixtures/synthetic-blind-draw-challenge-v1.json
```

For a synthetic mechanics rehearsal, create a preparer response that follows [`contracts/blind-draw-response.schema.json`](contracts/blind-draw-response.schema.json), then create the private answer key in a protected directory:

```sh
python -m packages.reviewer.blind_draw_review prepare \
  fixtures/synthetic-blind-draw-challenge-v1.json \
  --preparer-response /protected/preparer-response.json \
  --answer-key /protected/answer-key.json
```

The prepare summary prints the answer-key digest without printing its contents. Send only the source challenge to the reviewer, who returns a response with role `INDEPENDENT_REVIEWER`, a different pseudonymous reference, rack calls, required actions and source indices. Keep that response separate from the key. A designated comparator checks the reviewer response against the challenge and private key:

```sh
python -m packages.reviewer.blind_draw_review compare \
  fixtures/synthetic-blind-draw-challenge-v1.json \
  --answer-key /protected/answer-key.json \
  --answer-key-sha256 <digest-from-prepare-summary> \
  --reviewer-response /protected/reviewer-response.json \
  --report /protected/comparison.json
```

The default CLI workflow requires signed responses checked against an Ed25519 trust bundle whose digest is pinned separately. Create role keys with `blind_draw_review keygen`, combine the public entries with `trust-bundle`, and sign each response with its operator's private key using `blind_draw_review sign`. Pass `--trust-bundle` and `--trust-bundle-sha256` to both `prepare` and `compare`. Unsigned mechanics tests require an explicit `--allow-unsigned-synthetic` flag. The preparer answer key and comparison report are written with mode `0600`; the comparator rejects challenge substitution, changed key bytes, invalid signatures, revoked keys, out-of-scope citations, wrong roles, repeated respondent references, and invalid response timing. A valid signature proves that a key signed the response bytes. The pinned key/reference association and timestamps remain operator assertions; they do not prove human identity, independence, authority, or trusted time.

After the reviewer locks their response, `python -m packages.reviewer.blind_draw_dossier package` creates a ZIP containing the challenge, both signed responses, the disclosed answer key, public trust bundle, comparison, and component digests. Verify it offline in another clean checkout with:

```sh
python -m packages.reviewer.blind_draw_dossier verify replay-dossier.zip \
  --trust-bundle-sha256 <independently-delivered-trust-bundle-digest>
```

Verification checks component digests, replays the comparison, and verifies both signatures. The dossier is labeled synthetic. It does not establish source truth, human identity, reviewer independence, lender adoption, or institutional evidence. The archive hash should be transferred separately when later byte-for-byte integrity is needed.

### Offline signing key rotation

Offline signature verification can use a versioned public-key trust bundle rather than a bare allowlist. Export `/api/v1/attestations/public-keys` to a JSON file, then create the initial bundle:

```sh
python -m packages.reviewer.signing_trust create public-keys.json \
  --output signing-trust.json
```

After changing the configured signer keys and restarting the signing service, export its new public keys and create a replacement bundle. The old active keys become `retired`; the new keys become `active`:

```sh
python -m packages.reviewer.signing_trust rotate signing-trust.json new-public-keys.json \
  --output signing-trust-rotated.json
```

The CLI prints a SHA-256 for each bundle. Transfer the bundle and its digest separately from the signing system. Pin that digest when verifying a signed facility file; the same flags are available on `verify_abs`, `verify_oracle_witness`, and the lifecycle-dossier `create` and `verify` commands:

```sh
python -m packages.reviewer.verify facility-file.json \
  --trust-bundle signing-trust-rotated.json \
  --trust-bundle-sha256 <independently-delivered-bundle-digest>
```

Signatures from `retired` keys remain verifiable, while `revoked`, unknown, mismatched-role, and unpinned or modified trust bundles fail. To revoke a retired key, create a new bundle with `python -m packages.reviewer.signing_trust revoke signing-trust-rotated.json <key-id> --output signing-trust-revoked.json`; distribute and pin the new file digest. Revocation rejects that key's signatures, including old artifacts. The existing attestation format does not carry an authenticated signing time, so retirement does not prove an artifact was signed before rotation. Bundle states are operator declarations, and the separate digest channel is essential. KMS signing protects private key material but does not establish institutional signer authorization, trusted signing time, KMS policy review, or independent approval of the trust bundle.

### Facility authorization

In **Draw review → Facility authorization**, Aster opens with a $5 million draw sublimit, $3 million outstanding and $500,000 in existing reservations. That leaves $1.5 million available. Recording the proposed $1.25 million A-01 reservation leaves $250,000. The $750,000 A-02 eligibility hold consumes no capacity.

For a new facility, enter its opening servicing statement, commitment, outstanding advances, external reservations and previously encumbered rack IDs. Select a saved eligibility packet, verify its date and sources, inspect the facility calculation and enter a rationale. Choose the displayed allocation or hold the entire draw. Only officer and admin identities can save an opening position or authorization in production.

The preview considers racks in the order submitted. Each eligible rack receives its full requested amount when it fits the remaining balance and has no prior encumbrance. A rack that cannot fit stays on hold and later smaller racks can qualify. Each recorded decision preserves the opening statement reference, previous reservations, before and after balances, rack allocations, officer identity, rationale and eligibility packet fingerprint. Concurrent requests serialize per deal. Refresh a stale preview before authorizing. An identical retry by the same officer returns the saved decision.

Use `POST /api/v1/deals/{id}/facility-opening` to initialize the ledger. Read `GET /api/v1/deals/{id}/draws/{review_id}/authorization` for the preview or saved authorization. POST to the same authorization URL with its `preview_hash`, `hold_all` and `rationale` to record it. API amounts are integer USD cents.

### Service a rack reservation

Open **Rack servicing ledger** beneath a recorded authorization. Select the rack and action, enter an amount and a unique statement-line reference, inspect the projected available capacity, then post. The receipt freezes the officer, timestamp, reference, and rack and facility balances before and after. The original authorization remains available above the live ledger.

| Aster A-01 transaction | Rack reserved | Rack principal outstanding | Facility available |
| --- | ---: | ---: | ---: |
| Original reservation | $1,250,000 | $0 | $250,000 |
| Book a $1,000,000 advance | $250,000 | $1,000,000 | $250,000 |
| Release the remaining $250,000 | $0 | $1,000,000 | $500,000 |
| Record $400,000 in principal repayments | $0 | $600,000 | $900,000 |

A newly seeded Aster facility is revolving. Repayment restores availability on revolving facilities. On non-revolving facilities it retires capacity, so the same last transaction leaves $500,000 available. Facilities opened before repayment terms were recorded use the conservative non-revolving treatment. Use the effective opening commitment net of previously retired capacity. The opening statement, prior external encumbrances and terms remain officer-attested.

GET the draw's **/servicing** endpoint for the current version, facility balances, racks and receipt history. POST to the same endpoint with the version, rack, action (book, release or repay), amount_cents and reference. Posting references are unique per facility. An identical retry by the same officer returns the original receipt. Refresh after a stale version conflict. A rack can qualify for a new reservation once its prior reservation and booked principal both reach zero.

A repayment posting remains `POSTED_UNVERIFIED` until a separate settlement custodian reviews its receipt using `POST /api/v1/deals/{deal_id}/servicing/{posting_reference}/verify-receipt`. The review must bind the full integer-cent amount, receipt reference, source identity/authority, evidence digest, and settlement time; it is stored in an append-only record and cannot be authored by the posting officer. ABS collection ignores unreviewed repayments. The status `REVIEWER_ATTESTATION_RECORDED` means a distinct application identity made this assertion; it does not automatically prove a bank source, settlement, signer authority, or institutional acceptance. Keep actual receipt material in the institution's approved evidence system and pass only authorized metadata to the application.

The ledger services reservations recorded here. External opening balances, amendments, accrued interest and cash transfers stay in the lender's servicing system. Reconcile each posted line with that system.

### Reconcile and independently review a facility

In **Draw review → Statement reconciliation**, import the lender's UTF-8 CSV or paste its text. Required columns are reference, rack, action and amount_cents, in that order. The date range covers every ledger posting recorded during the inclusive UTC days. Each reference must be unique on the statement. A header-only statement is valid. Use a distinct reference for a revised statement. Each import preserves its own comparison as of import time.

For a feed converted by `python -m packages.servicing.convert_feed`, set `facility_reference` to the exact facility/deal ID that will receive the statement, and supply the original UTF-8 CSV source snapshot with `--source-snapshot`. Synthetic feeds use intake `/1`. Partner feeds use intake `/3`, include `authorization_reference`, `authorization_sha256`, and declared `authorization_claims` for distinct grantor/recipient references, exact facility and source system, servicing reconciliation and evidence retention purposes, and effective dates. The corresponding approval artifact is required via `--authorization-record PATH`; conversion checks its bytes, checks that the operator-declared claims match the feed and cover the source snapshot date, and carries both the claims and digest into conversion manifest `/3`. The claims are not authenticated and do not prove that they match the underlying approval document. Older saved conversion manifests `/2` remain readable for historical replay and are explicitly reported as `LEGACY_UNSCOPED`; new partner statement imports require `/3`. The converter checks the source snapshot byte digest, requires the exact documented source columns, matches every mapped feed field to one source row, and checks `source_record_sha256` against that row serialized in source-column order with canonical CSV quoting and a trailing LF. Paste or select the resulting optional `.manifest.json` sidecar in **Conversion manifest JSON** with the CSV. The converter rejects generated CSVs over the statement API's 500 KB limit. Receipt claims remain in the sidecar for both included and excluded source rows; an excluded row is not emitted as a statement line. The API binds the manifest to the target facility ID, CSV bytes, statement reference, period, and each imported reference/rack/action/amount row, then stores it as `CSV_DIGEST_AND_ROWS_MATCHED_UNVERIFIED`. The offline sealed-file verifier rechecks that binding and reports the facility reference, source system, snapshot digest, included status strings, authorization claims and count of reported-unverified receipt claims under `statement_provenance_bindings`. When the original source snapshot is supplied, `statement_source_snapshot_checks` also reports verified snapshot, included, and excluded row counts, plus whether every snapshot row was bound. For offline checks, add `--authorization-record SHA256=PATH` to `python -m packages.reviewer.verify` to confirm supplied approval bytes match the digest and inspect the declared claims; this does not authenticate parties or validate the legal instrument. Repeat `--receipt-record SHA256=PATH` to compare separately held repayment receipt bytes with reported feed claims and second-person receipt reviews; every such receipt claim must have matching bytes by default. `--allow-missing-receipt-records` explicitly permits inspection-only replay and marks bytes incomplete; programmatic calls must explicitly pass `require_servicing_receipt_artifacts=False` for this mode. A match is byte correspondence only and does not prove source authority, payment, or settlement. The verifier report retains the feed classification and `REPORTED_UNVERIFIED` claim status alongside the digest result. To recheck a saved source artifact too, add `--servicing-source SHA256=PATH` and repeat for each distinct snapshot in the facility file. Current manifests carry source mappings for included and excluded rows so the verifier can check the full snapshot. Older manifests lacking excluded-row mappings are reported as included-rows-only. Hashes prove byte and field correspondence only; they do not authenticate who produced or authorized the source file, approve status mappings, or prove cash receipts. Keep the sidecar with the sealed facility record and original source artifact.

For a repayment that the ledger understated, select the cash reference and choose **Post confirmed repayment difference**. Enter the cash confirmation and its reference. The officer posts only the difference to the original rack and authorization. Revolving facilities restore that much availability. Non-revolving facilities retire the repaid principal. The original statement retains its variance, and the corrective receipt shows the before-and-after balances. A fresh comparison attributes corrective receipts to the original lender reference and statement period. The sealed facility file retains both entries and their evidence.

Recovery disposition requires two custodian approvals and the exact reconciled serial set. Synthetic proceeds are selected by default; a real disposition stays `REPORTED_UNVERIFIED` until a different custodian submits `POST /api/v1/recovery/{case_id}/verify-proceeds-receipt` with the full disposition amount, receipt reference, settlement source, settlement time and artifact SHA-256. In production, the immutable review statement also binds the institution workspace, authenticated reviewer role and reviewer subject hash to a KMS Ed25519 signature. The offline facility verifier requires the digest-pinned signing trust bundle for this review version and checks the signature, workspace, role and subject binding. The reviewer must inspect the source artifact outside the application; the app records its identifiers and hash but does not receive or authenticate the bank evidence. Trustee collection can then use the separately reviewed receipt fields, and the sealed-file verifier rechecks their linkage while labeling the result as reviewer-attested. This control does not establish an institution-approved receipt standard, artifact authority, settlement, or actual lender use.

For an ABS investor package, `python -m packages.reviewer.verify_abs PACKAGE.json --cash-receipt SHA256=PATH` requires separately held cash receipt bytes for every cash-source digest in the sealed package. Repeat the option for each receipt. Unreferenced files and mismatches are rejected; omitted receipts fail verification. `--allow-missing-cash-receipts` explicitly enables CLI inspection-only replay and marks the result `NOT_SUPPLIED_OR_INCOMPLETE`. Programmatic calls also require the receipt bytes by default; inspection callers must explicitly set `require_cash_receipt_artifacts=False` and treat the result as incomplete. Matching files are marked `ARTIFACT_DIGEST_MATCHED_UNVERIFIED`: byte equality does not prove source authority or settlement. `--facility-file FACILITY.json` can be repeated to verify included facility exports and join servicing, recovery, and RVI cash sources by internal event reference, integer cents, receipt digest, and receipt status. If an included facility has repayment receipt claims, supply those distinct bytes with repeatable `--facility-receipt SHA256=PATH`; for a reviewed recovery proceeds receipt, supply its bytes with `--facility-recovery-receipt SHA256=PATH`. `--allow-missing-facility-receipts` enables inspection-only replay and labels missing facility receipt bytes incomplete. Programmatic calls accept `facility_receipt_artifacts` or `facility_recovery_receipt_artifacts`, with explicit `require_facility_receipt_artifacts=False` or `require_facility_recovery_receipt_artifacts=False` inspection overrides. The output reports matched, missing, ambiguous, reused, unsupported, amount-mismatched, digest-mismatched, and status-mismatched links, and requires the ABS and facility receipt statuses to agree before reporting a match. These joins do not prove source authority, settlement, or reviewer entitlement; they are internal consistency checks across the supplied package bytes. Keep these artifacts in an approved private channel.

A matched line agrees on reference, rack, action and cents. An amount difference shows its absolute variance. A missing entry shows the full amount. A rack or action mismatch shows the larger of the two amounts for investigation. These figures measure the scope of an exception, not a realized loss. Statements covering overlapping periods can include the same underlying transaction.

Inspect the source, ledger sequence and dollar impact. Document an explanation or enter an independently confirmed recovery trigger, rationale and supporting evidence. Escalation opens a linked recovery case in the same transaction and preserves the facility collateral list. Dispositions do not change principal or available capacity. Monitor open exceptions and active escalations in Credit radar.

In **Independent facility review**, seal and download a JSON file. A second officer with workspace read access can download the same saved file. From the application directory, run **python -m packages.reviewer.verify PATH_TO_FILE** in the project environment. For uploaded PDFs and text files, the file retains the original upload digest plus a separate extract digest. Verify the upload digest against the original in the lender’s document store. The verifier checks the included text hashes, rack eligibility, ledger balances, statement comparisons and recovery links. Compare the SHA-256 to the value published by the trusted workspace. A file digest alone does not establish document authenticity.

**Worked journey.** After booking $1 million, releasing $250,000 and repaying $400,000 on simulated Aster A-01, import the three matching references with the lender repayment shown as $399,900. Review the $100 difference and attach the servicer's explanation. Escalate only when the officer has separately confirmed a supported default or damage event. The browser regression uses fictional default evidence to exercise the case handoff and verifies the sealed file after download.

The pilot still needs real lender statements, consent to retain outcomes, a second officer's timed replay and a comparison with the lender's normal process. CI demonstrates reproducibility on synthetic inputs.

### Bundle a synthetic lifecycle dossier

For an internal walkthrough, save the downloaded sealed facility file, ABS investor package and signed oracle bundle as JSON. Use Aster's sealed file and an ABS package containing that facility; the oracle bundle must use a SKU present in the facility collateral. Re-import any statement that lacks a conversion manifest from a synthetic conversion fixture before sealing: every statement in the sealed file must carry a manifest classified `SYNTHETIC_SCENARIO`, while unclassified uploads and partner-authorized feeds are rejected. Include the synthetic statement exception and its linked recovery case in the sealed file.

```sh
python -m packages.reviewer.lifecycle_dossier create \
  --facility-file aster-facility.json \
  --abs-package aster-abs-package.json \
  --oracle-bundle h100-oracle-bundle.json \
  --servicing-source aster-servicer-source.csv \
  --decision-replay aster-signed-draw-replay.zip \
  --decision-replay-trust-bundle-sha256 <independently-delivered-draw-trust-digest> \
  --facility-receipt <receipt-review-sha256>=/private/receipt.bin \
  --facility-recovery-receipt <recovery-receipt-sha256>=/private/recovery-receipt.bin \
  --cash-receipt <abs-receipt-sha256>=/private/receipt.bin \
  --output aster-synthetic-lifecycle.zip

python -m packages.reviewer.lifecycle_dossier verify aster-synthetic-lifecycle.zip \
  --decision-replay-trust-bundle-sha256 <independently-delivered-draw-trust-digest> \
  --facility-receipt <receipt-review-sha256>=/private/receipt.bin \
  --facility-recovery-receipt <recovery-receipt-sha256>=/private/recovery-receipt.bin \
  --cash-receipt <abs-receipt-sha256>=/private/receipt.bin
```

Repeat `--facility-file` for every facility in the ABS pool, `--oracle-bundle` for each synthetic family/SKU print, and `--servicing-source` for each distinct source CSV referenced by the included statement manifests. The source snapshots are embedded by digest and replayed against each manifest's included and excluded row mappings during offline verification. The builder rejects production-workspace facility files, non-synthetic draw evidence, statements without an explicitly synthetic conversion manifest, missing source snapshots, missing servicing/exception/recovery links, missing or duplicate ABS member facility IDs, members without an included facility file, contribution amounts that differ from each included facility's opening commitment (or principal when no opening exists), unsupported or mismatched ABS cash sources, non-synthetic oracle ticks, unsupported oracle families, and oracle SKUs absent from the included collateral. When an ABS package has cash sources, supply the separately held receipt bytes with both `--facility-receipt SHA256=PATH` and `--cash-receipt SHA256=PATH` during creation and verification. For a reviewed recovery proceeds receipt, also supply its separately held bytes with `--facility-recovery-receipt SHA256=PATH`. Receipt bytes are never embedded in the dossier; the verifier requires referenced bytes and rejects unreferenced or mismatched artifacts. The verifier requires each ABS source's deal ID, event reference, integer cents, digest, and receipt status to match the included facility event. The synthetic cross-component replay keeps the 44,000,000-cent facility ledger total distinct from the 40,000,000-cent ABS collection; it matches only the receipt-linked 40,000,000 cents. `--trusted-public-keys PATH` can be supplied to both commands to check signatures against an independently obtained trust set. Without that trust set, cryptographic integrity does not establish signer trust. The dossier cannot authenticate source authority, settlement cash, permission rights, or institution use; it is only a local synthetic rehearsal.

Create the lifecycle archive only after the reviewer has locked their signed response: it includes the saved outcome and is for post-review verification, not for blind handoff. Before that point, give the reviewer only the source-only challenge. An optional signed draw replay is embedded only when its challenge names an exact included deal ID and recorded draw reference, date, policy, rack/order pairs, requested cents, and source excerpts. The signed preparer call, exposure, required actions, and citations must agree with that saved facility draw. The lifecycle verifier checks the replay archive digest, separately pinned draw trust bundle, both response signatures, and exact source linkage, then replays the comparison offline. This links a draw decision to servicing, recovery, ABS, and oracle artifacts in one archive. It does not prove that a person was independent, that the declared review time is true, or that any source, cash, or outcome is authentic. The current checked-in [Stage 0 v4 reference dossier](fixtures/synthetic-lifecycle-dossier-stage0-v4.zip) embeds one signed synthetic Aster Draw 04 replay, a synthetic recovery disposition scenario, and one synthetic servicing repayment linked to an ABS remittance by facility ID, posting reference, cents, receipt digest, and status. The 5,000,000-cent recovery disposition is labeled `SYNTHETIC_SCENARIO`; it asserts no sale or received proceeds and is not included in ABS collected cash. The separate 40,000,000-cent servicing receipt claim remains synthetic and unverified; receipt bytes are not embedded. The replay trust digest is in [the v4 sidecar](fixtures/synthetic-lifecycle-dossier-stage0-v4-replay-trust.sha256), and `make verify-review` passes the separate receipt bytes to the offline verifier. Fixture keys and responses do not establish human identity or reviewer independence. The separate [Cobalt source-only challenge](fixtures/synthetic-blind-draw-challenge-v1.json) remains the input for an actual blinded exercise.

The lifecycle verification report also includes a derived `cash_evidence_summary`. It lists facility repayment references and integer-cent totals, reported unverified receipt claim amounts, receipt artifact byte checks, ABS remittance cash totals split by receipt status, recovery receipt review states, and matched ABS-to-facility cash source amounts. Facility posting dollars and ABS cash dollars remain separate totals; a matched link identifies only the subset tied by event reference, cents, receipt digest, and status. A byte-matched artifact remains unverified evidence, and no total promotes a posted ledger repayment or ABS input into independently authenticated settlement.


For permissioned recovery-sale witness checks, the offline verifier also accepts private sale-record artifacts: repeat `--sale-record SHA256=PATH` alongside any `--permission-record SHA256=PATH` arguments. It verifies supplied bytes against the sale evidence digest in each witness observation, rejects unrelated artifacts and mismatches, and reports missing artifacts separately. A digest match establishes byte correspondence only; it does not authenticate the source, prove buyer independence, validate sale terms, or establish data rights. Keep sale receipts and permission documents in an approved private channel and only pass them to a verifier authorized to review them.

### Conflicting source claims

New rack-draw/2 packets pair the governing evidence with competing dated claims, the precedence rule and both extracts. Equal-date contradictions that the policy cannot resolve show no governing source. The rack amount and decision are shown once; several conflicts or holds can apply to the same dollars.

New draw reviews also capture the preparer's per-rack rationale. It is stored in the frozen packet and included in its digest, then recomputed by the offline verifier. The operator view displays it with the policy basis. Historical packets and API clients may omit this field; the current web workflow requires it for new decisions. This records a decision explanation but does not establish the author's authority or validate the factual accuracy of the rationale.

The preparer's rationale remains hidden from an independent reviewer until that reviewer submits their blind replay. The saved comparison then includes both the reviewer rationale and the original per-rack rationale; the offline verifier binds the revealed rationale back to the frozen packet.

In **Add evidence**, choose **Borrower schedule reporting rack free** only for an affirmative borrower claim that the identified rack is unencumbered. A new draw pins the claim. During facility authorization, an opening encumbrance or an active reservation/advance takes precedence; inspect the named statement or reservation, the borrower extract and all policy blockers. Releasing a reservation or repaying principal flows through the servicing ledger. The independent verifier reconstructs active encumbrances for each authorization and checks the saved source attribution. Older rack-draw/1 packets retain their original replay and digest. Re-evaluate to produce a new version.
