#!/usr/bin/env python3
"""Create a secret-free repository packet for institution-specific control review."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

from apps.api.main import app
from apps.api.oracle import RecoveryDataRights
from tools.export_access_policy_inventory import (
    DEFAULT_OUTPUT,
    build_resource_scope_inventory,
)
from tools.export_access_audit_link_inventory import (
    DEFAULT_OUTPUT as DEFAULT_AUDIT_LINK_OUTPUT,
    build_inventory as build_audit_link_inventory,
    render_inventory as render_audit_link_inventory,
)
from tools.production_preflight import MANUAL_GATES, evaluate, read_env_file
from packages.reviewer.retention_disposition import ReviewManifest
from packages.reviewer.runtime_data_surfaces import evaluate as evaluate_runtime_data_surfaces
from packages.reviewer.runtime_deployment_review import ReviewManifest as RuntimeDeploymentReview
from packages.reviewer.identity_lifecycle_review import ReviewManifest as IdentityLifecycleReview
from packages.reviewer.lifecycle_custody_bundle_review_custody import ReviewCustody as LifecycleCustodyBundleReviewCustody

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]


CHECKLIST = (
    ("identity_lifecycle_review", "identity-provider ownership, revocation, MFA, and outage procedure"),
    ("database_roles_review", "database grant review and evidence that runtime roles are not overprivileged"),
    ("tenant_resource_isolation_review", "cross-workspace isolation and object-substitution review in the deployed boundary"),
    ("signing_key_custody_review", "signing-key custody, rotation, compromise response, and independently delivered trust material"),
    ("audit_delivery_review", "audit delivery, access review, and evidence completeness"),
    ("retention_deletion_review", "retention schedule, deletion authority, and verified deletion procedure"),
    ("backup_restore_review", "backup isolation and a witnessed restore exercise"),
    ("incident_response_review", "incident response, containment, notification authority, and recovery exercise"),
    ("institution_acceptance", "institution-specific production-control review and written acceptance"),
)

PACKET_README = """# ComputeCredit production control review packet

This packet contains a repository-generated static configuration report,
digest-pinned API access policy and audit-link inventories, plus the repository's identity,
tenant/resource isolation, backup/restore, audit-export review, and
incident/retention/deletion procedures. It contains no database URLs, keys,
tokens, partner records, or confidential evidence.
It also carries a source-derived inventory of the currently recognized API
runtime data/service call sites, including the screening snapshot path, KMS,
upload parsing, response spool, and database configuration. This does not
inventory provider-managed copies or replace deployment review.

## Review boundaries

The configuration report only checks supplied configuration text. It does not
connect to a deployment, inspect effective database privileges, prove key
custody, demonstrate tenant isolation, or establish that an institution
accepted a control. All nine institution-specific review items start OPEN.
File hashes show whether these packet files changed; they do not authenticate
their author, reviewer, source, or acceptance.

## Operator steps

