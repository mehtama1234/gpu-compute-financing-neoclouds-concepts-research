"""Reproduce Stage 0's synthetic lifecycle dossier, cash link, and tamper checks."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import zipfile

from packages.reviewer.lifecycle_dossier import verify_dossier

EXPECTED_ARCHIVE_SHA256 = "86f282488645eae03720fa328a4a8e806bf6c08c25f6c59008c74dd9dfbb36b2"
EXPECTED_DOSSIER_SHA256 = "6b31420304ceb6ea3178770ffe4330d20a62dcd67aed7d61485151c5c1359de1"
EXPECTED_RECEIPT_SHA256 = "efad42c5dbc0c75bd3ea3f36cfc824b371fe7c3c4215596edebdf85fd27f8306"
EXPECTED_DISTRIBUTION_RECEIPT_SHA256 = "7228053266db4e1a6f75732c5ef11b63ed2860a707a3cfd738584a50796d1aa9"
EXPECTED_DISTRIBUTION_STATEMENT_SHA256 = "8b0c95af39383386a235ecf21fea55dac21d848232b1aaccf37e71e354fbbe8b"
APPLIED_PAYOUT_RECEIPT_PATH = Path(__file__).resolve().parents[1] / "fixtures/synthetic-stage0-applied-correction-payout-receipt.bin"
APPLIED_PAYOUT_STATEMENT_PATH = Path(__file__).resolve().parents[1] / "fixtures/synthetic-stage0-applied-correction-payout-statement.csv"


def _applied_payout_artifacts() -> tuple[dict[str, Path], dict[str, Path]]:
    receipt = APPLIED_PAYOUT_RECEIPT_PATH
    statement = APPLIED_PAYOUT_STATEMENT_PATH
    return (
        {hashlib.sha256(receipt.read_bytes()).hexdigest(): receipt},
        {hashlib.sha256(statement.read_bytes()).hexdigest(): statement},
    )
TAMPER_TARGETS = {
    "component": "components/facility-01.json",
    "servicing_source": "sources/servicing-b6908a0ab6b7767ff50c46f6533f4f2c2b8c85e192a243443159bc9197699cb7.csv",
    "decision_replay": "decision-replays/blind-draw-01.zip",
}


def _sha256_file(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def _review_environment() -> dict:
    app_root = Path(__file__).resolve().parents[1]
    repository_root = app_root.parent
    try:
        revision = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=repository_root,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        working_tree_clean = not subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=repository_root,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        revision = None
        working_tree_clean = None
    return {
        "python_version": platform.python_version(),
        "python_implementation": platform.python_implementation(),
        "platform": sys.platform,
        "source_revision": revision,
        "source_worktree_clean": working_tree_clean,
        "verifier_source_sha256": _sha256_file(
            app_root / "packages/reviewer/lifecycle_dossier.py"
        ),
        "review_runner_sha256": _sha256_file(Path(__file__).resolve()),
        "requirements_lock_sha256": _sha256_file(
            app_root / "requirements-review.lock"
        ),
    }


def _tampered_copy(source: Path, destination: Path, target: str) -> None:
    with zipfile.ZipFile(source) as original, zipfile.ZipFile(
        destination, "w", compression=zipfile.ZIP_DEFLATED
    ) as changed:
        names = original.namelist()
        if target not in names:
            raise ValueError(f"Expected tamper target is absent: {target}")
        for name in names:
            data = original.read(name)
            if name == target:
                data += b" " if target.endswith(".json") else b"\n" if target.endswith(".csv") else bytes([data[-1] ^ 1])
            changed.writestr(name, data)


def _check_tamper(
    source: Path,
    target: str,
    directory: Path,
    replay_trust_sha256: str,
    receipt_artifact: Path,
    distribution_statement_artifact: Path,
    distribution_receipt_artifact: Path,
    disbursement_trust_bundle: dict,
    disbursement_trust_sha256: str,
    receipt_trust_bundle: dict,
    receipt_trust_sha256: str,
    correction_basis_artifact: Path | None = None,
    correction_authority_artifact: Path | None = None,
    correction_future_receipt_artifacts: dict[str, Path] | None = None,
) -> dict:
    copy = directory / f"tampered-{Path(target).name}.zip"
    _tampered_copy(source, copy, target)
    try:
        verify_dossier(
            copy,
            decision_replay_trust_bundle_sha256=replay_trust_sha256,
            facility_receipt_artifacts={EXPECTED_RECEIPT_SHA256: receipt_artifact},
            cash_receipt_artifacts={EXPECTED_RECEIPT_SHA256: receipt_artifact},
            distribution_receipt_artifacts={EXPECTED_DISTRIBUTION_RECEIPT_SHA256: distribution_receipt_artifact},
            distribution_statement_artifacts={EXPECTED_DISTRIBUTION_STATEMENT_SHA256: distribution_statement_artifact},
            cash_correction_scenario_distribution_receipt_artifacts=_applied_payout_artifacts()[0],
            cash_correction_scenario_distribution_statement_artifacts=_applied_payout_artifacts()[1],
            disbursement_authorization_trust_bundle=disbursement_trust_bundle,
            disbursement_authorization_trust_bundle_sha256=disbursement_trust_sha256,
            servicing_receipt_trust_bundle=receipt_trust_bundle,
            servicing_receipt_trust_bundle_sha256=receipt_trust_sha256,
            cash_correction_evidence_artifacts=(
                {
                    hashlib.sha256(correction_basis_artifact.read_bytes()).hexdigest():
                    correction_basis_artifact
                }
                if correction_basis_artifact else None
            ),
            cash_correction_authority_artifacts=(
                {
                    hashlib.sha256(correction_authority_artifact.read_bytes()).hexdigest():
                    correction_authority_artifact
                }
                if correction_authority_artifact else None
            ),
            cash_correction_scenario_cash_receipt_artifacts=correction_future_receipt_artifacts,
        )
    except (ValueError, zipfile.BadZipFile) as exc:
        reason = str(exc)
        if "digest" not in reason.lower():
            raise ValueError(f"{target} rejected for an unexpected reason: {reason}") from exc
        return {
            "target": target,
            "tampered_archive_sha256": hashlib.sha256(copy.read_bytes()).hexdigest(),
            "rejected": True,
            "reason": reason,
        }
    raise ValueError(f"Tampered dossier unexpectedly verified: {target}")


def review(
    dossier: Path,
    replay_trust_sha256: str,
    expected_archive_sha256: str,
    receipt_artifact: Path,
    distribution_statement_artifact: Path,
    distribution_receipt_artifact: Path,
    disbursement_trust_bundle: dict,
    disbursement_trust_sha256: str,
    receipt_trust_bundle: dict,
    receipt_trust_sha256: str,
    correction_basis_artifact: Path | None = None,
    correction_authority_artifact: Path | None = None,
    correction_future_receipt_artifacts: dict[str, Path] | None = None,
) -> dict:
    archive_sha256 = hashlib.sha256(dossier.read_bytes()).hexdigest()
    if archive_sha256 != expected_archive_sha256:
        raise ValueError(
            f"Archive SHA-256 differs: expected {expected_archive_sha256}, observed {archive_sha256}"
        )
    report = verify_dossier(
        dossier,
        decision_replay_trust_bundle_sha256=replay_trust_sha256,
        facility_receipt_artifacts={EXPECTED_RECEIPT_SHA256: receipt_artifact},
        cash_receipt_artifacts={EXPECTED_RECEIPT_SHA256: receipt_artifact},
        distribution_receipt_artifacts={EXPECTED_DISTRIBUTION_RECEIPT_SHA256: distribution_receipt_artifact},
        distribution_statement_artifacts={EXPECTED_DISTRIBUTION_STATEMENT_SHA256: distribution_statement_artifact},
        cash_correction_scenario_distribution_receipt_artifacts=_applied_payout_artifacts()[0],
        cash_correction_scenario_distribution_statement_artifacts=_applied_payout_artifacts()[1],
        disbursement_authorization_trust_bundle=disbursement_trust_bundle,
        disbursement_authorization_trust_bundle_sha256=disbursement_trust_sha256,
        servicing_receipt_trust_bundle=receipt_trust_bundle,
        servicing_receipt_trust_bundle_sha256=receipt_trust_sha256,
        cash_correction_evidence_artifacts=(
            {
                hashlib.sha256(correction_basis_artifact.read_bytes()).hexdigest():
                correction_basis_artifact
            }
            if correction_basis_artifact else None
        ),
        cash_correction_authority_artifacts=(
            {
                hashlib.sha256(correction_authority_artifact.read_bytes()).hexdigest():
                correction_authority_artifact
            }
            if correction_authority_artifact else None
        ),
        cash_correction_scenario_cash_receipt_artifacts=(
            correction_future_receipt_artifacts
        ),
    )
    if not report.get("integrity_verified"):
        raise ValueError("Dossier integrity was not verified")
    if report.get("dossier_sha256") != EXPECTED_DOSSIER_SHA256:
        raise ValueError("Internal dossier manifest digest differs from expected Stage 0 value")
    if (report.get("component_count"), report.get("servicing_source_count"), report.get("decision_replay_count")) != (4, 2, 1):
        raise ValueError("Dossier contents differ from expected Stage 0 inventory")
    cash_summary = report.get("cash_evidence_summary", {})
    facility_verification = next(
        item.get("verification", {})
        for item in report.get("verification", [])
        if item.get("kind") == "facility" and item.get("deal_id", "").startswith("cebf")
    )
    funding_instruction_check = facility_verification.get("draw_funding_instruction_checks", [{}])[0]
    if not funding_instruction_check.get("source_authorization_status", "").startswith(
        "SYNTHETIC_FUNDING_INSTRUCTION_SIGNATURE_VERIFIED"
    ):
        raise ValueError("Stage 0 synthetic funding instruction signature was not checked")
    if facility_verification.get("servicing_receipt_source_signature_statuses") != {
        "SYNTH-ASTER-A01-REPAY": "SYNTHETIC_SOURCE_SIGNATURE_VERIFIED; NO EXTERNAL AUTHORITY OR SETTLEMENT ESTABLISHED"
    }:
        raise ValueError("Stage 0 synthetic servicing receipt source signature was not checked")
    disbursement_status = facility_verification.get("draw_disbursement_statement_checks", [{}])[0].get("status")
    if disbursement_status != "FUNDING_INSTRUCTION_PARTIALLY_RECONCILED_UNVERIFIED":
        raise ValueError("Stage 0 funding instruction-to-booking reconciliation differs")
    if facility_verification.get("draw_disbursement_replay_review_checks", [{}])[0].get("decision") != "confirmed":
        raise ValueError("Stage 0 independent disbursement replay is missing")
    expected_cash = {
        "facility_repayment_posted_cents": 44_000_000,
        "abs_collected_cash_cents": 40_000_000,
        "abs_to_facility_cash_links": {
            "source_count": 1,
            "status_counts": {"REFERENCE_AMOUNT_DIGEST_AND_STATUS_MATCHED": 1},
            "matched_amount_cents": 40_000_000,
            "all_links_match": True,
        },
    }
    if any(cash_summary.get(key) != value for key, value in expected_cash.items()):
        raise ValueError("Stage 0 servicing-to-ABS cash linkage differs from expected synthetic result")
    if cash_summary.get("facility_repayment_statuses") != ["ALL_REPAYMENT_POSTINGS_UNVERIFIED"]:
        raise ValueError("Stage 0 facility cash evidence status differs from expected unverified state")
    if cash_summary.get("abs_receipt_status_cents") != {"REVIEWER_ATTESTATION_RECORDED": 40_000_000}:
        raise ValueError("Stage 0 ABS receipt status or cash amount differs from expected synthetic result")
    expected_abs_correction_lifecycle = cash_summary.get("abs_cash_correction_lifecycle", {})
    if (
        expected_abs_correction_lifecycle.get("status")
        != "CASH_CORRECTION_LIFECYCLE_MANIFESTS_REPLAYED"
        or expected_abs_correction_lifecycle.get("correction_count") != 1
        or expected_abs_correction_lifecycle.get("application_count") != 0
        or expected_abs_correction_lifecycle.get("legacy_package_count") != 0
    ):
        raise ValueError("Stage 0 v8 rejected correction lifecycle manifest differs")
    if cash_summary.get("recovery_receipt_review_statuses") != [
        "NO_DISPOSITION", "SYNTHETIC_SCENARIO"
    ]:
        raise ValueError("Stage 0 synthetic recovery disposition differs from expected result")
    abs_verification = next(
        item.get("verification", {})
        for item in report.get("verification", [])
        if item.get("kind") == "abs"
    )
    expected_distribution = {
        "statements_verified": 1,
        "matched_statement_cents": 39_999_900,
        "exception_cents": 100,
        "exception_count": 1,
        "source_status": "RECONCILIATION_REPLAYED; SOURCE_AUTHORITY_AND_SETTLEMENT_UNVERIFIED",
    }
    if abs_verification.get("distribution_statement_reconciliation") != expected_distribution:
        raise ValueError("Stage 0 payout statement reconciliation differs from expected synthetic result")
    if abs_verification.get("distribution_statement_artifact_bytes_status") != (
        "ALL_REQUIRED_BYTES_AND_RECONCILIATIONS_MATCHED_UNVERIFIED"
    ):
        raise ValueError("Stage 0 payout statement bytes were not verified")
    if abs_verification.get("distribution_settlement", {}).get("receipt_review_status") != (
        "PARTIAL_OR_NO_RECEIPT_REVIEWS"
    ):
        raise ValueError("Stage 0 synthetic partial payout review differs")
    payout_evidence = abs_verification.get("distribution_evidence_summary", {})
    if (
        payout_evidence.get("payment_count") != 2
        or payout_evidence.get("receipt_reviewed_count") != 1
        or not any(
            payment.get("receipt_review_status") == "AWAITING_RECEIPT_REVIEW"
            for payment in payout_evidence.get("payments", [])
        )
    ):
        raise ValueError("Stage 0 synthetic partial payout evidence differs")
    if abs_verification.get("distribution_receipt_artifact_bytes_status") != (
        "ALL_REQUIRED_BYTES_MATCHED_UNVERIFIED"
    ):
        raise ValueError("Stage 0 investor payout receipt bytes were not verified")
    followup_replay = abs_verification.get("cash_exception_followup_replay", {})
    origin_links = followup_replay.get("origin_followup_links", [])
    if (
        followup_replay.get("events_verified") != 0
        or len(origin_links) != 1
        or origin_links[0].get("status") != "ORIGIN_EXCEPTION_AND_FOLLOWUP_REPLAYED"
    ):
        raise ValueError("Stage 0 cross-package correction origin replay differs")
    correction_manifest = abs_verification.get("cash_correction_manifest", {})
    if (
        correction_manifest.get("corrections_verified") != 1
        or correction_manifest.get("outstanding_cents") != 40_000_000
        or abs_verification.get("cash_correction_summary", {}).get("applications_verified") != 0
    ):
        raise ValueError("Stage 0 rejected correction balance or application state differs")
    with zipfile.ZipFile(dossier) as archive:
        sealed_abs_record = json.loads(archive.read("components/abs-01.json"))["record"]
    sealed_correction = sealed_abs_record["cash_corrections"][0]
    correction_case_matrix = {
        "missing_correction_basis": sealed_correction["evidence_artifact"]["status"],
        "disputed_origin": sealed_correction["origin_exception_binding"]["exception_status"],
        "rejected_correction": {
            "decision": sealed_correction["review"]["decision"],
            "applications": sealed_correction["application_count"],
            "outstanding_cents": sealed_correction["outstanding_cents"],
        },
        "partial_payout": {
            "review_status": abs_verification["distribution_settlement"]["receipt_review_status"],
            "unreviewed_payments": abs_verification["distribution_settlement"][
                "payments_awaiting_receipt_review"
            ],
            "statement_exception_cents": expected_distribution["exception_cents"],
        },
    }
    if (
        correction_case_matrix["missing_correction_basis"] != "ARTIFACT_BYTES_NOT_SUPPLIED"
        or correction_case_matrix["disputed_origin"] != "RECEIPT_DISPUTED_AFTER_ALLOCATION"
        or correction_case_matrix["rejected_correction"]
        != {"decision": "reject", "applications": 0, "outstanding_cents": 40_000_000}
        or correction_case_matrix["partial_payout"]
        != {
            "review_status": "PARTIAL_OR_NO_RECEIPT_REVIEWS",
            "unreviewed_payments": 1,
            "statement_exception_cents": 100,
        }
    ):
        raise ValueError("Stage 0 correction and payout case matrix differs")
    scenario_reports = [
        item for item in report.get("verification", [])
        if item.get("kind") == "cash_correction_scenario"
    ]
    applied_entry = next(
        (item for item in scenario_reports
         if item.get("scenario_reference") == "SYNTHETIC-STAGE0-CORRECTION-PAYOUT-MATCHED-001"),
        None,
    )
    open_exception_entry = next(
        (item for item in scenario_reports
         if item.get("scenario_reference") == "SYNTHETIC-STAGE0-OPEN-CASH-EXCEPTIONS-001"),
        None,
    )
    applied_scenario = applied_entry.get("verification") if applied_entry else None
    open_exception_scenario = (
        open_exception_entry.get("verification") if open_exception_entry else None
    )
    if (
        report.get("cash_correction_scenario_count") != 2
        or not isinstance(applied_scenario, dict)
        or applied_scenario.get("cash_correction_manifest", {}).get("corrections_verified") != 1
        or applied_scenario.get("cash_correction_manifest", {}).get("outstanding_cents") != 0
        or applied_scenario.get("cash_correction_lifecycle", {}).get("applications_verified") != 2
        or applied_scenario.get("cash_correction_summary", {}).get("offset_cents") != 40_000_000
        or applied_scenario.get("cash_correction_evidence", [{}])[0].get("status")
        != "ARTIFACT_BYTES_MATCHED_UNVERIFIED"
        or applied_scenario.get("cash_correction_authority_documents", [{}])[0].get("status")
        != "ARTIFACT_BYTES_MATCHED_UNVERIFIED"
        or applied_scenario.get("cash_receipt_artifact_bytes_status")
        != "ALL_REQUIRED_BYTES_MATCHED_UNVERIFIED"
        or applied_scenario.get("distribution_receipt_artifact_bytes_status")
        != "ALL_REQUIRED_BYTES_MATCHED_UNVERIFIED"
        or applied_scenario.get("distribution_statement_artifact_bytes_status")
        != "ALL_REQUIRED_BYTES_AND_RECONCILIATIONS_MATCHED_UNVERIFIED"
        or applied_scenario.get("distribution_evidence_summary", {}).get("payment_count") != 3
        or applied_scenario.get("distribution_evidence_summary", {}).get("receipt_reviewed_count") != 2
        or not any(
            payment.get("payment_reference") == "SYNTHETIC-CORRECTION-PAYOUT-004"
            and payment.get("planned_cents") == 15_000_000
            and payment.get("receipt_review_status") == "REVIEWER_ATTESTATION_RECORDED"
            and payment.get("remittance_cash_sources", [{}])[0].get("facility_link_status")
            == "REFERENCE_AMOUNT_DIGEST_AND_STATUS_MATCHED"
            for payment in applied_scenario.get("distribution_evidence_summary", {}).get("payments", [])
        )
        or applied_scenario.get("cross_component_cash_links", {}).get("status_counts")
        != {"REFERENCE_AMOUNT_DIGEST_AND_STATUS_MATCHED": 3}
        or len(applied_scenario.get("scenario_facility_verifications", [])) != 1
        or applied_scenario.get("scenario_facility_verifications", [{}])[0].get("record_integrity_status")
        != "DIGEST_AND_REPLAY_VERIFIED"
    ):
        raise ValueError("Stage 0 applied correction and matched payout scenario differs")
    open_ledger_entries = (
        open_exception_scenario.get("cash_exception_ledger", {}).get("entries", [])
        if isinstance(open_exception_scenario, dict) else []
    )
    open_cash_link_statuses = (
        open_exception_scenario.get("cross_component_cash_links", {}).get("status_counts", {})
        if isinstance(open_exception_scenario, dict) else {}
    )
    missing_receipt_exceptions = [
        row for row in open_ledger_entries
        if row.get("kind") == "CASH_RECEIPT_ARTIFACT"
        and row.get("status") == "CASH_RECEIPT_ARTIFACT_NOT_SUPPLIED"
        and row.get("period_index") == 3
    ]
    mismatch_exceptions = [
        row for row in open_ledger_entries
        if row.get("kind") == "FACILITY_TO_ABS_CASH_LINK"
        and row.get("status") == "EVENT_AMOUNT_MISMATCH"
        and row.get("period_index") == 4
    ]
    if (
        report.get("cash_correction_scenario_count") != 2
        or not isinstance(open_exception_scenario, dict)
        or open_exception_scenario.get("integrity_verified") is not True
        or open_exception_scenario.get("open_cash_exception_replay_status")
        != "OPEN_CASH_LINK_EXCEPTIONS_PRESERVED"
        or open_cash_link_statuses
        != {
            "EVENT_AMOUNT_MISMATCH": 1,
            "REFERENCE_AMOUNT_DIGEST_AND_STATUS_MATCHED": 2,
        }
        or len(missing_receipt_exceptions) != 1
        or len(mismatch_exceptions) != 1
        or open_exception_scenario.get("cash_exception_ledger_replay", {}).get(
            "exceptions_verified"
        ) != len(open_ledger_entries)
    ):
        raise ValueError("Stage 0 open cash receipt and facility-link exceptions were not preserved")
    source_checks = [
        item.get("status")
        for result in report.get("verification", [])
        for item in result.get("verification", {}).get("statement_source_snapshot_checks", [])
    ]
    if len(source_checks) != 2 or any(status != "SNAPSHOT_AND_ALL_ROWS_MATCHED" for status in source_checks):
        raise ValueError("Servicing source replay did not match the expected two snapshots")
    replay = next((item.get("verification", {}) for item in report.get("verification", []) if item.get("kind") == "blind_draw_replay"), None)
    expected_limits = (
        report.get("evidence_status") == "SYNTHETIC_DEMONSTRATION"
        and report.get("signer_trust") == "NOT_ESTABLISHED"
        and report.get("source_authenticity") == "NOT_ESTABLISHED_BY_DOSSIER"
        and report.get("scope", "").find("NOT_INSTITUTIONAL_EVIDENCE") >= 0
        and isinstance(replay, dict)
        and replay.get("verified") is True
        and replay.get("reviewer_matches_preparer") is True
        and replay.get("reviewer_independence") == "NOT_ESTABLISHED"
        and replay.get("institutional_evidence") is False
    )
    if not expected_limits:
        raise ValueError("Dossier outcome or evidence limits differ from expected review")
    with tempfile.TemporaryDirectory(prefix="computecredit-stage0-tamper-") as temporary:
        temporary_path = Path(temporary)
        with zipfile.ZipFile(dossier) as archive:
            dossier_manifest = json.loads(archive.read("manifest.json"))
        followup_targets = [
            item["path"] for item in dossier_manifest.get("cash_exception_followup_exports", [])
        ]
        correction_scenario_targets = [
            item["path"] for item in dossier_manifest.get("cash_correction_scenarios", [])
        ]
        tamper_targets = [
            *TAMPER_TARGETS.values(),
            *followup_targets,
            *correction_scenario_targets,
        ]
        tamper_checks = [
            _check_tamper(
                dossier,
                target,
                temporary_path,
                replay_trust_sha256,
                receipt_artifact,
                distribution_statement_artifact,
                distribution_receipt_artifact,
                disbursement_trust_bundle,
                disbursement_trust_sha256,
                receipt_trust_bundle,
                receipt_trust_sha256,
                correction_basis_artifact,
                correction_authority_artifact,
                correction_future_receipt_artifacts,
            )
            for target in tamper_targets
        ]
        changed_receipt = temporary_path / "tampered-synthetic-receipt.bin"
        changed_receipt.write_bytes(receipt_artifact.read_bytes() + b"tampered")
        try:
            verify_dossier(
                dossier,
                decision_replay_trust_bundle_sha256=replay_trust_sha256,
                facility_receipt_artifacts={EXPECTED_RECEIPT_SHA256: changed_receipt},
                cash_receipt_artifacts={EXPECTED_RECEIPT_SHA256: changed_receipt},
                distribution_receipt_artifacts={EXPECTED_DISTRIBUTION_RECEIPT_SHA256: distribution_receipt_artifact},
                distribution_statement_artifacts={EXPECTED_DISTRIBUTION_STATEMENT_SHA256: distribution_statement_artifact},
                cash_correction_scenario_distribution_receipt_artifacts=_applied_payout_artifacts()[0],
                cash_correction_scenario_distribution_statement_artifacts=_applied_payout_artifacts()[1],
                disbursement_authorization_trust_bundle=disbursement_trust_bundle,
                disbursement_authorization_trust_bundle_sha256=disbursement_trust_sha256,
                servicing_receipt_trust_bundle=receipt_trust_bundle,
                servicing_receipt_trust_bundle_sha256=receipt_trust_sha256,
            )
        except ValueError as exc:
            if "receipt artifact digest differs" not in str(exc):
                raise ValueError(f"Receipt artifact rejected for unexpected reason: {exc}") from exc
            receipt_tamper_check = {"rejected": True, "reason": str(exc)}
        else:
            raise ValueError("Tampered external receipt artifact unexpectedly verified")
        changed_statement = temporary_path / "tampered-payout-statement.csv"
        changed_statement.write_bytes(distribution_statement_artifact.read_bytes() + b"tampered")
        try:
            verify_dossier(
                dossier,
                decision_replay_trust_bundle_sha256=replay_trust_sha256,
                facility_receipt_artifacts={EXPECTED_RECEIPT_SHA256: receipt_artifact},
                cash_receipt_artifacts={EXPECTED_RECEIPT_SHA256: receipt_artifact},
                distribution_receipt_artifacts={EXPECTED_DISTRIBUTION_RECEIPT_SHA256: distribution_receipt_artifact},
                distribution_statement_artifacts={EXPECTED_DISTRIBUTION_STATEMENT_SHA256: changed_statement},
                cash_correction_scenario_distribution_receipt_artifacts=_applied_payout_artifacts()[0],
                cash_correction_scenario_distribution_statement_artifacts=_applied_payout_artifacts()[1],
                disbursement_authorization_trust_bundle=disbursement_trust_bundle,
                disbursement_authorization_trust_bundle_sha256=disbursement_trust_sha256,
                servicing_receipt_trust_bundle=receipt_trust_bundle,
                servicing_receipt_trust_bundle_sha256=receipt_trust_sha256,
            )
        except ValueError as exc:
            if "Distribution statement artifact digest differs" not in str(exc):
                raise ValueError(f"Payout statement artifact rejected for unexpected reason: {exc}") from exc
            statement_tamper_check = {"rejected": True, "reason": str(exc)}
        else:
            raise ValueError("Tampered external payout statement unexpectedly verified")
        changed_distribution_receipt = temporary_path / "tampered-investor-payout-receipt.bin"
        changed_distribution_receipt.write_bytes(distribution_receipt_artifact.read_bytes() + b"tampered")
        try:
            verify_dossier(
                dossier,
                decision_replay_trust_bundle_sha256=replay_trust_sha256,
                facility_receipt_artifacts={EXPECTED_RECEIPT_SHA256: receipt_artifact},
                cash_receipt_artifacts={EXPECTED_RECEIPT_SHA256: receipt_artifact},
                distribution_receipt_artifacts={EXPECTED_DISTRIBUTION_RECEIPT_SHA256: changed_distribution_receipt},
                distribution_statement_artifacts={EXPECTED_DISTRIBUTION_STATEMENT_SHA256: distribution_statement_artifact},
                cash_correction_scenario_distribution_receipt_artifacts=_applied_payout_artifacts()[0],
                cash_correction_scenario_distribution_statement_artifacts=_applied_payout_artifacts()[1],
                disbursement_authorization_trust_bundle=disbursement_trust_bundle,
                disbursement_authorization_trust_bundle_sha256=disbursement_trust_sha256,
                servicing_receipt_trust_bundle=receipt_trust_bundle,
                servicing_receipt_trust_bundle_sha256=receipt_trust_sha256,
            )
        except ValueError as exc:
            if "distribution receipt artifact digest differs" not in str(exc).lower():
                raise ValueError(f"Investor payout receipt rejected for an unexpected reason: {exc}") from exc
            distribution_receipt_tamper_check = {"rejected": True, "reason": str(exc)}
        else:
            raise ValueError("Tampered investor payout receipt unexpectedly verified")
    return {
        "status": "REPRODUCED_SYNTHETIC_ONLY",
        "archive_sha256": archive_sha256,
        "dossier_manifest_sha256": report["dossier_sha256"],
        "format": report["format"],
        "component_count": report["component_count"],
        "servicing_source_count": report["servicing_source_count"],
        "servicing_source_checks": source_checks,
        "decision_replay_count": report["decision_replay_count"],
        "cash_exception_followup_replay": {
            "events_verified": followup_replay["events_verified"],
            "origin_followup_links": origin_links,
        },
        "cash_exception_case_matrix": correction_case_matrix,
        "applied_correction_scenario": {
            "corrections_verified": applied_scenario["cash_correction_manifest"]["corrections_verified"],
            "applications_verified": applied_scenario["cash_correction_lifecycle"]["applications_verified"],
            "offset_cents": applied_scenario["cash_correction_summary"]["offset_cents"],
            "outstanding_cents": applied_scenario["cash_correction_manifest"]["outstanding_cents"],
            "periods_verified": applied_scenario["periods_verified"],
            "basis_bytes_status": applied_scenario["cash_correction_evidence"][0]["status"],
            "authority_document_bytes_status": applied_scenario[
                "cash_correction_authority_documents"
            ][0]["status"],
            "future_receipt_bytes_status": applied_scenario[
                "cash_receipt_artifact_bytes_status"
            ],
            "payout": {
                "payment_count": applied_scenario["distribution_evidence_summary"]["payment_count"],
                "receipt_reviewed_count": applied_scenario["distribution_evidence_summary"]["receipt_reviewed_count"],
                "receipt_bytes_status": applied_scenario["distribution_receipt_artifact_bytes_status"],
                "statement_bytes_status": applied_scenario["distribution_statement_artifact_bytes_status"],
            "matched_payment": next(
                    payment for payment in applied_scenario["distribution_evidence_summary"]["payments"]
                    if payment.get("payment_reference") == "SYNTHETIC-CORRECTION-PAYOUT-004"
                ),
            },
            "facility_cash_links": {
                "facility_packages_supplied": applied_scenario["cross_component_cash_links"]["facility_packages_supplied"],
                "cash_source_count": applied_scenario["cross_component_cash_links"]["cash_source_count"],
                "status_counts": applied_scenario["cross_component_cash_links"]["status_counts"],
                "facility_package_replay": applied_scenario["scenario_facility_verifications"][0]["record_integrity_status"],
            },
        },
        "open_exception_scenario": {
            "scenario_reference": open_exception_entry["scenario_reference"],
            "missing_receipt_exception_count": len(missing_receipt_exceptions),
            "facility_link_exceptions": [
                {"status": row["status"], "amount_cents": row["amount_cents"],
                 "period_index": row["period_index"],
                 "exception_sha256": row["exception_sha256"]}
                for row in mismatch_exceptions
            ],
            "cash_link_status_counts": open_cash_link_statuses,
            "exception_ledger_replay": open_exception_scenario[
                "cash_exception_ledger_replay"
            ],
            "integrity_verified": open_exception_scenario["integrity_verified"],
        },
        "decision_replay": {
            key: replay[key]
            for key in ("verified", "reviewer_matches_preparer", "reviewer_independence", "institutional_evidence")
        },
        "cash_evidence_summary": cash_summary,
        "funding_instruction_signature_status": funding_instruction_check["source_authorization_status"],
        "disbursement_reconciliation_status": disbursement_status,
        "distribution_statement_reconciliation": expected_distribution,
        "distribution_settlement": abs_verification["distribution_settlement"],
        "distribution_receipt_artifact_bytes_status": abs_verification[
            "distribution_receipt_artifact_bytes_status"
        ],
        "signer_trust": report["signer_trust"],
        "source_authenticity": report["source_authenticity"],
        "scope": report["scope"],
        "tamper_checks": tamper_checks,
        "receipt_artifact_tamper_check": receipt_tamper_check,
        "distribution_statement_artifact_tamper_check": statement_tamper_check,
        "distribution_receipt_artifact_tamper_check": distribution_receipt_tamper_check,
        "synthetic_receipt_sha256": EXPECTED_RECEIPT_SHA256,
        "synthetic_distribution_statement_sha256": EXPECTED_DISTRIBUTION_STATEMENT_SHA256,
        "synthetic_distribution_receipt_sha256": EXPECTED_DISTRIBUTION_RECEIPT_SHA256,
        "review_environment": _review_environment(),
        "human_independent_review": "NOT_PERFORMED_BY_THIS_TOOL",
        "institutional_acceptance": False,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dossier", type=Path, default=Path("fixtures/synthetic-lifecycle-dossier-stage0-v8.zip"))
    parser.add_argument(
        "--receipt-artifact", type=Path,
        default=Path("fixtures/synthetic-stage0-repayment-receipt.bin"),
    )
    parser.add_argument(
        "--distribution-statement-artifact", type=Path,
        default=Path("fixtures/synthetic-stage0-v8-payout-statement.csv"),
    )
    parser.add_argument("--replay-trust-sha256", type=Path, default=Path("fixtures/synthetic-lifecycle-dossier-stage0-v8-replay-trust.sha256"))
    parser.add_argument("--disbursement-trust-bundle", type=Path, default=Path("fixtures/synthetic-stage0-disbursement-trust.json"))
    parser.add_argument("--disbursement-trust-sha256", type=Path, default=Path("fixtures/synthetic-stage0-disbursement-trust.sha256"))
    parser.add_argument("--receipt-trust-bundle", type=Path, default=Path("fixtures/synthetic-stage0-receipt-trust.json"))
    parser.add_argument("--receipt-trust-sha256", type=Path, default=Path("fixtures/synthetic-stage0-receipt-trust.sha256"))
    parser.add_argument("--distribution-receipt-artifact", type=Path, default=Path("fixtures/synthetic-stage0-distribution-receipt.bin"))
    parser.add_argument("--correction-basis-artifact", type=Path, default=Path("fixtures/synthetic-stage0-applied-correction-basis.bin"))
    parser.add_argument("--correction-authority-artifact", type=Path, default=Path("fixtures/synthetic-stage0-applied-correction-authority.bin"))
    parser.add_argument("--correction-future-receipt-3", type=Path, default=Path("fixtures/synthetic-stage0-applied-future-receipt-003.bin"))
    parser.add_argument("--correction-future-receipt-4", type=Path, default=Path("fixtures/synthetic-stage0-applied-future-receipt-004.bin"))
    parser.add_argument("--expected-archive-sha256", default=EXPECTED_ARCHIVE_SHA256)
    args = parser.parse_args()
    from packages.servicing.disbursement_authorization import load_pinned_trust_bundle
    disbursement_trust_sha256 = args.disbursement_trust_sha256.read_text(encoding="ascii").strip()
    disbursement_trust_bundle = load_pinned_trust_bundle(
        args.disbursement_trust_bundle, disbursement_trust_sha256
    )
    from packages.servicing.receipt_attestation import load_pinned_trust_bundle as load_receipt_trust
    receipt_trust_sha256 = args.receipt_trust_sha256.read_text(encoding="ascii").strip()
    receipt_trust_bundle = load_receipt_trust(args.receipt_trust_bundle, receipt_trust_sha256)
    result = review(
        args.dossier,
        args.replay_trust_sha256.read_text().strip(),
        args.expected_archive_sha256,
        args.receipt_artifact,
        args.distribution_statement_artifact,
        args.distribution_receipt_artifact,
        disbursement_trust_bundle,
        disbursement_trust_sha256,
        receipt_trust_bundle,
        receipt_trust_sha256,
        args.correction_basis_artifact,
        args.correction_authority_artifact,
        {
            EXPECTED_RECEIPT_SHA256: args.receipt_artifact,
            **{
            hashlib.sha256(path.read_bytes()).hexdigest(): path
            for path in (
                args.correction_future_receipt_3,
                args.correction_future_receipt_4,
            )
            },
        },
    )
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
