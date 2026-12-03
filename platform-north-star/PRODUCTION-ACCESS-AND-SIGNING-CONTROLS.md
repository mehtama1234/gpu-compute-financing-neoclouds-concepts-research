# Production Access and Signing Controls

## Scope

This design records production gaps found while reviewing the current access middleware, recovery custodian credentials, and Ed25519 signing configuration. These are findings about the current code shape and target controls, not a statement that the application has passed a security assessment.

## Current implementation findings

The workspace middleware at `computecredit-os/apps/api/security/access.py` now verifies an Ed25519-signed, five-minute identity-gateway assertion on each production request. It checks issuer, audience, key ID, stable subject, configured `workspace_id`, one role, MFA and token lifetime. The verified subject, role and workspace are attached to request state and the subject is recorded as the workflow actor. Static `WORKSPACE_TOKEN_HASHES` bearer credentials are no longer accepted. First production startup only binds an empty application database to a workspace in an immutable `workspace_database_binding` row; populated unbound databases fail closed. A different workspace configured against that database also fails closed. Point a fresh, dedicated database at each institutional deployment. This makes per-workspace database separation enforceable at startup but does not add row-level tenant isolation. Every POST route has an explicit route-template role policy; unregistered or ambiguous POSTs fail closed. PUT, PATCH and DELETE are currently denied for every role until method-specific policy support is deliberately added and reviewed. Analysts are limited to underwriting, evidence intake and scenario operations; officers handle servicing and recovery actions; settlement identities publish oracle and collect remittance records. The gateway itself remains an integration seam: the repository does not resolve live resource grants or bind a principal to a facility or pool. The institution must operate the gateway and review its issuance, revocation, session and MFA controls.

The signed oracle bundle and ABS investor-package exports are GET operations that mint trustee signatures. Both now require the settlement role (or admin) under an explicit sensitive-read policy; a read verb does not make signing an unrestricted operation. On privileged custodian routes, the API also requires the custodian assertion subject to equal the subject on the workspace assertion, preventing two identities' credentials from being combined in one request.

Every versioned API GET/HEAD route and WebSocket now has an explicit route-template policy, and an unregistered API read or stream is denied. HEAD receives the same read policy as GET because the web framework accepts HEAD on GET routes. Unknown HTTP methods on versioned API paths fail closed; CORS preflight is handled by the outer CORS middleware. Recovery state, servicing and covenant records, cross-portfolio exposure, and step-in readiness are restricted to officers or credit roles; signed oracle and investor exports require settlement/admin; the radar stream requires analyst/officer; ordinary read-only routes retain their assigned workspace roles. Health checks remain unauthenticated. These are coarse single-workspace role checks, not resource grants or row-level tenant isolation.

The middleware now emits a request ID in each authenticated production response and attempts to persist an append-only access decision event with principal, workspace, method, route template, allow/deny decision, response status (or WebSocket close code), policy version, and timestamp. The SQLite and PostgreSQL migrations reject event updates and deletes. Persistence is currently best-effort after the response; failures are logged and do not fail the request. This is a useful prototype trace, not a durable or complete institutional audit control: it is not transactionally coupled to business mutations, has no institution-facing export/retention workflow, and has not been reviewed against an institution's audit requirements. A production design must define delivery guarantees, access, export, retention, alerting, and failure behavior before relying on these events.

Development and test requests can still use the static `CUSTODIANS` map, but production startup now rejects it. Production custodian routes require a short-lived Ed25519-signed assertion from a configured identity gateway. The API verifies the issuer, audience, signing key ID, stable subject, deployment `workspace_id`, custodian role, MFA claim and token lifetime. It stores each `jti` in a database uniqueness table until expiry, rejecting reuse. The gateway itself is not implemented here and must validate an upstream institutional identity session before issuing assertions. TLS and a restricted gateway-to-API network path remain required. This identifies the intended single-workspace deployment, but does not enforce resource-level workspace or case grants and lacks a full authorization audit record.

Production package co-sign routes now require a specialized workspace role matching the requested signer role. They bind a hash of the authenticated subject into the signature and reject a cosigner who matches the original or a prior signer. Authorized specialist roles can read the sealed facility or ABS package they review; a generic officer cannot request a specialist signature. Development signatures remain role-only, and this code does not establish an institution's role-grant or gateway authority. The institution must review the gateway trust boundary and distinct-person policy before relying on co-signatures.

