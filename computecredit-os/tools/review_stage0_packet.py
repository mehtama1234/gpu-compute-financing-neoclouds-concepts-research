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

EXPECTED_ARCHIVE_SHA256 = "b69bf14415f9828bdbc43050a0b1ca7615dddf457582e87bcd42835ad0c30cb2"
EXPECTED_DOSSIER_SHA256 = "0cb6fcf4a4a68bc36adab500141021397a13c540ad9d82f01abe4ea9420f225e"
EXPECTED_RECEIPT_SHA256 = "efad42c5dbc0c75bd3ea3f36cfc824b371fe7c3c4215596edebdf85fd27f8306"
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
) -> dict:
    copy = directory / f"tampered-{Path(target).name}.zip"
    _tampered_copy(source, copy, target)
    try:
        verify_dossier(
            copy,
            decision_replay_trust_bundle_sha256=replay_trust_sha256,
            facility_receipt_artifacts={EXPECTED_RECEIPT_SHA256: receipt_artifact},
            cash_receipt_artifacts={EXPECTED_RECEIPT_SHA256: receipt_artifact},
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
    )
    if not report.get("integrity_verified"):
        raise ValueError("Dossier integrity was not verified")
    if report.get("dossier_sha256") != EXPECTED_DOSSIER_SHA256:
        raise ValueError("Internal dossier manifest digest differs from expected Stage 0 value")
    if (report.get("component_count"), report.get("servicing_source_count"), report.get("decision_replay_count")) != (4, 2, 1):
        raise ValueError("Dossier contents differ from expected Stage 0 inventory")
    cash_summary = report.get("cash_evidence_summary", {})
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
    if cash_summary.get("recovery_receipt_review_statuses") != [
        "NO_DISPOSITION", "SYNTHETIC_SCENARIO"
    ]:
        raise ValueError("Stage 0 synthetic recovery disposition differs from expected result")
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
        tamper_checks = [
            _check_tamper(
                dossier,
                target,
                temporary_path,
                replay_trust_sha256,
                receipt_artifact,
            )
            for target in TAMPER_TARGETS.values()
        ]
        changed_receipt = temporary_path / "tampered-synthetic-receipt.bin"
        changed_receipt.write_bytes(receipt_artifact.read_bytes() + b"tampered")
        try:
            verify_dossier(
                dossier,
                decision_replay_trust_bundle_sha256=replay_trust_sha256,
                facility_receipt_artifacts={EXPECTED_RECEIPT_SHA256: changed_receipt},
                cash_receipt_artifacts={EXPECTED_RECEIPT_SHA256: changed_receipt},
            )
        except ValueError as exc:
            if "receipt artifact digest differs" not in str(exc):
                raise ValueError(f"Receipt artifact rejected for unexpected reason: {exc}") from exc
            receipt_tamper_check = {"rejected": True, "reason": str(exc)}
        else:
            raise ValueError("Tampered external receipt artifact unexpectedly verified")
    return {
        "status": "REPRODUCED_SYNTHETIC_ONLY",
        "archive_sha256": archive_sha256,
        "dossier_manifest_sha256": report["dossier_sha256"],
        "format": report["format"],
        "component_count": report["component_count"],
        "servicing_source_count": report["servicing_source_count"],
        "servicing_source_checks": source_checks,
        "decision_replay_count": report["decision_replay_count"],
        "decision_replay": {
            key: replay[key]
            for key in ("verified", "reviewer_matches_preparer", "reviewer_independence", "institutional_evidence")
        },
        "cash_evidence_summary": cash_summary,
        "signer_trust": report["signer_trust"],
        "source_authenticity": report["source_authenticity"],
        "scope": report["scope"],
        "tamper_checks": tamper_checks,
        "receipt_artifact_tamper_check": receipt_tamper_check,
        "synthetic_receipt_sha256": EXPECTED_RECEIPT_SHA256,
        "review_environment": _review_environment(),
        "human_independent_review": "NOT_PERFORMED_BY_THIS_TOOL",
        "institutional_acceptance": False,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dossier", type=Path, default=Path("fixtures/synthetic-lifecycle-dossier-stage0-v4.zip"))
    parser.add_argument(
        "--receipt-artifact", type=Path,
        default=Path("fixtures/synthetic-stage0-repayment-receipt.bin"),
    )
    parser.add_argument("--replay-trust-sha256", type=Path, default=Path("fixtures/synthetic-lifecycle-dossier-stage0-v4-replay-trust.sha256"))
    parser.add_argument("--expected-archive-sha256", default=EXPECTED_ARCHIVE_SHA256)
    args = parser.parse_args()
    result = review(
        args.dossier,
        args.replay_trust_sha256.read_text().strip(),
        args.expected_archive_sha256,
        args.receipt_artifact,
    )
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
