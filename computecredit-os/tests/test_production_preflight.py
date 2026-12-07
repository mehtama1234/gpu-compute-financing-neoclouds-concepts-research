import json
import hashlib
import os
import subprocess
import sys
import pytest

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from packages.reviewer.end_to_end_evidence import GATE_REQUIREMENTS
from packages.reviewer.retention_disposition import ReviewManifest
from packages.reviewer.runtime_deployment_review import ReviewManifest as RuntimeDeploymentReview
from packages.reviewer.identity_lifecycle_review import ReviewManifest as IdentityLifecycleReview
from packages.reviewer.lifecycle_custody_bundle_review_custody import ReviewCustody
from tools.create_production_review_packet import CHECKLIST, REPOSITORY_ROOT, create_packet
from tools.production_preflight import evaluate, main, read_env_file


def _valid_environment():
    public_key = Ed25519PrivateKey.from_private_bytes(bytes([4]) * 32).public_key()
    identity_key = public_key.public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
    return {
        "COMPUTECREDIT_MODE": "production",
        "COMPUTECREDIT_WORKSPACE_ID": "northstar-workspace",
        "APPLICATION_DATABASE_URL": "postgresql+asyncpg://app:private-db-password@db/credit",
        "MIGRATION_DATABASE_URL": "postgresql+asyncpg://migrator:private-db-password@db/credit",
        "IDENTITY_ASSERTION_ISSUER": "https://identity.example.test",
        "IDENTITY_ASSERTION_PUBLIC_KEYS": json.dumps({"gateway-kid": identity_key}),
        "TELEMETRY_SOURCE_TRUST_BUNDLE_PATH": str(
            REPOSITORY_ROOT
            / "computecredit-os"
            / "tests"
            / "fixtures"
            / "telemetry-source-trust.synthetic.json"
        ),
        "TELEMETRY_SOURCE_TRUST_BUNDLE_SHA256": hashlib.sha256(
            (
                REPOSITORY_ROOT
                / "computecredit-os"
                / "tests"
                / "fixtures"
                / "telemetry-source-trust.synthetic.json"
            ).read_bytes()
        ).hexdigest(),
        "CUSTODIANS": "{}",
        "WEB_ORIGINS": "https://credit.example.test",
        **{
            f"ATTESTATION_KMS_KEY_ID_{role}": (
                f"arn:aws:kms:us-east-1:123456789012:key/00000000-0000-4000-8000-{index:012d}"
            )
            for index, role in enumerate(
                ("CREDIT_OFFICER", "COLLATERAL_AGENT", "TRUSTEE"), start=1
            )
        },
    }


def test_production_preflight_passes_static_checks_but_keeps_manual_gates_open():
    report = evaluate(_valid_environment())

    assert report["status"] == "CONFIGURATION_READY_FOR_CONTROL_REVIEW"
    assert report["configuration_failures"] == []
    assert report["telemetry_freshness_max_age_seconds"] == 86400
    assert report["telemetry_source_trust_bundle_sha256"] == _valid_environment()[
        "TELEMETRY_SOURCE_TRUST_BUNDLE_SHA256"
    ]
    assert report["checks"]["manual_control_gates"] == "OPEN"
    assert len(report["manual_control_gates"]) == 9
    assert {gate_id for gate_id, _control in CHECKLIST} == GATE_REQUIREMENTS[
        "production_controls"
    ]
    assert report["scope"] == (
        "STATIC_CONFIGURATION_ONLY; NO_SERVICE_CONNECTIONS; NOT_PRODUCTION_ACCEPTANCE"
    )


@pytest.mark.parametrize("value", ["0", "-1", "one-hour", "1.5"])
def test_preflight_rejects_invalid_telemetry_freshness_window(value):
    env = _valid_environment()
    env["COMPUTECREDIT_TELEMETRY_MAX_AGE_SECONDS"] = value
    report = evaluate(env)
    assert report["status"] == "CONFIGURATION_BLOCKED"
    assert report["telemetry_freshness_max_age_seconds"] in {None, 0, -1}
    assert any("telemetry freshness window" in item for item in report["configuration_failures"])


