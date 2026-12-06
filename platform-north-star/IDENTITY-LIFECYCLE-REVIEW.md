# Identity Lifecycle and Revocation Review

This runbook prepares institution-specific review of the identity gateway used
by a ComputeCredit deployment. The repository verifies short-lived signed
assertions; it does not implement the institution's identity provider or its
joiner, mover, leaver, session, or approval processes. Keep the production
control gate `identity_lifecycle_review` **OPEN** until the actual gateway and
deployment are tested, independently reviewed, and accepted by the institution.

## Machine-checkable review record

The generated production packet includes `identity-lifecycle-review.schema.json`. It defines an opaque-reference JSON record for all nine cases below, the institution's maximum acceptable revocation delay, measured delays for mover/leaver/grant-withdrawal/key-rotation cases, dated case evidence, open/closed findings, and distinct preparer, independent reviewer, and acceptor references. Run `make verify-identity-lifecycle` from `computecredit-os` to rehearse the synthetic fixture. A passing case must have a date, observer, and evidence reference; a passing revocation case must include a measurement within the declared maximum. A declared acceptance requires all cases to pass, all findings to close with a verifier, and an acceptor distinct from the preparer and reviewer.

The report remains a structural declaration. The validator cannot authenticate the identity provider, evidence references, measured behavior, or human roles. Synthetic evidence cannot declare acceptance, and an institutional acceptance declaration still requires external validation. Keep institution-specific records in the institution's approved evidence system and preserve the gate as **OPEN** until the institution accepts the tested deployed identity lifecycle.

The repository now includes `computecredit-os/apps/api/security/oidc_identity.py` as a reusable offline ID-token verifier and `computecredit-os/apps/api/security/oidc_gateway.py` to compose verification, an explicit group-to-role/resource-grant map, and KMS-backed assertion issuance. The verifier checks the signature against an operator-supplied JWKS plus exact issuer, client, login nonce, audience, time, and configured MFA-method policy. The deployment still owns approved OIDC discovery, JWKS refresh and rotation, nonce and session lifecycle, issuer-specific claim interpretation, approval and protection of mapping configuration, and human authentication. The verifier uses no network access and cannot establish that a JWKS or policy came from the institution; these components do not close the identity lifecycle gate. The signed workspace assertion carries SHA-256 commitments to the normalized mapping policy, verified group set, and OIDC ID token plus the OIDC signing key ID. The immutable access attempt and outcome journal stores these commitments, the workspace assertion jti digest, selected role, and resource-grant set digest without storing raw groups or tokens. Institutions must retain the approved mapping configuration associated with each policy digest and review export retention and collection separately.

## Workspace assertion revocation path

Production workspace assertions now check a PostgreSQL revocation table on each
authenticated request. The application stores only SHA-256 digests of `jti`
values and reads this table; it does not have INSERT, UPDATE, or DELETE rights.
Database lookup failures return 503 and do not dispatch the request. A matching
revocation record rejects the assertion while the signed assertion is
otherwise valid; `expires_at` is audit and retention metadata and never
reactivates a token. The independent operator tool
`python -m tools.revoke_workspace_assertion` accepts one JSON record on stdin
and requires a separately provisioned `WORKSPACE_REVOCATION_DATABASE_URL` role
with only `SELECT` and `INSERT` on this table. Before writing, the tool verifies
an Ed25519 approval against the exact-digest-pinned bundle configured by
`WORKSPACE_REVOCATION_APPROVER_BUNDLE` and
`WORKSPACE_REVOCATION_APPROVER_BUNDLE_SHA256`. The signed canonical statement
binds the `jti` digest, workspace, expiry, operator, evidence reference,
approver reference, and key ID. The raw `jti` is never signed, stored, or
printed. The database retains the signature, approver key ID, and bundle
digest alongside the revocation for later review. The signed approver reference
must differ from the operator reference; the implementation cannot establish
whether either reference corresponds to a distinct human. Database triggers reject
updates and deletes to revocation records, in addition to the separate writer's restricted grants.

This repository flow does not connect to an identity provider, authenticate
the human approver's identity or authority, validate the evidence reference,
guarantee a measured revocation window, or prove that the institution has
provisioned either trust bundle or database writer correctly. The institution
must govern key issuance, rotation, emergency recovery, bundle digest delivery,
and operator separation. The generated synthetic fixture and CI prove only the
local signature and persistence contract.

## Current API boundary

In production, each protected request must present an Ed25519-signed workspace
assertion. The API checks the configured issuer, audience, workspace, key ID,
stable subject, role, MFA claim, issue/not-before/expiration times, and exact
resource-grant shape. It rejects assertions with a lifetime greater than five
minutes. The API does not call the identity provider or consult a live
resource-grant registry. It hashes the assertion `jti` and checks the
workspace-specific revocation table on every protected request. Any matching
record returns 401 while the signed assertion is otherwise valid; recording
expiry is metadata and does not reactivate the token. If the table cannot be
checked, the API returns 503 and does not dispatch the request.

