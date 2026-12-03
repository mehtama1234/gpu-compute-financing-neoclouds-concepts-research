# Production Access and Signing Controls

## Scope

This design records production gaps found while reviewing the current access middleware, recovery custodian credentials, and Ed25519 signing configuration. These are findings about the current code shape and target controls, not a statement that the application has passed a security assessment.

## Current implementation findings

The workspace middleware at `computecredit-os/apps/api/security/access.py` requires a configured SHA-256 token-hash map in production and assigns coarse roles. It does not bind an authenticated principal to an institution, workspace, or facility. A valid reader role therefore has no tenant-level resource boundary. POST authorization is derived from URL suffixes, with most writes grouped into a broad analyst role. Resource ownership and role grants are not checked by a common route-level authorization policy.

The recovery dependency in `computecredit-os/apps/api/security/kms_escrow.py` maps static bearer secrets to actor names. The credentials have no workspace, case, operation, expiration, or external identity claims. Two-person approval counts distinct actor strings, so separate credentials alone do not prove separate people.

Signing keys in `computecredit-os/apps/api/security/attestation.py` come from environment variables. When absent, ephemeral per-process keys are generated. Existing attestations verify signatures against digests, but do not prove signer authority, review scope, or authorization at signing time.

Treat these mechanisms as prototype safeguards for a single deployment. They do not yet demonstrate cross-institution isolation, personnel separation, production key custody, or completion of a security review.

## Authorization model

Use an institutional identity provider with OIDC and MFA, or an equivalent enterprise identity service. Resolve each authenticated subject to a stable principal. Use short-lived credentials and do not represent a person with a shared long-lived bearer token.

Represent grants explicitly with a principal, institution/workspace, role, resource scope, allowed actions, validity period, and grant source. Bind every facility and pool to a workspace. Resolve the grant for the requested resource and operation before business logic runs. Default to deny. Use the same policy path for HTTP requests, WebSockets, downloads, exports, background jobs, and generated bundles.

Declare permissions on route operations rather than inferring them from URL suffixes. Separate high-impact actions including credit approval, sealing, co-signing, escrow release, recovery disposition, cash posting, index publication, and access administration. Require distinct human principals for four-eyes operations and prevent one person from satisfying quorum through multiple credentials.

Return a consistent not-found response for inaccessible and nonexistent resources when existence would reveal another institution's data.

## Tenant and audit boundaries

Add workspace identity to every tenant-owned record and enforce it on reads, writes, joins, lists, and exports. Resolve the workspace from authenticated grants rather than trusting a client-supplied identifier. Add database constraints or row-level security as a second enforcement layer after choosing a deployment model.

Cover cross-tenant denial for facilities, nested routes, documents, statements, cases, ABS pools, WebSockets, and offline bundle downloads. Include object-ID substitution, revoked and expired grants, disabled workspaces, background-job context, and unauthenticated health or metrics endpoints in the threat model.

For every sensitive read and write, emit an append-only audit event with principal, workspace, action, resource, result, request ID, policy version, and timestamp. Keep raw credentials, private keys, and unnecessary source passages out of logs. Make the security log access-controlled and exportable to the institution.

## Signing and key custody

Move private signing operations behind a managed KMS/HSM interface. Application code should request a signature over a canonical digest using a key alias and an authorized signing role. Private key material must not be present in application configuration, logs, database records, browser code, or reviewer bundles.

Bind each attestation to signer principal, institution, role grant, key ID, signing time, digest, algorithm, and canonicalization version. Preserve enough public trust material to verify historical records offline. Define key creation, custody, rotation, revocation, compromise response, backup, and retention. Report key trust and signer authorization at signing time as separate verification outcomes.

A signature proves that a key signed a digest. Identity grants and review evidence establish which person was authorized to attest and what they reviewed.

## Acceptance gates

Before an external pilot, use named institution accounts and workspace scopes, remove shared test credentials, document data retention and deletion, and demonstrate that one institution cannot enumerate or read another institution's records.

Before production, complete a threat model and independent authorization review. Demonstrate tenant isolation across all resource paths, route-level role/action enforcement, auditable denials, key custody and rotation, distinct human approvals, safe identity-provider outage behavior, and offline verification after key rotation.

Keep demo, staging, pilot, and production identities separate. Synthetic credentials are not evidence that institutional access separation or independent approval has passed review.
