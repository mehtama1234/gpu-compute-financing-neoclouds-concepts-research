"""Build the deterministic Stage 0 fixture with synthetic servicing cash and ABS payout reconciliation."""

import argparse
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
    b"SYNTHETIC-LINE-001,SYNTHETIC-EQUITY-PAYMENT-001,SYNTHETIC-EQUITY-BENEFICIARY,40000000,2026-12-04T07:24:30Z\n"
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
        statement_output = ROOT / "fixtures/synthetic-stage0-payout-statement.csv"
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
                "amount_cents": posting["amount_cents"],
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
            format="computecredit-abs-trustee/4",
            distribution_plans=[plan],
            distribution_receipt_reviews=[receipt_review],
            distribution_statements=[statement],
        )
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
            statement_path = root / "synthetic-stage0-payout-statement.csv"
            statement_path.write_bytes(PAYOUT_STATEMENT_BYTES)
            distribution_receipt_path = root / "synthetic-stage0-distribution-receipt.bin"
            distribution_receipt_path.write_bytes(PAYOUT_RECEIPT_BYTES)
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
                distribution_receipt_artifacts={
                    distribution_receipt_sha256: distribution_receipt_path
                },
                distribution_statement_artifacts={statement_sha256: statement_path},
                disbursement_authorization_trust_bundle=source_trust_bundle,
                disbursement_authorization_trust_bundle_sha256=source_trust_bundle_sha256,
                servicing_receipt_trust_bundle=receipt_trust_bundle,
                servicing_receipt_trust_bundle_sha256=receipt_trust_bundle_sha256,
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
        "institutional_acceptance": False,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output", type=Path,
        default=ROOT / "fixtures/synthetic-lifecycle-dossier-stage0-v7.zip",
    )
    parser.add_argument(
        "--receipt-output", type=Path,
        default=ROOT / "fixtures/synthetic-stage0-repayment-receipt.bin",
    )
    parser.add_argument(
        "--distribution-statement-output", type=Path,
        default=ROOT / "fixtures/synthetic-stage0-payout-statement.csv",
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
