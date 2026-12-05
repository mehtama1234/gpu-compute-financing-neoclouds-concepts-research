import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from packages.reviewer.end_to_end_evidence import (
    FORMAT,
    GATE_REQUIREMENTS,
    EvidenceRegister,
    summarize,
)

FIXTURE = (
    Path(__file__).parent.parent.parent
    / "platform-north-star"
    / "END-TO-END-EVIDENCE-REGISTER.json"
)
DIGEST = "a" * 64


def evidence(category, day="2026-12-04"):
    return {
        "category": category,
        "reference": f"protected://gate-evidence/{category}",
        "sha256": DIGEST,
        "captured_on": day,
    }


def register_with_declared_acceptance():
    gates = []
    for gate_id, requirements in GATE_REQUIREMENTS.items():
        acceptance_category = (
            "independent_review_acceptance"
            if gate_id == "internal_reproducibility"
            else "partner_acceptance"
            if gate_id == "recovery_operations"
            else "institution_acceptance"
        )
        categories = requirements - {acceptance_category}
        gates.append(
            {
                "gate_id": gate_id,
                "status": "ACCEPTANCE_DECLARED",
                "evidence": [evidence(category) for category in sorted(categories)],
                "acceptance": {
                    "prepared_by": "participant:preparer",
                    "accepted_by": "participant:owner",
                    "reviewer": "participant:independent-reviewer",
                    "accepted_on": "2026-12-05",
                    "acceptance_record": evidence(acceptance_category, "2026-12-05"),
                },
            }
        )
    return {"format": FORMAT, "updated_on": "2026-12-05", "gates": gates}


def test_checked_in_register_keeps_all_north_star_gates_open():
    register = EvidenceRegister.model_validate_json(FIXTURE.read_text(encoding="utf-8"))
    report = summarize(register)
    assert report["gate_count"] == len(GATE_REQUIREMENTS) == 7
    assert report["open_gate_count"] == 7
    assert report["acceptance_declared_gate_count"] == 0
    assert report["goal_complete"] is False
    assert report["human_review_required"] is True
    assert all(gate["missing_evidence_categories"] for gate in report["gates"])


def test_every_gate_must_appear_exactly_once():
    raw = json.loads(FIXTURE.read_text(encoding="utf-8"))
    raw["gates"][1]["gate_id"] = raw["gates"][0]["gate_id"]
    with pytest.raises(ValidationError, match="each north-star acceptance gate exactly once"):
        EvidenceRegister.model_validate(raw)


def test_open_gate_cannot_claim_human_acceptance():
    raw = json.loads(FIXTURE.read_text(encoding="utf-8"))
    raw["gates"][0]["acceptance"] = {
        "prepared_by": "participant:preparer",
        "accepted_by": "participant:owner",
        "reviewer": "participant:reviewer",
        "accepted_on": "2026-12-05",
        "acceptance_record": evidence("independent_review_acceptance", "2026-12-05"),
    }
    with pytest.raises(ValidationError, match="open gates cannot include an acceptance declaration"):
        EvidenceRegister.model_validate(raw)


def test_declared_acceptance_requires_every_gate_evidence_category():
    raw = register_with_declared_acceptance()
    raw["gates"][0]["evidence"].pop()
    with pytest.raises(ValidationError, match="missing required evidence categories"):
        EvidenceRegister.model_validate(raw)


def test_declared_acceptance_requires_a_distinct_preparer_and_protected_refs():
    raw = register_with_declared_acceptance()
    raw["gates"][0]["acceptance"]["accepted_by"] = "participant:preparer"
    with pytest.raises(ValidationError, match="cannot accept their own"):
        EvidenceRegister.model_validate(raw)

    raw = register_with_declared_acceptance()
    raw["gates"][0]["evidence"][0]["reference"] = "ref:synthetic"
    with pytest.raises(ValidationError, match="protected:// namespace"):
        EvidenceRegister.model_validate(raw)


def test_declared_gate_stays_unverified_and_goal_never_auto_completes():
    register = EvidenceRegister.model_validate(register_with_declared_acceptance())
    report = summarize(register)
    assert report["open_gate_count"] == 0
    assert report["acceptance_declared_gate_count"] == 7
    assert report["goal_complete"] is False
    assert report["human_review_required"] is True
    assert all(
        gate["declaration_requires_external_human_validation"]
        and not gate["missing_evidence_categories"]
        for gate in report["gates"]
    )
