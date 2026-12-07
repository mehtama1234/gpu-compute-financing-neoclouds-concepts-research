"""Verify a signed index bundle against its private recovery witness offline."""

import argparse
from datetime import date, datetime, timezone
import hashlib
import json
import os
import sys
from collections.abc import Mapping
from packages.reviewer.strict_json import loads as strict_json_loads
from pathlib import Path

from packages.reviewer.verify_oracle import (
    cross_reconcile_recovery_witness_facilities,
    verify_recovery_witness,
)
from packages.reviewer.verify import (
    SOURCE_SHA256,
    check_recovery_receipt_artifacts,
    referenced_servicing_receipt_artifact_digests,
    verify as verify_facility_package,
)
from packages.reviewer.verify_abs import verify_abs_package
from apps.api.draws import canonical


def join_recovery_witness_to_abs_cash(
    witness, witness_report, facility_links, abs_report, abs_package_sha256
):
    """Require the same selected sale observations in witness, facility, and ABS."""
    if witness_report.get("recovery_witness_verified") is not True:
        raise ValueError("Recovery witness must be verified before joining ABS cash")
    if abs_report.get("integrity_verified") is not True:
        raise ValueError("ABS package must be verified before joining recovery cash")
    selected_ids = set(witness.get("source_observation_ids", []))
    disposition_ids = {
        item.get("id")
        for item in (witness.get("reconciliation") or {}).get("dispositions", [])
        if isinstance(item, dict)
    }
    facility_by_case = {
        (item.get("deal_id"), item.get("case_id")): item
        for item in facility_links.get("links", [])
    }
    replay = abs_report.get("cash_exception_followup_replay") or {}
    matches = []
    for link in replay.get("recovery_case_links", []):
        facility = facility_by_case.get((link.get("deal_id"), link.get("case_id")))
        if not facility:
            continue
        abs_observations = {
            item.get("observation_id")
            for item in link.get("sale_observations", [])
            if isinstance(item, dict)
        }
        if (
            link.get("disposition_id") in disposition_ids
            and link.get("disposition_id") == facility.get("disposition_id")
            and selected_ids
            and selected_ids.issubset(set(facility.get("observation_ids", [])))
            and selected_ids.issubset(abs_observations)
            and link.get("status") == "EXCEPTION_TO_RECOVERY_CASE_REPLAYED"
        ):
            matches.append({
                "deal_id": link.get("deal_id"),
                "case_id": link.get("case_id"),
                "disposition_id": link.get("disposition_id"),
                "exception_sha256": link.get("exception_sha256"),
                "receipt_reference": link.get("receipt_reference"),
                "receipt_evidence_sha256": link.get("receipt_evidence_sha256"),
                "receipt_amount_cents": link.get("receipt_amount_cents"),
                "facility_cash_link_status": link.get("facility_cash_link_status"),
                "period_payout_context": link.get("period_payout_context"),
                "observation_ids": sorted(selected_ids),
                "status": link.get("status"),
            })
    if len(matches) != 1:
        raise ValueError(
            "Recovery witness must match exactly one verified ABS cash-exception recovery trace"
        )
    matched = matches[0]
    exception_rows = (abs_report.get("cash_exception_ledger") or {}).get("entries", [])
    exception_row = next(
        (row for row in exception_rows if row.get("exception_sha256") == matched.get("exception_sha256")),
        {},
    )
    receipt_checks = abs_report.get("cash_receipt_artifact_checks", [])
    receipt_check = next((
        item for item in receipt_checks
        if item.get("reference") == matched.get("receipt_reference")
        and item.get("sha256") == matched.get("receipt_evidence_sha256")
        and item.get("deal_id") == matched.get("deal_id")
    ), None)
    related_source_exceptions = [
        row for row in exception_rows
        if row.get("kind") == "SOURCE_CASH_EXCEPTION"
        and row.get("deal_id") == matched.get("deal_id")
        and row.get("source_reference") == matched.get("receipt_reference")
    ]
    issue_row = next(
        (
            row for row in related_source_exceptions
            if isinstance(row.get("status"), str)
            and any(marker in row["status"] for marker in ("DISPUTED", "REJECT", "NOT_SUPPLIED", "MISSING"))
        ),
        exception_row,
    )
    exception_status = issue_row.get("status")
    if isinstance(exception_status, str) and "DISPUTED" in exception_status:
        exception_outcome = "DISPUTED"
    elif isinstance(exception_status, str) and "REJECT" in exception_status:
        exception_outcome = "REJECTED"
    elif isinstance(exception_status, str) and any(
        marker in exception_status for marker in ("NOT_SUPPLIED", "MISSING", "INCOMPLETE")
    ):
        exception_outcome = "MISSING"
    elif (
        exception_status == "ARTIFACT_DIGEST_MATCHED_UNVERIFIED"
        and matched.get("facility_cash_link_status")
        == "REFERENCE_AMOUNT_DIGEST_AND_STATUS_MATCHED"
    ):
        exception_outcome = "MATCHED_UNVERIFIED"
    else:
        exception_outcome = "UNCLASSIFIED"
    payout_context = matched.get("period_payout_context") or {}
    recovery_remittance_id = payout_context.get("remittance_id")
    correction_lifecycle = abs_report.get("cash_correction_lifecycle") or {}
    same_period_corrections = []
    for entry in correction_lifecycle.get("entries", []):
        if not isinstance(entry, dict):
            continue
        matching_applications = [
            application for application in entry.get("applications", [])
            if application.get("remittance_id") == recovery_remittance_id
        ]
        if matching_applications:
            same_period_corrections.append({
                "correction_id": entry.get("correction_id"),
                "correction_sha256": entry.get("correction_sha256"),
                "origin_exception_sha256": (
                    entry.get("origin_exception_binding") or {}
                ).get("exception_sha256"),
                "same_origin_exception_as_recovery_receipt": (
                    (entry.get("origin_exception_binding") or {}).get("exception_sha256")
                    == matched.get("exception_sha256")
                ),
                "entry_sha256": entry.get("entry_sha256"),
                "applications": matching_applications,
                "linkage_basis": "SAME_ABS_REMITTANCE_PERIOD_ONLY",
            })
    correction_context = {
        "manifest_sha256": correction_lifecycle.get("manifest_sha256"),
        "manifest_status": (
            "VERIFIED_CASH_CORRECTION_LIFECYCLE_MANIFEST"
            if isinstance(correction_lifecycle.get("manifest_sha256"), str)
            else "LEGACY_OR_UNAVAILABLE_CASH_CORRECTION_LIFECYCLE_MANIFEST"
        ),
        "status": (
            "CORRECTION_APPLICATIONS_IN_SAME_COLLECTION_PERIOD"
            if same_period_corrections
            else "NO_CORRECTION_APPLICATION_IN_RECOVERY_COLLECTION_PERIOD"
        ),
        "remittance_id": recovery_remittance_id,
        "correction_count": len(same_period_corrections),
        "corrections": same_period_corrections,
        "scope": (
            "PERIOD_LEVEL_CASH_AND_PAYOUT_CONTEXT_ONLY; SAME_PERIOD DOES NOT PROVE CAUSALITY; "
            "NO_CORRECTION_CENTS_ATTRIBUTED_TO_AN_INVESTOR"
        ),
    }
    missing_artifacts = []

    def collect_missing(value, path=""):
        if isinstance(value, Mapping):
            for key, item in value.items():
                item_path = f"{path}.{key}" if path else str(key)
                if key.endswith("artifact_bytes_status") and item == "NOT_SUPPLIED_OR_INCOMPLETE":
                    missing_artifacts.append({"path": item_path, "status": item})
                elif key == "status" and isinstance(item, str) and (
                    "ARTIFACT_NOT_SUPPLIED" in item or item.endswith("_NOT_SUPPLIED")
                ):
                    missing_artifacts.append({"path": item_path, "status": item})
                else:
                    collect_missing(item, item_path)
        elif isinstance(value, list):
            for index, item in enumerate(value):
                collect_missing(item, f"{path}[{index}]")

    collect_missing(abs_report)
    sale_bytes_missing = (
        witness_report.get("source_artifact_bytes_status")
        != "ALL_REQUIRED_BYTES_MATCHED_UNVERIFIED"
    )
    if sale_bytes_missing:
        missing_artifacts.append({
            "path": "recovery_witness.source_artifact_bytes",
            "status": witness_report.get("source_artifact_bytes_status", "UNKNOWN"),
        })
    complete = not missing_artifacts and exception_outcome == "MATCHED_UNVERIFIED"
    if exception_outcome == "DISPUTED":
        trace_status = "RECOVERY_TRACE_LINKED_DISPUTED_CASH; NOT_EVIDENCE_READY"
    elif exception_outcome == "REJECTED":
        trace_status = "RECOVERY_TRACE_LINKED_REJECTED_CASH; NOT_EVIDENCE_READY"
    elif exception_outcome == "MISSING" or missing_artifacts:
        trace_status = "RECOVERY_TRACE_REPLAYED_WITH_MISSING_ARTIFACTS; INSPECTION_ONLY"
    elif complete:
        trace_status = "RECOVERY_ORACLE_TO_ABS_CASH_TRACE_REPLAYED; INSTITUTIONAL_USE_NOT_ESTABLISHED"
    else:
        trace_status = "RECOVERY_TRACE_REPLAYED_WITH_UNCLASSIFIED_CASH; REVIEW_REQUIRED"
    trace = {
        "abs_package_sha256": abs_package_sha256,
        "oracle_bundle_sha256": witness_report.get("sha256"),
        "witness_tick_sha256": witness.get("tick_sha256"),
        "witness_day": witness.get("day"),
        "observation_count": witness_report.get("observation_count"),
        "source_artifact_bytes_status": witness_report.get("source_artifact_bytes_status"),
        "permission_status": witness_report.get("permission_status"),
        "permission_attestation_status": witness_report.get("permission_attestation_status"),
        "review_signature_status": witness_report.get("review_signature_status"),
        "permission_artifact_checks": witness_report.get("permission_artifact_checks", []),
        "sale_evidence_artifact_checks": witness_report.get("sale_evidence_artifact_checks", []),
        "abs_cash_exception_recovery_trace": matched,
        "cash_exception_row": issue_row or None,
        "cash_receipt_artifact_check": receipt_check or {
            "reference": matched.get("receipt_reference"),
            "sha256": matched.get("receipt_evidence_sha256"),
            "status": "RECEIPT_ARTIFACT_STATUS_NOT_REPORTED",
        },
        "cash_correction_period_context": correction_context,
        "cash_exception_row_status": exception_status,
        "cash_exception_outcome": exception_outcome,
        "missing_artifacts": missing_artifacts,
        "trace_completeness": "COMPLETE_UNVERIFIED_BYTES" if complete else "INCOMPLETE",
        "facility_recovery_links": facility_links,
        "institutional_acceptance": False,
        "scope": (
            "SIGNED_ORACLE_WITNESS_SALE_OBSERVATIONS_JOINED_TO_SIGNED_FACILITY_DISPOSITION "
            "AND_VERIFIED_ABS_CASH_EXCEPTION_RECEIPT_AND_PAYOUT_CONTEXT; "
            "SALE_TRUTH_PERMISSION_SCOPE_AND_SETTLEMENT_STILL_REQUIRE_EXTERNAL_AUTHORITY"
        ),
        "status": trace_status,
    }
    trace["report_sha256"] = hashlib.sha256(canonical(trace)).hexdigest()
    return trace


