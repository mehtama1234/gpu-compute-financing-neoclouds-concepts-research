"""Validate the north-star evidence register without claiming gate acceptance."""

import argparse
from datetime import date
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator, model_validator

FORMAT = "computecredit-end-to-end-evidence-register/1"
SHA256 = re.compile(r"^[0-9a-f]{64}$")
MAX_PROTECTED_ARTIFACT_BYTES = 128 * 1024 * 1024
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
REPRODUCIBILITY_CATEGORIES = {
    "stage0_replay_report",
    "independent_draw_replay",
    "tamper_rejection_results",
    "independent_review_acceptance",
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
LIVE_SHADOW_CATEGORIES = {
    "authorized_shadow_packet",
    "second_officer_replay",
    "servicing_reconciliation",
    "repeat_facility_or_payment",
    "institution_acceptance",
}
ACCEPTANCE_SEQUENCE = {
    "internal_reproducibility": (
        "independent_review_acceptance",
        {"stage0_replay_report", "independent_draw_replay", "tamper_rejection_results"},
        ("replay_package_ref",),
    ),
    "historical_lender_replay": (
        "institution_acceptance",
        {"paired_baseline_metrics", "clean_draw_delay_waiver_replays", "second_officer_replay_results"},
        ("institution_ref",),
    ),
    "live_shadow_and_repeat_use": (
        "institution_acceptance",
        LIVE_SHADOW_CATEGORIES - {"institution_acceptance"},
        ("institution_ref", "facility_ref"),
    ),
    "production_controls": (
        "institution_acceptance",
        GATE_REQUIREMENTS["production_controls"] - {"institution_acceptance"},
        ("institution_ref", "deployment_ref"),
    ),
    "repeat_commercial_use": (
        "institution_acceptance",
        {"repeat_workflow_or_payment"},
        ("institution_ref",),
    ),
}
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
OracleRight = Literal["retention", "anonymize", "index_use", "credit_decision"]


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
    facility_ref: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
        pattern=r"^facility:[A-Za-z0-9._:-]+$",
    )
    replay_package_ref: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
        pattern=r"^replayset:[A-Za-z0-9._:-]+$",
    )
    institution_ref: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
        pattern=r"^institution:[A-Za-z0-9._:-]+$",
    )
    deployment_ref: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
        pattern=r"^deployment:[A-Za-z0-9._:-]+$",
    )
    exercise_ref: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
        pattern=r"^exercise:[A-Za-z0-9._:-]+$",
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
    sale_ref: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
        pattern=r"^sale:[A-Za-z0-9._:-]+$",
    )
    sale_on: date | None = None
    print_ref: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
        pattern=r"^print:[A-Za-z0-9._:-]+$",
    )
    decision_ref: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
        pattern=r"^decision:[A-Za-z0-9._:-]+$",
    )
    decision_on: date | None = None
    buyer_ref: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
        pattern=r"^party:[A-Za-z0-9._:-]+$",
    )
    seller_ref: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
        pattern=r"^party:[A-Za-z0-9._:-]+$",
    )
    quantity: StrictInt | None = Field(default=None, gt=0)
    net_proceeds_cents: StrictInt | None = Field(default=None, gt=0)
    permission_effective_on: date | None = None
    permission_valid_until: date | None = None
    permitted_uses: list[OracleRight] | None = None
    prepared_by: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
        pattern=r"^participant:[A-Za-z0-9._:-]+$",
    )
    reviewer_ref: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
        pattern=r"^participant:[A-Za-z0-9._:-]+$",
    )
    authorization_effective_on: date | None = None
    authorization_valid_until: date | None = None
    authorized_scenarios: list[ReplayScenario] | None = None

    @model_validator(mode="after")
    def required_coverage_fields(self):
        if self.category in LIVE_SHADOW_CATEGORIES - {"institution_acceptance"} and not self.facility_ref:
            raise ValueError(f"{self.category} evidence requires a facility reference")
        if self.facility_ref is not None and self.category not in LIVE_SHADOW_CATEGORIES:
            raise ValueError("facility reference is only valid on live-shadow evidence")
        if self.category in REPRODUCIBILITY_CATEGORIES and not self.replay_package_ref:
            raise ValueError(f"{self.category} evidence requires a replay package reference")
        if self.replay_package_ref is not None and self.category not in REPRODUCIBILITY_CATEGORIES:
            raise ValueError("replay package reference is only valid on internal reproducibility evidence")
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
            "institution_decision_use",
            "repeat_workflow_or_payment",
            "authorized_shadow_packet",
            "second_officer_replay",
            "servicing_reconciliation",
            "repeat_facility_or_payment",
        }
        production_control_categories = {
            "identity_lifecycle_review",
            "tenant_resource_isolation_review",
            "signing_key_custody_review",
            "audit_delivery_review",
            "retention_deletion_review",
            "incident_response_review",
            "database_roles_review",
            "backup_restore_review",
        }
        if self.category in production_control_categories and not self.deployment_ref:
            raise ValueError(f"{self.category} evidence requires a deployment reference")
        if self.deployment_ref is not None and self.category not in production_control_categories | {
            "institution_acceptance"
        }:
            raise ValueError("deployment reference is only valid on production control or acceptance evidence")
        recovery_categories = {
            "party_authority_records",
            "timed_handoff_records",
            "evidence_handoff_records",
            "blocker_closure_evidence",
            "partner_acceptance",
        }
        if self.category in recovery_categories and not self.exercise_ref:
            raise ValueError(f"{self.category} evidence requires a tabletop exercise reference")
        if self.exercise_ref is not None and self.category not in recovery_categories:
            raise ValueError("exercise reference is only valid on recovery tabletop evidence")
        scenario_scoped = {
            "clean_draw_delay_waiver_replays",
            "second_officer_replay_results",
        }
        if self.category in institution_scoped and not self.institution_ref:
            raise ValueError(f"{self.category} evidence requires an institution reference")
        if self.category in scenario_scoped and (not self.institution_ref or not self.scenario):
            raise ValueError(f"{self.category} evidence requires institution and scenario coverage")
        if self.category == "institution_authorizations":
            if self.authorization_effective_on is None or self.authorization_valid_until is None:
                raise ValueError("institution authorization evidence requires an effective period")
            if self.authorization_effective_on > self.authorization_valid_until:
                raise ValueError("authorization effective date follows its expiry")
            if not self.authorization_effective_on <= self.captured_on <= self.authorization_valid_until:
                raise ValueError("authorization evidence capture is outside its declared effective period")
            if not self.authorized_scenarios:
                raise ValueError("institution authorization evidence requires authorized replay scenarios")
            if len(self.authorized_scenarios) != len(set(self.authorized_scenarios)):
                raise ValueError("authorized replay scenarios cannot be duplicated")
        elif any(
            value is not None
            for value in (
                self.authorization_effective_on,
                self.authorization_valid_until,
                self.authorized_scenarios,
            )
        ):
            raise ValueError("authorization period fields are only valid on institution authorization evidence")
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
        if self.category == "arm_length_sale_records":
            if not all((self.sale_ref, self.buyer_ref, self.seller_ref, self.sale_on)):
                raise ValueError("arm's-length sale evidence requires sale, buyer, seller, and sale date")
            if self.sale_on > self.captured_on:
                raise ValueError("sale evidence cannot be captured before the sale date")
            if self.buyer_ref == self.seller_ref:
                raise ValueError("arm's-length sale buyer and seller must differ")
            if self.quantity is None or self.net_proceeds_cents is None:
                raise ValueError("arm's-length sale evidence requires quantity and net proceeds")
        elif self.sale_on is not None:
            raise ValueError("sale date is only valid on arm's-length sale evidence")
        if self.category == "provenance_and_permission_records":
            if (
                not self.sale_ref
                or self.permission_effective_on is None
                or self.permission_valid_until is None
            ):
                raise ValueError("sale permission evidence requires a sale reference and effective period")
            if self.permission_effective_on > self.permission_valid_until:
                raise ValueError("permission effective date follows its expiry")
            if self.permitted_uses is None or not {
                "retention",
                "anonymize",
                "index_use",
                "credit_decision",
            }.issubset(self.permitted_uses):
                raise ValueError(
                    "sale permission must cover retention, anonymization, index use, and credit decision use"
                )
            if not self.permission_effective_on <= self.captured_on <= self.permission_valid_until:
                raise ValueError("permission evidence capture is outside its declared effective period")
        if self.category == "independent_review":
            if not self.sale_ref or not self.prepared_by or not self.reviewer_ref:
                raise ValueError("independent sale review requires a sale reference and reviewer roster")
            if self.prepared_by == self.reviewer_ref:
                raise ValueError("sale reviewer must be distinct from the evidence preparer")
        if self.category == "offline_verification" and not all((self.sale_ref, self.print_ref)):
            raise ValueError("offline verification evidence requires sale and print references")
        if self.category == "institution_decision_use":
            if not all(
                (self.sale_ref, self.print_ref, self.decision_ref, self.institution_ref)
            ) or self.decision_on is None:
                raise ValueError(
                    "institution decision evidence requires institution, sale, print, decision references, and decision date"
                )
        elif self.decision_on is not None:
            raise ValueError("decision date is only valid on institution decision evidence")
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
        if len({self.prepared_by, self.reviewer, self.accepted_by}) != 3:
            raise ValueError(
                "gate evidence preparer, reviewer, and acceptor must be three distinct participants"
            )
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
            coverage_gaps.extend(missing_internal_reproducibility_coverage(self))
            coverage_gaps.extend(missing_live_shadow_coverage(self))
            coverage_gaps.extend(missing_recovery_coverage(self))
            coverage_gaps.extend(missing_production_coverage(self))
            coverage_gaps.extend(
                missing_oracle_coverage(self, as_of=self.acceptance.accepted_on)
            )
            coverage_gaps.extend(missing_commercial_use_coverage(self))
            coverage_gaps.extend(missing_acceptance_chronology(self))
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
        for gate in self.gates:
            if gate.gate_id == "permissioned_oracle" and gate.status == "ACCEPTANCE_DECLARED":
                permission_gaps = missing_oracle_coverage(gate, as_of=self.updated_on)
                if permission_gaps:
                    raise ValueError(
                        "permissioned oracle rights are not current at register update: "
                        + ", ".join(permission_gaps)
                    )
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
                + missing_internal_reproducibility_coverage(record)
                    + missing_live_shadow_coverage(record)
                    + missing_recovery_coverage(record)
                    + missing_production_coverage(record)
                    + missing_oracle_coverage(record, as_of=register.updated_on)
                    + missing_commercial_use_coverage(record)
                    + missing_acceptance_chronology(record)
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