def test_preflight_requires_pinned_telemetry_source_trust():
    env = _valid_environment()
    env.pop("TELEMETRY_SOURCE_TRUST_BUNDLE_PATH")
    env.pop("TELEMETRY_SOURCE_TRUST_BUNDLE_SHA256")
    report = evaluate(env)
    assert report["status"] == "CONFIGURATION_BLOCKED"
    assert any("telemetry source trust bundle" in item for item in report["configuration_failures"])

    env = _valid_environment()
    env["TELEMETRY_SOURCE_TRUST_BUNDLE_SHA256"] = "0" * 64
    report = evaluate(env)
    assert report["status"] == "CONFIGURATION_BLOCKED"
    assert any("telemetry source trust bundle or pin is invalid" == item for item in report["configuration_failures"])


def test_preflight_checks_servicing_authorization_trust_bundle_and_pin(tmp_path):
    env = _valid_environment()
    env["SERVICING_AUTHORIZATION_TRUST_BUNDLE_PATH"] = str(tmp_path / "missing.json")
    partial = evaluate(env)
    assert partial["status"] == "CONFIGURATION_BLOCKED"
    assert any("configured together" in item for item in partial["configuration_failures"])

    public = Ed25519PrivateKey.from_private_bytes(bytes([9]) * 32).public_key()
    public_hex = public.public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
    key_id = hashlib.sha256(bytes.fromhex(public_hex)).hexdigest()[:16]
    bundle = {
        "format": "computecredit-servicing-authorization-trust/1",
        "keys": [{
            "key_id": key_id,
            "signer_reference": "synthetic:servicer",
            "source_system": "synthetic:source",
            "public_key_hex": public_hex,
            "status": "active",
        }],
    }
    raw = (json.dumps(bundle, sort_keys=True) + "\n").encode()
    path = tmp_path / "servicing-trust.json"
    path.write_bytes(raw)
    env["SERVICING_AUTHORIZATION_TRUST_BUNDLE_PATH"] = str(path)
    env["SERVICING_AUTHORIZATION_TRUST_BUNDLE_SHA256"] = hashlib.sha256(raw).hexdigest()
    assert evaluate(env)["status"] == "CONFIGURATION_READY_FOR_CONTROL_REVIEW"

    env["SERVICING_AUTHORIZATION_TRUST_BUNDLE_SHA256"] = "0" * 64
    changed = evaluate(env)
    assert changed["status"] == "CONFIGURATION_BLOCKED"
    assert "servicing authorization trust bundle or pin is invalid" in changed["configuration_failures"]


def test_preflight_checks_oracle_permission_trust_bundle_and_pin(tmp_path):
    env = _valid_environment()
    env["ORACLE_PERMISSION_TRUST_BUNDLE_PATH"] = str(tmp_path / "missing.json")
    partial = evaluate(env)
    assert partial["status"] == "CONFIGURATION_BLOCKED"
    assert any("configured together" in item for item in partial["configuration_failures"])

    public = Ed25519PrivateKey.from_private_bytes(bytes([12]) * 32).public_key()
    public_hex = public.public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
    key_id = hashlib.sha256(bytes.fromhex(public_hex)).hexdigest()[:16]
    bundle = {
        "format": "computecredit-oracle-permission-trust/1",
        "keys": [{
            "key_id": key_id,
            "grantor_reference": "synthetic:grantor",
            "public_key_hex": public_hex,
            "status": "active",
        }],
    }
    raw = (json.dumps(bundle, sort_keys=True, separators=(",", ":"))).encode()
    path = tmp_path / "oracle-permission-trust.json"
    path.write_bytes(raw)
    env["ORACLE_PERMISSION_TRUST_BUNDLE_PATH"] = str(path)
    env["ORACLE_PERMISSION_TRUST_BUNDLE_SHA256"] = hashlib.sha256(raw).hexdigest()
    assert evaluate(env)["status"] == "CONFIGURATION_READY_FOR_CONTROL_REVIEW"

    env["ORACLE_PERMISSION_TRUST_BUNDLE_SHA256"] = "0" * 64
    changed = evaluate(env)
    assert changed["status"] == "CONFIGURATION_BLOCKED"
    assert "oracle permission trust bundle or pin is invalid" in changed["configuration_failures"]


