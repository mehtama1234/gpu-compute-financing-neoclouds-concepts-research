"""Validate an opaque-reference runtime data-surface deployment review."""

from __future__ import annotations

import argparse
from datetime import date
import json
from pathlib import Path
import re
import sys
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from packages.reviewer.runtime_data_surfaces import RUNTIME_SURFACES
from packages.reviewer.strict_json import loads as strict_json_loads

FORMAT = "computecredit-runtime-data-surface-deployment-review/1"
OPAQUE_REF = re.compile(r"^(?:ref|synthetic):[A-Za-z0-9._:/-]{1,180}$")
SURFACE_DOMAINS = {item["surface_id"]: set(item["domains"]) for item in RUNTIME_SURFACES}
COPY_TYPES = Literal[
    "primary", "temporary", "replica", "backup", "wal_pitr", "snapshot",
    "log", "kms_key", "export", "recipient", "workstation", "other",
]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class ManagedCopy(StrictModel):
    copy_id: str = Field(min_length=1, max_length=80, pattern=r"^[a-z0-9][a-z0-9._-]*$")
    copy_type: COPY_TYPES
    domain_ids: list[str] = Field(min_length=1, max_length=20)
    inventory_ref: str
    owner_ref: str
    access_boundary_ref: str
    purpose_ref: str
    retention_policy_ref: str
    retention_trigger_ref: str
    lifecycle_procedure_ref: str
    legal_hold_status: Literal["none", "active", "pending"]
    legal_hold_ref: str | None = None
    next_review_on: date

    @field_validator(
        "inventory_ref", "owner_ref", "access_boundary_ref", "purpose_ref",
        "retention_policy_ref", "retention_trigger_ref", "lifecycle_procedure_ref",
        "legal_hold_ref",
    )
    @classmethod
    def opaque_reference_only(cls, value):
        if not OPAQUE_REF.fullmatch(value):
            raise ValueError("references must be opaque ref: or synthetic: identifiers")
        return value

    @field_validator("domain_ids")
    @classmethod
    def unique_safe_domains(cls, value):
        if len(set(value)) != len(value):
            raise ValueError("copy domain identifiers must be unique")
        if any(not re.fullmatch(r"[a-z0-9][a-z0-9._-]*", item) for item in value):
            raise ValueError("copy domain identifiers must be safe opaque identifiers")
        return value

    @model_validator(mode="after")
    def require_hold_evidence(self):
        if self.legal_hold_status in {"active", "pending"} and not self.legal_hold_ref:
            raise ValueError("active or pending copy hold requires an evidence reference")
        if self.legal_hold_status == "none" and self.legal_hold_ref:
            raise ValueError("copy cannot cite a legal hold when its status is none")
        return self


class DomainDisposition(StrictModel):
    domain_id: str = Field(min_length=1, max_length=80, pattern=r"^[a-z0-9][a-z0-9._-]*$")
    inventory_status: Literal["present", "not_present", "out_of_scope"]
    scope_evidence_ref: str | None = None
    scope_determined_on: date | None = None

    @field_validator("scope_evidence_ref")
    @classmethod
    def opaque_scope_reference_only(cls, value):
        if value is not None and not OPAQUE_REF.fullmatch(value):
            raise ValueError("references must be opaque ref: or synthetic: identifiers")
        return value

    @model_validator(mode="after")
    def require_dated_scope_for_absence(self):
        if self.inventory_status == "present":
            if self.scope_evidence_ref or self.scope_determined_on:
                raise ValueError("present domain cannot use an absent-scope reference")
        elif not self.scope_evidence_ref or not self.scope_determined_on:
            raise ValueError("not-present or out-of-scope domain requires dated scope evidence")
        return self


