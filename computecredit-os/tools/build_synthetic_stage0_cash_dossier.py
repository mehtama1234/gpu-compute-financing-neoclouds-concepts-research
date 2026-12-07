"""Build the deterministic Stage 0 fixture with synthetic servicing cash and ABS payout reconciliation."""

import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import tempfile
import zipfile
from uuid import NAMESPACE_URL, uuid5
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from apps.api.abs_trustee import run_monthly_waterfall
from apps.api.draw_disbursement import booking_events_snapshot, disbursement_replay_commitment, reconcile_draw_disbursements
from apps.api.draws import canonical
from packages.reviewer.lifecycle_dossier import create_dossier
from packages.reviewer.verify_abs import (
    build_cash_correction_lifecycle,
    build_cash_exception_ledger,
    verify_abs_package,
)
from packages.reviewer.abs_distribution_statement import (
    parse_distribution_statement,
    reconcile_distribution_statement,
)
from packages.reviewer.strict_json import loads as strict_json_loads
from packages.reviewer.verify import verify as verify_facility
from packages.servicing.disbursement_authorization import TRUST_FORMAT, canonical_json
from packages.servicing.funding_instruction import instruction_statement
from packages.servicing.receipt_attestation import TRUST_FORMAT as RECEIPT_TRUST_FORMAT, ATTESTATION_FORMAT as RECEIPT_ATTESTATION_FORMAT


ROOT = Path(__file__).resolve().parents[1]
SOURCE_DOSSIER = ROOT / "fixtures/synthetic-lifecycle-dossier-stage0-v3.zip"
REPLAY_TRUST_PIN = ROOT / "fixtures/synthetic-lifecycle-dossier-stage0-v6-replay-trust.sha256"
RECEIPT_BYTES = b"synthetic reviewed repayment receipt; not settlement evidence\n"
PAYOUT_STATEMENT_BYTES = (
    b"line_reference,payment_reference,beneficiary_reference,amount_cents,posted_at\n"
    b"SYNTHETIC-LINE-001,SYNTHETIC-EQUITY-PAYMENT-001,SYNTHETIC-EQUITY-BENEFICIARY,39999900,2026-12-04T07:24:30Z\n"
)
PAYOUT_RECEIPT_BYTES = b"synthetic investor payout receipt; not settlement evidence\n"
DISBURSEMENT_CSV_BYTES = (
    b"line_reference,payment_reference,instruction_reference,payment_amount_cents,posting_reference,rack,allocated_cents,paid_at\n"
    b"SYNTHETIC-DISBURSEMENT-LINE-001,SYNTHETIC-WIRE-001,SYNTH-ASTER-FUNDING-INSTRUCTION-001,100000000,SYNTH-ASTER-A01-BOOK,A-01,100000000,2026-12-04T07:19:51.900000Z\n"
)
SOURCE_DISBURSEMENT_TRUST_OUTPUT = ROOT / "fixtures/synthetic-stage0-disbursement-trust.json"
SOURCE_DISBURSEMENT_TRUST_PIN_OUTPUT = ROOT / "fixtures/synthetic-stage0-disbursement-trust.sha256"
SOURCE_RECEIPT_TRUST_OUTPUT = ROOT / "fixtures/synthetic-stage0-receipt-trust.json"
SOURCE_RECEIPT_TRUST_PIN_OUTPUT = ROOT / "fixtures/synthetic-stage0-receipt-trust.sha256"
APPLIED_CORRECTION_BASIS = b"synthetic applied Stage 0 correction basis; not external evidence\n"
APPLIED_CORRECTION_AUTHORITY = b"synthetic applied Stage 0 transaction-authority document; not legal authority\n"
APPLIED_FUTURE_RECEIPTS = {
    3: b"synthetic Stage 0 future receipt for period 3; not settlement evidence\n",
    4: b"synthetic Stage 0 future receipt for period 4; not settlement evidence\n",
}
APPLIED_PAYOUT_RECEIPT = b"synthetic Stage 0 correction-scenario investor payout receipt; not settlement evidence\n"
APPLIED_PAYOUT_STATEMENT = (
    b"line_reference,payment_reference,beneficiary_reference,amount_cents,posted_at\n"
    b"SYNTHETIC-CORRECTION-LINE-004,SYNTHETIC-CORRECTION-PAYOUT-004,SYNTHETIC-EQUITY-BENEFICIARY,15000000,2027-02-28T12:10:00Z\n"
)