def missing_internal_reproducibility_coverage(record: GateRecord):
    if record.gate_id != "internal_reproducibility":
        return []
    refs = {
        item.replay_package_ref
        for item in record.evidence
        if item.category in REPRODUCIBILITY_CATEGORIES and item.replay_package_ref
    }
    if not refs:
        return ["internal_reproducibility_package_reference"]
    if len(refs) > 1:
        return ["all_internal_reproducibility_evidence_must_target_one_package"]
    return []


def missing_live_shadow_coverage(record: GateRecord):
    if record.gate_id != "live_shadow_and_repeat_use":
        return []
    institutions = {
        item.institution_ref
        for item in record.evidence
        if item.category in LIVE_SHADOW_CATEGORIES and item.institution_ref
    }
    missing = []
    if not institutions:
        missing.append("live_shadow_institution_reference")
    if len(institutions) > 1:
        missing.append("all_live_shadow_evidence_must_target_one_institution")
    facilities = {
        item.facility_ref
        for item in record.evidence
        if item.category in LIVE_SHADOW_CATEGORIES and item.facility_ref
    }
    if not facilities:
        missing.append("live_shadow_facility_reference")
    if len(facilities) > 1:
        missing.append("all_live_shadow_evidence_must_target_one_facility")
    for institution in sorted(institutions):
        for facility in sorted(facilities):
            for category in sorted(LIVE_SHADOW_CATEGORIES):
                if not any(
                    item.category == category
                    and item.institution_ref == institution
                    and item.facility_ref == facility
                    for item in record.evidence
                ):
                    missing.append(f"{category}:{institution}:{facility}")
    return missing


