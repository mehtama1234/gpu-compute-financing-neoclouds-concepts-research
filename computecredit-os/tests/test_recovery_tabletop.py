import hashlib
import json
import stat
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from pydantic import ValidationError

from apps.api.draws import canonical
from packages.reviewer.recovery_replay_review import sign_record, verify_review
from packages.reviewer.recovery_tabletop import (
    REQUIRED_GATES,
    REPLAY_CUSTODY_GATES,
    REPLAY_CUSTODY_ROLES,
    RecoveryTabletopPacket,
    _evidence_digests,
    main,
    verify,
)


def packet(classification="SYNTHETIC_SCENARIO"):
    participants = [
        {
            "participant_id": "lender-1",
            "role": "lender_incident_lead",
            "authority_evidence": {"reference": "protected://auth/lender", "sha256": "a" * 64},
        },
        {
            "participant_id": "site-1",
            "role": "site_representative",
            "authority_evidence": {"reference": "protected://auth/site", "sha256": "b" * 64},
        },
        {
            "participant_id": "agent-1",
            "role": "collateral_agent",
            "authority_evidence": {"reference": "protected://auth/agent", "sha256": "c" * 64},
        },
        {
            "participant_id": "operator-1",
            "role": "backup_operator",
            "authority_evidence": {"reference": "protected://auth/operator", "sha256": "d" * 64},
        },
        {
            "participant_id": "recorder-1",
            "role": "recorder",
            "authority_evidence": {"reference": "protected://auth/recorder", "sha256": "e" * 64},
        },
    ]
    gate_names = sorted(REQUIRED_GATES)
    receiver_by_gate = {
        "site_access": "site-1",
        "power_continuity": "site-1",
        "custody": "agent-1",
        "notice_and_cure": "lender-1",
        "sale_authority": "agent-1",
        "disposition": "agent-1",
        "cash_posting": "lender-1",
    }
    handoffs = []
    gates = []
    for index, gate in enumerate(gate_names, start=1):
        handoff_id = f"H-{index:03d}"
        evidence = {
            "reference": f"protected://handoff/{handoff_id}",
            "sha256": f"{index:064x}",
        }
        receiver = receiver_by_gate[gate]
        sender = "agent-1" if receiver == "lender-1" else "lender-1"
        handoffs.append(
            {
                "handoff_id": handoff_id,
                "gate": gate,
                "occurred_at": f"2026-12-05T10:{index:02d}:00Z",
                "from_participant": sender,
                "to_participant": receiver,
                "decision": f"Synthetic {gate} handoff rehearsed",
                "acknowledged_at": f"2026-12-05T10:{index:02d}:30Z",
                "acknowledged_by": receiver,
                "evidence": [evidence.copy()],
            }
        )
        gates.append(
            {
                "gate": gate,
                "handoff_id": handoff_id,
                "outcome": "CONFIRMED",
                "accountable_participant": receiver,
                "decided_at": f"2026-12-05T10:{index + 1:02d}:00Z",
                "evidence": [evidence],
                "rationale": "Synthetic scenario only; handoff evidence is shared by reference.",
            }
        )
    return {
        "format": "computecredit-recovery-tabletop/2",
        "evidence_classification": classification,
        "exercise_id": "EXERCISE-001",
        "institution_reference": "LENDER-001",
        "facility_reference": "ref:FACILITY-001",
        "recovery_case_reference": "ref:RECOVERY-CASE-001",
        "servicing_trigger_evidence": {
            "reference": "protected://servicing/trigger",
            "sha256": "4" * 64,
        },
        "sealed_facility_snapshot": {
            "reference": "protected://facility/snapshot",
            "sha256": "5" * 64,
        },
        "affected_collateral": [
            {"reference": "protected://facility/rack-01", "sha256": "6" * 64}
        ],
        "exercise_date": "2026-12-05T10:00:00Z",
        "authorization_evidence": (
            {"reference": "protected://authorization", "sha256": "f" * 64}
            if classification == "PARTNER_AUTHORIZED"
            else None
        ),
        "participants": participants,
        "handoffs": handoffs,
        "gates": gates,
        "findings": [
            {
                "blocker_id": "B-001",
                "description": "Fictional follow-up blocker closed for schema test",
                "owner_participant": "lender-1",
                "due_date": "2026-12-06",
                "status": "CLOSED",
                "closure_evidence": {
                    "reference": "protected://closure/B-001",
                    "sha256": "3" * 64,
                },
                "closed_by": "recorder-1",
            }
        ],
    }