def _applied_correction_scenario(
    source_record: dict, receipt_sha256: str, source_facility_package: dict
) -> tuple[dict, dict[str, bytes], dict[str, bytes]]:
    """Create an isolated, synthetic applied-correction replay package.

    The package is a separate scenario projection so its extra future cash does
    not inflate the primary Stage 0 pool totals.
    """
    record = deepcopy(source_record)
    facility_package = deepcopy(source_facility_package)
    facility_record = facility_package["record"]
    future_facility_events = []
    correction = deepcopy(record["cash_corrections"][0])
    correction_id = correction["id"]
    basis_sha256 = hashlib.sha256(APPLIED_CORRECTION_BASIS).hexdigest()
    authority_sha256 = hashlib.sha256(APPLIED_CORRECTION_AUTHORITY).hexdigest()
    correction_core = {
        key: value for key, value in correction.items()
        if key not in {
            "id", "row_binding", "review", "application_status", "applied_cents",
            "outstanding_cents", "application_count", "correction_sha256",
            "evidence_artifact", "transaction_authority_artifact",
        }
    }
    correction_core.update(
        basis_evidence_sha256=basis_sha256,
        basis_evidence_status="BYTES_RETAINED_AUTHORITY_UNVERIFIED",
        reason="Synthetic scenario: independently reviewed offset applied over two future periods.",
    )
    correction_sha256 = hashlib.sha256(canonical(correction_core)).hexdigest()
    review_core = {
        "format": "computecredit-abs-cash-correction-review/1",
        "correction_id": correction_id,
        "correction_sha256": correction_sha256,
        "evidence_sha256": basis_sha256,
        "evidence_status": "BYTES_RETAINED_AUTHORITY_UNVERIFIED",
        "source_authorization_status": "SOURCE_AUTHORIZATION_NOT_SUPPLIED",
        "transaction_authority_decision": "permitted_for_future_offset",
        "transaction_authority_reference": "SYNTHETIC-STAGE0-AUTHORITY-001",
        "transaction_authority_evidence_sha256": authority_sha256,
        "transaction_authority_status": "REVIEWER_ASSERTED_UNVERIFIED",
        "transaction_authority_document_status": "BYTES_RETAINED_TRANSACTION_AUTHORITY_UNVERIFIED",
        "decision": "approve_future_offset",
        "reason": "Synthetic scenario: separate officers approve future-period offsets for replay.",
        "reviewed_by": "synthetic-applied-correction-reviewer",
        "reviewed_at": "2026-12-06T01:04:00Z",
    }
    review = {
        **review_core,
        "id": str(uuid5(NAMESPACE_URL, f"abs-correction-review/{correction_id}/applied")),
        "review_sha256": hashlib.sha256(canonical(review_core)).hexdigest(),
    }
    correction.update(
        **correction_core,
        correction_sha256=correction_sha256,
        review=review,
        evidence_artifact={
            "evidence_sha256": basis_sha256,
            "evidence_classification": "SYNTHETIC_SCENARIO",
            "byte_count": len(APPLIED_CORRECTION_BASIS),
            "status": "BYTES_RETAINED_AUTHORITY_UNVERIFIED",
            "source_authorization_status": "SOURCE_AUTHORIZATION_NOT_SUPPLIED",
            "uploaded_by": "synthetic-applied-basis-custodian",
        },
        transaction_authority_artifact={
            "evidence_sha256": authority_sha256,
            "evidence_classification": "SYNTHETIC_SCENARIO",
            "byte_count": len(APPLIED_CORRECTION_AUTHORITY),
            "media_type": "application/octet-stream",
            "label": "synthetic Stage 0 authority document",
            "uploaded_by": "synthetic-applied-authority-custodian",
            "status": "BYTES_RETAINED_TRANSACTION_AUTHORITY_UNVERIFIED",
        },
        application_status="FULLY_APPLIED_TO_FUTURE_REMITTANCES",
        applied_cents=40_000_000,
        outstanding_cents=0,
        application_count=2,
    )
    opening = deepcopy(record["remittances"][-1]["closing_balances"])
    prev_sha256 = record["remittances"][-1]["remittance_sha256"]
    future_receipt_artifacts = {}
    for period_index, period_ref, collected_cents, applied_cents in (
        (3, "SYNTHETIC-2027-02", 15_000_000, 15_000_000),
        (4, "SYNTHETIC-2027-03", 40_000_000, 25_000_000),
    ):
        remittance_id = str(uuid5(
            NAMESPACE_URL, f"abs_remit/{record['pool']['id']}/{period_ref}"
        ))
        future_receipt_bytes = APPLIED_FUTURE_RECEIPTS[period_index]
        future_receipt_sha256 = hashlib.sha256(future_receipt_bytes).hexdigest()
        future_receipt_artifacts[future_receipt_sha256] = future_receipt_bytes
        source = {
            "deal_id": correction["deal_id"],
            "source_type": "servicing_repay",
            "reference": f"SYNTHETIC-FUTURE-RECEIPT-{period_index:03d}",
            "receipt_status": "REVIEWER_ATTESTATION_RECORDED",
            "source_identity": "SYNTHETIC-REPLAY-BANK",
            "source_authority": "SYNTHETIC-TEST-FIXTURE",
            "evidence_sha256": future_receipt_sha256,
            "settled_at": f"2027-0{period_index - 1}-28T12:00:00Z",
            "verified_by": "synthetic-future-receipt-reviewer",
            "verified_at": f"2027-0{period_index - 1}-28T12:05:00Z",
            "recorded_by": "synthetic-future-receipt-preparer",
            "posting_reference": f"SYNTHETIC-FUTURE-POSTING-{period_index:03d}",
            "amount_cents": collected_cents,
        }
        future_facility_events.append({
            "reference": source["posting_reference"],
            "receipt_reference": source["reference"],
            "amount_cents": collected_cents,
            "evidence_sha256": future_receipt_sha256,
            "recorded_at": f"{source['settled_at']}",
            "verified_at": source["verified_at"],
            "recorded_by": source["recorded_by"],
            "verified_by": source["verified_by"],
        })
        application_id = str(uuid5(
            NAMESPACE_URL,
            f"abs-cash-correction-application/{correction_id}/{remittance_id}",
        ))
        before = 40_000_000 if period_index == 3 else 25_000_000
        application_core = {
            "format": "computecredit-abs-cash-correction-application/1",
            "id": application_id,
            "correction_id": correction_id,
            "correction_sha256": correction_sha256,
            "review_id": review["id"],
            "review_sha256": review["review_sha256"],
            "pool_id": record["pool"]["id"],
            "remittance_id": remittance_id,
            "period_index": period_index,
            "amount_cents": applied_cents,
            "outstanding_before_cents": before,
            "outstanding_after_cents": before - applied_cents,
            "recorded_at": f"2026-12-06T01:0{period_index}:00Z",
        }
        application = {
            **application_core,
            "application_sha256": hashlib.sha256(canonical(application_core)).hexdigest(),
        }
        cash_available = collected_cents - applied_cents
        waterfall = run_monthly_waterfall(
            opening_balances=opening,
            collected_cash_cents=cash_available,
            servicing_fee_bps=0,
            super_senior_coupon_bps=0,
            mezzanine_coupon_bps=0,
            scheduled_senior_principal_cents=0,
            scheduled_mezz_principal_cents=0,
            trigger_reasons=[],
        )
        remittance = {
            "id": remittance_id,
            "pool_id": record["pool"]["id"],
            "period_index": period_index,
            "period_ref": period_ref,
            "prev_sha256": prev_sha256,
            "collected_cash_cents": collected_cents,
            "cash_available_cents": cash_available,
            "cash_correction_offset_cents": applied_cents,
            "cash_source_binding_version": 2,
            "cash_sources": [source],
            "cash_adjustments": [{
                "id": application_id,
                "correction": deepcopy(correction),
                "application": application,
            }],
            "cash_source_exceptions": [],
            "servicing_fee_bps": 0,
            "super_senior_coupon_bps": 0,
            "mezzanine_coupon_bps": 0,
            "scheduled_senior_principal_cents": 0,
            "scheduled_mezz_principal_cents": 0,
            **waterfall,
            "recorded_by": "synthetic-trustee",
            "recorded_at": f"2026-12-06T01:0{period_index}:30Z",
        }
        remittance_core = {
            key: value for key, value in remittance.items()
            if key not in {"id", "recorded_by", "recorded_at"}
        }
        remittance["remittance_sha256"] = hashlib.sha256(
            canonical(remittance_core)
        ).hexdigest()
        record["remittances"].append(remittance)
        if period_index == 4:
            # Exercise the positive payout path after the correction balance is
            # exhausted: $40m collected - $25m remaining correction = $15m.
            plan_id = str(uuid5(NAMESPACE_URL, f"abs_distribution_plan/{record['pool']['id']}/{remittance_id}/1"))
            plan_core = {
                "pool_id": record["pool"]["id"],
                "remittance_id": remittance_id,
                "revision": 1,
                "supersedes_plan_id": None,
                "period_index": period_index,
                "period_ref": period_ref,
                "plan_reference": "SYNTHETIC-CORRECTION-PAYOUT-PLAN-004",
                "payments": [{
                    "payment_reference": "SYNTHETIC-CORRECTION-PAYOUT-004",
                    "component": "equity_distribution",
                    "beneficiary_reference": "SYNTHETIC-EQUITY-BENEFICIARY",
                    "amount_cents": waterfall["waterfall"]["equity_distribution_paid_cents"],
                }],
                "recorded_by": "synthetic-correction-trustee",
                "recorded_at": "2026-12-06T01:04:40Z",
            }
            plan = {
                "id": plan_id,
                "row_binding": {
                    "pool_id": record["pool"]["id"],
                    "remittance_id": remittance_id,
                    "revision": 1,
                    "supersedes_plan_id": None,
                },
                **plan_core,
                "plan_sha256": hashlib.sha256(canonical(plan_core)).hexdigest(),
            }
            record.setdefault("distribution_plans", []).append(plan)
            payout_digest = hashlib.sha256(APPLIED_PAYOUT_RECEIPT).hexdigest()
            payout = plan["payments"][0]
            receipt_core = {
                "receipt_reference": "SYNTHETIC-CORRECTION-PAYOUT-RECEIPT-004",
                "source_identity": "SYNTHETIC-SETTLEMENT-RAIL",
                "source_authority": "SYNTHETIC-TEST-FIXTURE",
                "evidence_sha256": payout_digest,
                "settled_at": "2027-02-28T12:10:00Z",
                "amount_cents": payout["amount_cents"],
                "payment_reference": payout["payment_reference"],
                "status": "REVIEWER_ATTESTATION_RECORDED",
                "verified_by": "synthetic-independent-payout-reviewer",
                "verified_at": "2027-02-28T12:15:00Z",
                "recorded_by": "synthetic-independent-payout-reviewer",
                "plan_prepared_by": plan["recorded_by"],
                "plan_sha256": plan["plan_sha256"],
                "beneficiary_reference": payout["beneficiary_reference"],
                "component": payout["component"],
            }
            receipt_id = str(uuid5(NAMESPACE_URL, f"abs_distribution_receipt/{plan_id}/{payout['payment_reference']}"))
            record.setdefault("distribution_receipt_reviews", []).append({
                "id": receipt_id,
                **receipt_core,
                "plan_id": plan_id,
                "row_binding": {
                    "plan_id": plan_id,
                    "payment_reference": payout["payment_reference"],
                    "receipt_reference": receipt_core["receipt_reference"],
                    "source_identity": receipt_core["source_identity"],
                    "amount_cents": payout["amount_cents"],
                    "evidence_sha256": payout_digest,
                },
            })
            statement_digest = hashlib.sha256(APPLIED_PAYOUT_STATEMENT).hexdigest()
            parsed_lines = parse_distribution_statement(APPLIED_PAYOUT_STATEMENT.decode("utf-8"))
            statement_core = {
                "format": "computecredit-abs-distribution-statement/1",
                "pool_id": record["pool"]["id"],
                "remittance_id": remittance_id,
                "period_index": period_index,
                "period_ref": period_ref,
                "plan_id": plan_id,
                "plan_sha256": plan["plan_sha256"],
                "statement_reference": "SYNTHETIC-CORRECTION-TRUSTEE-STATEMENT-004",
                "source_identity": "SYNTHETIC-TRUSTEE-FEED",
                "source_authority": "SYNTHETIC-TEST-FIXTURE",
                "source_sha256": statement_digest,
                "reconciliation": reconcile_distribution_statement(plan, parsed_lines),
                "recorded_by": "synthetic-correction-trustee",
                "recorded_at": "2027-02-28T12:20:00Z",
            }
            statement_id = str(uuid5(NAMESPACE_URL, f"abs_distribution_statement/{remittance_id}/{statement_core['statement_reference']}"))
            record.setdefault("distribution_statements", []).append({
                "id": statement_id,
                "row_binding": {
                    "pool_id": record["pool"]["id"],
                    "remittance_id": remittance_id,
                    "plan_id": plan_id,
                    "statement_reference": statement_core["statement_reference"],
                },
                **statement_core,
                "statement_record_sha256": hashlib.sha256(canonical(statement_core)).hexdigest(),
            })
            future_receipt_artifacts[payout_digest] = APPLIED_PAYOUT_RECEIPT
        opening = deepcopy(waterfall["closing_balances"])
        prev_sha256 = remittance["remittance_sha256"]
    allocation_entries = []
    for remit in record["remittances"]:
        for source in remit.get("cash_sources") or []:
            allocation_source = {
                "deal_id": source["deal_id"],
                "source_type": source["source_type"],
                "reference": source["reference"],
            }
            allocation_owner = {
                "pool_id": record["pool"]["id"],
                "remittance_id": remit["id"],
                "amount_cents": source["amount_cents"],
            }
            allocation_entries.append({
                "source_sha256": hashlib.sha256(canonical(allocation_source)).hexdigest(),
                "owner_sha256": hashlib.sha256(canonical(allocation_owner)).hexdigest(),
            })
    allocation_core = {
        "format": "computecredit-abs-cash-allocation-witness/1",
        "scope_deal_ids": sorted(
            member["deal_id"] for member in record["pool"]["members"]
        ),
        "entry_count": len(allocation_entries),
        "entries": sorted(
            allocation_entries,
            key=lambda item: (item["source_sha256"], item["owner_sha256"]),
        ),
    }
    record["cash_allocation_witness"] = {
        **allocation_core,
        "sha256": hashlib.sha256(canonical(allocation_core)).hexdigest(),
    }
    record["cash_corrections"] = [correction]
    record["cash_correction_lifecycle"] = build_cash_correction_lifecycle(record)
    record.pop("cash_exception_ledger", None)
    record["cash_exception_ledger"] = build_cash_exception_ledger(
        record, package_sha256=hashlib.sha256(canonical(record)).hexdigest()
    )
    package = {"record": record, "sha256": hashlib.sha256(canonical(record)).hexdigest()}
    # Keep projected future receipts outside the primary facility component,
    # but include an independently replayable facility package in this pinned
    # correction scenario. Each receipt review binds to its exact new posting.
    servicing = facility_record["servicing"]
    opening_event = max(servicing, key=lambda item: item["sequence"])
    rack_state = deepcopy(opening_event["rack_after"])
    facility_state = deepcopy(opening_event["facility_after"])
    review_id = opening_event["review_id"]
    redraw_policy = opening_event["redraw_policy"]
    for item in future_facility_events:
        command = {
            "rack": rack_state["rack"],
            "action": "repay",
            "amount_cents": item["amount_cents"],
            "reference": item["reference"],
        }
        if item["amount_cents"] > rack_state["outstanding_cents"]:
            raise ValueError("Synthetic future repayment exceeds facility outstanding balance")
        rack_after = deepcopy(rack_state)
        rack_after["outstanding_cents"] -= item["amount_cents"]
        rack_after["repaid_cents"] += item["amount_cents"]
        facility_after = deepcopy(facility_state)
        facility_after["ledger_outstanding_cents"] -= item["amount_cents"]
        facility_after["total_outstanding_cents"] -= item["amount_cents"]
        facility_after["available_cents"] += item["amount_cents"]
        event = {
            **command,
            "command": command,
            "review_id": review_id,
            "officer": item["recorded_by"],
            "recorded_at": item["recorded_at"],
            "sequence": max(row["sequence"] for row in servicing) + 1,
            "redraw_policy": redraw_policy,
            "rack_before": rack_state,
            "rack_after": rack_after,
            "facility_before": facility_state,
            "facility_after": facility_after,
            "receipt_status": "POSTED_UNVERIFIED",
        }
        event["receipt_review"] = {
            "status": "REVIEWER_ATTESTATION_RECORDED",
            "receipt_reference": item["receipt_reference"],
            "amount_cents": item["amount_cents"],
            "source_identity": "SYNTHETIC-REPLAY-BANK",
            "source_authority": "SYNTHETIC-TEST-FIXTURE",
            "evidence_sha256": item["evidence_sha256"],
            "settled_at": item["recorded_at"],
            "recorded_by": item["recorded_by"],
            "verified_by": item["verified_by"],
            "verified_at": item["verified_at"],
            "posting_reference": item["reference"],
            "posting_sha256": hashlib.sha256(canonical(event)).hexdigest(),
            "source_attestation": None,
            "source_attestation_status": None,
        }
        servicing.append(event)
        rack_state = rack_after
        facility_state = facility_after
    facility_record["balances"] = facility_state
    facility_package["sha256"] = hashlib.sha256(canonical(facility_record)).hexdigest()
    package["facility_packages"] = [facility_package]
    verify_abs_package(
        package,
        require_cash_receipt_artifacts=False,
        require_distribution_receipt_artifacts=False,
        require_distribution_statement_artifacts=False,
    )
    return package, future_receipt_artifacts, {
        basis_sha256: APPLIED_CORRECTION_BASIS,
        authority_sha256: APPLIED_CORRECTION_AUTHORITY,
    }, {
        "receipt": {hashlib.sha256(APPLIED_PAYOUT_RECEIPT).hexdigest(): APPLIED_PAYOUT_RECEIPT},
        "statement": {hashlib.sha256(APPLIED_PAYOUT_STATEMENT).hexdigest(): APPLIED_PAYOUT_STATEMENT},
    }