1. Inspect `preflight.json`, `api-access-policy-inventory.json`, and
   `api-access-audit-link-inventory.json` against the intended deployment
   design. The audit-link inventory proves static call-path coverage only;
   review its eight read-only POST exceptions and dynamic link fields, then
   inspect route integration evidence for actual branch behavior. Use `identity-lifecycle-review.md`,
   `tenant-resource-isolation-drill.md`, `backup-restore-drill.md`, and
   `incident-retention-deletion-playbook.md` to prepare the corresponding
   institution-specific control reviews and exercises. The isolation drill
   describes the current dedicated-database boundary and is not evidence of
   row-level isolation. The identity review describes the five-minute maximum
   assertion lifetime and is not evidence of live revocation.
   `access-audit-export-review.md` explains how to capture contiguous pages
   and run the offline audit structure verifier; the result does not authenticate
   the source or prove that the export omitted nothing.
   Separately, an authorized operator can run
   `python tools/production_database_role_probe.py --env-file PATH` from the
   application checkout against the deployment's runtime database URL. Retain
   its sanitized output through the institution's approved evidence channel;
   it runs the same read-only catalog privilege guard as application startup.
   A deployment owner may also authorize
   `python tools/production_signing_key_probe.py --env-file PATH` to verify
   `GetPublicKey` and `Sign` capability and distinct public keys for each
   configured role. This
   creates normal KMS audit events; the disposable signatures are verified
   locally and discarded. Do not run it without approval for that account,
   workload identity, and review window.
   `retention-disposition-review.schema.json` defines the strict, reference-only
   manifest contract for documenting each data class and each known copy. It
   is an intake shape, not the institution's retention policy or deletion
   authority. Any declared acceptance still requires external verification,
   and synthetic examples cannot declare acceptance.
   `retention-action-attestation.schema.json` defines a signed provider-side
   receipt bound to an exact copy digest and disposition. Its signature proves
   only key control and declared byte bindings; it does not establish provider
   identity, trusted time, storage truth, policy authority, or deletion of all
   copies. `retention-action-trust.schema.json` defines the public-only provider
   signer bundle; the verifier requires its exact bytes to be pinned separately.
   `retention-action-observation.schema.json` defines a separate signed
   institutional observation bound to the exact provider statement bytes and
   retained copy. Its trust bundle is pinned independently; a signature does
   not establish key-to-person assignment, institutional authority, storage
   truth, trusted time, or legal effect.
   `lifecycle-dossier-custody-evidence-bundle-input.schema.json` and
   `lifecycle-dossier-custody-evidence-bundle.schema.json` define the local
   input and portable output contracts for replaying a complete custody packet
   offline. The bundle preserves exact bytes and evidence classifications; it
   does not prove source authority, provider custody, deletion, or acceptance.
   `runtime-data-surface-review.md` is the blank deployment worksheet for
   actual provider resources, temporary storage, backups, logs, KMS, and
   recipient copies. Complete it only in the institution's approved restricted
   evidence system; the copy included in this generated packet remains blank.
   `runtime-data-surface-deployment-review.schema.json` defines a strict intake
   manifest for declaring every known source surface and deployment-specific
   provider/recipient surface deployed, absent, or out of scope and listing each
   declared managed copy. Use the local synthetic fixture
   with `make verify-runtime-deployment-review` to rehearse it. A valid report
   remains self-declared and cannot authenticate inventory completeness.
   `identity-lifecycle-review.schema.json` captures the nine identity cases,
   approved maximum revocation delay, dated evidence, findings, and separate
   preparer/reviewer/acceptor references. Rehearse its contract with
   `make verify-identity-lifecycle`; the synthetic fixture cannot claim
   institutional acceptance.
   `workspace-revocation-approvers.schema.json` and
   `workspace-revocation-approval.schema.json` define the pinned approver
   bundle and signed revocation-request shapes. The approval signature binds
   the hashed assertion ID and revocation details; the verifier cannot prove
   human identity or authority, so the institution must govern key custody and
   deliver the bundle digest through an independent channel.
   `servicing-feed.schema.json` defines the minimum partner feed and
   `servicing-authorization-trust.schema.json` defines source-scoped public
   keys. New partner imports require an Ed25519 signature over the authorization
   claims, authorization artifact digest, source snapshot, and exact statement
   bytes. A valid signature proves key control only; configure the trust-bundle
   path and independent SHA-256 pin before accepting a partner import.
   `disbursement-authorization.schema.json` and
   `disbursement-authorization-trust.schema.json` define the source-signed
   draw payment statement and separately pinned, source-scoped public-key
   bundle. The facility endpoint stores manifests as unchecked; offline
   verification checks the signature only when both the bundle and its
   independently delivered digest are supplied. This proves a signature under
   that trust input, not legal authority, payment, or settlement.
   `lender-funding-instruction.schema.json` defines the source-signed
   instruction bound to the recorded draw authorization and exact rack cents.
   Its signature is checked only with the independently pinned source bundle.
   `servicing-receipt-attestation.schema.json` and
   `servicing-receipt-trust.schema.json` define a source-key-signed repayment
   receipt fact and its separately pinned, source-scoped key bundle. The
   facility API retains the source assertion alongside a distinct officer
   review; the offline verifier checks it against the exact posting, amount,
   receipt reference, source, timestamp, and evidence digest. ABS collection
   carries the same assertion and facility-to-ABS replay rejects a changed
   copy. A valid signature proves key control and field binding only, not legal
   authority, permission, or cash settlement.
   `oracle-permission-trust.schema.json` defines grantor-scoped public keys for
   verifying oracle permission claims. The signature proves key control over
   the declared scope only; legal authority and instrument meaning still need
   human review.
   `oracle-data-rights-claim.schema.json` defines the structured scope and
   signature carried with each observed sale. The offline witness verifier
   rechecks those signatures using a separately delivered pinned trust bundle.
   `oracle-recovery-witness.schema.json` defines the new signed `/2` recovery
   witness. The offline verifier requires a digest-pinned signing trust bundle
   to validate subject-bound reviewer signatures. Legacy unsigned `/1` witnesses
   remain replayable with their status marked as legacy claims.
   Run `make verify-runtime-retention-bundle` to cross-check that the runtime
   copy references, domain statuses, active holds, and next review dates match
   the retention/disposition manifest for the same deployment and review date.