Signing keys in `computecredit-os/apps/api/security/attestation.py` come from environment variables. Production startup now requires valid configured keys for every signer role and rejects reuse of one key across roles. Nonproduction may generate ephemeral per-process keys. Production key material is still supplied directly to the application as environment configuration; it is not held in a KMS/HSM, and signer-subject binding does not prove role-grant authority or review scope. Legacy signatures without subject binding remain identifiable as legacy and must not be treated as distinct-person production approval.

Treat these mechanisms as prototype safeguards for a single deployment. The signed assertion seam is not an OIDC integration or completed identity review. The repository does not yet demonstrate cross-institution isolation, resource-scoped grants, production signing-key custody, or completion of a security review.

## Authorization model

Use an institutional identity provider with OIDC and MFA, or an equivalent enterprise identity service. Resolve each authenticated subject to a stable principal. The trusted gateway must validate upstream identity and MFA before signing the short-lived workspace and custodian assertions accepted by the API. Keep the assertion private key at the gateway and configure only public keys in the application. Use short-lived credentials and do not represent a person with a shared long-lived bearer token. The browser currently accepts a gateway-issued assertion directly; it does not refresh the session, so the operator must obtain a new assertion after five minutes.

Represent grants explicitly with a principal, institution/workspace, role, resource scope, allowed actions, validity period, and grant source. The current token subject is only an attribution identity; it is not proof of a live role grant. Bind every facility and pool to a workspace. Resolve the grant for the requested resource and operation before business logic runs. Default to deny. Use the same policy path for HTTP requests, WebSockets, downloads, exports, background jobs, and generated bundles.

Keep the explicit route-template policy in `WRITE_ROLE_POLICIES` synchronized with the API. The route inventory test requires every OpenAPI POST operation to match exactly one policy, and unknown paths fail closed. If PUT, PATCH, or DELETE operations are introduced, extend the policy format and route inventory to match on both method and path before enabling them; the current middleware denies these verbs. Continue splitting high-impact actions including credit approval, sealing, co-signing, escrow release, recovery disposition, cash posting, index publication, and access administration into distinct permissions. Require distinct human principals for four-eyes operations and prevent one person from satisfying quorum through multiple credentials.

Return a consistent not-found response for inaccessible and nonexistent resources when existence would reveal another institution's data.

## Tenant and audit boundaries

Add workspace identity to every tenant-owned record and enforce it on reads, writes, joins, lists, and exports. Resolve the workspace from authenticated grants rather than trusting a client-supplied identifier. Add database constraints or row-level security as a second enforcement layer after choosing a deployment model.

Cover cross-tenant denial for facilities, nested routes, documents, statements, cases, ABS pools, WebSockets, and offline bundle downloads. Include object-ID substitution, revoked and expired grants, disabled workspaces, background-job context, and unauthenticated health or metrics endpoints in the threat model.

For every sensitive read and write, emit an append-only audit event with principal, workspace, action, resource, result, request ID, policy version, and timestamp. Keep raw credentials, private keys, and unnecessary source passages out of logs. Make the security log access-controlled and exportable to the institution. The current best-effort middleware record is only a prototype toward this gate.

## Signing and key custody

Move private signing operations behind a managed KMS/HSM interface. Application code should request a signature over a canonical digest using a key alias and an authorized signing role. Private key material must not be present in application configuration, logs, database records, browser code, or reviewer bundles.

Bind each attestation to signer principal, institution, role grant, key ID, signing time, digest, algorithm, and canonicalization version. Preserve enough public trust material to verify historical records offline. Define key creation, custody, rotation, revocation, compromise response, backup, and retention. Report key trust and signer authorization at signing time as separate verification outcomes.

A signature proves that a key signed a digest. Identity grants and review evidence establish which person was authorized to attest and what they reviewed.

## Acceptance gates

Before an external pilot, use named institution accounts and workspace scopes, remove shared test credentials, document data retention and deletion, and demonstrate that one institution cannot enumerate or read another institution's records.

Before production, complete a threat model and independent authorization review. Demonstrate tenant isolation across all resource paths, route-level role/action enforcement, auditable denials, key custody and rotation, distinct human approvals, safe identity-provider outage behavior, and offline verification after key rotation.

Keep demo, staging, pilot, and production identities separate. Synthetic credentials are not evidence that institutional access separation or independent approval has passed review.