The repo includes `apps/api/security/identity_gateway.py` as an assertion
signing component. An upstream adapter may pass it a `VerifiedPrincipal` after
validating the IdP session and applying the institution-approved role/grant
mapping; the component signs the short-lived assertion with a distinct
Ed25519 KMS key. It requires MFA in the verified context, validates every
resource/action against the API allowlist, and rejects wildcard resource IDs.
It does not validate upstream OIDC tokens, prove that a `VerifiedPrincipal` was
authentically produced, or decide which institutional groups deserve access.
The institution must implement and review those adapter and mapping rules.
The verifier accepts only the `alg`, `typ`, and `kid` JOSE header fields; it
rejects critical extensions and key-location headers because it implements
neither behavior.
Therefore, disabling an account or removing a resource grant at the gateway
prevents future assertions. An already issued assertion remains usable until
expiry unless an authorized operator records its `jti` in the revocation table.
The code path enforces the record once committed; it does not measure the
operator approval or feed latency. Removing an affected public key from the
deployment trust set invalidates assertions signed with that key after the new
configuration is deployed.

The custodian assertion also has a separate one-use `jti` record. It remains a
distinct control from ordinary workspace assertion revocation.

## Authorization and test preparation

Obtain approval from the institution's identity owner, application owner, and
security reviewer. Record the approved environment, test window, operator and
reviewer, synthetic test identities, allowed routes/resources, rollback plan,
and evidence destination. Use test accounts and synthetic records only. Never
place signed assertions, private keys, passwords, MFA recovery codes, or
confidential identity records in the review packet.

The institution should state its accepted maximum revocation delay before the
test. If its policy requires immediate revocation, the current five-minute
offline assertion model does not establish that requirement; record the gap
and keep the gate open until an accepted control or architecture change exists.

## Required review cases

1. **Joiner:** provision an approved test principal through the authoritative
   identity source; verify stable subject, intended workspace, MFA, role, and
   exact resource grants. Attempt one unauthorized role and resource.
2. **Mover:** change the test principal's role and resource scope at the
   identity source. Verify the gateway stops minting the old privileges, the
   new assertion reflects only the approved scope, and the old assertion's
   remaining acceptance duration does not exceed the institution-approved
   revocation window.
3. **Leaver:** disable the principal and revoke gateway sessions. Verify new
   assertions cannot be obtained. Use a previously issued, approved synthetic
   assertion to measure whether the API accepts it until expiry; verify it is
   rejected at expiry and record the measured cutoff. Do not use real user
   tokens for this test.
4. **Grant withdrawal:** remove one exact resource grant while retaining an
   unrelated grant. Verify that a fresh assertion cannot perform the withdrawn
   action and can perform the still-authorized action. Repeat for representative
   read, write, export, WebSocket, and body-resolved routes in the approved
   workflow.
5. **Signing-key rotation:** add a new gateway key ID, deploy its public key to
   the API, confirm new assertions work, then remove the old public key after
   the approved overlap. Verify assertions using the retired key fail and that
   trust material delivery, deployment rollback, and audit ownership match the
   change procedure.
6. **Gateway outage:** simulate the approved identity-provider or gateway
   failure. Verify no new assertion is issued, protected API paths reject
   missing or invalid assertions, health checks disclose no protected data,
   and already-issued assertions stop working at their expiry. Record whether
   dependent workflows fail safely and who owns recovery.
7. **MFA and account recovery:** verify the gateway requires the institution's
   approved MFA assurance for assertion issuance and that recovery/reset
   procedures cannot silently issue broader roles or grants.
8. **Human separation:** attempt the institution's four-eyes workflow with one
   principal represented by multiple credentials. Confirm distinct stable
   subjects are required where the business workflow requires independent
   officers. Credentials alone do not prove two humans are distinct.
9. **Audit and session inventory:** match the approved set of issuance,
   revocation, role-change, key-rotation, and API access events to the
   institution's identity and application audit systems. Verify clocks,
   retention, access restrictions, and incident ownership.

Use the generated route inventory to select the actual operations under test.
An inventory classifies routes but does not prove gateway behavior or handler
enforcement. Record unexpected access, missed audit events, and inconclusive
cases as findings; do not erase them by rerunning only the passing cases.

## Evidence record and close rule

Retain in the institution-approved system:

- institution, deployment, identity-provider, and gateway references;
- application commit, public-key IDs/fingerprints, route inventory digest, and
  test window;
- approved revocation-time objective and measured disable, grant-withdrawal,
  expiry, and key-removal results;
- test case, synthetic subject/resource references, expected/observed outcome,
  relevant audit event IDs, and sanitized response status;
- identity owner, operator, independent reviewer, findings and remediation
  owners, retest evidence, review date, and written institutional acceptance;
- the outage, key rollover, recovery, and four-eyes results.

Never retain assertion contents or secrets in this packet. A passing synthetic
test, key fingerprint, or structurally valid audit export is repository or
operator evidence only; it does not authenticate a person, prove the gateway's
source identity, or establish institutional acceptance. Keep the gate open for
failed or skipped controls, unaccepted revocation delay, missing independent
review, or unresolved findings. Repeat after changes to assertion claims,
trusted keys, gateway configuration, role grants, MFA policy, or API routes.