def evidence_artifacts(value, tmp_path):
    files = {}
    custody_paths = {}
    references = []
    for participant in value["participants"]:
        references.append(participant["authority_evidence"])
    if value["authorization_evidence"]:
        references.append(value["authorization_evidence"])
    references.extend(
        [
            value["servicing_trigger_evidence"],
            value["sealed_facility_snapshot"],
            *value["affected_collateral"],
        ]
    )
    for handoff in value["handoffs"]:
        references.extend(handoff["evidence"])
    for gate in value["gates"]:
        references.extend(gate["evidence"])
    for finding in value["findings"]:
        if finding.get("closure_evidence"):
            references.append(finding["closure_evidence"])
    if value.get("replay_custody"):
        custody = value["replay_custody"]
        report = {"status": "SYNTHETIC_ONLY", "scope": "TEST_FIXTURE"}
        report_sha256 = hashlib.sha256(canonical(report)).hexdigest()
        record = {
            "format": "computecredit-recovery-oracle-replay-record/1",
            "input_artifacts": [],
            "replay_report": report,
            "replay_report_sha256": report_sha256,
            "operator_reference": custody["operator_reference"],
            "scope": "TEST_FIXTURE",
            "independent_reproduction": "PENDING",
            "retention_status": "TEST_FIXTURE",
        }
        record["record_sha256"] = hashlib.sha256(canonical(record)).hexdigest()
        record_path = tmp_path / "replay-record.json"
        record_path.write_text(json.dumps(record, sort_keys=True, indent=2) + "\n")
        private_key_path = tmp_path / "reviewer-private.key"
        private_key_path.write_text("12" * 32)
        private_key_path.chmod(0o600)
        private_key = Ed25519PrivateKey.from_private_bytes(bytes.fromhex("12" * 32))
        public_key = private_key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
        key_id = hashlib.sha256(public_key).hexdigest()[:16]
        reviewer_trust = {
            "format": "computecredit-recovery-replay-review-trust/1",
            "keys": [{
                "reviewer_reference": custody["reviewer_reference"],
                "key_id": key_id,
                "public_key_hex": public_key.hex(),
                "status": "active",
            }],
        }
        trust_path = tmp_path / "reviewer-trust.json"
        trust_path.write_text(json.dumps(reviewer_trust, sort_keys=True, indent=2) + "\n")
        review_path = tmp_path / "review-attestation.json"
        sign_record(
            record_path,
            custody["reviewer_reference"],
            private_key_path,
            review_path,
            decision=custody["decision"],
            rationale="Synthetic test attestation.",
        )
        for field, path in (
            ("replay_record", record_path),
            ("offline_review", review_path),
            ("reviewer_trust_bundle", trust_path),
        ):
            custody[field]["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
            custody_paths[field] = path
        custody["record_sha256"] = record["record_sha256"]
        custody["report_sha256"] = report_sha256
        replay_bytes_sha256 = hashlib.sha256(record_path.read_bytes()).hexdigest()
        custody["retention_copy_artifact"]["sha256"] = replay_bytes_sha256
        retained_copy_path = tmp_path / "retained-replay-record.json"
        retained_copy_path.write_bytes(record_path.read_bytes())
        custody_paths["retention_copy_artifact"] = retained_copy_path
        retention_document = json.loads(
            Path("fixtures/synthetic-retention-disposition-review.json").read_text()
        )
        retained_ref = custody["retention_copy_reference"].removeprefix("ref:")
        matching_copy = [
            copy
            for category in retention_document["classes"]
            for copy in category["copies"]
            if copy["inventory_ref"] == retained_ref
        ]
        assert len(matching_copy) == 1
        matching_copy[0]["artifact_sha256"] = replay_bytes_sha256
        retention_path = tmp_path / "retention-manifest.json"
        retention_path.write_text(json.dumps(retention_document, sort_keys=True, indent=2) + "\n")
        custody["retention_manifest"]["sha256"] = hashlib.sha256(
            retention_path.read_bytes()
        ).hexdigest()
        custody_files = {
            "runtime_manifest": Path("fixtures/synthetic-runtime-data-surface-deployment-review.json"),
            "retention_manifest": retention_path,
        }
        for field in (
                "replay_record", "offline_review", "reviewer_trust_bundle",
                "facility_package", "facility_signer_trust_bundle",
                "access_audit_export", "runtime_manifest", "retention_manifest",
                "retention_copy_artifact",
            ):
            item = value["replay_custody"][field]
            references.append(item)
            if field in custody_files:
                item["sha256"] = hashlib.sha256(custody_files[field].read_bytes()).hexdigest()
    for item in references:
        raw = item["reference"].encode()
        digest = hashlib.sha256(raw).hexdigest()
        if value.get("replay_custody") and item in (
            value["replay_custody"]["runtime_manifest"],
            value["replay_custody"]["retention_manifest"],
        ):
            digest = item["sha256"]
        elif value.get("replay_custody") and item in (
            value["replay_custody"]["replay_record"],
            value["replay_custody"]["offline_review"],
            value["replay_custody"]["reviewer_trust_bundle"],
            value["replay_custody"]["retention_copy_artifact"],
        ):
            digest = item["sha256"]
        else:
            item["sha256"] = digest
        if digest not in files:
            path = tmp_path / digest
            custody_field = next((
                field for field in custody_paths
                if value["replay_custody"][field]["sha256"] == digest
            ), None) if value.get("replay_custody") else None
            if custody_field:
                files[digest] = custody_paths[custody_field]
            elif value.get("replay_custody") and digest in {
                value["replay_custody"]["runtime_manifest"]["sha256"],
                value["replay_custody"]["retention_manifest"]["sha256"],
            }:
                fixture = (
                    "fixtures/synthetic-runtime-data-surface-deployment-review.json"
                    if digest == value["replay_custody"]["runtime_manifest"]["sha256"]
                    else str(custody_files["retention_manifest"])
                )
                path.write_bytes(Path(fixture).read_bytes())
                files[digest] = path
            else:
                path.write_bytes(raw)
                files[digest] = path
    return [f"{digest}={path}" for digest, path in files.items()]


def replay_custody_packet(classification="SYNTHETIC_SCENARIO"):
    value = packet(classification)
    value["format"] = "computecredit-recovery-tabletop/3"
    participant_ids = {
        "recovery_replay_operator": "replay-operator-01",
        "independent_replay_reviewer": "replay-reviewer-01",
        "evidence_custodian": "replay-custodian-01",
        "retention_reviewer": "retention-reviewer-01",
    }
    for index, (role, participant_id) in enumerate(participant_ids.items(), start=20):
        value["participants"].append({
            "participant_id": participant_id,
            "role": role,
            "authority_evidence": {
                "reference": f"protected://replay/authority-{role}",
                "sha256": f"{index:064x}",
            },
        })
    transfers = [
        ("replay_intake", "operator-1", participant_ids["recovery_replay_operator"]),
        ("independent_reproduction", participant_ids["recovery_replay_operator"], participant_ids["independent_replay_reviewer"]),
        ("case_registration", participant_ids["independent_replay_reviewer"], participant_ids["evidence_custodian"]),
        ("access_audit", participant_ids["evidence_custodian"], "recorder-1"),
        ("retention_disposition", participant_ids["evidence_custodian"], participant_ids["retention_reviewer"]),
    ]
    for index, (gate_name, sender, receiver) in enumerate(transfers, start=20):
        handoff_id = f"REPLAY-H-{index:03d}"
        evidence = {
            "reference": f"protected://replay/handoff-{index}",
            "sha256": f"{index:064x}",
        }
        value["handoffs"].append({
            "handoff_id": handoff_id,
            "gate": gate_name,
            "occurred_at": f"2026-12-05T11:{index:02d}:00Z",
            "from_participant": sender,
            "to_participant": receiver,
            "decision": f"Synthetic {gate_name} handoff",
            "acknowledged_at": f"2026-12-05T11:{index:02d}:30Z",
            "acknowledged_by": receiver,
            "evidence": [evidence],
        })
        value["gates"].append({
            "gate": gate_name,
            "handoff_id": handoff_id,
            "outcome": "CONFIRMED",
            "accountable_participant": receiver,
            "decided_at": f"2026-12-05T12:{index:02d}:00Z",
            "evidence": [evidence],
            "rationale": "Synthetic replay custody flow only.",
        })
    custody_fields = (
        "replay_record", "offline_review", "reviewer_trust_bundle",
        "facility_package", "facility_signer_trust_bundle",
        "access_audit_export", "runtime_manifest", "retention_manifest",
    )
    value["replay_custody"] = {
        field: {
            "reference": f"protected://replay/{field}",
            "sha256": f"{index:064x}",
        }
        for index, field in enumerate(custody_fields, start=30)
    }
    value["replay_custody"].update({
        "operator_reference": participant_ids["recovery_replay_operator"],
        "reviewer_reference": participant_ids["independent_replay_reviewer"],
        "operator_participant_id": participant_ids["recovery_replay_operator"],
        "reviewer_participant_id": participant_ids["independent_replay_reviewer"],
        "custodian_participant_id": participant_ids["evidence_custodian"],
        "retention_reviewer_participant_id": participant_ids["retention_reviewer"],
        "record_sha256": "a" * 64,
        "report_sha256": "b" * 64,
        "disposition_sha256": "c" * 64,
        "access_request_id": "synthetic-request-001",
        "retention_copy_reference": "ref:synthetic:inventory-application-database-business_decision_records-1",
        "retention_copy_artifact": {
            "reference": "ref:synthetic:inventory-application-database-business_decision_records-1",
            "sha256": value["replay_custody"]["replay_record"]["sha256"],
        },
        "decision": "confirmed",
    })
    for field, fixture in (
        ("runtime_manifest", "synthetic-runtime-data-surface-deployment-review.json"),
        ("retention_manifest", "synthetic-retention-disposition-review.json"),
    ):
        value["replay_custody"][field]["sha256"] = hashlib.sha256(
            Path("fixtures", fixture).read_bytes()
        ).hexdigest()
    return value


def linked_custody_artifacts(value, tmp_path):
    """Build a fully linked synthetic replay, facility case, and audit export."""
    artifacts = evidence_artifacts(value, tmp_path)
    custody = value["replay_custody"]
    value["facility_reference"] = "ref:FACILITY-001"
    value["recovery_case_reference"] = "ref:case-001"
    custody["access_request_id"] = "request-001"
    disposition_core = {
        "command": {"serials": ["SERIAL-001"], "proceeds_cents": 2500},
        "officer": "original-officer",
        "synthetic": True,
        "source_sha256": "a" * 64,
    }
    disposition_sha256 = hashlib.sha256(canonical(disposition_core)).hexdigest()
    disposition = {
        **disposition_core,
        "id": "disposition-001",
        "reference": "REF-001",
    }
    report = {
        "status": "SYNTHETIC_ONLY",
        "recovery_to_cash_trace": {
            "abs_cash_exception_recovery_trace": {
                "deal_id": "FACILITY-001",
                "case_id": "case-001",
                "disposition_id": "disposition-001",
            }
        },
    }
    report_sha256 = hashlib.sha256(canonical(report)).hexdigest()
    record = {
        "format": "computecredit-recovery-oracle-replay-record/1",
        "input_artifacts": [],
        "replay_report": report,
        "replay_report_sha256": report_sha256,
        "operator_reference": custody["operator_reference"],
        "scope": "TEST_FIXTURE",
        "independent_reproduction": "PENDING",
        "retention_status": "TEST_FIXTURE",
    }
    record["record_sha256"] = hashlib.sha256(canonical(record)).hexdigest()
    record_path = tmp_path / "linked-replay-record.json"
    record_path.write_text(json.dumps(record, sort_keys=True, indent=2) + "\n")

    private_key_path = tmp_path / "linked-reviewer-private.key"
    private_key_path.write_text("12" * 32)
    private_key_path.chmod(0o600)
    key = Ed25519PrivateKey.from_private_bytes(bytes.fromhex("12" * 32))
    public_key = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    trust_bundle = {
        "format": "computecredit-recovery-replay-review-trust/1",
        "keys": [{
            "reviewer_reference": custody["reviewer_reference"],
            "key_id": hashlib.sha256(public_key).hexdigest()[:16],
            "public_key_hex": public_key.hex(),
            "status": "active",
        }],
    }
    reviewer_trust_path = tmp_path / "linked-reviewer-trust.json"
    reviewer_trust_path.write_text(json.dumps(trust_bundle, sort_keys=True, indent=2) + "\n")
    offline_review_path = tmp_path / "linked-offline-review.json"
    sign_record(
        record_path,
        custody["reviewer_reference"],
        private_key_path,
        offline_review_path,
        decision=custody["decision"],
        rationale="Synthetic facility/access linkage test.",
    )
    for field, path in (
        ("replay_record", record_path),
        ("offline_review", offline_review_path),
        ("reviewer_trust_bundle", reviewer_trust_path),
    ):
        old_digest = custody[field]["sha256"]
        custody[field]["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        artifacts = [arg for arg in artifacts if arg.partition("=")[0] != old_digest]
        artifacts.append(f"{custody[field]['sha256']}={path}")
    custody["record_sha256"] = record["record_sha256"]
    custody["report_sha256"] = report_sha256
    custody["disposition_sha256"] = disposition_sha256

    retained_digest = hashlib.sha256(record_path.read_bytes()).hexdigest()
    old_retained_digest = custody["retention_copy_artifact"]["sha256"]
    custody["retention_copy_artifact"]["sha256"] = retained_digest
    retained_path = tmp_path / "retained-replay-record.json"
    retained_path.write_bytes(record_path.read_bytes())
    artifacts = [arg for arg in artifacts if arg.partition("=")[0] not in {old_retained_digest, retained_digest}]
    artifacts.append(f"{retained_digest}={retained_path}")

    access_audit = {
        "resource_link": {
            "request_id": custody["access_request_id"],
            "workspace_id": "workspace-001",
            "principal": custody["reviewer_reference"],
            "action": "record_replay_review",
            "resource_type": "recovery_case",
            "resource_id": "case-001",
            "occurred_at": "2026-12-07T10:00:01+00:00",
        },
        "attempt": {
            "request_id": custody["access_request_id"],
            "workspace_id": "workspace-001",
            "principal": custody["reviewer_reference"],
            "method": "POST",
            "resource": "/api/v1/recovery/{key}/replay-review",
            "decision": "ALLOW",
            "policy_version": "workspace-access/1",
            "occurred_at": "2026-12-07T10:00:00+00:00",
        },
        "outcome": {
            "request_id": custody["access_request_id"],
            "workspace_id": "workspace-001",
            "principal": custody["reviewer_reference"],
            "method": "POST",
            "resource": "/api/v1/recovery/{key}/replay-review",
            "decision": "ALLOW",
            "response_status": 201,
            "policy_version": "workspace-access/1",
            "occurred_at": "2026-12-07T10:00:02+00:00",
        },
    }
    replay_review = {
        "status": "OFFLINE_REPLAY_REVIEW_REGISTERED",
        "evidence_classification": "SYNTHETIC_SCENARIO",
        "case_id": "case-001",
        "deal_id": "FACILITY-001",
        "disposition_id": "disposition-001",
        "disposition_sha256": disposition_sha256,
        "replay_record_sha256": custody["record_sha256"],
        "replay_report_sha256": custody["report_sha256"],
        "review_attestation_sha256": custody["offline_review"]["sha256"],
        "reviewer_trust_bundle_sha256": custody["reviewer_trust_bundle"]["sha256"],
        "operator_reference": custody["operator_reference"],
        "reviewer_reference": custody["reviewer_reference"],
        "verified_by": custody["reviewer_reference"],
        "decision": custody["decision"],
        "rationale": "Synthetic test record.",
        "offline_signature_status": "CALLER_SUPPLIED_DIGEST; API_DID_NOT_REVERIFY_OFFLINE_ATTESTATION",
        "scope": "TEST_FIXTURE",
    }
    case = {
        "case_id": "case-001",
        "deal_id": "FACILITY-001",
        "disposition": disposition,
        "history": [{
            "action": "offline recovery replay review registered",
            "access_request_id": custody["access_request_id"],
            "replay_review": replay_review,
            "access_audit": access_audit,
        }],
    }
    facility_record = {
        "format": "computecredit-facility/1",
        "workspace_id": "workspace-001",
        "facility": {"id": "FACILITY-001", "name": "Synthetic Facility"},
        "recovery": [case],
    }
    facility_package = {
        "record": facility_record,
        "sha256": hashlib.sha256(canonical(facility_record)).hexdigest(),
    }
    signer_trust_path = tmp_path / "facility-signer-trust.json"
    signer_trust_path.write_text(json.dumps({"keys": []}, sort_keys=True) + "\n")
    facility_path = tmp_path / "facility-package.json"
    facility_path.write_text(json.dumps(facility_package, sort_keys=True, indent=2) + "\n")
    audit_path = tmp_path / "access-audit.json"
    audit_path.write_text(json.dumps(access_audit, sort_keys=True, indent=2) + "\n")
    for field, path in (
        ("facility_package", facility_path),
        ("facility_signer_trust_bundle", signer_trust_path),
        ("access_audit_export", audit_path),
    ):
        old_digest = custody[field]["sha256"]
        custody[field]["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        artifacts = [arg for arg in artifacts if arg.partition("=")[0] != old_digest]
        artifacts.append(f"{custody[field]['sha256']}={path}")
    return value, artifacts, audit_path


def test_synthetic_tabletop_never_reports_institutional_acceptance():
    report = verify(packet())
    assert report["status"] == "SYNTHETIC_ONLY"
    assert report["structure_valid"] is True
    assert report["institutional_authority_verified"] is False
    assert report["institutional_acceptance"] is False


def test_tabletop_cli_writes_reproducible_no_overwrite_record(tmp_path, capsys):
    packet_path = tmp_path / "packet.json"
    value = packet()
    evidence_path = tmp_path / "synthetic-trigger.bin"
    evidence_path.write_bytes(b"synthetic trigger evidence")
    evidence_sha256 = hashlib.sha256(evidence_path.read_bytes()).hexdigest()
    value["servicing_trigger_evidence"]["sha256"] = evidence_sha256
    packet_path.write_text(json.dumps(value, sort_keys=True, indent=2) + "\n")
    record_path = tmp_path / "tabletop-replay.json"
    assert main([
        str(packet_path), "--report-output", str(record_path),
        "--operator-reference", "operator-synthetic",
        "--evidence-artifact", f"{evidence_sha256}={evidence_path}",
    ]) == 0
    first = json.loads(capsys.readouterr().out)
    record = json.loads(record_path.read_text())
    assert record["format"] == "computecredit-recovery-tabletop-replay-record/1"
    assert record["packet_sha256"] == hashlib.sha256(packet_path.read_bytes()).hexdigest()
    assert record["replay_report_sha256"] == hashlib.sha256(canonical(record["replay_report"])).hexdigest()
    assert record["operator_reference"] == "operator-synthetic"
    assert record["input_artifacts"] == [{
        "role": "packet.servicing_trigger_evidence",
        "reference": value["servicing_trigger_evidence"]["reference"],
        "sha256": evidence_sha256,
    }]
    assert "INSTITUTIONAL ACCEPTANCE" in record["scope"]
    assert stat.S_IMODE(record_path.stat().st_mode) == 0o600
    reviewer_key = Ed25519PrivateKey.from_private_bytes(bytes.fromhex("34" * 32))
    reviewer_key_path = tmp_path / "tabletop-reviewer.key"
    reviewer_key_path.write_text("34" * 32)
    reviewer_key_path.chmod(0o600)
    public_key = reviewer_key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    key_id = hashlib.sha256(public_key).hexdigest()[:16]
    reviewer_trust = {
        "format": "computecredit-recovery-replay-review-trust/1",
        "keys": [{
            "reviewer_reference": "reviewer-synthetic",
            "key_id": key_id,
            "public_key_hex": public_key.hex(),
            "status": "active",
        }],
    }
    trust_path = tmp_path / "tabletop-reviewer-trust.json"
    trust_path.write_text(json.dumps(reviewer_trust, sort_keys=True, indent=2) + "\n")
    attestation_path = tmp_path / "tabletop-review.json"
    sign_record(
        record_path, "reviewer-synthetic", reviewer_key_path, attestation_path,
        decision="confirmed", rationale="Synthetic tabletop replay reviewed.",
    )
    review_result = verify_review(
        record_path, attestation_path, trust_path,
        hashlib.sha256(trust_path.read_bytes()).hexdigest(),
    )
    assert review_result["verified"] is True
    assert review_result["record_sha256"] == record["record_sha256"]
    assert main([
        str(packet_path), "--report-output", str(record_path),
        "--operator-reference", "operator-synthetic",
        "--evidence-artifact", f"{evidence_sha256}={evidence_path}",
    ]) == 1
    assert "could not write tabletop replay record" in capsys.readouterr().err
    assert main([
        str(packet_path), "--report-output", str(tmp_path / "reproduced.json"),
        "--operator-reference", "independent-synthetic",
        "--expect-report-sha256", record["replay_report_sha256"],
        "--evidence-artifact", f"{evidence_sha256}={evidence_path}",
    ]) == 0
    second = json.loads(capsys.readouterr().out)
    assert second["replay_record"]["replay_report_sha256"] == record["replay_report_sha256"]
    assert main([
        str(packet_path), "--verify-record", str(record_path),
        "--evidence-artifact", f"{evidence_sha256}={evidence_path}",
    ]) == 0
    verified = json.loads(capsys.readouterr().out)
    assert verified["status"] == "TABLETOP_REPLAY_RECORD_REPRODUCED"
    assert verified["input_artifact_count"] == 1
    assert verified["institutional_acceptance"] is False
    assert main([str(packet_path), "--verify-record", str(record_path)]) == 2
    assert "input bytes do not match" in capsys.readouterr().err
    record["operator_reference"] = "tampered-operator"
    record_path.write_text(json.dumps(record, sort_keys=True, indent=2) + "\n")
    assert main([
        str(packet_path), "--verify-record", str(record_path),
        "--evidence-artifact", f"{evidence_sha256}={evidence_path}",
    ]) == 2
    assert "record digest is invalid" in capsys.readouterr().err


def test_checked_in_rehearsal_fixture_remains_synthetic():
    fixture = json.loads(
        Path("fixtures/synthetic-recovery-tabletop.json").read_text(
            encoding="utf-8"
        )
    )
    report = verify(fixture)
    assert report["status"] == "SYNTHETIC_ONLY"
    assert report["evidence_classification"] == "SYNTHETIC_SCENARIO"
    assert report["institutional_acceptance"] is False
    assert report["open_blockers"] == ["SYNTHETIC-BLOCKER-001"]
    assert report["confirmed_gate_count"] == 0
    assert report["incomplete_gates"] == sorted(REQUIRED_GATES)


def test_legacy_v1_packet_remains_readable_but_unbound():
    fixture = json.loads(
        Path("fixtures/synthetic-recovery-tabletop.json").read_text(
            encoding="utf-8"
        )
    )
    fixture["format"] = "computecredit-recovery-tabletop/1"
    for handoff in fixture["handoffs"]:
        handoff.pop("gate", None)
    for gate in fixture["gates"]:
        gate.pop("handoff_id", None)
    report = verify(fixture)
    assert report["format"] == "computecredit-recovery-tabletop/1"
    assert report["timed_handoff_gate_binding"] == "LEGACY_UNBOUND"
    assert report["status"] == "SYNTHETIC_ONLY"


def test_authorized_packet_is_only_ready_for_human_review(tmp_path):
    value = packet("PARTNER_AUTHORIZED")
    artifacts = evidence_artifacts(value, tmp_path)
    report = verify(value, artifacts)
    assert report["status"] == "READY_FOR_HUMAN_REVIEW"
    assert report["institutional_acceptance"] is False
    assert report["evidence_artifacts_missing"] == 0
    assert report["evidence_artifacts_verified"] == len(_evidence_digests(RecoveryTabletopPacket.model_validate(value)))
    assert report["handoff_count"] == len(REQUIRED_GATES)
    assert all(item["seconds"] == 30 for item in report["handoff_elapsed_seconds"])


def test_v3_tabletop_binds_replay_review_access_and_retention_roles(tmp_path):
    synthetic = replay_custody_packet()
    report = verify(synthetic)
    assert report["format"] == "computecredit-recovery-tabletop/3"
    assert report["required_gate_count"] == len(REQUIRED_GATES | REPLAY_CUSTODY_GATES)
    assert report["replay_custody_status"] == "REPLAY_CUSTODY_BYTES_INCOMPLETE"
    assert report["status"] == "SYNTHETIC_ONLY"
    assert report["institutional_acceptance"] is False

    partner_packet = replay_custody_packet("PARTNER_AUTHORIZED")
    artifacts = evidence_artifacts(partner_packet, tmp_path)
    ready_for_review = verify(partner_packet, artifacts)
    assert ready_for_review["status"] == "INCOMPLETE"
    assert ready_for_review["replay_custody_status"].startswith(
        "REPLAY_CUSTODY_BYTES_MATCHED"
    )
    assert ready_for_review["replay_record_review_verification"]["status"] == (
        "REPLAY_RECORD_AND_REVIEW_SIGNATURE_VERIFIED"
    )
    assert ready_for_review["facility_access_verification"]["status"] == (
        "FACILITY_ACCESS_LINK_INVALID"
    )
    assert ready_for_review["replay_custody_link_status"] == "RUNTIME_RETENTION_AND_COPY_REFERENCE_MATCHED"
    assert ready_for_review["runtime_retention_reconciliation"]["status"] == "BUNDLE_RECONCILED_OPEN"
    assert ready_for_review["institutional_acceptance"] is False
    incomplete = verify(partner_packet, artifacts[:-1])
    assert incomplete["status"] == "INCOMPLETE"
    assert incomplete["replay_custody_status"] == "REPLAY_CUSTODY_BYTES_INCOMPLETE"


def test_v3_tabletop_rejects_unreconciled_retention_copy_reference(tmp_path):
    partner_packet = replay_custody_packet("PARTNER_AUTHORIZED")
    artifacts = evidence_artifacts(partner_packet, tmp_path)
    partner_packet["replay_custody"]["retention_copy_reference"] = "ref:missing-copy"
    partner_packet["replay_custody"]["retention_copy_artifact"]["reference"] = "ref:missing-copy"
    report = verify(partner_packet, artifacts)
    assert report["replay_custody_status"].startswith("REPLAY_CUSTODY_BYTES_MATCHED")
    assert report["replay_custody_link_status"] == "RUNTIME_RETENTION_LINK_INVALID"
    assert report["status"] == "INCOMPLETE"


def test_v3_tabletop_rejects_retention_inventory_digest_mismatch(tmp_path):
    value = replay_custody_packet("PARTNER_AUTHORIZED")
    artifacts = evidence_artifacts(value, tmp_path)
    custody = value["replay_custody"]
    old_digest = custody["retention_manifest"]["sha256"]
    manifest_path = next(
        Path(item.partition("=")[2])
        for item in artifacts
        if item.partition("=")[0] == old_digest
    )
    manifest = json.loads(manifest_path.read_text())
    retained_ref = custody["retention_copy_reference"].removeprefix("ref:")
    matching = [
        copy
        for category in manifest["classes"]
        for copy in category["copies"]
        if copy["inventory_ref"] == retained_ref
    ]
    assert len(matching) == 1
    matching[0]["artifact_sha256"] = "f" * 64
    manifest_path.write_text(json.dumps(manifest, sort_keys=True, indent=2) + "\n")
    new_digest = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
    custody["retention_manifest"]["sha256"] = new_digest
    artifacts = [item for item in artifacts if item.partition("=")[0] != old_digest]
    artifacts.append(f"{new_digest}={manifest_path}")

    report = verify(value, artifacts)
    assert report["replay_custody_link_status"] == "RUNTIME_RETENTION_LINK_INVALID"
    assert report["status"] == "INCOMPLETE"


def test_v3_tabletop_rejects_tampered_reviewer_signature_after_digest_update(tmp_path):
    value = replay_custody_packet("PARTNER_AUTHORIZED")
    artifacts = evidence_artifacts(value, tmp_path)
    review_ref = value["replay_custody"]["offline_review"]
    review_path = next(
        Path(arg.partition("=")[2])
        for arg in artifacts
        if arg.partition("=")[0] == review_ref["sha256"]
    )
    review = json.loads(review_path.read_text())
    review["signature_hex"] = "0" * 128
    review_path.write_text(json.dumps(review, sort_keys=True, indent=2) + "\n")
    old_digest = review_ref["sha256"]
    new_digest = hashlib.sha256(review_path.read_bytes()).hexdigest()
    review_ref["sha256"] = new_digest
    artifacts = [arg for arg in artifacts if arg.partition("=")[0] != old_digest]
    artifacts.append(f"{new_digest}={review_path}")

    report = verify(value, artifacts)
    assert report["replay_custody_status"].startswith("REPLAY_CUSTODY_BYTES_MATCHED")
    assert report["replay_record_review_verification"]["status"] == (
        "REPLAY_RECORD_OR_REVIEW_INVALID"
    )
    assert report["status"] == "INCOMPLETE"


def test_v3_tabletop_joins_signed_replay_to_facility_disposition_and_access_audit(
    tmp_path, monkeypatch
):
    import importlib

    facility_verifier = importlib.import_module("packages.reviewer.verify")
    monkeypatch.setattr(
        facility_verifier,
        "verify",
        lambda *args, **kwargs: {
            "record_integrity_status": "DIGEST_AND_REPLAY_VERIFIED"
        },
    )
    value, artifacts, _audit_path = linked_custody_artifacts(
        replay_custody_packet("PARTNER_AUTHORIZED"), tmp_path
    )
    report = verify(value, artifacts)
    assert report["facility_access_verification"]["status"] == (
        "FACILITY_DISPOSITION_AND_ACCESS_AUDIT_LINK_VERIFIED"
    )
    assert report["facility_access_verification"]["disposition_sha256"] == (
        value["replay_custody"]["disposition_sha256"]
    )
    assert report["facility_access_verification"]["institutional_acceptance"] is False
    assert report["replay_custody_status"] == "REPLAY_CUSTODY_BYTES_MATCHED"


def test_v3_tabletop_rejects_access_audit_bytes_that_differ_from_facility_export(
    tmp_path, monkeypatch
):
    import importlib

    facility_verifier = importlib.import_module("packages.reviewer.verify")
    monkeypatch.setattr(
        facility_verifier,
        "verify",
        lambda *args, **kwargs: {
            "record_integrity_status": "DIGEST_AND_REPLAY_VERIFIED"
        },
    )
    value, artifacts, audit_path = linked_custody_artifacts(
        replay_custody_packet("PARTNER_AUTHORIZED"), tmp_path
    )
    audit = json.loads(audit_path.read_text())
    audit["outcome"]["principal"] = "other-reviewer"
    audit_path.write_text(json.dumps(audit, sort_keys=True, indent=2) + "\n")
    custody = value["replay_custody"]
    old_digest = custody["access_audit_export"]["sha256"]
    new_digest = hashlib.sha256(audit_path.read_bytes()).hexdigest()
    custody["access_audit_export"]["sha256"] = new_digest
    artifacts = [arg for arg in artifacts if arg.partition("=")[0] != old_digest]
    artifacts.append(f"{new_digest}={audit_path}")

    report = verify(value, artifacts)
    assert report["facility_access_verification"]["status"] == (
        "FACILITY_ACCESS_LINK_INVALID"
    )
    assert report["status"] == "INCOMPLETE"


def _upgrade_to_api_custody_v4(value, tmp_path):
    """Add deterministic synthetic API claim, signer trust, and request-audit bytes."""
    custody = value["replay_custody"]
    value["format"] = "computecredit-recovery-tabletop/4"
    reviewer = custody["reviewer_reference"]
    keys = []
    private_keys = {}
    for index, role in enumerate(("credit_officer", "collateral_agent", "trustee"), start=1):
        key = Ed25519PrivateKey.from_private_bytes(bytes([index + 30]) * 32)
        public = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
        key_id = hashlib.sha256(public).hexdigest()[:16]
        keys.append({
            "role": role,
            "algorithm": "Ed25519",
            "key_id": key_id,
            "public_key_hex": public.hex(),
            "status": "active",
        })
        private_keys[role] = (key, public, key_id)
    trust = {"format": "computecredit-signing-trust-bundle/1", "keys": keys}
    trust_path = tmp_path / "api-signer-trust.json"
    trust_path.write_text(json.dumps(trust, sort_keys=True, indent=2) + "\n")
    custody["api_signer_trust_bundle"] = {
        "reference": "protected://replay/api-signer-trust",
        "sha256": hashlib.sha256(trust_path.read_bytes()).hexdigest(),
    }
    custody["api_access_request_id"] = "tabletop-registration-request-001"
    claim = {
        "status": "OFFLINE_TABLETOP_REVIEW_REGISTERED",
        "replay_record_sha256": custody["record_sha256"],
        "replay_report_sha256": custody["report_sha256"],
        "review_attestation_sha256": custody["offline_review"]["sha256"],
        "reviewer_trust_bundle_sha256": custody["reviewer_trust_bundle"]["sha256"],
        "operator_reference": custody["operator_reference"],
        "reviewer_reference": reviewer,
        "verified_by": reviewer,
        "decision": custody["decision"],
        "rationale": "Synthetic tabletop API registration claim.",
        "access_request_id": custody["api_access_request_id"],
        "offline_signature_status": "CALLER_SUPPLIED_DIGEST; OFFLINE REVIEWER SIGNATURE NOT VERIFIED BY API",
        "scope": "SYNTHETIC TEST CLAIM",
        "review_version": 2,
        "workspace_id": "workspace-001",
        "reviewer_role": "officer",
    }
    statement_sha256 = hashlib.sha256(canonical(claim)).hexdigest()
    claim["statement_sha256"] = statement_sha256
    key, public, key_id = private_keys["credit_officer"]
    subject_hash = hashlib.sha256(reviewer.encode()).hexdigest()
    claim["review_attestation"] = {
        "algorithm": "Ed25519",
        "key_id": key_id,
        "public_key_hex": public.hex(),
        "signer_role": "credit_officer",
        "signed_digest": statement_sha256,
        "signer_subject_hash": subject_hash,
        "signature_hex": key.sign(
            f"credit_officer:{statement_sha256}:{subject_hash}".encode()
        ).hex(),
    }
    claim_path = tmp_path / "api-registration-claim.json"
    claim_path.write_text(json.dumps(claim, sort_keys=True, indent=2) + "\n")
    custody["api_registration_claim"] = {
        "reference": "protected://replay/api-registration-claim",
        "sha256": hashlib.sha256(claim_path.read_bytes()).hexdigest(),
    }
    api_audit = {
        "records": [{
            "request_id": custody["api_access_request_id"],
            "principal": reviewer,
            "workspace_id": "workspace-001",
            "method": "POST",
            "resource": "/api/v1/recovery/tabletop-replay-reviews",
            "decision": "ALLOW",
            "attempted_at": "2026-12-07T10:00:00Z",
            "response_status": 201,
            "outcome_decision": "ALLOW",
            "completed_at": "2026-12-07T10:00:03Z",
            "outcome_trace": {
                "principal": reviewer,
                "workspace_id": "workspace-001",
                "method": "POST",
                "resource": "/api/v1/recovery/tabletop-replay-reviews",
            },
            "resource_links": [{
                "workspace_id": "workspace-001",
                "action": "review_recovery_tabletop",
                "resource_type": "recovery_tabletop_replay_record",
                "resource_id": f"{custody['record_sha256']}:{custody['offline_review']['sha256']}",
                "principal": reviewer,
                "occurred_at": "2026-12-07T10:00:01Z",
            }],
        }],
    }
    api_audit_path = tmp_path / "api-registration-audit.json"
    api_audit_path.write_text(json.dumps(api_audit, sort_keys=True, indent=2) + "\n")
    custody["api_access_audit_export"] = {
        "reference": "protected://replay/api-registration-audit",
        "sha256": hashlib.sha256(api_audit_path.read_bytes()).hexdigest(),
    }
    artifacts = [claim_path, trust_path, api_audit_path]
    return [f"{hashlib.sha256(path.read_bytes()).hexdigest()}={path}" for path in artifacts]


def test_v4_tabletop_verifies_signed_api_registration_and_audit_binding(tmp_path, monkeypatch):
    import importlib

    facility_verifier = importlib.import_module("packages.reviewer.verify")
    monkeypatch.setattr(
        facility_verifier,
        "verify",
        lambda *args, **kwargs: {"record_integrity_status": "DIGEST_AND_REPLAY_VERIFIED"},
    )
    value, artifacts, _audit_path = linked_custody_artifacts(
        replay_custody_packet("PARTNER_AUTHORIZED"), tmp_path
    )
    artifacts.extend(_upgrade_to_api_custody_v4(value, tmp_path))
    report = verify(value, artifacts)
    assert report["format"] == "computecredit-recovery-tabletop/4"
    assert report["api_registration_verification"]["status"] == (
        "API_REGISTRATION_SIGNATURE_AND_AUDIT_LINK_VERIFIED"
    )
    assert report["institutional_acceptance"] is False


def test_v4_tabletop_rejects_tampered_api_registration_claim(tmp_path, monkeypatch):
    import importlib

    facility_verifier = importlib.import_module("packages.reviewer.verify")
    monkeypatch.setattr(
        facility_verifier,
        "verify",
        lambda *args, **kwargs: {"record_integrity_status": "DIGEST_AND_REPLAY_VERIFIED"},
    )
    value, artifacts, _audit_path = linked_custody_artifacts(
        replay_custody_packet("PARTNER_AUTHORIZED"), tmp_path
    )
    artifacts.extend(_upgrade_to_api_custody_v4(value, tmp_path))
    claim_ref = value["replay_custody"]["api_registration_claim"]
    claim_path = next(
        Path(item.partition("=")[2]) for item in artifacts
        if item.partition("=")[0] == claim_ref["sha256"]
    )
    claim = json.loads(claim_path.read_text())
    claim["decision"] = "disputed"
    claim_path.write_text(json.dumps(claim, sort_keys=True, indent=2) + "\n")
    old_digest = claim_ref["sha256"]
    claim_ref["sha256"] = hashlib.sha256(claim_path.read_bytes()).hexdigest()
    artifacts = [item for item in artifacts if item.partition("=")[0] != old_digest]
    artifacts.append(f"{claim_ref['sha256']}={claim_path}")
    report = verify(value, artifacts)
    assert report["api_registration_verification"]["status"] == "API_REGISTRATION_LINK_INVALID"
    assert report["status"] == "INCOMPLETE"


def test_v4_tabletop_rejects_api_registration_audit_for_another_record(tmp_path, monkeypatch):
    import importlib

    facility_verifier = importlib.import_module("packages.reviewer.verify")
    monkeypatch.setattr(
        facility_verifier,
        "verify",
        lambda *args, **kwargs: {"record_integrity_status": "DIGEST_AND_REPLAY_VERIFIED"},
    )
    value, artifacts, _audit_path = linked_custody_artifacts(
        replay_custody_packet("PARTNER_AUTHORIZED"), tmp_path
    )
    artifacts.extend(_upgrade_to_api_custody_v4(value, tmp_path))
    audit_ref = value["replay_custody"]["api_access_audit_export"]
    audit_path = next(
        Path(item.partition("=")[2]) for item in artifacts
        if item.partition("=")[0] == audit_ref["sha256"]
    )
    audit = json.loads(audit_path.read_text())
    audit["records"][0]["resource_links"][0]["resource_id"] = "f" * 64
    audit_path.write_text(json.dumps(audit, sort_keys=True, indent=2) + "\n")
    old_digest = audit_ref["sha256"]
    audit_ref["sha256"] = hashlib.sha256(audit_path.read_bytes()).hexdigest()
    artifacts = [item for item in artifacts if item.partition("=")[0] != old_digest]
    artifacts.append(f"{audit_ref['sha256']}={audit_path}")
    report = verify(value, artifacts)
    assert report["api_registration_verification"]["status"] == "API_REGISTRATION_LINK_INVALID"
    assert report["status"] == "INCOMPLETE"


def test_v3_tabletop_requires_separate_replay_custody_roles():
    value = replay_custody_packet()
    value["replay_custody"]["reviewer_participant_id"] = value["replay_custody"]["operator_participant_id"]
    with pytest.raises(ValidationError, match="must be distinct participants"):
        RecoveryTabletopPacket.model_validate(value)
    missing_roles = replay_custody_packet()
    missing_roles["participants"] = [
        row for row in missing_roles["participants"]
        if row["role"] != "retention_reviewer"
    ]
    with pytest.raises(ValidationError, match="required exercise roles are missing"):
        RecoveryTabletopPacket.model_validate(missing_roles)


def test_open_blocker_and_unconfirmed_gate_keep_packet_incomplete():
    value = packet("PARTNER_AUTHORIZED")
    value["findings"][0]["status"] = "OPEN"
    value["findings"][0].pop("closure_evidence")
    value["findings"][0].pop("closed_by")
    value["gates"][0]["outcome"] = "BLOCKED"
    value["gates"][0]["blocker_id"] = "B-001"
    report = verify(value)
    assert report["status"] == "INCOMPLETE"
    assert report["open_blockers"] == ["B-001"]
    assert report["incomplete_gates"] == [value["gates"][0]["gate"]]


@pytest.mark.parametrize(
    "mutate",
    [
        lambda value: value["participants"].pop(),
        lambda value: value["handoffs"][0].update(acknowledged_by="operator-1"),
        lambda value: value["handoffs"][0].update(acknowledged_at="2026-12-05T09:59:00Z"),
        lambda value: value["gates"][0].update(evidence=[]),
        lambda value: value["gates"][0].update(accountable_participant="missing"),
        lambda value: value["findings"][0].update(closed_by="lender-1"),
        lambda value: value.update(authorization_evidence=None),
    ],
)
def test_malformed_authority_handoff_gate_or_closure_is_rejected(mutate):
    value = packet("PARTNER_AUTHORIZED")
    mutate(value)
    with pytest.raises(ValidationError):
        verify(value)


def test_unknown_blocker_reference_is_rejected():
    value = packet("PARTNER_AUTHORIZED")
    next(g for g in value["gates"] if g["gate"] == "site_access").update(
        outcome="BLOCKED", blocker_id="UNKNOWN", evidence=[]
    )
    with pytest.raises(ValidationError, match="unknown blocker"):
        verify(value)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda value: value["gates"][0].update(handoff_id="UNKNOWN"),
        lambda value: value["handoffs"][0].update(gate="site_access"),
        lambda value: value["gates"][0]["evidence"][0].update(sha256="f" * 64),
        lambda value: value["gates"][0].update(accountable_participant="operator-1"),
    ],
)
def test_tested_gate_must_bind_matching_handoff_evidence_and_participant(mutate):
    value = packet("PARTNER_AUTHORIZED")
    mutate(value)
    with pytest.raises(ValidationError):
        verify(value)


@pytest.mark.parametrize("reference", ["/tmp/protected.pdf", "protected://../secret"])
def test_evidence_reference_cannot_be_a_local_path(reference):
    value = packet()
    value["participants"][0]["authority_evidence"]["reference"] = reference
    with pytest.raises(ValidationError, match="evidence reference"):
        verify(value)


def test_partner_packet_requires_all_referenced_bytes(tmp_path):
    value = packet("PARTNER_AUTHORIZED")
    artifacts = evidence_artifacts(value, tmp_path)
    report = verify(value, artifacts[:-1])
    assert report["status"] == "INCOMPLETE"
    assert report["evidence_artifacts_missing"] == 1

    bad = artifacts[0].split("=", 1)
    wrong = tmp_path / "wrong-evidence"
    wrong.write_bytes(b"not the referenced evidence")
    with pytest.raises(ValueError, match="digest mismatch"):
        verify(value, [bad[0] + "=" + str(wrong)])


def test_published_schema_matches_packet_model():
    schema = json.loads(
        Path("contracts/recovery-tabletop.schema.json").read_text(encoding="utf-8")
    )
    model_schema = RecoveryTabletopPacket.model_json_schema()
    for key, value in model_schema.items():
        if key != "title":
            assert schema[key] == value
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert set(schema["allOf"][0]["if"]["properties"]["format"]["enum"]) == {
        "computecredit-recovery-tabletop/2",
        "computecredit-recovery-tabletop/3",
        "computecredit-recovery-tabletop/4",
    }
    assert set(schema["allOf"][1]["if"]["properties"]["format"]["enum"]) == {
        "computecredit-recovery-tabletop/3",
        "computecredit-recovery-tabletop/4",
    }
    assert schema["allOf"][2]["if"]["properties"]["format"]["const"] == (
        "computecredit-recovery-tabletop/4"
    )


def test_cli_returns_nonzero_for_an_incomplete_partner_tabletop(tmp_path, capsys):
    value = packet("PARTNER_AUTHORIZED")
    value["findings"][0]["status"] = "OPEN"
    value["findings"][0].pop("closure_evidence")
    value["findings"][0].pop("closed_by")
    path = tmp_path / "tabletop.json"
    path.write_text(json.dumps(value), encoding="utf-8")

    assert main([str(path)]) == 1
    assert json.loads(capsys.readouterr().out)["status"] == "INCOMPLETE"