def missing_commercial_use_coverage(record: GateRecord):
    """Keep declared repeat use and its acceptance tied to the same institution."""
    if record.gate_id != "repeat_commercial_use":
        return []
    institutions = {
        item.institution_ref
        for item in record.evidence
        if item.category in {"repeat_workflow_or_payment", "institution_acceptance"}
        and item.institution_ref
    }
    if not institutions:
        return ["repeat_commercial_use_institution_reference"]
    missing = []
    if len(institutions) > 1:
        missing.append("repeat_use_and_acceptance_must_target_one_institution")
    for institution in sorted(institutions):
        for category in ("repeat_workflow_or_payment", "institution_acceptance"):
            if not any(
                item.category == category and item.institution_ref == institution
                for item in record.evidence
            ):
                missing.append(f"{category}:{institution}")
    return missing


def missing_acceptance_chronology(record: GateRecord):
    sequence = ACCEPTANCE_SEQUENCE.get(record.gate_id)
    if sequence is None:
        return []
    acceptance_category, prerequisite_categories, scope_fields = sequence
    missing = []
    for acceptance in (
        item for item in record.evidence if item.category == acceptance_category
    ):
        prerequisites = [
            item
            for item in record.evidence
            if item.category in prerequisite_categories
            and all(
                getattr(item, field) == getattr(acceptance, field)
                for field in scope_fields
            )
        ]
        if prerequisites and acceptance.captured_on < max(
            item.captured_on for item in prerequisites
        ):
            missing.append(f"acceptance_precedes_required_evidence:{record.gate_id}")
    return missing


