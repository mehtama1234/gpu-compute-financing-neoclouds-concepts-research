"""Build the deterministic Stage 0 fixture with a synthetic servicing-to-ABS receipt."""

import argparse
import hashlib
import json
from pathlib import Path
import tempfile
import zipfile

from apps.api.abs_trustee import run_monthly_waterfall
from apps.api.draws import canonical
from packages.reviewer.lifecycle_dossier import create_dossier
from packages.reviewer.strict_json import loads as strict_json_loads


ROOT = Path(__file__).resolve().parents[1]
SOURCE_DOSSIER = ROOT / "fixtures/synthetic-lifecycle-dossier-stage0-v3.zip"
REPLAY_TRUST_PIN = ROOT / "fixtures/synthetic-lifecycle-dossier-stage0-v4-replay-trust.sha256"
RECEIPT_BYTES = b"synthetic reviewed repayment receipt; not settlement evidence\n"


def build(output: Path, receipt_output: Path) -> dict:
    with zipfile.ZipFile(SOURCE_DOSSIER) as source_archive:
        manifest = strict_json_loads(source_archive.read("manifest.json").decode("utf-8"))
        components = {"facility": [], "abs": [], "oracle": []}
        for entry in manifest["components"]:
            components[entry["kind"]].append(
                strict_json_loads(source_archive.read(entry["path"]).decode("utf-8"))
            )

        aster = next(
            item for item in components["facility"]
            if item["record"]["facility"]["name"].startswith("Aster")
        )
        record = aster["record"]
        # Carry one recovery disposition into the canonical dossier as an
        # explicitly synthetic scenario. It is not a sale record, receipt, or
        # collected ABS cash source.
        recovery_case = next(
            case for case in record["recovery"]
            if case.get("statement_exception")
        )
        proceeds_cents = 5_000_000
        collateral_serials = sorted(
            asset["serial"] for asset in record["collateral"]
        )
        opening_balance = dict(
            next(
                item["facility_after"]
                for item in reversed(record["servicing"])
                if item.get("facility_after")
            )
        )
        closing_balance = dict(opening_balance)
        closing_balance["total_outstanding_cents"] = max(
            0, opening_balance["total_outstanding_cents"] - proceeds_cents
        )
        closing_balance["ledger_outstanding_cents"] = max(
            0, opening_balance["ledger_outstanding_cents"] - proceeds_cents
        )
        closing_balance["available_cents"] += proceeds_cents
        disposition_command = {
            "expected_step": recovery_case["step"],
            "reference": "SYNTHETIC-ASTER-RECOVERY-DISPOSITION-001",
            "serials": collateral_serials,
            "proceeds_cents": proceeds_cents,
            "evidence": "Synthetic scenario only; no sale or proceeds evidence.",
            "rationale": "Exercise disposition continuity without asserting a sale.",
            "synthetic": True,
        }
        disposition = {
            "case_id": recovery_case["case_id"],
            "deal_id": record["facility"]["id"],
            "command": disposition_command,
            "synthetic": True,
            "proceeds_status": "SYNTHETIC_SCENARIO",
            "officer": "synthetic-recovery-officer",
            "approvals": ["synthetic-recovery-officer", "synthetic-recovery-reviewer"],
            "recorded_at": "2026-12-04T00:03:00Z",
            "source_sha256": hashlib.sha256(
                disposition_command["evidence"].encode()
            ).hexdigest(),
            "facility_before": opening_balance,
            "facility_after": closing_balance,
        }
        recovery_case["disposition"] = disposition
        posting = next(item for item in record["servicing"] if item.get("action") == "repay")
        receipt_sha256 = hashlib.sha256(RECEIPT_BYTES).hexdigest()
        posting["receipt_review"] = {
            "status": "REVIEWER_ATTESTATION_RECORDED",
            "posting_reference": posting["reference"],
            "posting_sha256": hashlib.sha256(
                canonical({key: value for key, value in posting.items() if key != "receipt_review"})
            ).hexdigest(),
            "amount_cents": posting["amount_cents"],
            "recorded_by": posting["officer"],
            "verified_by": "synthetic-independent-receipt-reviewer",
            "receipt_reference": "SYNTHETIC-RECEIPT-ASTER-001",
            "source_identity": "SYNTHETIC-DEMO-BANK",
            "source_authority": "SYNTHETIC-TEST-FIXTURE",
            "evidence_sha256": receipt_sha256,
        }
        for field in ("attestation", "attestations", "quorum_status"):
            aster.pop(field, None)
        aster["sha256"] = hashlib.sha256(canonical(record)).hexdigest()

        abs_package = components["abs"][0]
        pool = abs_package["record"]["pool"]
        cash_source = {
            "deal_id": record["facility"]["id"],
            "source_type": "servicing_repay",
            "reference": "SYNTHETIC-RECEIPT-ASTER-001",
            "receipt_status": "REVIEWER_ATTESTATION_RECORDED",
            "source_identity": "SYNTHETIC-DEMO-BANK",
            "source_authority": "SYNTHETIC-TEST-FIXTURE",
            "evidence_sha256": receipt_sha256,
            "settled_at": "2026-12-04T00:00:00Z",
            "verified_by": "synthetic-independent-receipt-reviewer",
            "verified_at": "2026-12-04T00:01:00Z",
            "recorded_by": posting["officer"],
            "posting_reference": posting["reference"],
            "amount_cents": posting["amount_cents"],
        }
        opening = {item["name"]: item["principal_cents"] for item in pool["tranches"]}
        waterfall = run_monthly_waterfall(
            opening_balances=opening,
            collected_cash_cents=posting["amount_cents"],
            servicing_fee_bps=0,
            super_senior_coupon_bps=0,
            mezzanine_coupon_bps=0,
            scheduled_senior_principal_cents=0,
            scheduled_mezz_principal_cents=0,
            trigger_reasons=[],
        )
        remittance = {
            "pool_id": "synthetic-stage0-pool",
            "period_index": 1,
            "period_ref": "SYNTHETIC-2026-12",
            "prev_sha256": pool["pool_sha256"],
            "collected_cash_cents": posting["amount_cents"],
            "cash_source_binding_version": 1,
            "cash_sources": [cash_source],
            "servicing_fee_bps": 0,
            "super_senior_coupon_bps": 0,
            "mezzanine_coupon_bps": 0,
            "scheduled_senior_principal_cents": 0,
            "scheduled_mezz_principal_cents": 0,
            **waterfall,
        }
        remittance["remittance_sha256"] = hashlib.sha256(canonical(remittance)).hexdigest()
        remittance.update(recorded_by="synthetic-trustee", recorded_at="2026-12-04T00:02:00Z")
        abs_package["record"]["remittances"] = [remittance]
        for field in ("attestation", "attestations", "quorum_status"):
            abs_package.pop(field, None)
        abs_package["sha256"] = hashlib.sha256(canonical(abs_package["record"])).hexdigest()

        with tempfile.TemporaryDirectory(prefix="computecredit-stage0-cash-build-") as temp:
            root = Path(temp)
            component_paths = {kind: [] for kind in components}
            for kind, packages in components.items():
                for index, package in enumerate(packages, start=1):
                    path = root / f"{kind}-{index:02d}.json"
                    path.write_bytes(canonical(package) + b"\n")
                    component_paths[kind].append(path)
            sources = []
            for entry in manifest["servicing_sources"]:
                path = root / Path(entry["path"]).name
                path.write_bytes(source_archive.read(entry["path"]))
                sources.append(path)
            replay_entry = manifest["decision_replays"][0]
            replay_path = root / Path(replay_entry["path"]).name
            replay_path.write_bytes(source_archive.read(replay_entry["path"]))
            receipt_path = root / "synthetic-stage0-repayment-receipt.bin"
            receipt_path.write_bytes(RECEIPT_BYTES)
            dossier_report = create_dossier(
                component_paths["facility"],
                component_paths["abs"],
                component_paths["oracle"],
                sources,
                output,
                decision_replay_paths=[replay_path],
                decision_replay_trust_bundle_sha256=REPLAY_TRUST_PIN.read_text().strip(),
                facility_receipt_artifacts={receipt_sha256: receipt_path},
                cash_receipt_artifacts={receipt_sha256: receipt_path},
            )
            receipt_output.parent.mkdir(parents=True, exist_ok=True)
            receipt_output.write_bytes(RECEIPT_BYTES)
    return {
        "archive_sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
        "dossier_sha256": dossier_report["dossier_sha256"],
        "receipt_sha256": receipt_sha256,
        "receipt_bytes": len(RECEIPT_BYTES),
        "output": str(output),
        "receipt_output": str(receipt_output),
        "status": "SYNTHETIC_ONLY",
        "institutional_acceptance": False,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output", type=Path,
        default=ROOT / "fixtures/synthetic-lifecycle-dossier-stage0-v4.zip",
    )
    parser.add_argument(
        "--receipt-output", type=Path,
        default=ROOT / "fixtures/synthetic-stage0-repayment-receipt.bin",
    )
    args = parser.parse_args()
    print(json.dumps(build(args.output, args.receipt_output), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