def bind_tabletop_custody_to_recovery_cash(
    trace: dict, tabletop_packet: dict, evidence_artifacts: list[str]
) -> dict:
    """Bind the combined oracle/ABS cash trace to a complete tabletop /4 replay."""
    from packages.reviewer.recovery_tabletop import API_CUSTODY_FORMAT, verify as verify_tabletop

    if tabletop_packet.get("format") != API_CUSTODY_FORMAT:
        raise ValueError("Recovery-to-cash custody binding requires tabletop format /4")
    report = verify_tabletop(tabletop_packet, evidence_artifacts)
    facility = report.get("facility_access_verification") or {}
    linked = trace.get("abs_cash_exception_recovery_trace") or {}
    custody = tabletop_packet.get("replay_custody") or {}
    api_status = (report.get("api_registration_verification") or {}).get("status")
    custody_error = None
    if report.get("replay_custody_status") != "REPLAY_CUSTODY_BYTES_MATCHED":
        custody_error = ("TABLETOP_CUSTODY_EVIDENCE_INCOMPLETE", "Tabletop custody evidence bytes are incomplete")
    elif report.get("replay_record_review_verification", {}).get("status") != (
        "REPLAY_RECORD_AND_REVIEW_SIGNATURE_VERIFIED"
    ):
        custody_error = ("TABLETOP_REPLAY_REVIEW_INVALID", "Tabletop replay record or offline reviewer signature is invalid")
    elif facility.get("status") != "FACILITY_DISPOSITION_AND_ACCESS_AUDIT_LINK_VERIFIED":
        custody_error = ("TABLETOP_FACILITY_AUDIT_INVALID", "Tabletop facility disposition or case audit link is invalid")
    elif report.get("runtime_retention_reconciliation", {}).get(
        "replay_copy_reference_matched"
    ) is not True:
        custody_error = ("TABLETOP_RETENTION_LINK_INVALID", "Tabletop retained replay copy is not linked to its retention inventory")
    elif api_status != "API_REGISTRATION_SIGNATURE_AND_AUDIT_LINK_VERIFIED":
        custody_error = (
            "TABLETOP_API_REGISTRATION_INVALID" if api_status == "API_REGISTRATION_LINK_INVALID"
            else "TABLETOP_API_REGISTRATION_EVIDENCE_INCOMPLETE",
            "Tabletop API registration signature or audit link is not verified",
        )
    elif (
        facility.get("facility_id") != linked.get("deal_id")
        or facility.get("case_id") != linked.get("case_id")
        or facility.get("disposition_id") != linked.get("disposition_id")
        or facility.get("disposition_sha256") != custody.get("disposition_sha256")
    ):
        custody_error = (
            "TABLETOP_DISPOSITION_DIFFERS_FROM_CASH_TRACE",
            "Tabletop custody disposition differs from the recovery-to-ABS cash trace",
        )
    bound = {key: value for key, value in trace.items() if key != "report_sha256"}
    bound["tabletop_custody_verification"] = {
        "status": (
            custody_error[0]
            if custody_error
            else "TABLETOP_CUSTODY_BOUND_TO_RECOVERY_ABS_CASH_TRACE"
        ),
        "packet_format": API_CUSTODY_FORMAT,
        "evidence_classification": report.get("evidence_classification"),
        "tabletop_report_sha256": hashlib.sha256(canonical(report)).hexdigest(),
        "record_sha256": custody.get("record_sha256"),
        "case_id": facility.get("case_id"),
        "deal_id": facility.get("facility_id"),
        "disposition_id": facility.get("disposition_id"),
        "disposition_sha256": facility.get("disposition_sha256"),
        "api_registration_status": report["api_registration_verification"]["status"],
        "binding_error": custody_error[1] if custody_error else None,
        "missing_artifact_count": report.get("evidence_artifacts_missing", 0),
        "trace_binding_verified": custody_error is None,
        "institutional_acceptance": False,
        "scope": "SIGNED_REPLAY_API_AUDIT_FACILITY_DISPOSITION_AND_RETENTION_LINKS_BOUND_TO_ORACLE_ABS_TRACE; SOURCE_AUTHORITY_SETTLEMENT_AND_INSTITUTIONAL_ACCEPTANCE_NOT_ESTABLISHED",
    }
    bound["scope"] = (
        bound.get("scope", "")
        + "; TABLETOP_CUSTODY_BOUND; NO_EXTERNAL_IDENTITY_SOURCE_AUTHORITY_OR_SETTLEMENT_INFERRED"
    )
    if custody_error:
        bound["trace_completeness"] = "INCOMPLETE"
        bound["status"] = "RECOVERY_TRACE_WITH_UNVERIFIED_TABLETOP_CUSTODY; INSPECTION_ONLY"
    bound["report_sha256"] = hashlib.sha256(canonical(bound)).hexdigest()
    return bound


