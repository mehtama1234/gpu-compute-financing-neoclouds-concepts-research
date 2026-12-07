import hashlib
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from packages.reviewer.end_to_end_evidence import (
    FORMAT,
    GATE_REQUIREMENTS,
    EvidenceRegister,
    check_protected_artifacts,
    summarize,
)

FIXTURE = (
    Path(__file__).parent.parent.parent
    / "platform-north-star"
    / "END-TO-END-EVIDENCE-REGISTER.json"
)
DIGEST = "a" * 64


def evidence(category=None, day="2026-12-04", institution=None, scenario=None, **extras):
    if category in {
        "institution_authorizations",
        "paired_baseline_metrics",
        "institution_acceptance",
        "identity_lifecycle_review",
        "tenant_resource_isolation_review",
        "signing_key_custody_review",
        "audit_delivery_review",
        "retention_deletion_review",
        "incident_response_review",
        "database_roles_review",
        "backup_restore_review",
        "authorized_shadow_packet",
        "second_officer_replay",
        "servicing_reconciliation",
        "repeat_facility_or_payment",
        "repeat_workflow_or_payment",
    } and institution is None:
        institution = "institution:test"
    if category in {
        "clean_draw_delay_waiver_replays",
        "second_officer_replay_results",
    }:
        institution = institution or "institution:test"
        scenario = scenario or "clean_draw"
    result = {
        "category": category,
        "reference": f"protected://gate-evidence/{category}",
        "sha256": DIGEST,
        "captured_on": day,
    }
    if category is None:
        result.pop("category")
    if category in {
        "stage0_replay_report",
        "independent_draw_replay",
        "tamper_rejection_results",
        "independent_review_acceptance",
    }:
        result["replay_package_ref"] = "replayset:stage0-v3"
    if institution:
        result["institution_ref"] = institution
    if scenario:
        result["scenario"] = scenario
    if category in {
        "party_authority_records",
        "timed_handoff_records",
        "evidence_handoff_records",
        "blocker_closure_evidence",
        "partner_acceptance",
    }:
        result["exercise_ref"] = "exercise:recovery-01"
    if category == "institution_authorizations":
        result.update(
            authorization_effective_on="2026-12-01",
            authorization_valid_until="2026-12-31",
            authorized_scenarios=["clean_draw", "delay", "waiver"],
        )
    result.update(extras)
    return result


