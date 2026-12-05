import hashlib
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from packages.reviewer.recovery_tabletop import (
    REQUIRED_GATES,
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
    for item in references:
        raw = item["reference"].encode()
        digest = hashlib.sha256(raw).hexdigest()
        item["sha256"] = digest
        if digest not in files:
            path = tmp_path / digest
            path.write_bytes(raw)
            files[digest] = path
    return [f"{digest}={path}" for digest, path in files.items()]


def test_synthetic_tabletop_never_reports_institutional_acceptance():
    report = verify(packet())
    assert report["status"] == "SYNTHETIC_ONLY"
    assert report["structure_valid"] is True
    assert report["institutional_authority_verified"] is False
    assert report["institutional_acceptance"] is False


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
    assert schema["allOf"][0]["if"]["properties"]["format"]["const"] == (
        "computecredit-recovery-tabletop/2"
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