def missing_historical_coverage(record: GateRecord):
    if record.gate_id != "historical_lender_replay":
        return []
    authorizations = [
        item for item in record.evidence if item.category == "institution_authorizations"
    ]
    institutions = sorted({item.institution_ref for item in authorizations if item.institution_ref})
    missing = []
    scoped_categories = {
        "paired_baseline_metrics",
        "institution_acceptance",
        "clean_draw_delay_waiver_replays",
        "second_officer_replay_results",
    }
    evidence_institutions = {
        item.institution_ref
        for item in record.evidence
        if item.category in scoped_categories and item.institution_ref
    }
    for institution in sorted(evidence_institutions - set(institutions)):
        missing.append(f"institution_evidence_without_authorization:{institution}")
    if len(institutions) < 2:
        missing.append("at_least_two_distinct_institution_authorizations")
    for institution in institutions:
        authorization_windows = [
            (
                item.authorization_effective_on,
                item.authorization_valid_until,
                set(item.authorized_scenarios or []),
            )
            for item in authorizations
            if item.institution_ref == institution
        ]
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
        for item in record.evidence:
            if item.institution_ref != institution or item.category not in scoped_categories:
                continue
            if item.category in {"clean_draw_delay_waiver_replays", "second_officer_replay_results"}:
                scoped_windows = [
                    (start, end)
                    for start, end, scenarios in authorization_windows
                    if item.scenario in scenarios
                ]
                if not scoped_windows:
                    missing.append(
                        f"authorization_does_not_cover_scenario:{institution}:{item.scenario}"
                    )
                    continue
                authorized = any(start <= item.captured_on <= end for start, end in scoped_windows)
            else:
                authorized = any(
                    start <= item.captured_on <= end
                    for start, end, _scenarios in authorization_windows
                )
            if not authorized:
                missing.append(f"authorization_not_active_for_{item.category}:{institution}")
        for scenario in ("clean_draw", "delay", "waiver"):
            if not any(scenario in scenarios for _start, _end, scenarios in authorization_windows):
                missing.append(f"authorization_scenario:{institution}:{scenario}")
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
    exercises = {
        item.exercise_ref
        for item in record.evidence
        if item.category
        in {
            "party_authority_records",
            "timed_handoff_records",
            "evidence_handoff_records",
            "blocker_closure_evidence",
            "partner_acceptance",
        }
        and item.exercise_ref
    }
    if not exercises:
        missing.append("recovery_exercise_reference")
    elif len(exercises) > 1:
        missing.append("all_recovery_evidence_must_target_one_exercise")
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

    authorized_roles = authority_roles & acceptance_roles
    handoff_parties = {}
    for category in ("timed_handoff_records", "evidence_handoff_records"):
        observed = {
            item.handoff_gate
            for item in record.evidence
            if item.category == category and item.handoff_gate
        }
        missing.extend(
            f"{category}:{handoff}" for handoff in sorted(required_handoffs - observed)
        )
        handoff_parties[category] = {
            gate: {
                (item.from_party_role, item.to_party_role)
                for item in record.evidence
                if item.category == category and item.handoff_gate == gate
            }
            for gate in required_handoffs
        }
        for gate in required_handoffs:
            for source_role, recipient_role in handoff_parties[category][gate]:
                if source_role not in authorized_roles or recipient_role not in authorized_roles:
                    missing.append(f"{category}:{gate}:party_lacks_authority_or_acceptance")

    for handoff in required_handoffs:
        if not (
            handoff_parties["timed_handoff_records"][handoff]
            & handoff_parties["evidence_handoff_records"][handoff]
        ):
            missing.append(f"handoff_party_pair_mismatch:{handoff}")
    if not any(
        item.category == "blocker_closure_evidence"
        and item.blocker_status == "CLOSED"
        and item.blocker_ref
        and item.owner_ref
        for item in record.evidence
    ):
        missing.append("at_least_one_owned_closed_blocker")

    operational_completion_dates = [
        item.captured_on
        for item in record.evidence
        if item.category
        in {
            "timed_handoff_records",
            "evidence_handoff_records",
            "blocker_closure_evidence",
        }
    ]
    if operational_completion_dates:
        completion_date = max(operational_completion_dates)
        if any(
            item.captured_on < completion_date
            for item in record.evidence
            if item.category == "partner_acceptance"
        ):
            missing.append("partner_acceptance_precedes_exercise_completion")
    return missing