def _open_exception_correction_scenario(package: dict) -> dict:
    """Derive a pinned exception replay with a missing receipt and one-cent facility mismatch."""
    scenario = deepcopy(package)
    scenario["open_exception_rehearsal"] = True
    scenario["scenario_reference"] = "SYNTHETIC-STAGE0-OPEN-CASH-EXCEPTIONS-001"
    remittance_3 = next(
        item for item in scenario["record"]["remittances"]
        if item.get("period_index") == 3
    )
    missing_digest = remittance_3["cash_sources"][0]["evidence_sha256"]
    scenario["missing_cash_receipt_artifact_digests"] = [missing_digest]
    facility_package = scenario["facility_packages"][0]
    facility_record = facility_package["record"]
    event = next(
        item for item in facility_record["servicing"]
        if item.get("reference") == "SYNTHETIC-FUTURE-POSTING-004"
    )
    amount_cents = event["amount_cents"] - 1
    event["amount_cents"] = amount_cents
    event["command"]["amount_cents"] = amount_cents
    event["rack_after"]["outstanding_cents"] = (
        event["rack_before"]["outstanding_cents"] - amount_cents
    )
    event["rack_after"]["repaid_cents"] = (
        event["rack_before"]["repaid_cents"] + amount_cents
    )
    event["facility_after"]["ledger_outstanding_cents"] = (
        event["facility_before"]["ledger_outstanding_cents"] - amount_cents
    )
    event["facility_after"]["total_outstanding_cents"] = (
        event["facility_before"]["total_outstanding_cents"] - amount_cents
    )
    event["facility_after"]["available_cents"] = (
        event["facility_before"]["available_cents"] + amount_cents
    )
    event["receipt_review"]["amount_cents"] = amount_cents
    event_core = {
        key: value for key, value in event.items()
        if key not in {"receipt_review", "receipt_review_history"}
    }
    event["receipt_review"]["posting_sha256"] = hashlib.sha256(
        canonical(event_core)
    ).hexdigest()
    facility_record["balances"] = deepcopy(event["facility_after"])
    facility_package["sha256"] = hashlib.sha256(canonical(facility_record)).hexdigest()
    scenario["open_exception_expected_cash_link_statuses"] = {
        "SYNTHETIC-FUTURE-POSTING-004": "EVENT_AMOUNT_MISMATCH"
    }
    return scenario


