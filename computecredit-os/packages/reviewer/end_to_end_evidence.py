"""Validate the north-star evidence register without claiming gate acceptance."""

import argparse
from datetime import date
import json
from pathlib import Path
import re
import sys
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator, model_validator

FORMAT = "computecredit-end-to-end-evidence-register/1"
SHA256 = re.compile(r"^[0-9a-f]{64}$")
GATE_REQUIREMENTS = {
    "internal_reproducibility": {
        "stage0_replay_report",
        "independent_draw_replay",
        "tamper_rejection_results",
        "independent_review_acceptance",
    },
    "historical_lender_replay": {
        "institution_authorizations",
        "clean_draw_delay_waiver_replays",
        "paired_baseline_metrics",
        "second_officer_replay_results",
        "institution_acceptance",
    },
    "live_shadow_and_repeat_use": {
        "authorized_shadow_packet",
        "second_officer_replay",
        "servicing_reconciliation",
        "repeat_facility_or_payment",
        "institution_acceptance",
    },
    "production_controls": {
        "identity_lifecycle_review",
        "tenant_resource_isolation_review",
        "signing_key_custody_review",
        "audit_delivery_review",
        "retention_deletion_review",
        "incident_response_review",
        "database_roles_review",
        "backup_restore_review",
        "institution_acceptance",
    },
    "recovery_operations": {
        "party_authority_records",
        "timed_handoff_records",
        "evidence_handoff_records",
        "blocker_closure_evidence",
        "partner_acceptance",
    },
    "permissioned_oracle": {
        "arm_length_sale_records",
        "provenance_and_permission_records",
        "independent_review",
        "offline_verification",
        "institution_decision_use",
    },
    "repeat_commercial_use": {
        "repeat_workflow_or_payment",
        "institution_acceptance",
    },
}
GateId = Literal[
    "internal_reproducibility",
    "historical_lender_replay",
    "live_shadow_and_repeat_use",
    "production_controls",
    "recovery_operations",
    "permissioned_oracle",
    "repeat_commercial_use",
]
EvidenceCategory = Literal[
    "stage0_replay_report",
    "independent_draw_replay",
    "tamper_rejection_results",
    "independent_review_acceptance",
    "institution_authorizations",
    "clean_draw_delay_waiver_replays",
    "paired_baseline_metrics",
    "second_officer_replay_results",
    "institution_acceptance",
    "authorized_shadow_packet",
    "second_officer_replay",
    "servicing_reconciliation",
    "repeat_facility_or_payment",
    "identity_lifecycle_review",
    "tenant_resource_isolation_review",
    "signing_key_custody_review",
    "audit_delivery_review",
    "retention_deletion_review",
    "incident_response_review",
    "database_roles_review",
    "backup_restore_review",
    "party_authority_records",
    "timed_handoff_records",
    "evidence_handoff_records",
    "blocker_closure_evidence",
    "partner_acceptance",
    "arm_length_sale_records",
    "provenance_and_permission_records",
    "independent_review",
    "offline_verification",
    "institution_decision_use",
    "repeat_workflow_or_payment",
]
ReplayScenario = Literal["clean_draw", "delay", "waiver"]
RecoveryPartyRole = Literal[
    "lender",
    "site_operator",
    "collateral_agent",
    "backup_operator",
    "counsel",
    "insurer",
]
RecoveryHandoff = Literal[
    "authority",
    "site_access",
    "power_continuity",
    "custody",
    "notice_and_cure",
    "sale_authority",
    "fees",
    "cash_posting",
]