def missing_production_coverage(record: GateRecord):
    if record.gate_id != "production_controls":
        return []
    control_categories = GATE_REQUIREMENTS["production_controls"] - {"institution_acceptance"}
    control_evidence = [item for item in record.evidence if item.category in control_categories]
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
    deployments = {item.deployment_ref for item in control_evidence if item.deployment_ref}
    if not deployments:
        missing.append("production_review_deployment_reference")
        return missing
    if len(deployments) > 1:
        missing.append("all_production_controls_must_target_one_deployment")
    target_deployment = sorted(deployments)[0]
    if any(
        item.institution_ref != target_institution or item.deployment_ref != target_deployment
        for item in control_evidence
    ):
        missing.append("all_production_controls_must_target_one_institution_and_deployment")
    if not any(
        item.category == "institution_acceptance"
        and item.institution_ref == target_institution
        and item.deployment_ref == target_deployment
        for item in record.evidence
    ):
        missing.append(f"institution_acceptance:{target_institution}:{target_deployment}")
    return missing


def missing_oracle_coverage(record: GateRecord, *, as_of: date | None = None):
    if record.gate_id != "permissioned_oracle":
        return []
    sale_records = [
        item for item in record.evidence if item.category == "arm_length_sale_records"
    ]
    sales_by_ref = {
        item.sale_ref: item for item in sale_records if item.sale_ref is not None
    }
    sale_ref_counts = {}
    for item in sale_records:
        if item.sale_ref is not None:
            sale_ref_counts[item.sale_ref] = sale_ref_counts.get(item.sale_ref, 0) + 1
    sale_refs = sorted(sales_by_ref)
    if not sale_refs:
        return ["at_least_one_arm_length_sale_record"]

    permissions = [
        item
        for item in record.evidence
        if item.category == "provenance_and_permission_records"
    ]
    reviews = [item for item in record.evidence if item.category == "independent_review"]
    offline_checks = [item for item in record.evidence if item.category == "offline_verification"]
    decisions = [item for item in record.evidence if item.category == "institution_decision_use"]
    missing = []
    missing.extend(
        f"duplicate_arm_length_sale_reference:{sale_ref}"
        for sale_ref, count in sorted(sale_ref_counts.items())
        if count > 1
    )
    print_refs = set()
    for sale_ref in sale_refs:
        if not any(item.sale_ref == sale_ref for item in permissions):
            missing.append(f"permission:{sale_ref}")
        else:
            sale_on = sales_by_ref[sale_ref].sale_on
            sale_permissions = [item for item in permissions if item.sale_ref == sale_ref]
            if not any(
                item.permission_effective_on <= sale_on <= item.permission_valid_until
                for item in sale_permissions
            ):
                missing.append(f"permission_active_on_sale_date:{sale_ref}")
            if as_of is not None and not any(
                item.permission_effective_on <= as_of <= item.permission_valid_until
                for item in sale_permissions
            ):
                missing.append(f"current_permission:{sale_ref}")
        sale_reviews = [item for item in reviews if item.sale_ref == sale_ref]
        if not sale_reviews:
            missing.append(f"independent_review:{sale_ref}")
        if not any(item.sale_ref == sale_ref for item in offline_checks):
            missing.append(f"offline_verification:{sale_ref}")
        sale_record_captured_on = sales_by_ref[sale_ref].captured_on
        for offline_check in (
            item for item in offline_checks if item.sale_ref == sale_ref
        ):
            if offline_check.captured_on < sale_record_captured_on:
                missing.append(
                    f"offline_verification_predates_sale_record:{sale_ref}:{offline_check.print_ref}"
                )
            if not any(
                sale_record_captured_on
                <= review.captured_on
                <= offline_check.captured_on
                for review in sale_reviews
            ):
                missing.append(
                    f"independent_review_after_sale_record_and_before_print:{sale_ref}:{offline_check.print_ref}"
                )
        linked_prints = {
            item.print_ref
            for item in offline_checks
            if item.sale_ref == sale_ref and item.print_ref
        }
        print_refs.update(linked_prints)
        linked_decisions = [
            item
            for item in decisions
            if item.sale_ref == sale_ref and item.print_ref in linked_prints
        ]
        if linked_prints and not linked_decisions:
            missing.append(f"institution_decision_use:{sale_ref}")
        for decision in linked_decisions:
            if decision.decision_on < sales_by_ref[sale_ref].sale_on:
                missing.append(
                    f"institution_decision_predates_sale:{sale_ref}:{decision.decision_ref}"
                )
            if not any(
                item.sale_ref == sale_ref
                and item.print_ref == decision.print_ref
                and item.captured_on <= decision.decision_on
                for item in offline_checks
            ):
                missing.append(
                    f"offline_verification_after_decision:{sale_ref}:{decision.decision_ref}"
                )
            decision_permissions = [
                item for item in permissions if item.sale_ref == sale_ref
            ]
            if not any(
                item.permission_effective_on
                <= decision.decision_on
                <= item.permission_valid_until
                for item in decision_permissions
            ):
                missing.append(
                    f"permission_active_on_decision_date:{sale_ref}:{decision.decision_ref}"
                )
    if not print_refs:
        missing.append("offline_verifiable_print_reference")
    return missing