def _replay_input_digests(args) -> list[dict]:
    """Return path-free digests for every byte input used by a CLI replay."""
    inputs = []

    def add(role, path):
        if path is not None:
            inputs.append({"role": role, "sha256": hashlib.sha256(Path(path).read_bytes()).hexdigest()})

    for role, attribute in (
        ("bundle", "bundle"), ("witness", "witness"),
        ("legacy_trusted_keys", "trusted_keys"),
        ("signer_trust_bundle", "trust_bundle"),
        ("servicing_receipt_trust_bundle", "servicing_receipt_trust_bundle"),
        ("permission_trust_bundle", "permission_trust_bundle"),
        ("abs_package", "abs_package"),
        ("cash_exception_followups", "cash_exception_followups"),
        ("tabletop_packet", "tabletop_packet"),
    ):
        add(role, getattr(args, attribute, None))
    for path in args.facility_package:
        add("facility_package", path)
    for role in (
        "servicing_source", "receipt_record", "recovery_receipt",
        "permission_record", "permission_revocation", "sale_record", "cash_receipt",
        "distribution_receipt", "distribution_statement",
    ):
        for value in getattr(args, role, []):
            _, _, path = value.partition("=")
            if path:
                add(role, path)
    for value in getattr(args, "tabletop_evidence_artifact", []):
        _, _, path = value.partition("=")
        if path:
            add("tabletop_evidence_artifact", path)
    return sorted(inputs, key=lambda item: (item["role"], item["sha256"]))