class ProtectedArtifact(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reference: str = Field(min_length=1, max_length=500)
    sha256: str
    captured_on: date

    @field_validator("reference")
    @classmethod
    def protected_reference_only(cls, value):
        if not value.startswith("protected://"):
            raise ValueError("evidence references must use the protected:// namespace")
        if ".." in value.split("/") or "\\" in value or "@" in value:
            raise ValueError("evidence references cannot contain paths or email addresses")
        return value

    @field_validator("sha256")
    @classmethod
    def digest_shape(cls, value):
        if not SHA256.fullmatch(value):
            raise ValueError("sha256 must be 64 lowercase hexadecimal characters")
        return value


class EvidenceArtifact(ProtectedArtifact):
    category: EvidenceCategory
    institution_ref: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
        pattern=r"^institution:[A-Za-z0-9._:-]+$",
    )
    scenario: ReplayScenario | None = None
    party_role: RecoveryPartyRole | None = None
    handoff_gate: RecoveryHandoff | None = None
    elapsed_seconds: StrictInt | None = Field(default=None, ge=0)
    from_party_role: RecoveryPartyRole | None = None
    to_party_role: RecoveryPartyRole | None = None
    blocker_ref: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
        pattern=r"^blocker:[A-Za-z0-9._:-]+$",
    )
    blocker_status: Literal["OPEN", "CLOSED"] | None = None
    owner_ref: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
        pattern=r"^participant:[A-Za-z0-9._:-]+$",
    )

    @model_validator(mode="after")
    def required_coverage_fields(self):
        institution_scoped = {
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
        }
        scenario_scoped = {
            "clean_draw_delay_waiver_replays",
            "second_officer_replay_results",
        }
        if self.category in institution_scoped and not self.institution_ref:
            raise ValueError(f"{self.category} evidence requires an institution reference")
        if self.category in scenario_scoped and (not self.institution_ref or not self.scenario):
            raise ValueError(f"{self.category} evidence requires institution and scenario coverage")
        if self.scenario is not None and self.category not in scenario_scoped:
            raise ValueError("scenario is only valid on replay evidence")
        if self.category == "party_authority_records" and not self.party_role:
            raise ValueError("party authority evidence requires a party role")
        if self.category == "partner_acceptance" and not self.party_role:
            raise ValueError("partner acceptance evidence requires a party role")
        if self.category == "timed_handoff_records":
            if (
                self.handoff_gate is None
                or self.elapsed_seconds is None
                or not self.from_party_role
                or not self.to_party_role
            ):
                raise ValueError(
                    "timed handoff evidence requires a gate, elapsed seconds, and source/recipient roles"
                )
            if self.from_party_role == self.to_party_role:
                raise ValueError("timed handoff source and recipient roles must differ")
        elif self.elapsed_seconds is not None:
            raise ValueError("elapsed seconds are only valid on timed handoff evidence")
        if self.category == "evidence_handoff_records":
            if self.handoff_gate is None or not self.from_party_role or not self.to_party_role:
                raise ValueError("evidence handoff requires a gate and source/recipient party roles")
            if self.from_party_role == self.to_party_role:
                raise ValueError("evidence handoff source and recipient roles must differ")
        if self.category == "blocker_closure_evidence":
            if not self.blocker_ref or self.blocker_status != "CLOSED" or not self.owner_ref:
                raise ValueError("blocker closure evidence requires a closed blocker and accountable owner")
        elif any((self.blocker_ref, self.blocker_status, self.owner_ref)):
            raise ValueError("blocker fields are only valid on blocker closure evidence")
        return self