def build(
    output: Path,
    receipt_output: Path,
    statement_output: Path | None = None,
    distribution_receipt_output: Path | None = None,
    source_trust_output: Path | None = None,
    source_trust_pin_output: Path | None = None,
    receipt_trust_output: Path | None = None,
    receipt_trust_pin_output: Path | None = None,
) -> dict:
    if statement_output is None:
        statement_output = ROOT / "fixtures/synthetic-stage0-v8-payout-statement.csv"
    if distribution_receipt_output is None:
        distribution_receipt_output = ROOT / "fixtures/synthetic-stage0-distribution-receipt.bin"
    if source_trust_output is None:
        source_trust_output = SOURCE_DISBURSEMENT_TRUST_OUTPUT
    if source_trust_pin_output is None:
        source_trust_pin_output = SOURCE_DISBURSEMENT_TRUST_PIN_OUTPUT
    if receipt_trust_output is None:
        receipt_trust_output = SOURCE_RECEIPT_TRUST_OUTPUT
    if receipt_trust_pin_output is None:
        receipt_trust_pin_output = SOURCE_RECEIPT_TRUST_PIN_OUTPUT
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
            "recorded_at": "2026-12-04T07:20:30Z",
            "source_sha256": hashlib.sha256(
                disposition_command["evidence"].encode()
            ).hexdigest(),
            "facility_before": opening_balance,
            "facility_after": closing_balance,
        }
        recovery_case["disposition"] = disposition
        posting = next(item for item in record["servicing"] if item.get("action") == "repay")
        receipt_sha256 = hashlib.sha256(RECEIPT_BYTES).hexdigest()
        receipt_private_key = Ed25519PrivateKey.from_private_bytes(bytes(range(32, 64)))
        receipt_public_key = receipt_private_key.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw
        )
        receipt_key_id = hashlib.sha256(receipt_public_key).hexdigest()[:16]
        receipt_statement = {
            "format": RECEIPT_ATTESTATION_FORMAT,
            "evidence_classification": "SYNTHETIC_SCENARIO",
            "facility_reference": record["facility"]["id"],
            "posting_reference": posting["reference"],
            "receipt_reference": "SYNTHETIC-RECEIPT-ASTER-001",
            "source_system": "SYNTHETIC-DEMO-BANK",
            "source_authority": "SYNTHETIC-TEST-FIXTURE",
            "amount_cents": posting["amount_cents"],
            "currency": "USD",
            "settled_at": "2026-12-04T07:19:52Z",
            "evidence_sha256": receipt_sha256,
        }
        receipt_attestation = {
            **receipt_statement,
            "attestation": {
                "key_id": receipt_key_id,
                "signer_reference": "synthetic-demo-bank-receipt-exporter",
                "signature": receipt_private_key.sign(canonical_json(receipt_statement)).hex(),
            },
        }
        receipt_trust_bundle = {
            "format": RECEIPT_TRUST_FORMAT,
            "keys": [{
                "key_id": receipt_key_id,
                "signer_reference": "synthetic-demo-bank-receipt-exporter",
                "source_system": "SYNTHETIC-DEMO-BANK",
                "public_key_hex": receipt_public_key.hex(),
                "status": "active",
            }],
        }
        receipt_trust_bundle_sha256 = hashlib.sha256(canonical_json(receipt_trust_bundle)).hexdigest()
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
            "settled_at": receipt_statement["settled_at"],
            "source_attestation": receipt_attestation,
            "source_attestation_status": "SOURCE_SIGNATURE_NOT_CHECKED_OFFLINE_TRUST_REQUIRED",
        }
        draw_review_id = posting["review_id"]
        draw_authorization = next(
            item for item in record["authorizations"]
            if item.get("review_id") == draw_review_id
        )
        instruction_private_key = Ed25519PrivateKey.from_private_bytes(bytes(range(32)))
        instruction_public_key = instruction_private_key.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw
        )
        instruction_key_id = hashlib.sha256(instruction_public_key).hexdigest()[:16]
        funding_instruction = {
            "format": "computecredit-lender-funding-instruction/1",
            "evidence_classification": "SYNTHETIC_SCENARIO",
            "facility_reference": record["facility"]["id"],
            "review_reference": draw_review_id,
            "source_system": "SYNTHETIC-DEMO-BANK",
            "instruction_reference": "SYNTH-ASTER-FUNDING-INSTRUCTION-001",
            "issued_at": "2026-12-04T07:19:51.650000Z",
            "currency": "USD",
            "amount_cents": draw_authorization["approved_cents"],
            "authorization_sha256": hashlib.sha256(canonical(draw_authorization)).hexdigest(),
            "allocations": [
                {"rack": row["rack"], "amount_cents": row["approved_cents"]}
                for row in draw_authorization["racks"] if row["approved_cents"] > 0
            ],
            "attestation": {
                "key_id": instruction_key_id,
                "signer_reference": "synthetic-demo-bank-exporter",
                "signature": "0" * 128,
            },
        }
        funding_instruction["attestation"]["signature"] = instruction_private_key.sign(
            canonical_json(instruction_statement(funding_instruction))
        ).hex()
        source_trust_bundle = {
            "format": TRUST_FORMAT,
            "keys": [{
                "key_id": instruction_key_id,
                "signer_reference": "synthetic-demo-bank-exporter",
                "source_system": "SYNTHETIC-DEMO-BANK",
                "public_key_hex": instruction_public_key.hex(),
                "status": "active",
            }],
        }
        source_trust_bundle_sha256 = hashlib.sha256(
            canonical_json(source_trust_bundle)
        ).hexdigest()
        funding_instruction_id = str(uuid5(
            NAMESPACE_URL,
            f"draw_funding_instruction/{record['facility']['id']}/{draw_review_id}/{funding_instruction['instruction_reference']}",
        ))
        funding_instruction_row = {
            "id": funding_instruction_id,
            "deal_id": record["facility"]["id"],
            "review_id": draw_review_id,
            "instruction_reference": funding_instruction["instruction_reference"],
            "instruction": funding_instruction,
            "instruction_sha256": hashlib.sha256(
                canonical(instruction_statement(funding_instruction))
            ).hexdigest(),
            "authorization_sha256": funding_instruction["authorization_sha256"],
            "imported_by": "synthetic-funding-instruction-importer",
            "imported_at": "2026-12-04T07:19:51.700000Z",
            "status": "SOURCE_SIGNATURE_NOT_CHECKED_OFFLINE_TRUST_REQUIRED",
            "scope": "DECLARED_LENDER_FUNDING_INSTRUCTION; SOURCE_IDENTITY_AND_PAYMENT_NOT_ESTABLISHED",
        }
        record["draw_funding_instructions"] = [funding_instruction_row]
        booked_snapshot = booking_events_snapshot([
            event for event in record["servicing"]
            if event.get("review_id") == draw_review_id and event.get("action") == "book"
            and event.get("reference") == "SYNTH-ASTER-A01-BOOK"
        ])
        disbursement_csv = DISBURSEMENT_CSV_BYTES.decode("utf-8")
        funding_snapshot = [{
            "id": funding_instruction_id,
            "instruction_reference": funding_instruction["instruction_reference"],
            "instruction": funding_instruction,
        }]
        disbursement_statement = {
            "format": "computecredit-draw-disbursement-statement/1",
            "statement_reference": "SYNTH-ASTER-DISBURSEMENT-STATEMENT-001",
            "source_identity": "SYNTHETIC-DEMO-BANK",
            "source_authority": "SYNTHETIC-TEST-FIXTURE",
            "source_sha256": hashlib.sha256(DISBURSEMENT_CSV_BYTES).hexdigest(),
            "authorization_manifest": None,
            "authorization_manifest_status": "SOURCE_AUTHORIZATION_NOT_SUPPLIED",
            "csv_text": disbursement_csv,
            "booked_events_snapshot": booked_snapshot,
            "funding_instructions_snapshot": funding_snapshot,
            "reconciliation": reconcile_draw_disbursements(
                disbursement_csv, booked_snapshot, [funding_instruction]
            ),
            "imported_by": "synthetic-disbursement-importer",
            "imported_at": "2026-12-04T07:19:52.000000Z",
            "scope": "DECLARED_SOURCE_AND_ALLOCATION_CLAIMS; SOURCE_AUTHORITY_AND_SETTLEMENT_NOT_ESTABLISHED",
        }
        disbursement_statement_id = str(uuid5(
            NAMESPACE_URL,
            f"draw_disbursement_statement/{record['facility']['id']}/{draw_review_id}/{disbursement_statement['statement_reference']}",
        ))
        disbursement_commitment = disbursement_replay_commitment(
            facility_id=record["facility"]["id"],
            review_id=draw_review_id,
            statement_id=disbursement_statement_id,
            statement=disbursement_statement,
            booked_events=booked_snapshot,
        )
        disbursement_statement_row = {
            "id": disbursement_statement_id,
            "deal_id": record["facility"]["id"],
            "review_id": draw_review_id,
            **disbursement_statement,
        }
        record["draw_disbursement_statements"] = [disbursement_statement_row]
        for field in ("attestation", "attestations", "quorum_status"):
            aster.pop(field, None)
        aster["sha256"] = hashlib.sha256(canonical(record)).hexdigest()
        instruction_replay_report = verify_facility(
            aster,
            disbursement_authorization_trust_bundle=source_trust_bundle,
            disbursement_authorization_trust_bundle_sha256=source_trust_bundle_sha256,
            servicing_receipt_trust_bundle=receipt_trust_bundle,
            servicing_receipt_trust_bundle_sha256=receipt_trust_bundle_sha256,
            require_servicing_receipt_artifacts=False,
        )
        report_bytes = (
            json.dumps(
                {
                    **instruction_replay_report,
                    "disbursement_authorization_trust_bundle_sha256": source_trust_bundle_sha256,
                },
                indent=2,
                sort_keys=True,
            ) + "\n"
        ).encode("utf-8")
        review_claim = {
            "format": "computecredit-draw-disbursement-replay-review/1",
            "decision": "confirmed",
            "rationale": "Synthetic second officer reproduced the partial instruction-to-booking reconciliation offline.",
            "verified_by": "synthetic-independent-disbursement-reviewer",
            "reviewed_at": "2026-12-04T07:20:10Z",
            "statement_id": disbursement_statement_id,
            "statement_reference": disbursement_statement["statement_reference"],
            "review_id": draw_review_id,
            "facility_id": record["facility"]["id"],
            "source_sha256": disbursement_statement["source_sha256"],
            "replay_basis_sha256": disbursement_commitment["replay_basis_sha256"],
            "reconciliation_sha256": disbursement_commitment["reconciliation_sha256"],
            "offline_report_sha256": hashlib.sha256(report_bytes).hexdigest(),
            "trust_bundle_sha256": None,
            "source_authorization_status_claim": "SOURCE_AUTHORIZATION_NOT_SUPPLIED",
            "scope": "SECOND_OFFICER_ATTESTATION_OF_REPORTED_OFFLINE_REPLAY; REPORT_BYTES_AND_EXTERNAL_TRUST_AUTHORITY_NOT_ESTABLISHED_BY_API",
        }
        record["draw_disbursement_replay_reviews"] = [{
            "id": str(uuid5(NAMESPACE_URL, f"draw_disbursement_replay_review/{disbursement_statement_id}")),
            "deal_id": record["facility"]["id"],
            "review_id": draw_review_id,
            "statement_id": disbursement_statement_id,
            "reviewer": "synthetic-independent-disbursement-reviewer",
            **review_claim,
        }]
        aster["sha256"] = hashlib.sha256(canonical(record)).hexdigest()
        for field in ("attestation", "attestations", "quorum_status"):
            aster.pop(field, None)

        abs_package = components["abs"][0]
        pool = abs_package["record"]["pool"]
        pool_id = "synthetic-stage0-pool"
        pool["id"] = pool_id
        cash_source = {
            "deal_id": record["facility"]["id"],
            "source_type": "servicing_repay",
            "reference": "SYNTHETIC-RECEIPT-ASTER-001",
            "receipt_status": "REVIEWER_ATTESTATION_RECORDED",
            "source_identity": "SYNTHETIC-DEMO-BANK",
            "source_authority": "SYNTHETIC-TEST-FIXTURE",
            "evidence_sha256": receipt_sha256,
            "source_attestation": receipt_attestation,
            "source_attestation_status": "SOURCE_SIGNATURE_NOT_CHECKED_OFFLINE_TRUST_REQUIRED",
            "settled_at": "2026-12-04T07:19:52Z",
            "verified_by": "synthetic-independent-receipt-reviewer",
            "verified_at": "2026-12-04T07:20:10Z",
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
            "id": "synthetic-stage0-remittance-001",
            "pool_id": pool_id,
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
        remittance_core = {key: value for key, value in remittance.items() if key != "id"}
        remittance["remittance_sha256"] = hashlib.sha256(canonical(remittance_core)).hexdigest()
        remittance.update(recorded_by="synthetic-trustee", recorded_at="2026-12-04T07:21:00Z")
        abs_package["record"]["remittances"] = [remittance]
        allocation_source = {
            "deal_id": cash_source["deal_id"],
            "source_type": cash_source["source_type"],
            "reference": cash_source["reference"],
        }
        allocation_owner = {
            "pool_id": pool_id,
            "remittance_id": remittance["id"],
            "amount_cents": cash_source["amount_cents"],
        }
        witness_core = {
            "format": "computecredit-abs-cash-allocation-witness/1",
            "scope_deal_ids": sorted(member["deal_id"] for member in pool["members"]),
            "entry_count": 1,
            "entries": [{
                "source_sha256": hashlib.sha256(canonical(allocation_source)).hexdigest(),
                "owner_sha256": hashlib.sha256(canonical(allocation_owner)).hexdigest(),
            }],
        }
        abs_record = abs_package["record"]
        abs_record["cash_allocation_witness"] = {
            **witness_core,
            "sha256": hashlib.sha256(canonical(witness_core)).hexdigest(),
        }
        remittance_id = remittance["id"]
        plan_id = str(uuid5(NAMESPACE_URL, f"abs_distribution_plan/{pool_id}/{remittance_id}/1"))
        plan_core = {
            "pool_id": pool_id,
            "remittance_id": remittance_id,
            "revision": 1,
            "supersedes_plan_id": None,
            "period_index": remittance["period_index"],
            "period_ref": remittance["period_ref"],
            "plan_reference": "SYNTHETIC-STAGE0-PAYOUT-PLAN-001",
            "payments": [{
                "payment_reference": "SYNTHETIC-EQUITY-PAYMENT-001",
                "component": "equity_distribution",
                "beneficiary_reference": "SYNTHETIC-EQUITY-BENEFICIARY",
                "amount_cents": posting["amount_cents"] - 100,
            }, {
                "payment_reference": "SYNTHETIC-EQUITY-PAYMENT-UNREVIEWED-001",
                "component": "equity_distribution",
                "beneficiary_reference": "SYNTHETIC-EQUITY-BENEFICIARY",
                "amount_cents": 100,
            }],
            "recorded_by": "synthetic-trustee",
            "recorded_at": "2026-12-04T07:23:00Z",
        }
        plan = {
            "id": plan_id,
            "row_binding": {
                "pool_id": pool_id,
                "remittance_id": remittance_id,
                "revision": 1,
                "supersedes_plan_id": None,
            },
            **plan_core,
            "plan_sha256": hashlib.sha256(canonical(plan_core)).hexdigest(),
        }
        distribution_receipt_sha256 = hashlib.sha256(PAYOUT_RECEIPT_BYTES).hexdigest()
        payment = plan["payments"][0]
        receipt_review_core = {
            "receipt_reference": "SYNTHETIC-INVESTOR-PAYOUT-RECEIPT-001",
            "source_identity": "SYNTHETIC-SETTLEMENT-RAIL",
            "source_authority": "SYNTHETIC-TEST-FIXTURE",
            "evidence_sha256": distribution_receipt_sha256,
            "settled_at": "2026-12-04T07:25:00+00:00",
            "amount_cents": payment["amount_cents"],
            "payment_reference": payment["payment_reference"],
            "status": "REVIEWER_ATTESTATION_RECORDED",
            "verified_by": "synthetic-independent-payout-reviewer",
            "verified_at": "2026-12-04T07:26:00+00:00",
            "recorded_by": "synthetic-independent-payout-reviewer",
            "plan_prepared_by": plan["recorded_by"],
            "plan_sha256": plan["plan_sha256"],
            "beneficiary_reference": payment["beneficiary_reference"],
            "component": payment["component"],
        }
        receipt_review_id = str(
            uuid5(
                NAMESPACE_URL,
                f"abs_distribution_receipt/{plan_id}/{payment['payment_reference']}",
            )
        )
        receipt_review = {
            "id": receipt_review_id,
            **receipt_review_core,
            "plan_id": plan_id,
            "row_binding": {
                "plan_id": plan_id,
                "payment_reference": payment["payment_reference"],
                "receipt_reference": receipt_review_core["receipt_reference"],
                "source_identity": receipt_review_core["source_identity"],
                "amount_cents": payment["amount_cents"],
                "evidence_sha256": distribution_receipt_sha256,
            },
        }
        statement_sha256 = hashlib.sha256(PAYOUT_STATEMENT_BYTES).hexdigest()
        statement_lines = parse_distribution_statement(PAYOUT_STATEMENT_BYTES.decode("utf-8"))
        statement_core = {
            "format": "computecredit-abs-distribution-statement/1",
            "pool_id": pool_id,
            "remittance_id": remittance_id,
            "period_index": remittance["period_index"],
            "period_ref": remittance["period_ref"],
            "plan_id": plan_id,
            "plan_sha256": plan["plan_sha256"],
            "statement_reference": "SYNTHETIC-TRUSTEE-STATEMENT-001",
            "source_identity": "SYNTHETIC-TRUSTEE-FEED",
            "source_authority": "SYNTHETIC-TEST-FIXTURE",
            "source_sha256": statement_sha256,
            "reconciliation": reconcile_distribution_statement(plan, statement_lines),
            "recorded_by": "synthetic-trustee",
            "recorded_at": "2026-12-04T07:24:40Z",
        }
        statement_id = str(uuid5(NAMESPACE_URL, f"abs_distribution_statement/{remittance_id}/{statement_core['statement_reference']}"))
        statement = {
            "id": statement_id,
            "row_binding": {
                "pool_id": pool_id,
                "remittance_id": remittance_id,
                "plan_id": plan_id,
                "statement_reference": statement_core["statement_reference"],
            },
            **statement_core,
            "statement_record_sha256": hashlib.sha256(canonical(statement_core)).hexdigest(),
        }
        abs_record.update(
            format="computecredit-abs-trustee/8",
            distribution_plans=[plan],
            distribution_receipt_reviews=[receipt_review],
            distribution_statements=[statement],
            cash_corrections=[],
        )
        abs_record["cash_correction_lifecycle"] = build_cash_correction_lifecycle(
            abs_record
        )
        abs_record["cash_exception_ledger"] = build_cash_exception_ledger(
            abs_record,
            package_sha256=hashlib.sha256(canonical(abs_record)).hexdigest(),
        )
        # Seal a prior late-dispute snapshot and a current rejected correction.
        # The origin snapshot remains nested in the current package's pinned
        # follow-up export so the dossier cash summary counts the pool once.
        origin_record = deepcopy(abs_record)
        origin_record.pop("cash_exception_ledger", None)
        prior_remittance = origin_record["remittances"][0]
        origin_exception = {
            "deal_id": cash_source["deal_id"],
            "source_type": cash_source["source_type"],
            "posting_reference": cash_source["posting_reference"],
            "receipt_reference": cash_source["reference"],
            "amount_cents": cash_source["amount_cents"],
            "status": "RECEIPT_DISPUTED_AFTER_ALLOCATION",
            "review_event_sha256": hashlib.sha256(
                b"synthetic stage0 late receipt dispute event"
            ).hexdigest(),
            "reason": "Synthetic scenario: prior allocated receipt challenged after allocation.",
            "recorded_at": "2026-12-06T00:00:00Z",
            "prepared_by": "synthetic-dispute-preparer",
            "evidence_custodian": "synthetic-receipt-custodian",
            "reviewed_by": "synthetic-dispute-reviewer",
            "prior_remittance_id": prior_remittance["id"],
            "prior_period_index": prior_remittance["period_index"],
            "prior_receipt_reference": cash_source["reference"],
            "prior_amount_cents": cash_source["amount_cents"],
        }
        next_opening = dict(prior_remittance["closing_balances"])
        next_waterfall = run_monthly_waterfall(
            opening_balances=next_opening,
            collected_cash_cents=0,
            servicing_fee_bps=0,
            super_senior_coupon_bps=0,
            mezzanine_coupon_bps=0,
            scheduled_senior_principal_cents=0,
            scheduled_mezz_principal_cents=0,
            trigger_reasons=[],
        )
        origin_remittance = {
            "id": str(uuid5(NAMESPACE_URL, f"abs_remit/{pool_id}/SYNTHETIC-2027-01")),
            "pool_id": pool_id,
            "period_index": 2,
            "period_ref": "SYNTHETIC-2027-01",
            "prev_sha256": prior_remittance["remittance_sha256"],
            "collected_cash_cents": 0,
            "cash_available_cents": 0,
            "cash_correction_offset_cents": 0,
            "cash_source_binding_version": 2,
            "cash_sources": [],
            "cash_adjustments": [],
            "cash_source_exceptions": [origin_exception],
            "servicing_fee_bps": 0,
            "super_senior_coupon_bps": 0,
            "mezzanine_coupon_bps": 0,
            "scheduled_senior_principal_cents": 0,
            "scheduled_mezz_principal_cents": 0,
            **next_waterfall,
        }
        origin_remittance["remittance_sha256"] = hashlib.sha256(
            canonical({key: value for key, value in origin_remittance.items() if key != "id"})
        ).hexdigest()
        origin_remittance.update(
            recorded_by="synthetic-trustee",
            recorded_at="2026-12-06T00:01:00Z",
        )
        origin_record["remittances"].append(origin_remittance)
        origin_record["cash_correction_lifecycle"] = build_cash_correction_lifecycle(origin_record)
        origin_record["cash_exception_ledger"] = build_cash_exception_ledger(
            origin_record,
            package_sha256=hashlib.sha256(canonical(origin_record)).hexdigest(),
        )
        origin_package_sha256 = hashlib.sha256(canonical(origin_record)).hexdigest()
        origin_package = {"record": origin_record, "sha256": origin_package_sha256}
        origin_ledger = origin_record["cash_exception_ledger"]
        origin_exception_row = next(
            row for row in origin_ledger["entries"]
            if row["kind"] == "SOURCE_CASH_EXCEPTION"
            and row["status"] == "RECEIPT_DISPUTED_AFTER_ALLOCATION"
        )
        event_core = {
            "format": "computecredit-abs-cash-exception-followup/1",
            "package_sha256": origin_package_sha256,
            "ledger_sha256": origin_ledger["ledger_sha256"],
            "exception_sha256": origin_exception_row["exception_sha256"],
            "exception_kind": origin_exception_row["kind"],
            "original_exception_status": origin_exception_row["status"],
            "sequence": 1,
            "previous_event_sha256": None,
            "action": "reconciliation_finding",
            "status": "RECONCILIATION_FINDING_RECORDED",
            "decision_reference": "SYNTHETIC-STAGE0-CORRECTION-FINDING-001",
            "note": "Synthetic internal finding: record a rejected future-offset proposal.",
            "evidence_sha256": None,
            "evidence_status": "NO_EVIDENCE_CITED",
            "evidence_custody_review_sha256": None,
            "reviewer": "synthetic-origin-exception-reviewer",
            "recorded_at": "2026-12-06T00:02:00Z",
            "source_settlement_status": "UNVERIFIED",
            "legal_effect_status": "UNVERIFIED",
            "institutional_acceptance_status": "UNVERIFIED",
        }
        origin_event = {
            **event_core,
            "id": str(uuid5(NAMESPACE_URL, f"abs-followup/{origin_package_sha256}/stage0-correction-finding")),
            "event_sha256": hashlib.sha256(canonical(event_core)).hexdigest(),
        }
        origin_followup_export = {
            "package_sha256": origin_package_sha256,
            "events": [origin_event],
            "current_status_by_exception": {
                origin_exception_row["exception_sha256"]: "RECONCILIATION_FINDING_RECORDED"
            },
            "scope": "INTERNAL_OPERATOR_FOLLOW_UP_ONLY; SETTLEMENT_AND_AUTHORITY_UNVERIFIED",
            "evidence_custody": [],
            "package_record": origin_record,
        }
        correction_id = str(uuid5(
            NAMESPACE_URL,
            f"abs-cash-correction/{pool_id}/{cash_source['deal_id']}/{cash_source['source_type']}/{cash_source['reference']}",
        ))
        origin_binding = {
            "package_sha256": origin_package_sha256,
            "ledger_sha256": origin_ledger["ledger_sha256"],
            "exception_sha256": origin_exception_row["exception_sha256"],
            "exception_kind": origin_exception_row["kind"],
            "exception_status": origin_exception_row["status"],
            "followup_event_sha256": origin_event["event_sha256"],
            "followup_sequence": 1,
            "decision_reference": event_core["decision_reference"],
        }
        correction_core = {
            "format": "computecredit-abs-cash-correction/1",
            "pool_id": pool_id,
            "source_remittance_id": prior_remittance["id"],
            "source_period_index": prior_remittance["period_index"],
            "deal_id": cash_source["deal_id"],
            "source_type": cash_source["source_type"],
            "posting_reference": cash_source["posting_reference"],
            "source_reference": cash_source["reference"],
            "amount_cents": cash_source["amount_cents"],
            "evidence_classification": "SYNTHETIC_SCENARIO",
            "basis_evidence_status": "ARTIFACT_BYTES_NOT_SUPPLIED",
            "dispute_event_sha256": origin_exception["review_event_sha256"],
            "origin_exception_binding": origin_binding,
            "source_receipt_verified_by": cash_source["verified_by"],
            "dispute_reviewed_by": origin_exception["reviewed_by"],
            "basis_evidence_sha256": hashlib.sha256(b"synthetic rejected correction basis").hexdigest(),
            "reason": "Synthetic scenario: independent reviewer rejects the proposed offset.",
            "prepared_by": "synthetic-correction-preparer",
            "recorded_at": "2026-12-06T00:03:00Z",
        }
        correction_sha256 = hashlib.sha256(canonical(correction_core)).hexdigest()
        review_core = {
            "format": "computecredit-abs-cash-correction-review/1",
            "correction_id": correction_id,
            "correction_sha256": correction_sha256,
            "evidence_sha256": None,
            "evidence_status": "ARTIFACT_BYTES_NOT_SUPPLIED",
            "source_authorization_status": "SOURCE_AUTHORIZATION_NOT_SUPPLIED",
            "transaction_authority_decision": "not_established",
            "transaction_authority_reference": None,
            "transaction_authority_evidence_sha256": None,
            "transaction_authority_status": "REVIEWER_ASSERTED_UNVERIFIED",
            "transaction_authority_document_status": "ARTIFACT_BYTES_NOT_SUPPLIED",
            "decision": "reject",
            "reason": "Synthetic scenario: evidence is insufficient to permit an offset.",
            "reviewed_by": "synthetic-independent-correction-reviewer",
            "reviewed_at": "2026-12-06T00:04:00Z",
        }
        correction = {
            "id": correction_id,
            "row_binding": {
                "pool_id": pool_id,
                "source_remittance_id": prior_remittance["id"],
                "deal_id": cash_source["deal_id"],
                "source_type": cash_source["source_type"],
                "source_reference": cash_source["reference"],
                "amount_cents": cash_source["amount_cents"],
            },
            **correction_core,
            "correction_sha256": correction_sha256,
            "review": {
                **review_core,
                "id": str(uuid5(NAMESPACE_URL, f"abs-correction-review/{correction_id}")),
                "review_sha256": hashlib.sha256(canonical(review_core)).hexdigest(),
            },
            "evidence_artifact": {
                "evidence_sha256": correction_core["basis_evidence_sha256"],
                "evidence_classification": "SYNTHETIC_SCENARIO",
                "byte_count": 0,
                "status": "ARTIFACT_BYTES_NOT_SUPPLIED",
                "source_authorization_status": "SOURCE_AUTHORIZATION_NOT_SUPPLIED",
            },
            "application_status": "REVIEW_REJECTED",
            "applied_cents": 0,
            "outstanding_cents": cash_source["amount_cents"],
            "application_count": 0,
        }
        abs_record = deepcopy(origin_record)
        abs_record.pop("cash_exception_ledger", None)
        abs_record["cash_corrections"] = [correction]
        abs_record["cash_correction_lifecycle"] = build_cash_correction_lifecycle(abs_record)
        abs_record["cash_exception_ledger"] = build_cash_exception_ledger(
            abs_record,
            package_sha256=hashlib.sha256(canonical(abs_record)).hexdigest(),
        )
        abs_package["record"] = abs_record
        for field in ("attestation", "attestations", "quorum_status"):
            abs_package.pop(field, None)
        abs_package["sha256"] = hashlib.sha256(canonical(abs_package["record"])).hexdigest()
        (
            applied_correction_scenario,
            applied_future_cash_artifacts,
            applied_correction_artifacts,
            applied_payout_artifacts,
        ) = (
            _applied_correction_scenario(abs_record, receipt_sha256, aster)
        )
        applied_correction_scenario["scenario_reference"] = (
            "SYNTHETIC-STAGE0-CORRECTION-PAYOUT-MATCHED-001"
        )
        open_exception_scenario = _open_exception_correction_scenario(
            applied_correction_scenario
        )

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
            statement_path = root / "synthetic-stage0-payout-statement.csv"
            statement_path.write_bytes(PAYOUT_STATEMENT_BYTES)
            distribution_receipt_path = root / "synthetic-stage0-distribution-receipt.bin"
            distribution_receipt_path.write_bytes(PAYOUT_RECEIPT_BYTES)
            followup_export_path = root / "synthetic-stage0-cash-exception-followups.json"
            followup_export_path.write_bytes(canonical({
                "package_sha256": abs_package["sha256"],
                "events": [],
                "evidence_custody": [],
                "origin_packages": [{
                    key: value for key, value in origin_followup_export.items()
                    if key != "package_record"
                } | {"package_record": origin_record}],
                "package_record": abs_package["record"],
            }) + b"\n")
            applied_scenario_path = root / "synthetic-stage0-applied-correction-scenario.json"
            applied_scenario_path.write_bytes(
                canonical(applied_correction_scenario) + b"\n"
            )
            open_exception_scenario_path = root / "synthetic-stage0-open-exception-correction-scenario.json"
            open_exception_scenario_path.write_bytes(
                canonical(open_exception_scenario) + b"\n"
            )
            correction_basis_path = root / "synthetic-stage0-applied-correction-basis.bin"
            correction_basis_path.write_bytes(APPLIED_CORRECTION_BASIS)
            correction_authority_path = root / "synthetic-stage0-applied-correction-authority.bin"
            correction_authority_path.write_bytes(APPLIED_CORRECTION_AUTHORITY)
            applied_payout_receipt_path = root / "synthetic-stage0-applied-correction-payout-receipt.bin"
            applied_payout_receipt_path.write_bytes(APPLIED_PAYOUT_RECEIPT)
            applied_payout_statement_path = root / "synthetic-stage0-applied-correction-payout-statement.csv"
            applied_payout_statement_path.write_bytes(APPLIED_PAYOUT_STATEMENT)
            applied_future_cash_paths = {receipt_sha256: receipt_path}
            for period_index, raw in APPLIED_FUTURE_RECEIPTS.items():
                future_path = root / f"synthetic-stage0-applied-future-receipt-{period_index:03d}.bin"
                future_path.write_bytes(raw)
                applied_future_cash_paths[
                    hashlib.sha256(raw).hexdigest()
                ] = future_path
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
                distribution_receipt_artifacts={distribution_receipt_sha256: distribution_receipt_path},
                distribution_statement_artifacts={statement_sha256: statement_path},
                disbursement_authorization_trust_bundle=source_trust_bundle,
                disbursement_authorization_trust_bundle_sha256=source_trust_bundle_sha256,
                servicing_receipt_trust_bundle=receipt_trust_bundle,
                servicing_receipt_trust_bundle_sha256=receipt_trust_bundle_sha256,
                cash_exception_followup_paths=[followup_export_path],
                cash_correction_scenario_paths=[
                    applied_scenario_path,
                    open_exception_scenario_path,
                ],
                cash_correction_scenario_cash_receipt_artifacts=applied_future_cash_paths,
                cash_correction_scenario_distribution_receipt_artifacts={
                    digest: applied_payout_receipt_path
                    for digest in applied_payout_artifacts["receipt"]
                },
                cash_correction_scenario_distribution_statement_artifacts={
                    digest: applied_payout_statement_path
                    for digest in applied_payout_artifacts["statement"]
                },
                cash_correction_evidence_artifacts={
                    hashlib.sha256(APPLIED_CORRECTION_BASIS).hexdigest(): correction_basis_path
                },
                cash_correction_authority_artifacts={
                    hashlib.sha256(APPLIED_CORRECTION_AUTHORITY).hexdigest(): correction_authority_path
                },
            )
            source_trust_output.parent.mkdir(parents=True, exist_ok=True)
            source_trust_output.write_bytes(canonical_json(source_trust_bundle))
            source_trust_pin_output.parent.mkdir(parents=True, exist_ok=True)
            source_trust_pin_output.write_text(source_trust_bundle_sha256 + "\n", encoding="ascii")
            receipt_trust_output.parent.mkdir(parents=True, exist_ok=True)
            receipt_trust_output.write_bytes(canonical_json(receipt_trust_bundle))
            receipt_trust_pin_output.parent.mkdir(parents=True, exist_ok=True)
            receipt_trust_pin_output.write_text(receipt_trust_bundle_sha256 + "\n", encoding="ascii")
            receipt_output.parent.mkdir(parents=True, exist_ok=True)
            receipt_output.write_bytes(RECEIPT_BYTES)
            statement_output.parent.mkdir(parents=True, exist_ok=True)
            statement_output.write_bytes(PAYOUT_STATEMENT_BYTES)
            distribution_receipt_output.parent.mkdir(parents=True, exist_ok=True)
            distribution_receipt_output.write_bytes(PAYOUT_RECEIPT_BYTES)
            applied_scenario_output = ROOT / "fixtures/synthetic-stage0-applied-correction-scenario.json"
            applied_scenario_output.write_bytes(
                canonical(applied_correction_scenario) + b"\n"
            )
            open_exception_scenario_output = ROOT / "fixtures/synthetic-stage0-open-exception-correction-scenario.json"
            open_exception_scenario_output.write_bytes(
                canonical(open_exception_scenario) + b"\n"
            )
            correction_basis_output = ROOT / "fixtures/synthetic-stage0-applied-correction-basis.bin"
            correction_basis_output.write_bytes(APPLIED_CORRECTION_BASIS)
            correction_authority_output = ROOT / "fixtures/synthetic-stage0-applied-correction-authority.bin"
            correction_authority_output.write_bytes(APPLIED_CORRECTION_AUTHORITY)
            (ROOT / "fixtures/synthetic-stage0-applied-correction-payout-receipt.bin").write_bytes(
                APPLIED_PAYOUT_RECEIPT
            )
            (ROOT / "fixtures/synthetic-stage0-applied-correction-payout-statement.csv").write_bytes(
                APPLIED_PAYOUT_STATEMENT
            )
            applied_future_cash_outputs = {}
            for period_index, raw in APPLIED_FUTURE_RECEIPTS.items():
                future_output = ROOT / f"fixtures/synthetic-stage0-applied-future-receipt-{period_index:03d}.bin"
                future_output.write_bytes(raw)
                applied_future_cash_outputs[str(period_index)] = str(future_output)
    return {
        "archive_sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
        "dossier_sha256": dossier_report["dossier_sha256"],
        "receipt_sha256": receipt_sha256,
        "receipt_bytes": len(RECEIPT_BYTES),
        "distribution_statement_sha256": statement_sha256,
        "distribution_statement_bytes": len(PAYOUT_STATEMENT_BYTES),
        "distribution_receipt_sha256": distribution_receipt_sha256,
        "distribution_receipt_bytes": len(PAYOUT_RECEIPT_BYTES),
        "disbursement_trust_bundle_sha256": source_trust_bundle_sha256,
        "disbursement_trust_bundle_output": str(source_trust_output),
        "disbursement_trust_bundle_pin_output": str(source_trust_pin_output),
        "receipt_trust_bundle_sha256": receipt_trust_bundle_sha256,
        "receipt_trust_bundle_output": str(receipt_trust_output),
        "receipt_trust_bundle_pin_output": str(receipt_trust_pin_output),
        "output": str(output),
        "receipt_output": str(receipt_output),
        "distribution_receipt_output": str(distribution_receipt_output),
        "status": "SYNTHETIC_ONLY",
        "applied_correction_scenario_sha256": applied_correction_scenario["sha256"],
        "open_exception_scenario_sha256": hashlib.sha256(
            canonical(open_exception_scenario)
        ).hexdigest(),
        "open_exception_scenario_output": str(open_exception_scenario_output),
        "applied_correction_scenario_output": str(applied_scenario_output),
        "applied_correction_artifact_sha256s": sorted(applied_correction_artifacts),
        "applied_future_cash_artifact_sha256s": sorted(applied_future_cash_artifacts),
        "applied_future_cash_artifact_outputs": applied_future_cash_outputs,
        "institutional_acceptance": False,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output", type=Path,
        default=ROOT / "fixtures/synthetic-lifecycle-dossier-stage0-v8.zip",
    )
    parser.add_argument(
        "--receipt-output", type=Path,
        default=ROOT / "fixtures/synthetic-stage0-repayment-receipt.bin",
    )
    parser.add_argument(
        "--distribution-statement-output", type=Path,
        default=ROOT / "fixtures/synthetic-stage0-v8-payout-statement.csv",
    )
    parser.add_argument(
        "--distribution-receipt-output", type=Path,
        default=ROOT / "fixtures/synthetic-stage0-distribution-receipt.bin",
    )
    parser.add_argument(
        "--source-trust-output", type=Path,
        default=SOURCE_DISBURSEMENT_TRUST_OUTPUT,
    )
    parser.add_argument(
        "--source-trust-pin-output", type=Path,
        default=SOURCE_DISBURSEMENT_TRUST_PIN_OUTPUT,
    )
    args = parser.parse_args()
    print(json.dumps(build(
        args.output, args.receipt_output, args.distribution_statement_output,
        args.distribution_receipt_output,
        args.source_trust_output,
        args.source_trust_pin_output,
    ), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