2. Have the institution's named control owners review the corresponding gates
   in `review-checklist.json` using their approved evidence channel.
3. Keep confidential evidence and signed acceptance records outside this
   generated packet unless the institution explicitly approves their handling.
4. Record findings, evidence references, reviewers, dates, and acceptance in
   the institution's controlled review system. Update the north-star charter
   only when the institution accepts the dated evidence.

This packet is marked REPOSITORY_GENERATED and DRAFT_AWAITING_INSTITUTION_REVIEW.
It is not a security assessment or production approval.
"""


def _sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _write_private(path: Path, raw: bytes) -> None:
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags, 0o600)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(raw)
    except Exception:
        try:
            os.close(fd)
        except OSError:
            pass
        raise


def _repo_metadata() -> dict:
    try:
        revision = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
            timeout=5,
            cwd=REPOSITORY_ROOT,
        ).stdout.strip()
        status = subprocess.run(
            ["git", "status", "--porcelain", "--untracked-files=normal"],
            check=True,
            capture_output=True,
            text=True,
            timeout=5,
            cwd=REPOSITORY_ROOT,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return {"revision": None, "worktree": "UNKNOWN"}
    return {
        "revision": revision or None,
        "worktree": "CLEAN" if not status.strip() else "HAS_UNCOMMITTED_CHANGES",
    }


def create_packet(output_dir: Path, *, env: dict[str, str] | None = None) -> dict:
    output_dir = output_dir.resolve()
    inventory = build_resource_scope_inventory(app)
    unclassified = [row for row in inventory if row["classification"] == "UNCLASSIFIED"]
    if unclassified:
        raise ValueError("API access inventory contains unclassified routes")
    inventory_raw = (json.dumps(inventory, indent=2, sort_keys=True) + "\n").encode()
    checked_in_inventory = DEFAULT_OUTPUT.read_bytes()
    if checked_in_inventory != inventory_raw:
        raise ValueError("Checked-in API access policy inventory is stale")
    audit_link_inventory = build_audit_link_inventory()
    audit_link_route_errors = [
        row for row in audit_link_inventory
        if row["classification"] not in {
            "TRANSACTIONAL_LINK_HELPER_REACHABLE",
            "READ_ONLY_POST_EXCEPTION",
        }
        or row["analysis_errors"]
        or any(
            entry["fields"] == ["unexpected_link_helper_on_read_only_route"]
            for entry in row["dynamic_link_fields"]
        )
    ]
    if audit_link_route_errors:
        raise ValueError("API audit-link inventory contains unclassified routes")
    audit_link_inventory_raw = render_audit_link_inventory(
        audit_link_inventory
    ).encode()
    if DEFAULT_AUDIT_LINK_OUTPUT.read_bytes() != audit_link_inventory_raw:
        raise ValueError("Checked-in API access audit-link inventory is stale")

    environment = dict(os.environ) if env is None else dict(env)
    preflight = evaluate(environment)
    runtime_surfaces = evaluate_runtime_data_surfaces(REPOSITORY_ROOT / "computecredit-os")
    if runtime_surfaces["status"] != "REPOSITORY_RUNTIME_SURFACES_MAPPED":
        raise ValueError("runtime data-surface inventory contains unmapped call sites")
    created_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    gates = [
        {
            "id": gate_id,
            "control": control,
            "status": "OPEN",
            "owner_reference": None,
            "evidence_reference": None,
            "reviewer_reference": None,
            "reviewed_at_utc": None,
            "acceptance_reference": None,
        }
        for gate_id, control in CHECKLIST
    ]
    if tuple(control for _gate_id, control in CHECKLIST) != MANUAL_GATES:
        raise RuntimeError("Production review gate list differs from preflight controls")

    preflight_raw = (json.dumps(preflight, indent=2, sort_keys=True) + "\n").encode()
    runtime_surfaces_raw = (
        json.dumps(runtime_surfaces, indent=2, sort_keys=True) + "\n"
    ).encode()
    checklist = {
        "format": "computecredit-production-control-checklist/1",
        "evidence_classification": "REPOSITORY_GENERATED",
        "review_status": "DRAFT_AWAITING_INSTITUTION_REVIEW",
        "claims_allowed": False,
        "created_at_utc": created_at,
        "gates": gates,
    }
    checklist_raw = (json.dumps(checklist, indent=2, sort_keys=True) + "\n").encode()
    packet = {
        "format": "computecredit-production-control-review-packet/1",
        "evidence_classification": "REPOSITORY_GENERATED",
        "review_status": "DRAFT_AWAITING_INSTITUTION_REVIEW",
        "claims_allowed": False,
        "created_at_utc": created_at,
        "repository": _repo_metadata(),
        "preflight_status": preflight["status"],
        "preflight_sha256": _sha256(preflight_raw),
        "runtime_surfaces_sha256": _sha256(runtime_surfaces_raw),
        "api_access_inventory_sha256": _sha256(inventory_raw),
        "api_access_audit_link_inventory_sha256": _sha256(audit_link_inventory_raw),
        "checklist_sha256": _sha256(checklist_raw),
        "scope": "REPOSITORY_CONFIGURATION_ROUTE_INVENTORY_AND_REVIEW_PROCEDURE_ONLY; NO_DEPLOYMENT_EVIDENCE_OR_INSTITUTIONAL_ACCEPTANCE",
    }
    packet_raw = (json.dumps(packet, indent=2, sort_keys=True) + "\n").encode()
    readme_raw = PACKET_README.encode()
    backup_restore_raw = (
        REPOSITORY_ROOT / "platform-north-star" / "BACKUP-RESTORE-DRILL.md"
    ).read_bytes()
    incident_lifecycle_raw = (
        REPOSITORY_ROOT
        / "platform-north-star"
        / "INCIDENT-RETENTION-DELETION-PLAYBOOK.md"
    ).read_bytes()
    retention_schema_raw = (
        json.dumps(ReviewManifest.model_json_schema(), indent=2, sort_keys=True) + "\n"
    ).encode()
    retention_action_schema_raw = (
        REPOSITORY_ROOT / "computecredit-os" / "contracts" / "retention-action-attestation.schema.json"
    ).read_bytes()
    retention_action_trust_schema_raw = (
        REPOSITORY_ROOT / "computecredit-os" / "contracts" / "retention-action-trust.schema.json"
    ).read_bytes()
    retention_action_observation_schema_raw = (
        REPOSITORY_ROOT / "computecredit-os" / "contracts" / "retention-action-observation.schema.json"
    ).read_bytes()
    retention_action_observation_trust_schema_raw = (
        REPOSITORY_ROOT / "computecredit-os" / "contracts" / "retention-action-observation-trust.schema.json"
    ).read_bytes()
    lifecycle_custody_bundle_schema_raw = (
        REPOSITORY_ROOT / "computecredit-os" / "contracts" / "lifecycle-dossier-custody-evidence-bundle.schema.json"
    ).read_bytes()
    lifecycle_custody_bundle_input_schema_raw = (
        REPOSITORY_ROOT / "computecredit-os" / "contracts" / "lifecycle-dossier-custody-evidence-bundle-input.schema.json"
    ).read_bytes()
    lifecycle_bundle_review_schema_raw = (
        REPOSITORY_ROOT / "computecredit-os" / "contracts" / "lifecycle-custody-bundle-review.schema.json"
    ).read_bytes()
    lifecycle_bundle_review_trust_schema_raw = (
        REPOSITORY_ROOT / "computecredit-os" / "contracts" / "lifecycle-custody-bundle-review-trust.schema.json"
    ).read_bytes()
    lifecycle_bundle_review_custody_schema_raw = (
        json.dumps(LifecycleCustodyBundleReviewCustody.model_json_schema(), indent=2, sort_keys=True) + "\n"
    ).encode()
    runtime_deployment_schema_raw = (
        json.dumps(RuntimeDeploymentReview.model_json_schema(), indent=2, sort_keys=True) + "\n"
    ).encode()
    identity_lifecycle_schema_raw = (
        json.dumps(IdentityLifecycleReview.model_json_schema(), indent=2, sort_keys=True) + "\n"
    ).encode()
    servicing_feed_schema_raw = (
        REPOSITORY_ROOT / "computecredit-os" / "contracts" / "servicing-feed.schema.json"
    ).read_bytes()
    servicing_authorization_trust_schema_raw = (
        REPOSITORY_ROOT / "computecredit-os" / "contracts" / "servicing-authorization-trust.schema.json"
    ).read_bytes()
    disbursement_authorization_schema_raw = (
        REPOSITORY_ROOT / "computecredit-os" / "contracts" / "disbursement-authorization.schema.json"
    ).read_bytes()
    disbursement_authorization_trust_schema_raw = (
        REPOSITORY_ROOT / "computecredit-os" / "contracts" / "disbursement-authorization-trust.schema.json"
    ).read_bytes()
    lender_funding_instruction_schema_raw = (
        REPOSITORY_ROOT / "computecredit-os" / "contracts" / "lender-funding-instruction.schema.json"
    ).read_bytes()
    servicing_receipt_attestation_schema_raw = (
        REPOSITORY_ROOT / "computecredit-os" / "contracts" / "servicing-receipt-attestation.schema.json"
    ).read_bytes()
    servicing_receipt_trust_schema_raw = (
        REPOSITORY_ROOT / "computecredit-os" / "contracts" / "servicing-receipt-trust.schema.json"
    ).read_bytes()
    oracle_recovery_witness_schema_raw = (
        REPOSITORY_ROOT / "computecredit-os" / "contracts" / "oracle-recovery-witness.schema.json"
    ).read_bytes()
    oracle_permission_trust_schema_raw = (
        REPOSITORY_ROOT / "computecredit-os" / "contracts" / "oracle-permission-trust.schema.json"
    ).read_bytes()
    credit_decision_permission_schema_raw = (
        REPOSITORY_ROOT / "computecredit-os" / "contracts" / "credit-decision-permission.schema.json"
    ).read_bytes()
    oracle_data_rights_claim_schema_raw = (
        json.dumps(RecoveryDataRights.model_json_schema(), indent=2, sort_keys=True) + "\n"
    ).encode()
    revocation_approvers_schema_raw = (
        REPOSITORY_ROOT / "computecredit-os" / "contracts" / "workspace-revocation-approvers.schema.json"
    ).read_bytes()
    revocation_approval_schema_raw = (
        REPOSITORY_ROOT / "computecredit-os" / "contracts" / "workspace-revocation-approval.schema.json"
    ).read_bytes()
    runtime_review_worksheet_raw = (
        REPOSITORY_ROOT
        / "platform-north-star"
        / "RUNTIME-DATA-SURFACE-REVIEW.md"
    ).read_bytes()
    access_audit_review_raw = (
        REPOSITORY_ROOT / "platform-north-star" / "ACCESS-AUDIT-EXPORT-REVIEW.md"
    ).read_bytes()
    tenant_isolation_raw = (
        REPOSITORY_ROOT / "platform-north-star" / "TENANT-RESOURCE-ISOLATION-DRILL.md"
    ).read_bytes()
    identity_lifecycle_raw = (
        REPOSITORY_ROOT / "platform-north-star" / "IDENTITY-LIFECYCLE-REVIEW.md"
    ).read_bytes()
    files = {
        "preflight.json": preflight_raw,
        "runtime-data-surface-inventory.json": runtime_surfaces_raw,
        "api-access-policy-inventory.json": inventory_raw,
        "api-access-audit-link-inventory.json": audit_link_inventory_raw,
        "review-checklist.json": checklist_raw,
        "packet.json": packet_raw,
        "README.md": readme_raw,
        "backup-restore-drill.md": backup_restore_raw,
        "incident-retention-deletion-playbook.md": incident_lifecycle_raw,
        "retention-disposition-review.schema.json": retention_schema_raw,
        "retention-action-attestation.schema.json": retention_action_schema_raw,
        "retention-action-trust.schema.json": retention_action_trust_schema_raw,
        "retention-action-observation.schema.json": retention_action_observation_schema_raw,
        "retention-action-observation-trust.schema.json": retention_action_observation_trust_schema_raw,
        "lifecycle-dossier-custody-evidence-bundle.schema.json": lifecycle_custody_bundle_schema_raw,
        "lifecycle-dossier-custody-evidence-bundle-input.schema.json": lifecycle_custody_bundle_input_schema_raw,
        "lifecycle-custody-bundle-review.schema.json": lifecycle_bundle_review_schema_raw,
        "lifecycle-custody-bundle-review-trust.schema.json": lifecycle_bundle_review_trust_schema_raw,
        "lifecycle-custody-bundle-review-custody.schema.json": lifecycle_bundle_review_custody_schema_raw,
        "runtime-data-surface-deployment-review.schema.json": runtime_deployment_schema_raw,
        "identity-lifecycle-review.schema.json": identity_lifecycle_schema_raw,
        "servicing-feed.schema.json": servicing_feed_schema_raw,
        "servicing-authorization-trust.schema.json": servicing_authorization_trust_schema_raw,
        "disbursement-authorization.schema.json": disbursement_authorization_schema_raw,
        "disbursement-authorization-trust.schema.json": disbursement_authorization_trust_schema_raw,
        "lender-funding-instruction.schema.json": lender_funding_instruction_schema_raw,
        "servicing-receipt-attestation.schema.json": servicing_receipt_attestation_schema_raw,
        "servicing-receipt-trust.schema.json": servicing_receipt_trust_schema_raw,
        "oracle-recovery-witness.schema.json": oracle_recovery_witness_schema_raw,
        "oracle-permission-trust.schema.json": oracle_permission_trust_schema_raw,
        "credit-decision-permission.schema.json": credit_decision_permission_schema_raw,
        "oracle-data-rights-claim.schema.json": oracle_data_rights_claim_schema_raw,
        "workspace-revocation-approvers.schema.json": revocation_approvers_schema_raw,
        "workspace-revocation-approval.schema.json": revocation_approval_schema_raw,
        "runtime-data-surface-review.md": runtime_review_worksheet_raw,
        "access-audit-export-review.md": access_audit_review_raw,
        "tenant-resource-isolation-drill.md": tenant_isolation_raw,
        "identity-lifecycle-review.md": identity_lifecycle_raw,
    }
    manifest = {
        "format": "computecredit-production-review-packet-manifest/1",
        "files": {
            name: {"sha256": _sha256(raw), "bytes": len(raw)}
            for name, raw in sorted(files.items())
        },
        "scope": "FILE_INTEGRITY_ONLY; DOES_NOT_AUTHENTICATE_REVIEWER_OR_ACCEPTANCE",
    }
    files["MANIFEST.json"] = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode()

    output_dir.mkdir(parents=True, exist_ok=False, mode=0o700)
    os.chmod(output_dir, 0o700)
    try:
        for name, raw in files.items():
            _write_private(output_dir / name, raw)
    except Exception:
        for path in output_dir.iterdir():
            path.unlink()
        output_dir.rmdir()
        raise
    return packet


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, help="simple KEY=VALUE file; values are never copied")
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        env = dict(os.environ)
        if args.env_file:
            env.update(read_env_file(args.env_file))
        packet = create_packet(args.output_dir, env=env)
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        print(f"Could not create production review packet: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"status": "CREATED", "output_dir": str(args.output_dir), "packet": packet}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