class HumanAcceptance(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prepared_by: str = Field(min_length=1, max_length=100, pattern=r"^participant:[A-Za-z0-9._:-]+$")
    accepted_by: str = Field(min_length=1, max_length=100, pattern=r"^participant:[A-Za-z0-9._:-]+$")
    reviewer: str = Field(min_length=1, max_length=100, pattern=r"^participant:[A-Za-z0-9._:-]+$")
    accepted_on: date
    acceptance_record: ProtectedArtifact

    @model_validator(mode="after")
    def independent_acceptance(self):
        if self.prepared_by == self.accepted_by:
            raise ValueError("the preparer cannot accept their own gate evidence")
        if self.prepared_by == self.reviewer:
            raise ValueError("the reviewer must be distinct from the preparer")
        if self.acceptance_record.captured_on > self.accepted_on:
            raise ValueError("acceptance record cannot be dated after its declared acceptance")
        return self


class GateRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    gate_id: GateId
    status: Literal["OPEN", "ACCEPTANCE_DECLARED"] = "OPEN"
    evidence: list[EvidenceArtifact] = Field(default_factory=list, max_length=1000)
    acceptance: HumanAcceptance | None = None

    @model_validator(mode="after")
    def status_matches_declared_evidence(self):
        if self.status == "OPEN" and self.acceptance is not None:
            raise ValueError("open gates cannot include an acceptance declaration")
        if self.status == "ACCEPTANCE_DECLARED":
            if self.acceptance is None:
                raise ValueError("declared acceptance requires a human acceptance record")
            categories = {item.category for item in self.evidence}
            missing = GATE_REQUIREMENTS[self.gate_id] - categories
            if missing:
                raise ValueError(
                    "declared acceptance is missing required evidence categories: "
                    + ", ".join(sorted(missing))
                )
            coverage_gaps = missing_historical_coverage(self)
            coverage_gaps.extend(missing_recovery_coverage(self))
            coverage_gaps.extend(missing_production_coverage(self))
            if coverage_gaps:
                raise ValueError(
                    "gate is missing required scoped evidence coverage: "
                    + ", ".join(coverage_gaps)
                )
            if any(item.captured_on > self.acceptance.accepted_on for item in self.evidence):
                raise ValueError("gate evidence cannot be dated after its declared acceptance")
        return self


class EvidenceRegister(BaseModel):
    model_config = ConfigDict(extra="forbid")

    format: Literal["computecredit-end-to-end-evidence-register/1"]
    updated_on: date
    gates: list[GateRecord] = Field(min_length=len(GATE_REQUIREMENTS), max_length=len(GATE_REQUIREMENTS))

    @model_validator(mode="after")
    def exact_gate_set(self):
        ids = [gate.gate_id for gate in self.gates]
        if len(ids) != len(set(ids)) or set(ids) != set(GATE_REQUIREMENTS):
            raise ValueError("register must contain each north-star acceptance gate exactly once")
        if any(
            artifact.captured_on > self.updated_on
            for gate in self.gates
            for artifact in gate.evidence
        ):
            raise ValueError("evidence capture date cannot be after the register update date")
        if any(
            gate.acceptance and gate.acceptance.accepted_on > self.updated_on
            for gate in self.gates
        ):
            raise ValueError("gate acceptance date cannot be after the register update date")
        return self


def summarize(register: EvidenceRegister):
    gates = []
    for record in register.gates:
        categories = {item.category for item in record.evidence}
        missing = sorted(GATE_REQUIREMENTS[record.gate_id] - categories)
        gates.append(
            {
                "gate_id": record.gate_id,
                "declared_status": record.status,
                "evidence_category_count": len(categories),
                "missing_evidence_categories": missing,
                "missing_coverage_requirements": (
                    missing_historical_coverage(record)
                    + missing_recovery_coverage(record)
                    + missing_production_coverage(record)
                ),
                "declaration_requires_external_human_validation": (
                    record.status == "ACCEPTANCE_DECLARED"
                ),
            }
        )
    open_gates = [item["gate_id"] for item in gates if item["declared_status"] == "OPEN"]
    declared = len(gates) - len(open_gates)
    return {
        "format": FORMAT,
        "updated_on": register.updated_on.isoformat(),
        "gate_count": len(gates),
        "open_gate_count": len(open_gates),
        "open_gate_ids": open_gates,
        "acceptance_declared_gate_count": declared,
        "gates": gates,
        "goal_complete": False,
        "scope": "PROTECTED_REFERENCES_AND_OPERATOR_DECLARATIONS_ONLY; SOURCE_AUTHORITY_AND_HUMAN_ACCEPTANCE_NOT_AUTHENTICATED",
        "human_review_required": True,
    }


def missing_historical_coverage(record: GateRecord):
    if record.gate_id != "historical_lender_replay":
        return []
    authorizations = [
        item for item in record.evidence if item.category == "institution_authorizations"
    ]
    institutions = sorted({item.institution_ref for item in authorizations if item.institution_ref})
    missing = []
    if len(institutions) < 2:
        missing.append("at_least_two_distinct_institution_authorizations")
    for institution in institutions:
        if not any(
            item.category == "paired_baseline_metrics" and item.institution_ref == institution
            for item in record.evidence
        ):
            missing.append(f"paired_baseline_metrics:{institution}")
        if not any(
            item.category == "institution_acceptance" and item.institution_ref == institution
            for item in record.evidence
        ):
            missing.append(f"institution_acceptance:{institution}")
        for scenario in ("clean_draw", "delay", "waiver"):
            for category in (
                "clean_draw_delay_waiver_replays",
                "second_officer_replay_results",
            ):
                if not any(
                    item.category == category
                    and item.institution_ref == institution
                    and item.scenario == scenario
                    for item in record.evidence
                ):
                    missing.append(f"{category}:{institution}:{scenario}")
    return missing


def missing_recovery_coverage(record: GateRecord):
    if record.gate_id != "recovery_operations":
        return []
    required_party_roles = {
        "lender",
        "site_operator",
        "collateral_agent",
        "backup_operator",
    }
    required_handoffs = {
        "authority",
        "site_access",
        "power_continuity",
        "custody",
        "notice_and_cure",
        "sale_authority",
        "fees",
        "cash_posting",
    }
    missing = []
    authority_roles = {
        item.party_role
        for item in record.evidence
        if item.category == "party_authority_records" and item.party_role
    }
    if not required_party_roles.issubset(authority_roles):
        missing.extend(
            f"party_authority:{role}" for role in sorted(required_party_roles - authority_roles)
        )
    if not {"counsel", "insurer"}.intersection(authority_roles):
        missing.append("party_authority:counsel_or_insurer")

    acceptance_roles = {
        item.party_role
        for item in record.evidence
        if item.category == "partner_acceptance" and item.party_role
    }
    if not required_party_roles.issubset(acceptance_roles):
        missing.extend(
            f"partner_acceptance:{role}"
            for role in sorted(required_party_roles - acceptance_roles)
        )
    if not {"counsel", "insurer"}.intersection(acceptance_roles):
        missing.append("partner_acceptance:counsel_or_insurer")

    for category in ("timed_handoff_records", "evidence_handoff_records"):
        observed = {
            item.handoff_gate
            for item in record.evidence
            if item.category == category and item.handoff_gate
        }
        missing.extend(
            f"{category}:{handoff}" for handoff in sorted(required_handoffs - observed)
        )
    if not any(
        item.category == "blocker_closure_evidence"
        and item.blocker_status == "CLOSED"
        and item.blocker_ref
        and item.owner_ref
        for item in record.evidence
    ):
        missing.append("at_least_one_owned_closed_blocker")
    return missing


def missing_production_coverage(record: GateRecord):
    if record.gate_id != "production_controls":
        return []
    control_categories = GATE_REQUIREMENTS["production_controls"] - {"institution_acceptance"}
    institutions = {
        item.institution_ref
        for item in record.evidence
        if item.category in control_categories and item.institution_ref
    }
    missing = []
    if not institutions:
        return ["production_review_institution_reference"]
    if len(institutions) > 1:
        missing.append("all_production_controls_must_target_the_same_institution")
    target_institution = sorted(institutions)[0]
    if not any(
        item.category == "institution_acceptance"
        and item.institution_ref == target_institution
        for item in record.evidence
    ):
        missing.append(f"institution_acceptance:{target_institution}")
    return missing


def verify(path):
    raw = Path(path).read_text(encoding="utf-8")
    register = EvidenceRegister.model_validate_json(raw)
    return summarize(register)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("register", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.register), indent=2, sort_keys=True))
    except Exception as exc:
        print(f"End-to-end evidence register rejected: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