def _artifact_paths(values: list[str]) -> dict[str, Path]:
    artifacts = {}
    for value in values:
        digest, separator, path = value.partition("=")
        if not separator or not SHA256.fullmatch(digest) or not path:
            raise ValueError("Protected artifacts must use SHA256=PATH")
        if digest in artifacts:
            raise ValueError("A protected artifact digest was supplied more than once")
        artifacts[digest] = Path(path)
    return artifacts


def check_protected_artifacts(register: EvidenceRegister, supplied_artifacts=None):
    """Check supplied bytes against protected hashes without exposing file contents."""
    supplied = supplied_artifacts or {}
    references = []
    for gate in register.gates:
        for artifact in gate.evidence:
            references.append((gate.gate_id, artifact.reference, artifact.sha256))
        if gate.acceptance is not None:
            artifact = gate.acceptance.acceptance_record
            references.append((gate.gate_id, artifact.reference, artifact.sha256))

    known_digests = {digest for _, _, digest in references}
    if set(supplied) - known_digests:
        raise ValueError("A supplied protected artifact digest is not referenced by this register")

    byte_matches = {}
    for digest, path in supplied.items():
        path = Path(path)
        try:
            size = path.stat().st_size
        except OSError as exc:
            raise ValueError(f"Protected artifact cannot be read: {digest}") from exc
        if not path.is_file():
            raise ValueError(f"Protected artifact is not a regular file: {digest}")
        if size > MAX_PROTECTED_ARTIFACT_BYTES:
            raise ValueError(f"Protected artifact exceeds {MAX_PROTECTED_ARTIFACT_BYTES} bytes: {digest}")
        hasher = hashlib.sha256()
        byte_count = 0
        try:
            with path.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    byte_count += len(chunk)
                    if byte_count > MAX_PROTECTED_ARTIFACT_BYTES:
                        raise ValueError(
                            f"Protected artifact exceeds {MAX_PROTECTED_ARTIFACT_BYTES} bytes: {digest}"
                        )
                    hasher.update(chunk)
        except OSError as exc:
            raise ValueError(f"Protected artifact cannot be read: {digest}") from exc
        if hasher.hexdigest() != digest:
            raise ValueError(f"Protected artifact digest differs: {digest}")
        byte_matches[digest] = True

    checks = [
        {
            "gate_id": gate_id,
            "reference": reference,
            "sha256": digest,
            "status": (
                "ARTIFACT_BYTES_MATCHED_UNVERIFIED"
                if digest in byte_matches
                else "ARTIFACT_NOT_SUPPLIED"
            ),
            "scope": "DECLARED_DIGEST_MATCH_ONLY; SOURCE_AUTHORITY_AND_TRUTH_NOT_VERIFIED",
        }
        for gate_id, reference, digest in references
    ]
    return {
        "artifact_reference_count": len(checks),
        "matched_unverified_count": sum(
            check["status"] == "ARTIFACT_BYTES_MATCHED_UNVERIFIED" for check in checks
        ),
        "not_supplied_count": sum(
            check["status"] == "ARTIFACT_NOT_SUPPLIED" for check in checks
        ),
        "checks": checks,
        "scope": "BYTE_INTEGRITY_ONLY; NO SOURCE_AUTHORITY_OR_TRUTH_CLAIM",
    }


def verify(path, supplied_artifacts=None):
    raw = Path(path).read_text(encoding="utf-8")
    register = EvidenceRegister.model_validate_json(raw)
    report = summarize(register)
    report["protected_artifact_checks"] = check_protected_artifacts(
        register, supplied_artifacts
    )
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("register", type=Path)
    parser.add_argument(
        "--artifact",
        action="append",
        default=[],
        metavar="SHA256=PATH",
        help="supply a protected artifact for local byte-integrity checking; repeat as needed",
    )
    args = parser.parse_args()
    try:
        artifacts = _artifact_paths(args.artifact)
        print(json.dumps(verify(args.register, artifacts), indent=2, sort_keys=True))
    except Exception as exc:
        print(f"End-to-end evidence register rejected: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