class SurfaceReview(StrictModel):
    surface_id: str = Field(min_length=1, max_length=80, pattern=r"^[a-z0-9][a-z0-9._-]*$")
    deployment_status: Literal["deployed", "not_deployed", "out_of_scope"]
    owner_ref: str | None = None
    domains: list[DomainDisposition] = Field(min_length=1, max_length=20)
    copies: list[ManagedCopy] = Field(default_factory=list, max_length=200)

    @field_validator("owner_ref")
    @classmethod
    def opaque_optional_reference_only(cls, value):
        if value is not None and not OPAQUE_REF.fullmatch(value):
            raise ValueError("references must be opaque ref: or synthetic: identifiers")
        return value

    @model_validator(mode="after")
    def enforce_status_evidence(self):
        if self.deployment_status == "deployed":
            if not self.owner_ref or not self.copies:
                raise ValueError("deployed surface requires an owner and at least one inventoried copy")
        else:
            if self.copies:
                raise ValueError("not-deployed or out-of-scope surface cannot list managed copies")
            if self.owner_ref:
                raise ValueError("non-deployed surface cannot claim a deployed owner")
        allowed_domains = SURFACE_DOMAINS.get(self.surface_id)
        if allowed_domains is None:
            raise ValueError("unknown runtime surface identifier")
        domain_ids = [item.domain_id for item in self.domains]
        if len(domain_ids) != len(set(domain_ids)):
            raise ValueError("surface domain identifiers must be unique")
        if set(domain_ids) != allowed_domains:
            raise ValueError("surface must disposition every mapped lifecycle domain exactly once")
        dispositions = {item.domain_id: item for item in self.domains}
        present_domains = {key for key, item in dispositions.items() if item.inventory_status == "present"}
        expected_status = (
            "deployed" if present_domains else
            "out_of_scope" if all(item.inventory_status == "out_of_scope" for item in self.domains) else
            "not_deployed"
        )
        if self.deployment_status != expected_status:
            raise ValueError("surface deployment status conflicts with its domain dispositions")
        copied_domains = set()
        for copy in self.copies:
            if not set(copy.domain_ids) <= allowed_domains:
                raise ValueError("copy domain does not map to its runtime surface")
            copied_domains.update(copy.domain_ids)
        if copied_domains != present_domains:
            raise ValueError("copy domains must match present domain dispositions exactly")
        return self


class DeploymentSpecificSurfaceReview(StrictModel):
    surface_ref: str
    surface_kind: Literal[
        "provider_backup", "replica", "log_sink", "temporary_storage", "kms_service",
        "recipient_system", "operator_workstation", "export_destination", "other",
    ]
    deployment_status: Literal["deployed", "not_deployed", "out_of_scope"]
    owner_ref: str | None = None
    domains: list[DomainDisposition] = Field(min_length=1, max_length=40)
    copies: list[ManagedCopy] = Field(default_factory=list, max_length=400)

    @field_validator("surface_ref", "owner_ref")
    @classmethod
    def opaque_external_reference_only(cls, value):
        if value is not None and not OPAQUE_REF.fullmatch(value):
            raise ValueError("deployment-specific surface and owner references must be opaque")
        return value

    @model_validator(mode="after")
    def reconcile_external_domains_and_copies(self):
        ids = [item.domain_id for item in self.domains]
        if len(ids) != len(set(ids)):
            raise ValueError("deployment-specific surface domain identifiers must be unique")
        dispositions = {item.domain_id: item for item in self.domains}
        present_domains = {key for key, item in dispositions.items() if item.inventory_status == "present"}
        expected_status = (
            "deployed" if present_domains else
            "out_of_scope" if all(item.inventory_status == "out_of_scope" for item in self.domains) else
            "not_deployed"
        )
        if self.deployment_status != expected_status:
            raise ValueError("deployment-specific surface status conflicts with its domain dispositions")
        if present_domains and (not self.owner_ref or not self.copies):
            raise ValueError("deployed external surface requires an owner and inventoried copies")
        if not present_domains and (self.owner_ref or self.copies):
            raise ValueError("non-deployed external surface cannot list an owner or copies")
        copied_domains = {domain for copy in self.copies for domain in copy.domain_ids}
        if copied_domains != present_domains:
            raise ValueError("external copy domains must match present domain dispositions exactly")
        return self


