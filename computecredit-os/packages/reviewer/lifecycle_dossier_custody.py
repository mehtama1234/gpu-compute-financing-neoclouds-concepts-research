"""Bind an offline lifecycle dossier to one declared retained export copy."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

from pydantic import ValidationError

from apps.api.draws import canonical
from packages.reviewer.lifecycle_dossier import verify_dossier
from packages.reviewer.retention_disposition import ReviewManifest as RetentionManifest
from packages.reviewer.runtime_deployment_review import ReviewManifest as RuntimeManifest
from packages.reviewer.runtime_retention_bundle import evaluate as evaluate_runtime_retention
from packages.reviewer.strict_json import loads as strict_json_loads

FORMAT = "computecredit-lifecycle-dossier-custody/1"
MAX_DOSSIER_BYTES = 64 * 1024 * 1024


def evaluate(
    dossier_path: Path,
    runtime_raw: str,
    retention_raw: str,
    verification_inputs: dict | None = None,
    *,
    external_action_attestation_raw: bytes | None = None,
    external_action_trust_bundle_raw: bytes | None = None,
    external_action_trust_bundle_sha256: str | None = None,
    institution_observation_attestation_raw: bytes | None = None,
    institution_observation_trust_bundle_raw: bytes | None = None,
    institution_observation_trust_bundle_sha256: str | None = None,
    institution_observation_evidence_raw: bytes | None = None,
) -> dict:
    """Verify dossier bytes and bind them to an inventoried export disposition.

    This is an offline consistency review. It does not authenticate the inventory,
    retention policy, legal hold, disposal action, or external storage provider.
    """
    raw = dossier_path.read_bytes()
    if len(raw) > MAX_DOSSIER_BYTES:
        raise ValueError("lifecycle dossier exceeds the custody review size limit")
    archive_sha256 = hashlib.sha256(raw).hexdigest()
    dossier_report = verify_dossier(dossier_path, **(verification_inputs or {}))
    if dossier_report.get("integrity_verified") is not True:
        raise ValueError("lifecycle dossier integrity is not verified")

    runtime_value = strict_json_loads(runtime_raw)
    retention_value = strict_json_loads(retention_raw)
    runtime = RuntimeManifest.model_validate_json(
        json.dumps(runtime_value, allow_nan=False)
    )
    retention = RetentionManifest.model_validate_json(
        json.dumps(retention_value, allow_nan=False)
    )
    retention_bundle = evaluate_runtime_retention(runtime_raw, retention_raw)

    export_class = next(
        (
            item for item in retention.classes
            if item.domain_id == "external_evidence_exports"
        ),
        None,
    )
    if export_class is None:
        raise ValueError("retention manifest omits the external evidence exports domain")
    exact_copies = [
        item for item in export_class.copies
        if item.artifact_sha256 == archive_sha256
    ]
    if len(exact_copies) != 1:
        raise ValueError(
            "retention manifest must bind exactly one external export copy to the dossier archive digest"
        )
    copy = exact_copies[0]
    runtime_copy_refs = {
        item.inventory_ref
        for surface in runtime.surfaces
        for item in surface.copies
        if "external_evidence_exports" in item.domain_ids
    } | {
        item.inventory_ref
        for surface in runtime.deployment_specific_surfaces
        for item in surface.copies
        if "external_evidence_exports" in item.domain_ids
    }
    if copy.inventory_ref not in runtime_copy_refs:
        raise ValueError("dossier copy is not present in the runtime external-export inventory")
    if copy.decision == "not_present":
        raise ValueError("a supplied dossier archive cannot bind to a not-present copy disposition")

    action_report = {
        "status": "NOT_SUPPLIED",
        "scope": "NO_EXTERNAL_PROVIDER_ACTION_STATEMENT_SUPPLIED",
    }
    observation_report = {
        "status": "NOT_SUPPLIED",
        "scope": "NO_INSTITUTION_SIGNED_OBSERVATION_SUPPLIED",
    }
    external_action_statement_body = None
    if any(value is not None for value in (
        external_action_attestation_raw,
        external_action_trust_bundle_raw,
        external_action_trust_bundle_sha256,
    )):
        if any(value is None for value in (
            external_action_attestation_raw,
            external_action_trust_bundle_raw,
            external_action_trust_bundle_sha256,
        )):
            raise ValueError("external action statement and pinned trust bundle must be supplied together")
        from packages.reviewer.retention_action_attestation import load_statement

        external_action_attestation = load_statement(external_action_attestation_raw)
        from packages.reviewer.retention_action_attestation import parse_statement as parse_action_statement

        external_action_statement_body, _ = parse_action_statement(external_action_attestation)
        external_action_file_sha256 = hashlib.sha256(external_action_attestation_raw).hexdigest()
        from packages.reviewer.retention_action_attestation import (
            digest as action_digest,
            verify_attestation as verify_action_attestation,
        )

        expected_action = {
            "retain": "copy_custody",
            "legal_hold": "legal_hold_custody",
            "delete": "delete",
            "minimize": "minimize",
        }[copy.decision]
        copy_sha256 = action_digest(copy.model_dump(mode="json"))
        expected = {
            "action": expected_action,
            "institution_ref": retention.institution_ref,
            "deployment_ref": retention.deployment_ref,
            "inventory_ref": copy.inventory_ref,
            "artifact_sha256": archive_sha256,
            "copy_disposition_sha256": copy_sha256,
        }
        if copy.approved_method_ref:
            expected["method_ref"] = copy.approved_method_ref
        action_report = verify_action_attestation(
            external_action_attestation,
            external_action_trust_bundle_raw,
            expected=expected,
            expected_trust_bundle_sha256=external_action_trust_bundle_sha256,
        )
        if action_report["acted_at_asserted"][:10] < copy.disposition_on.isoformat():
            raise ValueError("external action statement predates the declared disposition")
        action_report["attestation_file_sha256"] = external_action_file_sha256

    observation_inputs = (
        institution_observation_attestation_raw,
        institution_observation_trust_bundle_raw,
        institution_observation_trust_bundle_sha256,
        institution_observation_evidence_raw,
    )
    if any(value is not None for value in observation_inputs):
        if any(value is None for value in observation_inputs[:3]):
            raise ValueError(
                "institution observation statement and pinned trust bundle must be supplied together"
            )
        if external_action_statement_body is None or action_report.get("status") in {
            "NOT_SUPPLIED", "INVALID_OR_UNRECONCILED"
        }:
            raise ValueError(
                "institution observation requires a verified provider action statement"
            )
        from packages.reviewer.retention_action_observation import (
            load_observation,
            verify_observation,
        )

        observation_value = load_observation(institution_observation_attestation_raw)
        observation_file_sha256 = hashlib.sha256(
            institution_observation_attestation_raw
        ).hexdigest()
        expected_observation = {
            "action": external_action_statement_body["action"],
            "institution_ref": retention.institution_ref,
            "deployment_ref": retention.deployment_ref,
            "inventory_ref": copy.inventory_ref,
            "artifact_sha256": archive_sha256,
            "copy_disposition_sha256": copy_sha256,
            "provider_ref": external_action_statement_body["provider_ref"],
            "provider_action_ref": external_action_statement_body["action_ref"],
            "provider_attestation_file_sha256": action_report["attestation_file_sha256"],
            "provider_statement_sha256": action_report["statement_sha256"],
            "observer_ref": external_action_statement_body["observer_ref"],
        }
        observation_report = verify_observation(
            observation_value,
            institution_observation_trust_bundle_raw,
            expected=expected_observation,
            expected_trust_bundle_sha256=institution_observation_trust_bundle_sha256,
            provider_observed_at=external_action_statement_body["observed_at"],
            observation_evidence_raw=institution_observation_evidence_raw,
        )
        if observation_report["signing_key_id"] == action_report.get("signing_key_id"):
            raise ValueError(
                "institution observation signer key must differ from the provider action signer key"
            )
        observation_report["attestation_file_sha256"] = observation_file_sha256

    decision_status = {
        "retain": "DECLARED_RETAINED_COPY_REVIEWED",
        "legal_hold": "DECLARED_COPY_LEGAL_HOLD_REVIEWED",
        "delete": "DECLARED_DELETE_REQUIRES_EXTERNAL_ACTION_VERIFICATION",
        "minimize": "DECLARED_MINIMIZE_REQUIRES_EXTERNAL_ACTION_VERIFICATION",
    }[copy.decision]
    review_status = {
        "open": "DOSSIER_CUSTODY_REVIEW_OPEN",
        "accepted": "DECLARED_CUSTODY_ACCEPTANCE_REQUIRES_EXTERNAL_VALIDATION",
        "rejected": "DECLARED_CUSTODY_REJECTION_REQUIRES_EXTERNAL_VALIDATION",
    }[retention.review_decision]
    report = {
        "format": FORMAT,
        "status": review_status,
        "evidence_kind": retention.evidence_kind,
        "institution_ref": retention.institution_ref,
        "deployment_ref": retention.deployment_ref,
        "reviewed_on": retention.reviewed_on.isoformat(),
        "retention_bundle_status": retention_bundle["status"],
        "external_action_evidence": action_report,
        "institution_observation_evidence": observation_report,
        "dossier_archive_sha256": archive_sha256,
        "dossier_manifest_sha256": dossier_report.get("dossier_sha256"),
        "dossier_integrity_verified": True,
        "dossier_evidence_status": dossier_report.get("evidence_status"),
        "dossier_component_count": dossier_report.get("component_count"),
        "export_copy_disposition": {
            "copy_class": copy.copy_class,
            "inventory_ref": copy.inventory_ref,
            "artifact_sha256": copy.artifact_sha256,
            "decision": copy.decision,
            "decision_status": decision_status,
            "decision_ref": copy.decision_ref,
            "disposition_on": copy.disposition_on.isoformat(),
            "approved_by_ref": copy.approved_by_ref,
            "actioned_by_ref": copy.actioned_by_ref,
            "approved_method_ref": copy.approved_method_ref,
            "verification_ref": copy.verification_ref,
            "verified_by_ref": copy.verified_by_ref,
            "verified_on": copy.verified_on.isoformat() if copy.verified_on else None,
            "expiry_or_review_on": copy.expiry_or_review_on.isoformat() if copy.expiry_or_review_on else None,
        },
        "scope": (
            "DOSSIER_ARCHIVE_BYTES_AND_MANIFEST_DIGEST_BOUND_TO_ONE_DECLARED_RUNTIME_EXPORT_COPY; "
            "POLICY_AUTHORITY_STORAGE_CUSTODY_LEGAL_HOLD_AND_DISPOSAL_EXECUTION_NOT_AUTHENTICATED"
        ),
    }
    report["sha256"] = hashlib.sha256(canonical(report)).hexdigest()
    return report


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dossier", type=Path)
    parser.add_argument("runtime_manifest", type=Path)
    parser.add_argument("retention_manifest", type=Path)
    parser.add_argument("--trusted-public-keys", type=Path)
    parser.add_argument("--trust-bundle", type=Path)
    parser.add_argument("--trust-bundle-sha256")
    parser.add_argument("--disbursement-authorization-trust-bundle", type=Path)
    parser.add_argument("--disbursement-authorization-trust-bundle-sha256")
    parser.add_argument("--servicing-receipt-trust-bundle", type=Path)
    parser.add_argument("--servicing-receipt-trust-bundle-sha256")
    parser.add_argument("--decision-replay-trust-bundle-sha256")
    parser.add_argument("--external-action-attestation", type=Path)
    parser.add_argument("--external-action-trust-bundle", type=Path)
    parser.add_argument("--external-action-trust-bundle-sha256")
    parser.add_argument("--institution-observation-attestation", type=Path)
    parser.add_argument("--institution-observation-trust-bundle", type=Path)
    parser.add_argument("--institution-observation-trust-bundle-sha256")
    parser.add_argument("--institution-observation-evidence", metavar="SHA256=PATH")
    for option, help_text in (
        ("--facility-receipt", "facility servicing receipt bytes"),
        ("--cash-receipt", "ABS cash receipt bytes"),
        ("--facility-recovery-receipt", "facility recovery receipt bytes"),
        ("--distribution-receipt", "ABS distribution receipt bytes"),
        ("--distribution-statement", "ABS distribution statement bytes"),
        ("--cash-correction-evidence", "cash-correction evidence bytes"),
        ("--cash-correction-authority-document", "cash-correction authority document bytes"),
        ("--correction-scenario-cash-receipt", "correction-scenario cash receipt bytes"),
        ("--correction-scenario-distribution-receipt", "correction-scenario payout receipt bytes"),
        ("--correction-scenario-distribution-statement", "correction-scenario payout statement bytes"),
    ):
        parser.add_argument(option, action="append", default=[], metavar="SHA256=PATH", help=f"Supply {help_text}; repeat as needed")
    parser.add_argument("--recovery-cash-replay-record", action="append", default=[], type=Path)
    parser.add_argument("--recovery-cash-replay-input", action="append", default=[], metavar="ROLE=PATH")
    args = parser.parse_args(argv)
    try:
        from packages.reviewer.lifecycle_dossier import _artifact_paths, _trusted_keys

        trusted_pubkeys = _trusted_keys(args.trusted_public_keys)
        if bool(args.trust_bundle) != bool(args.trust_bundle_sha256):
            raise ValueError("trust bundle and SHA-256 pin must be supplied together")
        trust_bundle = None
        if args.trust_bundle:
            from packages.reviewer.signing_trust import load_pinned_bundle

            trust_bundle, _ = load_pinned_bundle(args.trust_bundle, args.trust_bundle_sha256)
        if bool(args.disbursement_authorization_trust_bundle) != bool(
            args.disbursement_authorization_trust_bundle_sha256
        ):
            raise ValueError("disbursement trust bundle and SHA-256 pin must be supplied together")
        disbursement_trust_bundle = None
        if args.disbursement_authorization_trust_bundle:
            from packages.servicing.disbursement_authorization import load_pinned_trust_bundle

            disbursement_trust_bundle = load_pinned_trust_bundle(
                args.disbursement_authorization_trust_bundle,
                args.disbursement_authorization_trust_bundle_sha256,
            )
        if bool(args.servicing_receipt_trust_bundle) != bool(
            args.servicing_receipt_trust_bundle_sha256
        ):
            raise ValueError("servicing receipt trust bundle and SHA-256 pin must be supplied together")
        servicing_trust_bundle = None
        if args.servicing_receipt_trust_bundle:
            from packages.servicing.receipt_attestation import load_pinned_trust_bundle

            servicing_trust_bundle = load_pinned_trust_bundle(
                args.servicing_receipt_trust_bundle,
                args.servicing_receipt_trust_bundle_sha256,
            )

        external_action_attestation_raw = None
        external_action_trust_bundle_raw = None
        if args.external_action_attestation:
            external_action_attestation_raw = args.external_action_attestation.read_bytes()
        if bool(external_action_attestation_raw) != bool(args.external_action_trust_bundle):
            raise ValueError("external action attestation and trust bundle must be supplied together")
        if bool(args.external_action_trust_bundle) != bool(args.external_action_trust_bundle_sha256):
            raise ValueError("external action trust bundle and SHA-256 pin must be supplied together")
        external_action_trust_bundle_sha256 = None
        if args.external_action_trust_bundle:
            external_action_trust_bundle_raw = args.external_action_trust_bundle.read_bytes()
            external_action_trust_bundle_sha256 = args.external_action_trust_bundle_sha256

        institution_observation_attestation_raw = None
        institution_observation_trust_bundle_raw = None
        institution_observation_trust_bundle_sha256 = None
        institution_observation_evidence_raw = None
        if args.institution_observation_attestation:
            institution_observation_attestation_raw = args.institution_observation_attestation.read_bytes()
        if bool(args.institution_observation_attestation) != bool(args.institution_observation_trust_bundle):
            raise ValueError(
                "institution observation attestation and trust bundle must be supplied together"
            )
        if bool(args.institution_observation_trust_bundle) != bool(
            args.institution_observation_trust_bundle_sha256
        ):
            raise ValueError(
                "institution observation trust bundle and SHA-256 pin must be supplied together"
            )
        if args.institution_observation_trust_bundle:
            institution_observation_trust_bundle_raw = (
                args.institution_observation_trust_bundle.read_bytes()
            )
            institution_observation_trust_bundle_sha256 = (
                args.institution_observation_trust_bundle_sha256
            )
        if args.institution_observation_evidence:
            evidence_artifacts = _artifact_paths([args.institution_observation_evidence])
            if len(evidence_artifacts) != 1:
                raise ValueError("supply exactly one institution observation evidence artifact")
            evidence_digest, evidence_path = next(iter(evidence_artifacts.items()))
            institution_observation_evidence_raw = evidence_path.read_bytes()
            if hashlib.sha256(institution_observation_evidence_raw).hexdigest() != evidence_digest:
                raise ValueError("institution observation evidence artifact digest differs")

        verification_inputs = {
            "trusted_pubkeys": trusted_pubkeys,
            "trust_bundle": trust_bundle,
            "decision_replay_trust_bundle_sha256": args.decision_replay_trust_bundle_sha256,
            "disbursement_authorization_trust_bundle": disbursement_trust_bundle,
            "disbursement_authorization_trust_bundle_sha256": args.disbursement_authorization_trust_bundle_sha256,
            "servicing_receipt_trust_bundle": servicing_trust_bundle,
            "servicing_receipt_trust_bundle_sha256": args.servicing_receipt_trust_bundle_sha256,
            "facility_receipt_artifacts": _artifact_paths(args.facility_receipt),
            "cash_receipt_artifacts": _artifact_paths(args.cash_receipt),
            "facility_recovery_receipt_artifacts": _artifact_paths(args.facility_recovery_receipt),
            "distribution_receipt_artifacts": _artifact_paths(args.distribution_receipt),
            "distribution_statement_artifacts": _artifact_paths(args.distribution_statement),
            "cash_correction_evidence_artifacts": _artifact_paths(args.cash_correction_evidence),
            "cash_correction_authority_artifacts": _artifact_paths(args.cash_correction_authority_document),
            "cash_correction_scenario_cash_receipt_artifacts": _artifact_paths(args.correction_scenario_cash_receipt),
            "cash_correction_scenario_distribution_receipt_artifacts": _artifact_paths(args.correction_scenario_distribution_receipt),
            "cash_correction_scenario_distribution_statement_artifacts": _artifact_paths(args.correction_scenario_distribution_statement),
            "recovery_cash_replay_record_paths": args.recovery_cash_replay_record,
            "recovery_cash_replay_input_values": args.recovery_cash_replay_input,
        }
        report = evaluate(
            args.dossier,
            args.runtime_manifest.read_text(encoding="utf-8"),
            args.retention_manifest.read_text(encoding="utf-8"),
            verification_inputs=verification_inputs,
            external_action_attestation_raw=external_action_attestation_raw,
            external_action_trust_bundle_raw=external_action_trust_bundle_raw,
            external_action_trust_bundle_sha256=external_action_trust_bundle_sha256,
            institution_observation_attestation_raw=institution_observation_attestation_raw,
            institution_observation_trust_bundle_raw=institution_observation_trust_bundle_raw,
            institution_observation_trust_bundle_sha256=institution_observation_trust_bundle_sha256,
            institution_observation_evidence_raw=institution_observation_evidence_raw,
        )
        print(json.dumps(report, indent=2, sort_keys=True))
        return 0
    except (OSError, UnicodeDecodeError, ValueError, ValidationError):
        print(json.dumps({
            "format": FORMAT,
            "status": "INVALID_OR_UNRECONCILED",
            "error": "dossier and retention records could not be reconciled; inspect them in the authorized local environment",
            "scope": "NO_STORAGE_CUSTODY_OR_RETENTION_ACTION_AUTHENTICATED",
        }, indent=2, sort_keys=True))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