def _write_replay_record(
    path: Path, result: dict, inputs: list[dict], operator_reference: str,
    permission_evaluation_date: str | None = None,
) -> dict:
    replay_sha256 = hashlib.sha256(canonical(result)).hexdigest()
    record = {
        "format": "computecredit-recovery-oracle-replay-record/1",
        "input_artifacts": inputs,
        "replay_report": result,
        "replay_report_sha256": replay_sha256,
        "operator_reference": operator_reference,
        "scope": (
            "OFFLINE_REPLAY_AND_INPUT_BYTE_DIGESTS_ONLY; LOCAL_OUTPUT_IS_NOT_WORM_STORAGE, "
            "AN ACCESS AUDIT, IDENTITY PROOF, SETTLEMENT, OR INSTITUTIONAL ACCEPTANCE"
        ),
        "independent_reproduction": "PENDING",
        "retention_status": "INSTITUTION_POLICY_AND_STORAGE_CONTROLS_REQUIRED",
    }
    if permission_evaluation_date is not None:
        record["permission_evaluation_date"] = permission_evaluation_date
    record["record_sha256"] = hashlib.sha256(canonical(record)).hexdigest()
    raw = (json.dumps(record, sort_keys=True, indent=2) + "\n").encode("utf-8")
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as output:
            output.write(raw)
            output.flush()
            os.fsync(output.fileno())
    except OSError:
        path.unlink(missing_ok=True)
        raise
    return {"path": str(path), "record_sha256": record["record_sha256"], "replay_report_sha256": replay_sha256}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path, help="JSON from the signed-index endpoint")
    parser.add_argument("witness", type=Path, help="Custodian-only recovery witness JSON")
    parser.add_argument(
        "--trusted-keys",
        type=Path,
        help="Legacy JSON key allowlist from /api/v1/attestations/public-keys",
    )
    parser.add_argument("--trust-bundle", type=Path)
    parser.add_argument("--trust-bundle-sha256")
    parser.add_argument("--servicing-receipt-trust-bundle", type=Path)
    parser.add_argument("--servicing-receipt-trust-bundle-sha256")
    parser.add_argument("--permission-trust-bundle", type=Path)
    parser.add_argument("--permission-trust-bundle-sha256")
    parser.add_argument(
        "--permission-history", action="store_true",
        help="Replay signed permission and withdrawal claims at an explicit date and include their observation/print links.",
    )
    parser.add_argument(
        "--permission-evaluated-on", metavar="YYYY-MM-DD",
        help="Evaluation date archived in the replay record for deterministic permission expiry/withdrawal status.",
    )
    parser.add_argument(
        "--permission-revocation", action="append", default=[], metavar="SHA256=PATH",
        help="Signed grantor withdrawal claim; reports current claim state without rewriting historical witness bytes.",
    )
    parser.add_argument(
        "--facility-package",
        action="append",
        default=[],
        type=Path,
        help="Optionally verify and bind selected recovery sales to signed facility dispositions and serial/SKU records; requires the pinned role trust bundle.",
    )
    parser.add_argument(
        "--servicing-source",
        action="append",
        default=[],
        metavar="SHA256=PATH",
        help="Original servicing source snapshot for facility package verification; repeat as needed.",
    )
    parser.add_argument(
        "--receipt-record",
        action="append",
        default=[],
        metavar="SHA256=PATH",
        help="Servicing receipt bytes for facility package verification; repeat as needed.",
    )
    parser.add_argument(
        "--recovery-receipt",
        action="append",
        default=[],
        metavar="SHA256=PATH",
        help="Recovery proceeds receipt bytes for facility package verification; repeat as needed.",
    )
    parser.add_argument(
        "--allow-missing-facility-receipt-records",
        action="store_true",
        help="Inspection only: permit required servicing or recovery receipt bytes to be absent; facility report remains incomplete.",
    )
    parser.add_argument(
        "--permission-record",
        action="append",
        default=[],
        metavar="SHA256=PATH",
        help="Optionally check external permission-record bytes against a witness digest; this does not validate legal authority or scope.",
    )
    parser.add_argument(
        "--sale-record",
        action="append",
        default=[],
        metavar="SHA256=PATH",
        help="Optionally check private sale-record bytes against a witness digest; this does not verify source authority or sale terms.",
    )
    parser.add_argument(
        "--allow-missing-source-artifacts",
        action="store_true",
        help="Inspection only: report a reconstruction even when permission or sale bytes are missing. This does not make the result evidence-ready.",
    )
    parser.add_argument(
        "--abs-package",
        type=Path,
        help="Optionally bind the verified witness and facility dispositions to a reviewed ABS cash exception and payout context.",
    )
    parser.add_argument("--cash-exception-followups", type=Path)
    parser.add_argument(
        "--tabletop-packet", type=Path,
        help="Bind the ABS recovery trace to a fully replayed recovery tabletop /4 custody packet.",
    )
    parser.add_argument(
        "--tabletop-evidence-artifact", action="append", default=[], metavar="SHA256=PATH",
        help="Supply bytes referenced by the tabletop /4 packet; repeat for all evidence refs.",
    )
    parser.add_argument(
        "--cash-receipt", action="append", default=[], metavar="SHA256=PATH"
    )
    parser.add_argument(
        "--distribution-receipt", action="append", default=[], metavar="SHA256=PATH"
    )
    parser.add_argument(
        "--distribution-statement", action="append", default=[], metavar="SHA256=PATH"
    )
    parser.add_argument(
        "--allow-missing-abs-artifacts",
        action="store_true",
        help="Inspection only: preserve missing cash receipt, payout receipt, or trustee statement bytes in the combined trace.",
    )
    parser.add_argument(
        "--report-output", type=Path,
        help="Create a mode-0600, no-overwrite replay record with input byte digests.",
    )
    parser.add_argument(
        "--operator-reference",
        help="Record a reviewer-provided operator reference in the replay record; this is an unverified claim.",
    )
    parser.add_argument(
        "--expect-report-sha256",
        help="Require the independently reproduced replay report to match this SHA-256 before writing output.",
    )
    args = parser.parse_args(argv)
    try:
        if args.expect_report_sha256 and not SOURCE_SHA256.fullmatch(args.expect_report_sha256):
            parser.error("--expect-report-sha256 must be a lowercase 64-character SHA-256")
        if args.expect_report_sha256 and not args.report_output:
            parser.error("--expect-report-sha256 requires --report-output")
        if args.report_output and not args.operator_reference:
            parser.error("--report-output requires --operator-reference")
        if bool(args.trust_bundle) != bool(args.trust_bundle_sha256):
            parser.error("--trust-bundle and --trust-bundle-sha256 must be supplied together")
        if bool(args.servicing_receipt_trust_bundle) != bool(
            args.servicing_receipt_trust_bundle_sha256
        ):
            parser.error(
                "--servicing-receipt-trust-bundle and its SHA-256 pin must be supplied together"
            )
        if not args.trusted_keys and not args.trust_bundle:
            parser.error("Supply a pinned --trust-bundle or legacy --trusted-keys file")
        if args.facility_package and not args.trust_bundle:
            parser.error("--facility-package requires a pinned --trust-bundle and --trust-bundle-sha256")
        if args.abs_package and not args.facility_package:
            parser.error("--abs-package requires at least one --facility-package")
        if args.abs_package and not args.servicing_receipt_trust_bundle:
            parser.error(
                "--abs-package requires a pinned --servicing-receipt-trust-bundle for the receipt review chain"
            )
        if args.cash_exception_followups and not args.abs_package:
            parser.error("--cash-exception-followups requires --abs-package")
        if args.tabletop_packet and not args.abs_package:
            parser.error("--tabletop-packet requires --abs-package")
        if args.tabletop_evidence_artifact and not args.tabletop_packet:
            parser.error("--tabletop-evidence-artifact requires --tabletop-packet")
        if bool(args.permission_trust_bundle) != bool(args.permission_trust_bundle_sha256):
            parser.error(
                "--permission-trust-bundle and --permission-trust-bundle-sha256 must be supplied together"
            )
        if args.permission_revocation and not args.permission_trust_bundle:
            parser.error("--permission-revocation requires the pinned permission trust bundle")
        if args.permission_history and not args.permission_trust_bundle:
            parser.error("--permission-history requires the pinned permission trust bundle")
        if args.permission_evaluated_on and not (
            args.permission_history or args.permission_revocation
        ):
            parser.error("--permission-evaluated-on requires --permission-history")
        permission_history_requested = args.permission_history or bool(args.permission_revocation)
        permission_evaluation_date = None
        if permission_history_requested:
            raw_evaluation_date = args.permission_evaluated_on or datetime.now(timezone.utc).date().isoformat()
            try:
                permission_evaluation_date = date.fromisoformat(raw_evaluation_date)
            except ValueError:
                parser.error("--permission-evaluated-on must use a valid YYYY-MM-DD date")
            if permission_evaluation_date.isoformat() != raw_evaluation_date:
                parser.error("--permission-evaluated-on must use canonical YYYY-MM-DD form")
        bundle = strict_json_loads(args.bundle.read_text(encoding="utf-8"))
        witness = strict_json_loads(args.witness.read_text(encoding="utf-8"))
        trusted = None
        if args.trusted_keys:
            key_data = strict_json_loads(args.trusted_keys.read_text(encoding="utf-8"))
            trusted = {item["public_key_hex"] for item in key_data["keys"]}
        trust_bundle = None
        trust_bundle_digest = None
        if args.trust_bundle:
            from packages.reviewer.signing_trust import load_pinned_bundle

            trust_bundle, trust_bundle_digest = load_pinned_bundle(
                args.trust_bundle, args.trust_bundle_sha256
            )
        servicing_receipt_trust_bundle = None
        servicing_receipt_trust_bundle_digest = None
        if args.servicing_receipt_trust_bundle:
            from packages.servicing.receipt_attestation import load_pinned_trust_bundle

            servicing_receipt_trust_bundle = load_pinned_trust_bundle(
                args.servicing_receipt_trust_bundle,
                args.servicing_receipt_trust_bundle_sha256,
            )
            servicing_receipt_trust_bundle_digest = (
                args.servicing_receipt_trust_bundle_sha256
            )
        permission_trust_bundle = None
        permission_trust_bundle_digest = None
        if args.permission_trust_bundle:
            from packages.oracle.permission import load_pinned_trust_bundle

            permission_trust_bundle, permission_trust_bundle_digest = (
                load_pinned_trust_bundle(
                    args.permission_trust_bundle,
                    args.permission_trust_bundle_sha256,
                )
            )
        permission_artifacts = {}
        for value in args.permission_record:
            digest, separator, path = value.partition("=")
            if not separator or not path:
                parser.error("--permission-record must use SHA256=PATH")
            if digest in permission_artifacts:
                parser.error("Each permission-record digest may be supplied only once")
            permission_artifacts[digest] = Path(path)
        permission_revocations = {}
        for value in args.permission_revocation:
            digest, separator, path = value.partition("=")
            if not separator or not path or not SOURCE_SHA256.fullmatch(digest):
                parser.error("--permission-revocation must use SHA256=PATH")
            if digest in permission_revocations:
                parser.error("Each permission revocation digest may be supplied only once")
            permission_revocations[digest] = Path(path)
        if args.permission_history:
            referenced_permission_digests = {
                (item.get("data", {}).get("input", {}).get("permission_evidence") or {}).get("permission_sha256")
                for item in (witness.get("reconciliation") or {}).get("observations", [])
                if isinstance(item, dict) and not item.get("synthetic")
            }
            referenced_permission_digests.discard(None)
            missing_permission_documents = referenced_permission_digests - set(permission_artifacts)
            if missing_permission_documents:
                raise ValueError(
                    "Permission-history replay requires the exact source bytes for every referenced permission digest"
                )
        sale_artifacts = {}
        for value in args.sale_record:
            digest, separator, path = value.partition("=")
            if not separator or not path:
                parser.error("--sale-record must use SHA256=PATH")
            if digest in sale_artifacts:
                parser.error("Each sale-record digest may be supplied only once")
            sale_artifacts[digest] = Path(path)
        facility_snapshots = {}
        for value in args.servicing_source:
            digest, separator, path = value.partition("=")
            if not separator or not SOURCE_SHA256.fullmatch(digest) or not path:
                parser.error("--servicing-source must use SHA256=PATH")
            if digest in facility_snapshots:
                parser.error("Each servicing source digest may be supplied only once")
            facility_snapshots[digest] = Path(path)
        facility_receipts = {}
        for value in args.receipt_record:
            digest, separator, path = value.partition("=")
            if not separator or not SOURCE_SHA256.fullmatch(digest) or not path:
                parser.error("--receipt-record must use SHA256=PATH")
            if digest in facility_receipts:
                parser.error("Each receipt digest may be supplied only once")
            facility_receipts[digest] = Path(path)
        recovery_receipts = {}
        for value in args.recovery_receipt:
            digest, separator, path = value.partition("=")
            if not separator or not SOURCE_SHA256.fullmatch(digest) or not path:
                parser.error("--recovery-receipt must use SHA256=PATH")
            if digest in recovery_receipts:
                parser.error("Each recovery receipt digest may be supplied only once")
            recovery_receipts[digest] = Path(path)
        result = verify_recovery_witness(
            bundle,
            witness,
            trusted_pubkeys=trusted,
            trust_bundle=trust_bundle,
            permission_artifacts=permission_artifacts,
            sale_artifacts=sale_artifacts,
            require_source_artifacts=not args.allow_missing_source_artifacts,
            permission_trust_bundle=permission_trust_bundle,
            permission_trust_bundle_sha256=permission_trust_bundle_digest,
        )
        if permission_trust_bundle_digest:
            result["permission_trust_bundle_sha256"] = (
                permission_trust_bundle_digest
            )
        if permission_history_requested:
            from packages.oracle.permission_history import replay_permission_history

            revocation_inputs = []
            for digest, path in sorted(permission_revocations.items()):
                raw = path.read_bytes()
                if hashlib.sha256(raw).hexdigest() != digest:
                    raise ValueError("Permission revocation artifact digest differs")
                revocation_inputs.append({
                    "sha256": digest,
                    "claim": strict_json_loads(raw.decode("utf-8")),
                })
            history = replay_permission_history(
                witness,
                permission_trust_bundle,
                permission_trust_bundle_digest,
                revocation_inputs,
                permission_evaluation_date,
            )
            history["permission_document_bytes_status"] = (
                "ALL_REFERENCED_PERMISSION_DOCUMENTS_MATCHED_UNVERIFIED"
                if set(history["permission_document_digests"]) <= set(permission_artifacts)
                else "PERMISSION_DOCUMENT_BYTES_INCOMPLETE"
            )
            result["permission_history_replay"] = history
        if args.facility_package:
            facility_packages = [
                strict_json_loads(path.read_text(encoding="utf-8"))
                for path in args.facility_package
            ]
            facility_verifications = []
            all_source_digests = set()
            all_receipt_digests = set()
            all_recovery_receipt_digests = set()
            for package in facility_packages:
                record = package["record"]
                source_digests = {
                    (statement.get("conversion_manifest") or {}).get(
                        "source_snapshot_sha256"
                    )
                    for statement in record.get("statements", [])
                    if statement.get("conversion_manifest")
                }
                source_digests.discard(None)
                receipt_digests = referenced_servicing_receipt_artifact_digests(
                    record.get("statements", []), record.get("servicing", [])
                )
                recovery_receipt_digests = {
                    item["evidence_sha256"]
                    for item in check_recovery_receipt_artifacts(
                        record.get("recovery", [])
                    )
                }
                all_source_digests.update(source_digests)
                all_receipt_digests.update(receipt_digests)
                all_recovery_receipt_digests.update(recovery_receipt_digests)
                facility_verifications.append(
                    verify_facility_package(
                        package,
                        trust_bundle=trust_bundle,
                        servicing_source_snapshots={
                            digest: path
                            for digest, path in facility_snapshots.items()
                            if digest in source_digests
                        },
                        servicing_receipt_artifacts={
                            digest: path
                            for digest, path in facility_receipts.items()
                            if digest in receipt_digests
                        },
                        recovery_receipt_artifacts={
                            digest: path
                            for digest, path in recovery_receipts.items()
                            if digest in recovery_receipt_digests
                        },
                        require_servicing_receipt_artifacts=(
                            not args.allow_missing_facility_receipt_records
                        ),
                        require_recovery_receipt_artifacts=(
                            not args.allow_missing_facility_receipt_records
                        ),
                        servicing_receipt_trust_bundle=servicing_receipt_trust_bundle,
                        servicing_receipt_trust_bundle_sha256=(
                            servicing_receipt_trust_bundle_digest
                        ),
                    )
                )
            if set(facility_snapshots) - all_source_digests:
                raise ValueError(
                    "A supplied servicing source snapshot is not referenced by any facility package"
                )
            if set(facility_receipts) - all_receipt_digests:
                raise ValueError(
                    "A supplied servicing receipt artifact is not referenced by any facility package"
                )
            if set(recovery_receipts) - all_recovery_receipt_digests:
                raise ValueError(
                    "A supplied recovery receipt artifact is not referenced by any facility package"
                )
            result["facility_recovery_links"] = (
                cross_reconcile_recovery_witness_facilities(
                    witness, facility_packages
                )
            )
            result["facility_package_verifications"] = [
                {
                    "facility": report["facility"],
                    "record_integrity_status": report["record_integrity_status"],
                    "attestation": report["attestation"],
                    "attestations": report["attestations"],
                    "signer_authority_status": report["signer_authority_status"],
                    "source_authenticity_status": report["source_authenticity_status"],
                    "servicing_source_snapshot_checks": report[
                        "statement_source_snapshot_checks"
                    ],
                    "servicing_receipt_artifact_bytes_status": report[
                        "servicing_receipt_artifact_bytes_status"
                    ],
                    "recovery_receipt_artifact_bytes_status": report[
                        "recovery_receipt_artifact_bytes_status"
                    ],
                    "recovery_replay_reviews": report.get(
                        "recovery_replay_reviews", []
                    ),
                    "scope": (
                        "FACILITY_DIGEST_REPLAY_AND_PINNED_SIGNER_ROLE_TRUST_CHECKED; "
                        "SIGNER_AUTHORITY_SOURCE_AUTHENTICITY_SETTLEMENT_AND_HUMAN_IDENTITY_NOT_ESTABLISHED"
                    ),
                }
                for report in facility_verifications
            ]
        if "permission_history_replay" in result:
            history = result["permission_history_replay"]
            facility_links = result.get("facility_recovery_links") or {}
            links_by_observation = {}
            for link in facility_links.get("links", []):
                for observation_id in link.get("observation_ids", []):
                    links_by_observation.setdefault(observation_id, []).append({
                        "deal_id": link.get("deal_id"),
                        "case_id": link.get("case_id"),
                        "disposition_id": link.get("disposition_id"),
                        "facility_link_status": link.get("status"),
                    })
            for claim in history["permission_claims"]:
                claim["facility_case_links"] = links_by_observation.get(
                    claim["observation_id"], []
                )
            history["facility_case_link_status"] = (
                "ALL_SELECTED_PERMISSION_OBSERVATIONS_LINKED_TO_FACILITY_CASES"
                if history["permission_claim_count"]
                and all(
                    claim["facility_case_links"]
                    for claim in history["permission_claims"]
                    if claim["permission_sha256"] is not None
                )
                else "FACILITY_CASE_LINKS_NOT_SUPPLIED_OR_INCOMPLETE"
            )
        if args.abs_package:
            abs_package = strict_json_loads(
                args.abs_package.read_text(encoding="utf-8")
            )
            cash_receipt_artifacts = {}
            for value in args.cash_receipt:
                digest, separator, path = value.partition("=")
                if not separator or not path or digest in cash_receipt_artifacts:
                    parser.error("--cash-receipt must use a unique SHA256=PATH value")
                cash_receipt_artifacts[digest] = Path(path)
            distribution_receipt_artifacts = {}
            for value in args.distribution_receipt:
                digest, separator, path = value.partition("=")
                if not separator or not path or digest in distribution_receipt_artifacts:
                    parser.error("--distribution-receipt must use a unique SHA256=PATH value")
                distribution_receipt_artifacts[digest] = Path(path)
            distribution_statement_artifacts = {}
            for value in args.distribution_statement:
                digest, separator, path = value.partition("=")
                if not separator or not path or digest in distribution_statement_artifacts:
                    parser.error("--distribution-statement must use a unique SHA256=PATH value")
                distribution_statement_artifacts[digest] = Path(path)
            followups = (
                strict_json_loads(
                    args.cash_exception_followups.read_text(encoding="utf-8")
                )
                if args.cash_exception_followups
                else None
            )
            abs_report = verify_abs_package(
                abs_package,
                trusted_pubkeys=trusted,
                trust_bundle=trust_bundle,
                cash_receipt_artifacts=cash_receipt_artifacts,
                facility_packages=facility_packages,
                facility_receipt_artifacts=facility_receipts,
                require_cash_receipt_artifacts=not args.allow_missing_abs_artifacts,
                distribution_receipt_artifacts=distribution_receipt_artifacts,
                require_distribution_receipt_artifacts=not args.allow_missing_abs_artifacts,
                distribution_statement_artifacts=distribution_statement_artifacts,
                require_distribution_statement_artifacts=not args.allow_missing_abs_artifacts,
                facility_recovery_receipt_artifacts=recovery_receipts,
                require_facility_recovery_receipt_artifacts=(
                    not args.allow_missing_facility_receipt_records
                ),
                servicing_receipt_trust_bundle=servicing_receipt_trust_bundle,
                servicing_receipt_trust_bundle_sha256=(
                    servicing_receipt_trust_bundle_digest
                ),
                cash_exception_followups=followups,
            )
            result["abs_package_verification"] = abs_report
            result["recovery_to_cash_trace"] = join_recovery_witness_to_abs_cash(
                witness,
                result,
                result.get("facility_recovery_links") or {},
                abs_report,
                abs_package.get("sha256"),
            )
            if args.tabletop_packet:
                tabletop_packet = strict_json_loads(
                    args.tabletop_packet.read_text(encoding="utf-8")
                )
                result["recovery_to_cash_trace"] = bind_tabletop_custody_to_recovery_cash(
                    result["recovery_to_cash_trace"],
                    tabletop_packet,
                    args.tabletop_evidence_artifact,
                )
            else:
                trace = result["recovery_to_cash_trace"]
                trace.pop("report_sha256", None)
                trace["tabletop_custody_verification"] = {
                    "status": "TABLETOP_CUSTODY_NOT_SUPPLIED",
                    "institutional_acceptance": False,
                }
                trace["trace_completeness"] = "INCOMPLETE"
                trace["status"] = "RECOVERY_TRACE_REPLAYED_WITHOUT_TABLETOP_CUSTODY; INSPECTION_ONLY"
                trace["scope"] = (
                    trace.get("scope", "")
                    + "; TABLETOP_CUSTODY_NOT_SUPPLIED; INTERNAL_LINKS_ONLY"
                )
                trace["report_sha256"] = hashlib.sha256(canonical(trace)).hexdigest()
            if "permission_history_replay" in result:
                trace = result["recovery_to_cash_trace"]
                trace.pop("report_sha256", None)
                trace["permission_history_link"] = {
                    "permission_history_report_sha256": hashlib.sha256(
                        canonical(result["permission_history_replay"])
                    ).hexdigest(),
                    "evaluation_date": result["permission_history_replay"]["evaluation_date"],
                    "permission_claim_count": result["permission_history_replay"]["permission_claim_count"],
                    "facility_case_link_status": result["permission_history_replay"]["facility_case_link_status"],
                    "historical_print_bytes_rewritten": False,
                }
                trace["report_sha256"] = hashlib.sha256(canonical(trace)).hexdigest()
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        print(f"INVALID: {exc}", file=sys.stderr)
        return 1
    if trust_bundle_digest:
        result["trust_bundle_sha256"] = trust_bundle_digest
    if servicing_receipt_trust_bundle_digest:
        result["servicing_receipt_trust_bundle_sha256"] = (
            servicing_receipt_trust_bundle_digest
        )
    if args.report_output or args.expect_report_sha256:
        replay_sha256 = hashlib.sha256(canonical(result)).hexdigest()
        if args.expect_report_sha256 and replay_sha256 != args.expect_report_sha256:
            print("INVALID: independently reproduced report digest differs from the expected digest", file=sys.stderr)
            return 1
        if args.report_output:
            try:
                result["replay_record"] = _write_replay_record(
                    args.report_output, result, _replay_input_digests(args),
                    args.operator_reference,
                    permission_evaluation_date.isoformat()
                    if permission_evaluation_date is not None else None,
                )
            except OSError as exc:
                print(f"INVALID: could not write replay record: {exc}", file=sys.stderr)
                return 1
    print(json.dumps(result, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