class ReviewManifest(StrictModel):
    format: Literal["computecredit-runtime-data-surface-deployment-review/1"]
    evidence_kind: Literal["synthetic", "institutional"]
    institution_ref: str
    deployment_ref: str
    prepared_on: date
    prepared_by_ref: str
    reviewed_on: date
    independent_reviewer_ref: str
    review_decision: Literal["open", "accepted", "rejected"]
    review_record_ref: str
    surfaces: list[SurfaceReview] = Field(min_length=1)
    deployment_specific_surfaces: list[DeploymentSpecificSurfaceReview] = Field(default_factory=list, max_length=100)

    @field_validator("institution_ref", "deployment_ref", "prepared_by_ref", "independent_reviewer_ref", "review_record_ref")
    @classmethod
    def opaque_reference_only(cls, value):
        if not OPAQUE_REF.fullmatch(value):
            raise ValueError("references must be opaque ref: or synthetic: identifiers")
        return value

    @model_validator(mode="after")
    def check_coverage_and_chronology(self):
        if self.independent_reviewer_ref == self.prepared_by_ref:
            raise ValueError("preparer and independent reviewer must differ")
        if self.reviewed_on < self.prepared_on:
            raise ValueError("review cannot predate preparation")
        ids = [item.surface_id for item in self.surfaces]
        if len(set(ids)) != len(ids):
            raise ValueError("runtime surface identifiers must be unique")
        external_refs = [item.surface_ref for item in self.deployment_specific_surfaces]
        if len(set(external_refs)) != len(external_refs):
            raise ValueError("deployment-specific surface references must be unique")
        missing = set(SURFACE_DOMAINS) - set(ids)
        if missing:
            raise ValueError("runtime surfaces are missing: " + ", ".join(sorted(missing)))
        copy_ids = [
            copy.copy_id
            for surface in [*self.surfaces, *self.deployment_specific_surfaces]
            for copy in surface.copies
        ]
        if len(set(copy_ids)) != len(copy_ids):
            raise ValueError("managed copy identifiers must be unique across the deployment")
        for surface in self.surfaces:
            for disposition in surface.domains:
                if disposition.scope_determined_on and not self.prepared_on <= disposition.scope_determined_on <= self.reviewed_on:
                    raise ValueError("scope determination date must fall within the review period")
            for copy in surface.copies:
                if copy.next_review_on < self.reviewed_on:
                    raise ValueError("copy review date cannot predate the deployment review")
        for surface in self.deployment_specific_surfaces:
            for disposition in surface.domains:
                if disposition.scope_determined_on and not self.prepared_on <= disposition.scope_determined_on <= self.reviewed_on:
                    raise ValueError("scope determination date must fall within the review period")
            for copy in surface.copies:
                if copy.next_review_on < self.reviewed_on:
                    raise ValueError("copy review date cannot predate the deployment review")
        if self.evidence_kind == "synthetic" and self.review_decision == "accepted":
            raise ValueError("synthetic evidence cannot declare institutional review acceptance")
        return self


def evaluate(raw: str) -> dict:
    parsed = strict_json_loads(raw)
    value = ReviewManifest.model_validate_json(json.dumps(parsed, allow_nan=False))
    copies = [copy for surface in value.surfaces for copy in surface.copies]
    external_copies = [copy for surface in value.deployment_specific_surfaces for copy in surface.copies]
    return {
        "format": FORMAT,
        "status": (
            "REVIEW_OPEN" if value.review_decision == "open" else
            "DECLARED_ACCEPTANCE_REQUIRES_EXTERNAL_VALIDATION" if value.review_decision == "accepted" else
            "DECLARED_REJECTION_REQUIRES_EXTERNAL_VALIDATION"
        ),
        "evidence_kind": value.evidence_kind,
        "institution_ref": value.institution_ref,
        "deployment_ref": value.deployment_ref,
        "review_decision": value.review_decision,
        "surface_count": len(value.surfaces),
        "deployment_specific_surface_count": len(value.deployment_specific_surfaces),
        "deployment_statuses": {
            item.surface_id: item.deployment_status for item in sorted(value.surfaces, key=lambda item: item.surface_id)
        },
        "deployment_specific_surface_statuses": {
            item.surface_ref: item.deployment_status
            for item in sorted(value.deployment_specific_surfaces, key=lambda item: item.surface_ref)
        },
        "domain_inventory_statuses": {
            item.surface_id: {
                domain.domain_id: domain.inventory_status for domain in sorted(item.domains, key=lambda row: row.domain_id)
            }
            for item in sorted(value.surfaces, key=lambda row: row.surface_id)
        },
        "deployment_specific_domain_inventory_statuses": {
            item.surface_ref: {
                domain.domain_id: domain.inventory_status for domain in sorted(item.domains, key=lambda row: row.domain_id)
            }
            for item in sorted(value.deployment_specific_surfaces, key=lambda row: row.surface_ref)
        },
        "copy_count": len(copies) + len(external_copies),
        "copy_types": sorted({copy.copy_type for copy in [*copies, *external_copies]}),
        "domains_inventoried": sorted({domain for copy in [*copies, *external_copies] for domain in copy.domain_ids}),
        "next_review_dates_recorded": len(copies) + len(external_copies),
        "acceptance_scope": "DECLARED_REVIEW_ONLY; REFERENCES_NOT_AUTHENTICATED; PROVIDER_COPY_COMPLETENESS_NOT_AUTHENTICATED",
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    args = parser.parse_args(argv)
    try:
        report = evaluate(args.manifest.read_text(encoding="utf-8"))
        print(json.dumps(report, indent=2, sort_keys=True))
        return 0 if report["status"] != "DECLARED_REJECTION_REQUIRES_EXTERNAL_VALIDATION" else 1
    except (OSError, UnicodeDecodeError, ValueError, ValidationError):
        print(json.dumps({
            "format": FORMAT,
            "status": "INVALID",
            "error": "manifest could not be validated; inspect it in the authorized local environment",
            "acceptance_scope": "NO_DEPLOYMENT_EVIDENCE_AUTHENTICATED",
        }, indent=2, sort_keys=True))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