def test_preflight_fails_unsafe_or_incomplete_configuration_without_echoing_secrets():
    env = _valid_environment()
    env["APPLICATION_DATABASE_URL"] = env["MIGRATION_DATABASE_URL"]
    env["WEB_ORIGINS"] = "http://localhost:3000"
    env["CUSTODIANS"] = '{"shared-token":"top-secret-value"}'
    report = evaluate(env)

    assert report["status"] == "CONFIGURATION_BLOCKED"
    assert any("distinct named roles" in item for item in report["configuration_failures"])
    assert any("local development origins" in item for item in report["configuration_failures"])
    assert any("static CUSTODIANS" in item for item in report["configuration_failures"])
    assert "top-secret-value" not in json.dumps(report)
    assert "secret" not in json.dumps(report)


def test_preflight_rejects_migration_url_for_a_different_database():
    env = _valid_environment()
    env["MIGRATION_DATABASE_URL"] = (
        "postgresql+asyncpg://migrator:migration-password@db/other_credit"
    )

    report = evaluate(env)

    assert report["status"] == "CONFIGURATION_BLOCKED"
    assert any("same named database" in item for item in report["configuration_failures"])
    assert "migration-password" not in json.dumps(report)


def test_production_entrypoint_fails_before_migrating_a_different_database():
    result = subprocess.run(
        ["sh", "apps/api/entrypoint.sh"],
        cwd=REPOSITORY_ROOT / "computecredit-os",
        env={
            **os.environ,
            "PATH": f"{os.path.dirname(sys.executable)}:{os.environ.get('PATH', '')}",
            "COMPUTECREDIT_MODE": "production",
            "APPLICATION_DATABASE_URL": "postgresql+asyncpg://runtime:secret-one@db/credit",
            "MIGRATION_DATABASE_URL": "postgresql+asyncpg://migrator:secret-two@db/other_credit",
        },
        capture_output=True,
        text=True,
        timeout=10,
    )

    assert result.returncode != 0
    assert "same PostgreSQL database" in result.stderr
    assert "secret-one" not in result.stderr
    assert "secret-two" not in result.stderr


def test_preflight_rejects_application_private_signing_material_and_duplicate_kms_arns():
    env = _valid_environment()
    env["ATTESTATION_PRIVATE_KEY_TRUSTEE_HEX"] = "a" * 64
    env["ATTESTATION_KMS_KEY_ID_TRUSTEE"] = env[
        "ATTESTATION_KMS_KEY_ID_CREDIT_OFFICER"
    ]

    report = evaluate(env)

    assert report["status"] == "CONFIGURATION_BLOCKED"
    assert any("must use distinct KMS key ARNs" in failure for failure in report["configuration_failures"])
    assert any("private keys must not be configured" in failure for failure in report["configuration_failures"])
    assert "a" * 64 not in json.dumps(report)


def test_env_file_parser_reads_literal_values_and_rejects_duplicates(tmp_path):
    env_path = tmp_path / "production.env"
    env_path.write_text(
        "# no shell evaluation\nA=one\nexport B='two=parts'\n",
        encoding="utf-8",
    )
    assert read_env_file(env_path) == {"A": "one", "B": "two=parts"}

    env_path.write_text("A=one\nA=two\n", encoding="utf-8")
    try:
        read_env_file(env_path)
    except ValueError as exc:
        assert "duplicate" in str(exc)
    else:
        raise AssertionError("duplicate environment variable was accepted")


