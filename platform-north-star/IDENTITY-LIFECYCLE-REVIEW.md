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

## Current API boundary

In production, each protected request must present an Ed25519-signed workspace
assertion. The API checks the configured issuer, audience, workspace, key ID,
stable subject, role, MFA claim, issue/not-before/expiration times, and exact
resource-grant shape. It rejects assertions with a lifetime greater than five
minutes. The API does not call the identity provider, consult a live grant
registry, or check a workspace assertion's `jti` against a revocation list.
The verifier accepts only the `alg`, `typ`, and `kid` JOSE header fields; it
rejects critical extensions and key-location headers because it implements
neither behavior.
Therefore, disabling an account or removing a resource grant at the gateway
prevents future assertions, while an already issued assertion can remain
usable until expiry (up to five minutes, plus the documented clock allowance).
Removing an affected public key from the deployment trust set invalidates
assertions signed with that key after the new configuration is deployed.

The custodian assertion has a separate one-use `jti` record, but that mechanism
does not revoke ordinary workspace assertions. Do not present custodian replay
protection as a general session or access revocation feature.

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
