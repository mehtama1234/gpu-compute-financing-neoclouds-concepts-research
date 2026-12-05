import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from packages.reviewer.recovery_tabletop import (
    REQUIRED_GATES,
    RecoveryTabletopPacket,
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
    return {
        "format": "computecredit-recovery-tabletop/1",
        "evidence_classification": classification,
        "exercise_id": "EXERCISE-001",
        "institution_reference": "LENDER-001",
        "exercise_date": "2026-12-05T10:00:00Z",
        "authorization_evidence": (
            {"reference": "protected://authorization", "sha256": "f" * 64}
            if classification == "PARTNER_AUTHORIZED"
            else None
        ),
        "participants": participants,
        "handoffs": [
            {
                "handoff_id": "H-001",
                "occurred_at": "2026-12-05T10:01:00Z",
                "from_participant": "lender-1",
                "to_participant": "site-1",
                "decision": "Site access conditions reviewed",
                "acknowledged_at": "2026-12-05T10:02:00Z",
                "acknowledged_by": "site-1",
                "evidence": [
                    {"reference": "protected://handoff/H-001", "sha256": "1" * 64}
                ],
            }
        ],
        "gates": [
            {
                "gate": gate,
                "outcome": "CONFIRMED",
                "evidence": [
                    {"reference": f"protected://gate/{gate}", "sha256": "2" * 64}
                ],
                "rationale": "Reviewed in the exercise",
            }
            for gate in sorted(REQUIRED_GATES)
        ],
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


def test_synthetic_tabletop_never_reports_institutional_acceptance():
    report = verify(packet())
    assert report["status"] == "SYNTHETIC_ONLY"
    assert report["structure_valid"] is True
    assert report["institutional_authority_verified"] is False
    assert report["institutional_acceptance"] is False


def test_authorized_packet_is_only_ready_for_human_review():
    report = verify(packet("PARTNER_AUTHORIZED"))
    assert report["status"] == "READY_FOR_HUMAN_REVIEW"
    assert report["institutional_acceptance"] is False


def test_open_blocker_and_unconfirmed_gate_keep_packet_incomplete():
    value = packet("PARTNER_AUTHORIZED")
    value["findings"][0]["status"] = "OPEN"
    value["findings"][0].pop("closure_evidence")
    value["findings"][0].pop("closed_by")
    value["gates"][0]["outcome"] = "BLOCKED"
    value["gates"][0]["blocker_id"] = "B-001"
    value["gates"][0]["evidence"] = []
    report = verify(value)
    assert report["status"] == "INCOMPLETE"
    assert report["open_blockers"] == ["B-001"]
    assert report["incomplete_gates"] == [value["gates"][0]["gate"]]


@pytest.mark.parametrize(
    "mutate",
    [
        lambda value: value["participants"].pop(),
        lambda value: value["handoffs"][0].update(acknowledged_by="lender-1"),
        lambda value: value["handoffs"][0].update(acknowledged_at="2026-12-05T09:59:00Z"),
        lambda value: value["gates"][0].update(evidence=[]),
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


def test_published_schema_matches_packet_model():
    schema = json.loads(
        Path("contracts/recovery-tabletop.schema.json").read_text(encoding="utf-8")
    )
    model_schema = RecoveryTabletopPacket.model_json_schema()
    for key, value in model_schema.items():
        if key != "title":
            assert schema[key] == value
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"


def test_cli_returns_nonzero_for_an_incomplete_partner_tabletop(tmp_path, capsys):
    value = packet("PARTNER_AUTHORIZED")
    value["findings"][0]["status"] = "OPEN"
    value["findings"][0].pop("closure_evidence")
    value["findings"][0].pop("closed_by")
    path = tmp_path / "tabletop.json"
    path.write_text(json.dumps(value), encoding="utf-8")

    assert main([str(path)]) == 1
    assert json.loads(capsys.readouterr().out)["status"] == "INCOMPLETE"