def register_with_declared_acceptance():
    gates = []
    for gate_id, requirements in GATE_REQUIREMENTS.items():
        items = [evidence(category) for category in sorted(requirements)]
        if gate_id == "production_controls":
            for item in items:
                item["deployment_ref"] = "deployment:computecredit-prod-01"
        if gate_id == "live_shadow_and_repeat_use":
            for item in items:
                if item["category"] in {
                    "authorized_shadow_packet",
                    "second_officer_replay",
                    "servicing_reconciliation",
                    "repeat_facility_or_payment",
                    "institution_acceptance",
                }:
                    item["facility_ref"] = "facility:computecredit-shadow-01"
        if gate_id == "historical_lender_replay":
            institutions = ("institution:alpha", "institution:beta")
            items = [
                evidence("institution_authorizations", institution=institution)
                for institution in institutions
            ]
            for institution in institutions:
                items.append(evidence("paired_baseline_metrics", institution=institution))
                items.append(evidence("institution_acceptance", institution=institution))
                for scenario in ("clean_draw", "delay", "waiver"):
                    items.append(
                        evidence(
                            "clean_draw_delay_waiver_replays",
                            institution=institution,
                            scenario=scenario,
                        )
                    )
                    items.append(
                        evidence(
                            "second_officer_replay_results",
                            institution=institution,
                            scenario=scenario,
                        )
                    )
        if gate_id == "recovery_operations":
            parties = (
                "lender",
                "site_operator",
                "collateral_agent",
                "backup_operator",
                "counsel",
            )
            handoffs = (
                "authority",
                "site_access",
                "power_continuity",
                "custody",
                "notice_and_cure",
                "sale_authority",
                "fees",
                "cash_posting",
            )
            items = [
                evidence("party_authority_records", party_role=role)
                for role in parties
            ]
            items += [
                evidence("partner_acceptance", party_role=role)
                for role in parties
            ]
            items += [
                evidence(
                    "timed_handoff_records",
                    handoff_gate=handoff,
                    elapsed_seconds=60,
                    from_party_role="lender",
                    to_party_role="backup_operator",
                )
                for handoff in handoffs
            ]
            items += [
                evidence(
                    "evidence_handoff_records",
                    handoff_gate=handoff,
                    from_party_role="lender",
                    to_party_role="backup_operator",
                )
                for handoff in handoffs
            ]
            items.append(
                evidence(
                    "blocker_closure_evidence",
                    blocker_ref="blocker:exercise-01",
                    blocker_status="CLOSED",
                    owner_ref="participant:blocker-owner",
                )
            )
        if gate_id == "permissioned_oracle":
            sale_ref = "sale:record-001"
            print_ref = "print:sku-001-2026-12-04"
            items = [
                evidence(
                    "arm_length_sale_records",
                    sale_ref=sale_ref,
                    sale_on="2026-12-03",
                    buyer_ref="party:buyer-001",
                    seller_ref="party:seller-001",
                    quantity=4,
                    net_proceeds_cents=125000,
                ),
                evidence(
                    "provenance_and_permission_records",
                    sale_ref=sale_ref,
                    permission_effective_on="2026-12-01",
                    permission_valid_until="2027-06-30",
                    permitted_uses=["retention", "anonymize", "index_use", "credit_decision"],
                ),
                evidence(
                    "independent_review",
                    sale_ref=sale_ref,
                    prepared_by="participant:sale-preparer",
                    reviewer_ref="participant:sale-reviewer",
                ),
                evidence(
                    "offline_verification",
                    sale_ref=sale_ref,
                    print_ref=print_ref,
                ),
                evidence(
                    "institution_decision_use",
                    sale_ref=sale_ref,
                    print_ref=print_ref,
                    decision_ref="decision:facility-review-001",
                    decision_on="2026-12-04",
                    institution="institution:oracle-user",
                ),
            ]
        gates.append(
            {
                "gate_id": gate_id,
                "status": "ACCEPTANCE_DECLARED",
                "evidence": items,
                "acceptance": {
                    "prepared_by": "participant:preparer",
                    "accepted_by": "participant:owner",
                    "reviewer": "participant:independent-reviewer",
                    "accepted_on": "2026-12-05",
                    "acceptance_record": evidence(day="2026-12-05"),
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
    internal = next(gate for gate in report["gates"] if gate["gate_id"] == "internal_reproducibility")
    assert "internal_reproducibility_package_reference" in internal[
        "missing_coverage_requirements"
    ]
    historical = next(gate for gate in report["gates"] if gate["gate_id"] == "historical_lender_replay")
    assert "at_least_two_distinct_institution_authorizations" in historical[
        "missing_coverage_requirements"
    ]
    recovery = next(gate for gate in report["gates"] if gate["gate_id"] == "recovery_operations")
    assert "party_authority:lender" in recovery["missing_coverage_requirements"]
    assert "recovery_exercise_reference" in recovery["missing_coverage_requirements"]
    assert "timed_handoff_records:cash_posting" in recovery[
        "missing_coverage_requirements"
    ]
    production = next(gate for gate in report["gates"] if gate["gate_id"] == "production_controls")
    assert "tenant_resource_isolation_review" in production["missing_evidence_categories"]
    assert "production_review_institution_reference" in production[
        "missing_coverage_requirements"
    ]
    shadow = next(gate for gate in report["gates"] if gate["gate_id"] == "live_shadow_and_repeat_use")
    assert "live_shadow_institution_reference" in shadow["missing_coverage_requirements"]
    assert "live_shadow_facility_reference" in shadow["missing_coverage_requirements"]
    commercial = next(gate for gate in report["gates"] if gate["gate_id"] == "repeat_commercial_use")
    assert "repeat_commercial_use_institution_reference" in commercial[
        "missing_coverage_requirements"
    ]


def test_repeat_commercial_use_and_acceptance_must_share_institution():
    raw = register_with_declared_acceptance()
    commercial = next(gate for gate in raw["gates"] if gate["gate_id"] == "repeat_commercial_use")
    use = next(
        item for item in commercial["evidence"] if item["category"] == "repeat_workflow_or_payment"
    )
    assert use["institution_ref"] == "institution:test"
    use["institution_ref"] = "institution:other"
    with pytest.raises(ValidationError, match="repeat_use_and_acceptance_must_target_one_institution"):
        EvidenceRegister.model_validate(raw)


def test_recovery_partner_acceptance_must_follow_handoffs_and_blocker_closure():
    raw = register_with_declared_acceptance()
    recovery = next(gate for gate in raw["gates"] if gate["gate_id"] == "recovery_operations")
    partner_acceptance = next(
        item for item in recovery["evidence"] if item["category"] == "partner_acceptance"
    )
    partner_acceptance["captured_on"] = "2026-12-03"

    with pytest.raises(
        ValidationError,
        match="partner_acceptance_precedes_exercise_completion",
    ):
        EvidenceRegister.model_validate(raw)


@pytest.mark.parametrize(
    ("gate_id", "acceptance_category"),
    [
        ("internal_reproducibility", "independent_review_acceptance"),
        ("historical_lender_replay", "institution_acceptance"),
        ("live_shadow_and_repeat_use", "institution_acceptance"),
        ("production_controls", "institution_acceptance"),
        ("repeat_commercial_use", "institution_acceptance"),
    ],
)
def test_gate_acceptance_must_follow_scoped_required_evidence(gate_id, acceptance_category):
    raw = register_with_declared_acceptance()
    gate = next(item for item in raw["gates"] if item["gate_id"] == gate_id)
    acceptance_evidence = next(
        item for item in gate["evidence"] if item["category"] == acceptance_category
    )
    acceptance_evidence["captured_on"] = "2026-12-03"

    with pytest.raises(
        ValidationError,
        match=f"acceptance_precedes_required_evidence:{gate_id}",
    ):
        EvidenceRegister.model_validate(raw)


def test_production_control_acceptance_requires_one_deployment():
    raw = register_with_declared_acceptance()
    production = next(gate for gate in raw["gates"] if gate["gate_id"] == "production_controls")
    review = next(
        item for item in production["evidence"] if item["category"] == "backup_restore_review"
    )
    review["deployment_ref"] = "deployment:other"
    with pytest.raises(
        ValidationError,
        match="all_production_controls_must_target_one_deployment",
    ):
        EvidenceRegister.model_validate(raw)

    raw = register_with_declared_acceptance()
    production = next(gate for gate in raw["gates"] if gate["gate_id"] == "production_controls")
    acceptance = next(
        item for item in production["evidence"] if item["category"] == "institution_acceptance"
    )
    acceptance["deployment_ref"] = "deployment:other"
    with pytest.raises(
        ValidationError,
        match="institution_acceptance:institution:test:deployment:computecredit-prod-01",
    ):
        EvidenceRegister.model_validate(raw)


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
        "acceptance_record": evidence(day="2026-12-05"),
    }
    with pytest.raises(ValidationError, match="open gates cannot include an acceptance declaration"):
        EvidenceRegister.model_validate(raw)


def test_declared_acceptance_requires_every_gate_evidence_category():
    raw = register_with_declared_acceptance()
    raw["gates"][0]["evidence"].pop()
    with pytest.raises(ValidationError, match="missing required evidence categories"):
        EvidenceRegister.model_validate(raw)


def test_internal_reproducibility_evidence_must_bind_to_one_replay_package():
    raw = register_with_declared_acceptance()
    internal = next(gate for gate in raw["gates"] if gate["gate_id"] == "internal_reproducibility")
    internal["evidence"][1]["replay_package_ref"] = "replayset:other-package"
    with pytest.raises(
        ValidationError,
        match="all_internal_reproducibility_evidence_must_target_one_package",
    ):
        EvidenceRegister.model_validate(raw)

    raw = register_with_declared_acceptance()
    internal = next(gate for gate in raw["gates"] if gate["gate_id"] == "internal_reproducibility")
    internal["evidence"][0].pop("replay_package_ref")
    with pytest.raises(ValidationError, match="requires a replay package reference"):
        EvidenceRegister.model_validate(raw)


def test_declared_acceptance_requires_three_distinct_participants_and_protected_refs():
    raw = register_with_declared_acceptance()
    raw["gates"][0]["acceptance"]["accepted_by"] = "participant:preparer"
    with pytest.raises(ValidationError, match="three distinct participants"):
        EvidenceRegister.model_validate(raw)

    raw = register_with_declared_acceptance()
    raw["gates"][0]["acceptance"]["accepted_by"] = "participant:independent-reviewer"
    with pytest.raises(ValidationError, match="three distinct participants"):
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


def test_live_shadow_gate_requires_one_institution_across_all_evidence():
    raw = register_with_declared_acceptance()
    shadow = next(gate for gate in raw["gates"] if gate["gate_id"] == "live_shadow_and_repeat_use")
    shadow_items = [
        item
        for item in shadow["evidence"]
        if item["category"] in {
            "authorized_shadow_packet",
            "second_officer_replay",
            "servicing_reconciliation",
            "repeat_facility_or_payment",
            "institution_acceptance",
        }
    ]
    assert len({item["institution_ref"] for item in shadow_items}) == 1
    shadow_items[2]["institution_ref"] = "institution:other"
    with pytest.raises(
        ValidationError,
        match="all_live_shadow_evidence_must_target_one_institution",
    ):
        EvidenceRegister.model_validate(raw)


def test_live_shadow_evidence_must_follow_one_facility_through_reconciliation_and_repeat_use():
    raw = register_with_declared_acceptance()
    shadow = next(gate for gate in raw["gates"] if gate["gate_id"] == "live_shadow_and_repeat_use")
    reconciliation = next(
        item for item in shadow["evidence"] if item["category"] == "servicing_reconciliation"
    )
    reconciliation["facility_ref"] = "facility:different-shadow-02"
    with pytest.raises(
        ValidationError,
        match="all_live_shadow_evidence_must_target_one_facility",
    ):
        EvidenceRegister.model_validate(raw)


def test_historical_replay_acceptance_requires_every_scenario_at_both_institutions():
    raw = register_with_declared_acceptance()
    historical = next(gate for gate in raw["gates"] if gate["gate_id"] == "historical_lender_replay")
    historical["evidence"] = [
        item
        for item in historical["evidence"]
        if not (
            item.get("category") == "second_officer_replay_results"
            and item.get("institution_ref") == "institution:beta"
            and item.get("scenario") == "delay"
        )
    ]
    with pytest.raises(ValidationError, match="required scoped evidence coverage"):
        EvidenceRegister.model_validate(raw)


def test_historical_replay_evidence_must_fall_inside_authorization_window():
    raw = register_with_declared_acceptance()
    historical = next(gate for gate in raw["gates"] if gate["gate_id"] == "historical_lender_replay")
    authorization = next(
        item
        for item in historical["evidence"]
        if item["category"] == "institution_authorizations"
        and item["institution_ref"] == "institution:alpha"
    )
    authorization.update(
        captured_on="2026-12-02",
        authorization_effective_on="2026-12-01",
        authorization_valid_until="2026-12-03",
    )
    with pytest.raises(
        ValidationError,
        match="authorization_not_active_for_clean_draw_delay_waiver_replays:institution:alpha",
    ):
        EvidenceRegister.model_validate(raw)


def test_historical_replay_rejects_evidence_for_unauthorized_institution():
    raw = register_with_declared_acceptance()
    historical = next(gate for gate in raw["gates"] if gate["gate_id"] == "historical_lender_replay")
    historical["evidence"].append(
        evidence(
            "clean_draw_delay_waiver_replays",
            institution="institution:gamma",
            scenario="clean_draw",
        )
    )
    with pytest.raises(
        ValidationError,
        match="institution_evidence_without_authorization:institution:gamma",
    ):
        EvidenceRegister.model_validate(raw)


def test_historical_replay_scenarios_must_be_in_institution_authorization_scope():
    raw = register_with_declared_acceptance()
    historical = next(gate for gate in raw["gates"] if gate["gate_id"] == "historical_lender_replay")
    authorization = next(
        item
        for item in historical["evidence"]
        if item["category"] == "institution_authorizations"
        and item["institution_ref"] == "institution:alpha"
    )
    authorization["authorized_scenarios"] = ["clean_draw"]
    with pytest.raises(
        ValidationError,
        match="authorization_does_not_cover_scenario:institution:alpha:delay",
    ):
        EvidenceRegister.model_validate(raw)


def test_institution_authorization_requires_a_valid_capture_window():
    raw = register_with_declared_acceptance()
    historical = next(gate for gate in raw["gates"] if gate["gate_id"] == "historical_lender_replay")
    authorization = next(
        item for item in historical["evidence"] if item["category"] == "institution_authorizations"
    )
    authorization.pop("authorization_valid_until")
    with pytest.raises(ValidationError, match="requires an effective period"):
        EvidenceRegister.model_validate(raw)


def test_recovery_acceptance_requires_party_roles_every_handoff_and_closed_blockers():
    raw = register_with_declared_acceptance()
    recovery = next(gate for gate in raw["gates"] if gate["gate_id"] == "recovery_operations")
    recovery["evidence"] = [
        item
        for item in recovery["evidence"]
        if not (
            item.get("category") == "evidence_handoff_records"
            and item.get("handoff_gate") == "cash_posting"
        )
    ]
    with pytest.raises(ValidationError, match="evidence_handoff_records:cash_posting"):
        EvidenceRegister.model_validate(raw)

    raw = register_with_declared_acceptance()
    recovery = next(gate for gate in raw["gates"] if gate["gate_id"] == "recovery_operations")
    recovery["evidence"][0]["exercise_ref"] = "exercise:other"
    with pytest.raises(
        ValidationError,
        match="all_recovery_evidence_must_target_one_exercise",
    ):
        EvidenceRegister.model_validate(raw)

    raw = register_with_declared_acceptance()
    recovery = next(gate for gate in raw["gates"] if gate["gate_id"] == "recovery_operations")
    blocker = next(
        item
        for item in recovery["evidence"]
        if item.get("category") == "blocker_closure_evidence"
    )
    blocker["blocker_status"] = "OPEN"
    with pytest.raises(ValidationError, match="requires a closed blocker"):
        EvidenceRegister.model_validate(raw)


def test_recovery_timed_and_evidence_handoffs_must_bind_the_same_accepted_parties():
    raw = register_with_declared_acceptance()
    recovery = next(gate for gate in raw["gates"] if gate["gate_id"] == "recovery_operations")
    evidence_handoff = next(
        item
        for item in recovery["evidence"]
        if item["category"] == "evidence_handoff_records"
        and item["handoff_gate"] == "cash_posting"
    )
    evidence_handoff["to_party_role"] = "insurer"
    with pytest.raises(ValidationError, match="handoff_party_pair_mismatch:cash_posting"):
        EvidenceRegister.model_validate(raw)

    raw = register_with_declared_acceptance()
    recovery = next(gate for gate in raw["gates"] if gate["gate_id"] == "recovery_operations")
    timed_handoff = next(
        item
        for item in recovery["evidence"]
        if item["category"] == "timed_handoff_records"
        and item["handoff_gate"] == "cash_posting"
    )
    timed_handoff["to_party_role"] = "insurer"
    with pytest.raises(
        ValidationError,
        match="timed_handoff_records:cash_posting:party_lacks_authority_or_acceptance",
    ):
        EvidenceRegister.model_validate(raw)


def test_production_controls_require_every_area_for_one_institution():
    raw = register_with_declared_acceptance()
    production = next(gate for gate in raw["gates"] if gate["gate_id"] == "production_controls")
    production["evidence"] = [
        item
        for item in production["evidence"]
        if item.get("category") != "tenant_resource_isolation_review"
    ]
    with pytest.raises(ValidationError, match="missing required evidence categories"):
        EvidenceRegister.model_validate(raw)

    raw = register_with_declared_acceptance()
    production = next(gate for gate in raw["gates"] if gate["gate_id"] == "production_controls")
    next(
        item
        for item in production["evidence"]
        if item.get("category") == "tenant_resource_isolation_review"
    )["institution_ref"] = "institution:other"
    with pytest.raises(ValidationError, match="all_production_controls_must_target_the_same_institution"):
        EvidenceRegister.model_validate(raw)


def test_oracle_gate_requires_linked_permission_review_print_and_decision():
    raw = register_with_declared_acceptance()
    oracle = next(gate for gate in raw["gates"] if gate["gate_id"] == "permissioned_oracle")
    offline = next(item for item in oracle["evidence"] if item["category"] == "offline_verification")
    offline["sale_ref"] = "sale:unlinked"
    with pytest.raises(ValidationError, match="offline_verification:sale:record-001"):
        EvidenceRegister.model_validate(raw)



    raw = register_with_declared_acceptance()
    oracle = next(gate for gate in raw["gates"] if gate["gate_id"] == "permissioned_oracle")
    permission = next(
        item for item in oracle["evidence"] if item["category"] == "provenance_and_permission_records"
    )
    permission["permission_valid_until"] = "2026-12-04"
    with pytest.raises(ValidationError, match="current_permission:sale:record-001"):
        EvidenceRegister.model_validate(raw)

    raw = register_with_declared_acceptance()
    oracle = next(gate for gate in raw["gates"] if gate["gate_id"] == "permissioned_oracle")
    review = next(item for item in oracle["evidence"] if item["category"] == "independent_review")
    review["reviewer_ref"] = review["prepared_by"]
    with pytest.raises(ValidationError, match="reviewer must be distinct"):
        EvidenceRegister.model_validate(raw)


def test_oracle_gate_rejects_duplicate_sale_references():
    raw = register_with_declared_acceptance()
    oracle = next(gate for gate in raw["gates"] if gate["gate_id"] == "permissioned_oracle")
    sale = next(item for item in oracle["evidence"] if item["category"] == "arm_length_sale_records")
    duplicate = dict(sale)
    duplicate["reference"] = "protected://gate-evidence/duplicate-sale-record"
    duplicate["sha256"] = "b" * 64
    duplicate["net_proceeds_cents"] += 1
    oracle["evidence"].append(duplicate)

    with pytest.raises(
        ValidationError,
        match="duplicate_arm_length_sale_reference:sale:record-001",
    ):
        EvidenceRegister.model_validate(raw)


def test_oracle_permission_must_cover_sale_date():
    raw = register_with_declared_acceptance()
    oracle = next(gate for gate in raw["gates"] if gate["gate_id"] == "permissioned_oracle")
    permission = next(
        item
        for item in oracle["evidence"]
        if item["category"] == "provenance_and_permission_records"
    )
    permission["permission_effective_on"] = "2026-12-04"
    with pytest.raises(ValidationError, match="permission_active_on_sale_date:sale:record-001"):
        EvidenceRegister.model_validate(raw)

    raw = register_with_declared_acceptance()
    oracle = next(gate for gate in raw["gates"] if gate["gate_id"] == "permissioned_oracle")
    sale = next(item for item in oracle["evidence"] if item["category"] == "arm_length_sale_records")
    sale.pop("sale_on")
    with pytest.raises(ValidationError, match="sale date"):
        EvidenceRegister.model_validate(raw)

    raw = register_with_declared_acceptance()
    oracle = next(gate for gate in raw["gates"] if gate["gate_id"] == "permissioned_oracle")
    sale = next(item for item in oracle["evidence"] if item["category"] == "arm_length_sale_records")
    sale["captured_on"] = "2026-12-02"
    with pytest.raises(ValidationError, match="cannot be captured before the sale date"):
        EvidenceRegister.model_validate(raw)


def test_oracle_institution_decision_requires_prior_sale_and_offline_verification():
    raw = register_with_declared_acceptance()
    oracle = next(gate for gate in raw["gates"] if gate["gate_id"] == "permissioned_oracle")
    decision = next(item for item in oracle["evidence"] if item["category"] == "institution_decision_use")
    decision["decision_on"] = "2026-12-02"
    with pytest.raises(
        ValidationError,
        match="institution_decision_predates_sale:sale:record-001:decision:facility-review-001",
    ):
        EvidenceRegister.model_validate(raw)

    raw = register_with_declared_acceptance()
    oracle = next(gate for gate in raw["gates"] if gate["gate_id"] == "permissioned_oracle")
    offline = next(item for item in oracle["evidence"] if item["category"] == "offline_verification")
    offline["captured_on"] = "2026-12-05"
    with pytest.raises(
        ValidationError,
        match="offline_verification_after_decision:sale:record-001:decision:facility-review-001",
    ):
        EvidenceRegister.model_validate(raw)

    raw = register_with_declared_acceptance()
    oracle = next(gate for gate in raw["gates"] if gate["gate_id"] == "permissioned_oracle")
    review = next(item for item in oracle["evidence"] if item["category"] == "independent_review")
    review["captured_on"] = "2026-12-05"
    with pytest.raises(
        ValidationError,
        match="independent_review_after_sale_record_and_before_print:sale:record-001:print:sku-001-2026-12-04",
    ):
        EvidenceRegister.model_validate(raw)


def test_oracle_review_and_print_must_follow_sale_record_capture():
    raw = register_with_declared_acceptance()
    oracle = next(gate for gate in raw["gates"] if gate["gate_id"] == "permissioned_oracle")
    review = next(item for item in oracle["evidence"] if item["category"] == "independent_review")
    review["captured_on"] = "2026-12-03"
    with pytest.raises(
        ValidationError,
        match="independent_review_after_sale_record_and_before_print:sale:record-001:print:sku-001-2026-12-04",
    ):
        EvidenceRegister.model_validate(raw)

    raw = register_with_declared_acceptance()
    oracle = next(gate for gate in raw["gates"] if gate["gate_id"] == "permissioned_oracle")
    offline = next(item for item in oracle["evidence"] if item["category"] == "offline_verification")
    offline["captured_on"] = "2026-12-03"
    with pytest.raises(
        ValidationError,
        match="offline_verification_predates_sale_record:sale:record-001:print:sku-001-2026-12-04",
    ):
        EvidenceRegister.model_validate(raw)


def test_oracle_permission_must_include_credit_decision_use():
    raw = register_with_declared_acceptance()
    oracle = next(gate for gate in raw["gates"] if gate["gate_id"] == "permissioned_oracle")
    permission = next(
        item
        for item in oracle["evidence"]
        if item["category"] == "provenance_and_permission_records"
    )
    permission["permitted_uses"] = ["retention", "index_use"]
    with pytest.raises(ValidationError, match="credit decision use"):
        EvidenceRegister.model_validate(raw)


def test_oracle_permission_must_include_anonymization_use():
    raw = register_with_declared_acceptance()
    oracle = next(gate for gate in raw["gates"] if gate["gate_id"] == "permissioned_oracle")
    permission = next(
        item
        for item in oracle["evidence"]
        if item["category"] == "provenance_and_permission_records"
    )
    permission["permitted_uses"] = ["retention", "index_use", "credit_decision"]
    with pytest.raises(ValidationError, match="anonymization"):
        EvidenceRegister.model_validate(raw)


def test_oracle_permission_must_cover_institution_decision_date():
    raw = register_with_declared_acceptance()
    oracle = next(gate for gate in raw["gates"] if gate["gate_id"] == "permissioned_oracle")
    sale = next(item for item in oracle["evidence"] if item["category"] == "arm_length_sale_records")
    sale["sale_on"] = "2026-12-01"
    decision = next(
        item
        for item in oracle["evidence"]
        if item["category"] == "institution_decision_use"
    )
    decision["decision_on"] = "2026-12-03"
    permission = next(
        item
        for item in oracle["evidence"]
        if item["category"] == "provenance_and_permission_records"
    )
    permission.update(
        permission_effective_on="2026-12-01",
        permission_valid_until="2026-12-02",
        captured_on="2026-12-02",
    )
    renewal = dict(permission)
    renewal.update(
        reference="protected://permission/renewal",
        sha256="b" * 64,
        permission_effective_on="2026-12-04",
        permission_valid_until="2026-12-05",
        captured_on="2026-12-04",
    )
    oracle["evidence"].append(renewal)

    with pytest.raises(
        ValidationError,
        match="permission_active_on_decision_date:sale:record-001:decision:facility-review-001",
    ):
        EvidenceRegister.model_validate(raw)


def test_protected_artifact_checker_reports_byte_match_without_claiming_authenticity(tmp_path):
    raw = json.loads(FIXTURE.read_text(encoding="utf-8"))
    raw["updated_on"] = "2026-12-05"
    gate = next(item for item in raw["gates"] if item["gate_id"] == "internal_reproducibility")
    payload = b"synthetic protected evidence bytes\n"
    digest = hashlib.sha256(payload).hexdigest()
    gate["evidence"] = [
        {
            "category": "stage0_replay_report",
            "replay_package_ref": "replayset:stage0-v3",
            "reference": "protected://review/stage0-report",
            "sha256": digest,
            "captured_on": "2026-12-05",
        },
        {
            "category": "independent_draw_replay",
            "replay_package_ref": "replayset:stage0-v3",
            "reference": "protected://review/draw-replay",
            "sha256": digest,
            "captured_on": "2026-12-05",
        },
    ]
    register = EvidenceRegister.model_validate(raw)
    report = check_protected_artifacts(register)
    assert report["artifact_reference_count"] == 2
    assert report["not_supplied_count"] == 2
    assert all(item["status"] == "ARTIFACT_NOT_SUPPLIED" for item in report["checks"])

    path = tmp_path / "evidence.bin"
    path.write_bytes(payload)
    matched = check_protected_artifacts(register, {digest: path})
    assert matched["matched_unverified_count"] == 2
    assert all(
        item["status"] == "ARTIFACT_BYTES_MATCHED_UNVERIFIED"
        for item in matched["checks"]
    )
    assert all("SOURCE_AUTHORITY_AND_TRUTH_NOT_VERIFIED" in item["scope"] for item in matched["checks"])


def test_protected_artifact_checker_rejects_changed_or_unreferenced_bytes(tmp_path):
    raw = json.loads(FIXTURE.read_text(encoding="utf-8"))
    raw["updated_on"] = "2026-12-05"
    gate = next(item for item in raw["gates"] if item["gate_id"] == "internal_reproducibility")
    payload = b"expected bytes"
    digest = hashlib.sha256(payload).hexdigest()
    gate["evidence"] = [
        {
            "category": "stage0_replay_report",
            "replay_package_ref": "replayset:stage0-v3",
            "reference": "protected://review/stage0-report",
            "sha256": digest,
            "captured_on": "2026-12-05",
        }
    ]
    register = EvidenceRegister.model_validate(raw)
    path = tmp_path / "evidence.bin"
    path.write_bytes(b"changed bytes")
    with pytest.raises(ValueError, match="digest differs"):
        check_protected_artifacts(register, {digest: path})
    with pytest.raises(ValueError, match="not referenced by this register"):
        check_protected_artifacts(register, {"b" * 64: path})