def test_cli_reports_only_configuration_summary_and_nonzero_for_missing_env(tmp_path, capsys):
    env_path = tmp_path / "empty.env"
    env_path.write_text("", encoding="utf-8")

    assert main(["--env-file", str(env_path)]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["status"] == "CONFIGURATION_BLOCKED"
    assert report["scope"].endswith("NOT_PRODUCTION_ACCEPTANCE")


def test_review_packet_is_secret_free_digest_pinned_and_open_by_default(tmp_path):
    output = tmp_path / "review-packet"
    packet = create_packet(output, env=_valid_environment())

    assert packet["review_status"] == "DRAFT_AWAITING_INSTITUTION_REVIEW"
    assert packet["claims_allowed"] is False
    assert packet["preflight_status"] == "CONFIGURATION_READY_FOR_CONTROL_REVIEW"
    runtime_surfaces = json.loads(
        (output / "runtime-data-surface-inventory.json").read_text()
    )
    assert runtime_surfaces["status"] == "REPOSITORY_RUNTIME_SURFACES_MAPPED"
    assert packet["runtime_surfaces_sha256"] == hashlib.sha256(
        (output / "runtime-data-surface-inventory.json").read_bytes()
    ).hexdigest()
    runtime_worksheet = output / "runtime-data-surface-review.md"
    source_runtime_worksheet = (
        REPOSITORY_ROOT / "platform-north-star" / "RUNTIME-DATA-SURFACE-REVIEW.md"
    )
    assert runtime_worksheet.read_bytes() == source_runtime_worksheet.read_bytes()
    assert "Keep this worksheet blank in the repository" in runtime_worksheet.read_text()
    assert os.stat(output).st_mode & 0o777 == 0o700
    checklist = json.loads((output / "review-checklist.json").read_text())
    assert len(checklist["gates"]) == 9
    assert {gate["id"] for gate in checklist["gates"]} == {
        "identity_lifecycle_review",
        "database_roles_review",
        "tenant_resource_isolation_review",
        "signing_key_custody_review",
        "audit_delivery_review",
        "retention_deletion_review",
        "backup_restore_review",
        "incident_response_review",
        "institution_acceptance",
    }
    assert {gate["status"] for gate in checklist["gates"]} == {"OPEN"}
    assert all(gate["evidence_reference"] is None for gate in checklist["gates"])
    retention_schema = json.loads(
        (output / "retention-disposition-review.schema.json").read_text()
    )
    assert retention_schema == ReviewManifest.model_json_schema()
    retention_action_schema = json.loads(
        (output / "retention-action-attestation.schema.json").read_text()
    )
    assert retention_action_schema == json.loads(
        (REPOSITORY_ROOT / "computecredit-os" / "contracts" / "retention-action-attestation.schema.json").read_text()
    )
    retention_action_trust_schema = json.loads(
        (output / "retention-action-trust.schema.json").read_text()
    )
    assert retention_action_trust_schema == json.loads(
        (REPOSITORY_ROOT / "computecredit-os" / "contracts" / "retention-action-trust.schema.json").read_text()
    )
    retention_observation_schema = json.loads(
        (output / "retention-action-observation.schema.json").read_text()
    )
    assert retention_observation_schema == json.loads(
        (REPOSITORY_ROOT / "computecredit-os" / "contracts" / "retention-action-observation.schema.json").read_text()
    )
    retention_observation_trust_schema = json.loads(
        (output / "retention-action-observation-trust.schema.json").read_text()
    )
    assert retention_observation_trust_schema == json.loads(
        (REPOSITORY_ROOT / "computecredit-os" / "contracts" / "retention-action-observation-trust.schema.json").read_text()
    )
    lifecycle_custody_bundle_schema = json.loads(
        (output / "lifecycle-dossier-custody-evidence-bundle.schema.json").read_text()
    )
    assert lifecycle_custody_bundle_schema == json.loads(
        (REPOSITORY_ROOT / "computecredit-os" / "contracts" / "lifecycle-dossier-custody-evidence-bundle.schema.json").read_text()
    )
    lifecycle_custody_bundle_input_schema = json.loads(
        (output / "lifecycle-dossier-custody-evidence-bundle-input.schema.json").read_text()
    )
    assert lifecycle_custody_bundle_input_schema == json.loads(
        (REPOSITORY_ROOT / "computecredit-os" / "contracts" / "lifecycle-dossier-custody-evidence-bundle-input.schema.json").read_text()
    )
    for schema_name in (
        "lifecycle-custody-bundle-review.schema.json",
        "lifecycle-custody-bundle-review-trust.schema.json",
    ):
        assert json.loads((output / schema_name).read_text()) == json.loads(
            (REPOSITORY_ROOT / "computecredit-os" / "contracts" / schema_name).read_text()
        )
    assert json.loads(
        (output / "lifecycle-custody-bundle-review-custody.schema.json").read_text()
    ) == ReviewCustody.model_json_schema()
    runtime_deployment_schema = json.loads(
        (output / "runtime-data-surface-deployment-review.schema.json").read_text()
    )
    assert runtime_deployment_schema == RuntimeDeploymentReview.model_json_schema()
    identity_lifecycle_schema = json.loads(
        (output / "identity-lifecycle-review.schema.json").read_text()
    )
    assert identity_lifecycle_schema == IdentityLifecycleReview.model_json_schema()
    revocation_approvers_schema = json.loads(
        (output / "workspace-revocation-approvers.schema.json").read_text()
    )
    revocation_approval_schema = json.loads(
        (output / "workspace-revocation-approval.schema.json").read_text()
    )
    assert revocation_approvers_schema == json.loads(
        (REPOSITORY_ROOT / "computecredit-os" / "contracts" / "workspace-revocation-approvers.schema.json").read_text()
    )
    assert revocation_approval_schema == json.loads(
        (REPOSITORY_ROOT / "computecredit-os" / "contracts" / "workspace-revocation-approval.schema.json").read_text()
    )
    assert json.loads((output / "servicing-feed.schema.json").read_text()) == json.loads(
        (REPOSITORY_ROOT / "computecredit-os" / "contracts" / "servicing-feed.schema.json").read_text()
    )
    assert json.loads((output / "servicing-authorization-trust.schema.json").read_text()) == json.loads(
        (REPOSITORY_ROOT / "computecredit-os" / "contracts" / "servicing-authorization-trust.schema.json").read_text()
    )
    for schema_name in (
        "disbursement-authorization.schema.json",
        "disbursement-authorization-trust.schema.json",
            "lender-funding-instruction.schema.json",
        "servicing-receipt-attestation.schema.json",
        "servicing-receipt-trust.schema.json",
    ):
        assert json.loads((output / schema_name).read_text()) == json.loads(
            (REPOSITORY_ROOT / "computecredit-os" / "contracts" / schema_name).read_text()
        )
    assert json.loads((output / "oracle-recovery-witness.schema.json").read_text()) == json.loads(
        (REPOSITORY_ROOT / "computecredit-os" / "contracts" / "oracle-recovery-witness.schema.json").read_text()
    )
    from apps.api.oracle import RecoveryDataRights

    assert json.loads((output / "oracle-data-rights-claim.schema.json").read_text()) == (
        RecoveryDataRights.model_json_schema()
    )
    assert json.loads((output / "oracle-permission-trust.schema.json").read_text()) == json.loads(
        (REPOSITORY_ROOT / "computecredit-os" / "contracts" / "oracle-permission-trust.schema.json").read_text()
    )
    assert json.loads((output / "credit-decision-permission.schema.json").read_text()) == json.loads(
        (REPOSITORY_ROOT / "computecredit-os" / "contracts" / "credit-decision-permission.schema.json").read_text()
    )
    drill_copy = output / "backup-restore-drill.md"
    source_drill = REPOSITORY_ROOT / "platform-north-star" / "BACKUP-RESTORE-DRILL.md"
    assert drill_copy.read_bytes() == source_drill.read_bytes()
    assert "not evidence that a backup exists" in drill_copy.read_text()
    lifecycle_copy = output / "incident-retention-deletion-playbook.md"
    source_lifecycle = (
        REPOSITORY_ROOT
        / "platform-north-star"
        / "INCIDENT-RETENTION-DELETION-PLAYBOOK.md"
    )
    assert lifecycle_copy.read_bytes() == source_lifecycle.read_bytes()
    assert "does not declare an incident response team" in lifecycle_copy.read_text()
    audit_copy = output / "access-audit-export-review.md"
    source_audit = REPOSITORY_ROOT / "platform-north-star" / "ACCESS-AUDIT-EXPORT-REVIEW.md"
    assert audit_copy.read_bytes() == source_audit.read_bytes()
    assert "cannot authenticate the endpoint" in audit_copy.read_text()
    audit_link_inventory_copy = output / "api-access-audit-link-inventory.json"
    source_audit_link_inventory = (
        REPOSITORY_ROOT
        / "platform-north-star"
        / "API-ACCESS-AUDIT-LINK-INVENTORY.json"
    )
    assert audit_link_inventory_copy.read_bytes() == source_audit_link_inventory.read_bytes()
    assert packet["api_access_audit_link_inventory_sha256"] == hashlib.sha256(
        audit_link_inventory_copy.read_bytes()
    ).hexdigest()
    assert json.loads(audit_link_inventory_copy.read_text())["route_count"] == 72
    isolation_copy = output / "tenant-resource-isolation-drill.md"
    source_isolation = (
        REPOSITORY_ROOT / "platform-north-star" / "TENANT-RESOURCE-ISOLATION-DRILL.md"
    )
    assert isolation_copy.read_bytes() == source_isolation.read_bytes()
    isolation_text = " ".join(isolation_copy.read_text().split())
    assert "shared-database and multi-workspace deployments are unsupported" in isolation_text
    assert "Keep the production control gate `tenant_resource_isolation_review` **OPEN**" in isolation_text
    identity_copy = output / "identity-lifecycle-review.md"
    source_identity = REPOSITORY_ROOT / "platform-north-star" / "IDENTITY-LIFECYCLE-REVIEW.md"
    assert identity_copy.read_bytes() == source_identity.read_bytes()
    identity_text = " ".join(identity_copy.read_text().split())
    assert (
        "An already issued assertion remains usable until expiry unless an authorized "
        "operator records its `jti` in the revocation table"
    ) in identity_text
    assert "Keep the production control gate `identity_lifecycle_review` **OPEN**" in identity_text

    manifest = json.loads((output / "MANIFEST.json").read_text())
    assert "runtime-data-surface-inventory.json" in manifest["files"]
    assert "api-access-audit-link-inventory.json" in manifest["files"]
    assert "runtime-data-surface-review.md" in manifest["files"]
    assert "retention-disposition-review.schema.json" in manifest["files"]
    assert "retention-action-attestation.schema.json" in manifest["files"]
    assert "retention-action-trust.schema.json" in manifest["files"]
    assert "retention-action-observation.schema.json" in manifest["files"]
    assert "retention-action-observation-trust.schema.json" in manifest["files"]
    assert "lifecycle-dossier-custody-evidence-bundle.schema.json" in manifest["files"]
    assert "lifecycle-dossier-custody-evidence-bundle-input.schema.json" in manifest["files"]
    assert "runtime-data-surface-deployment-review.schema.json" in manifest["files"]
    assert "identity-lifecycle-review.schema.json" in manifest["files"]
    assert "workspace-revocation-approvers.schema.json" in manifest["files"]
    assert "workspace-revocation-approval.schema.json" in manifest["files"]
    assert "servicing-feed.schema.json" in manifest["files"]
    assert "servicing-authorization-trust.schema.json" in manifest["files"]
    assert "disbursement-authorization.schema.json" in manifest["files"]
    assert "disbursement-authorization-trust.schema.json" in manifest["files"]
    assert "servicing-receipt-attestation.schema.json" in manifest["files"]
    assert "servicing-receipt-trust.schema.json" in manifest["files"]
    assert "oracle-recovery-witness.schema.json" in manifest["files"]
    assert "oracle-data-rights-claim.schema.json" in manifest["files"]
    assert "oracle-permission-trust.schema.json" in manifest["files"]
    assert "credit-decision-permission.schema.json" in manifest["files"]
    for name, expected in manifest["files"].items():
        contents = (output / name).read_bytes()
        assert len(contents) == expected["bytes"]
        assert hashlib.sha256(contents).hexdigest() == expected["sha256"]
        assert b"private-db-password" not in contents
        for role in ("CREDIT_OFFICER", "COLLATERAL_AGENT", "TRUSTEE"):
            assert _valid_environment()[f"ATTESTATION_KMS_KEY_ID_{role}"].encode() not in contents
        assert b"ATTESTATION_PRIVATE_KEY" not in contents

    with pytest.raises(FileExistsError):
        create_packet(output, env=_valid_environment())
