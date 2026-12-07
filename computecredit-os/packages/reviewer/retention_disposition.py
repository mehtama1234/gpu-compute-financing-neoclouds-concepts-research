"""Validate retention/disposition review manifests without executing deletion."""

from __future__ import annotations

import argparse
from datetime import date
import json
from pathlib import Path
import re
import sys
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

FORMAT = "computecredit-retention-disposition-review/1"
OPAQUE_REF = re.compile(r"^(?:ref|synthetic):[A-Za-z0-9._:/-]{1,180}$")
REQUIRED_DATA_DOMAINS = frozenset({
    "business_decision_records",
    "access_audit",
    "recovery_vault",
    "custodian_assertion_use",
    "source_manifests_uploads",
    "screening_telemetry",
    "database_backups_wal",
    "signing_identity_material",
    "external_evidence_exports",
})
DOMAIN_RUNTIME_SURFACES = {
    "business_decision_records": {"application_database", "uploaded_document_ingest"},
    "access_audit": {
        "application_database",
        "audited_response_spool_and_logging",
        "browser_idempotency_storage",
    },
    "recovery_vault": {"application_database", "external_aws_kms"},
    "custodian_assertion_use": {"application_database"},
    "source_manifests_uploads": {"uploaded_document_ingest"},
    "screening_telemetry": {"screening_snapshot_file_and_feed"},
    "database_backups_wal": {"application_database"},
    "signing_identity_material": {"external_aws_kms"},
    "external_evidence_exports": {"audited_response_spool_and_logging"},
}


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class CopyDisposition(StrictModel):
    copy_class: str = Field(min_length=1, max_length=80, pattern=r"^[a-z0-9][a-z0-9._-]*$")
    inventory_ref: str
    artifact_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    decision: Literal["retain", "delete", "minimize", "legal_hold", "not_present"]
    decision_ref: str
    disposition_on: date
    approved_by_ref: str | None = None
    actioned_by_ref: str | None = None
    approved_method_ref: str | None = None
    verification_ref: str | None = None
    verified_by_ref: str | None = None
    verified_on: date | None = None
    expiry_or_review_on: date | None = None

    @field_validator(
        "inventory_ref", "decision_ref", "approved_by_ref", "actioned_by_ref",
        "approved_method_ref", "verification_ref", "verified_by_ref",
    )
    @classmethod
    def opaque_reference_only(cls, value):
        if value is not None and not OPAQUE_REF.fullmatch(value):
            raise ValueError("references must be opaque ref: or synthetic: identifiers")
        return value

    @model_validator(mode="after")
    def require_procedure_evidence(self):
        if self.decision in {"delete", "minimize"} and not self.approved_method_ref:
            raise ValueError("delete/minimize disposition requires an approved method reference")
        if self.decision in {"delete", "minimize", "not_present"} and not self.verification_ref:
            raise ValueError("disposition requires an independent verification reference")
        if self.decision in {"delete", "minimize"}:
            if not all((self.approved_by_ref, self.actioned_by_ref, self.verified_by_ref, self.verified_on)):
                raise ValueError("delete/minimize disposition requires approver, operator, and dated verifier")
            actors = {self.approved_by_ref, self.actioned_by_ref, self.verified_by_ref}
            if len(actors) != 3:
                raise ValueError("approver, operator, and verifier must be distinct")
        elif self.decision == "legal_hold" and not self.approved_by_ref:
            raise ValueError("legal hold disposition requires an approval reference")
        elif self.decision == "not_present" and not all((self.verified_by_ref, self.verified_on)):
            raise ValueError("not-present disposition requires a dated verifier")
        if self.verification_ref and (not self.verified_by_ref or not self.verified_on):
            raise ValueError("verification evidence requires verifier identity and date")
        if self.decision in {"retain", "legal_hold"} and not self.expiry_or_review_on:
            raise ValueError("retained or held copy requires an expiry or review date")
        return self


class DataClass(StrictModel):
    class_id: str = Field(min_length=1, max_length=80, pattern=r"^[a-z0-9][a-z0-9._-]*$")
    domain_id: str = Field(min_length=1, max_length=80, pattern=r"^[a-z0-9][a-z0-9._-]*$")
    runtime_surface_ids: list[str] = Field(default_factory=list, max_length=10)
    additional_surface_refs: list[str] = Field(default_factory=list, max_length=20)
    inventory_status: Literal["present", "not_present", "out_of_scope"]
    coverage_ref: str
    scope_basis_ref: str | None = None
    record_scope_ref: str
    policy_ref: str
    policy_effective_on: date
    owner_ref: str
    retention_trigger_ref: str
    legal_hold_decision: Literal["none", "active", "pending"]
    legal_hold_ref: str
    copies: list[CopyDisposition] = Field(default_factory=list)

    @field_validator("runtime_surface_ids")
    @classmethod
    def known_runtime_surface_ids(cls, value):
        if any(not re.fullmatch(r"[a-z0-9][a-z0-9._-]*", item) for item in value):
            raise ValueError("runtime surface identifiers must be safe opaque identifiers")
        return value

    @field_validator("additional_surface_refs")
    @classmethod
    def opaque_additional_surface_refs(cls, value):
        if any(not OPAQUE_REF.fullmatch(item) for item in value):
            raise ValueError("additional surface references must be opaque ref: or synthetic: identifiers")
        return value

    @field_validator(
        "coverage_ref", "scope_basis_ref", "record_scope_ref", "policy_ref",
        "owner_ref", "retention_trigger_ref", "legal_hold_ref",
    )
    @classmethod
    def opaque_reference_only(cls, value):
        if not OPAQUE_REF.fullmatch(value):
            raise ValueError("references must be opaque ref: or synthetic: identifiers")
        return value

    @model_validator(mode="after")
    def ensure_hold_covers_each_copy(self):
        allowed_surfaces = DOMAIN_RUNTIME_SURFACES.get(self.domain_id)
        if allowed_surfaces is not None:
            if not self.runtime_surface_ids:
                raise ValueError("repository-known domain requires a runtime surface link")
            if not set(self.runtime_surface_ids) <= allowed_surfaces:
                raise ValueError("runtime surface does not map to the selected repository domain")
        elif not self.additional_surface_refs:
            raise ValueError("deployment-specific domain requires an external surface reference")
        if len(set(self.runtime_surface_ids)) != len(self.runtime_surface_ids):
            raise ValueError("runtime surface identifiers must be unique")
        if len(set(self.additional_surface_refs)) != len(self.additional_surface_refs):
            raise ValueError("additional surface references must be unique")
        if self.inventory_status == "present" and not self.copies:
            raise ValueError("present data domain must inventory at least one copy")
        if self.inventory_status != "present" and self.copies:
            raise ValueError("not-present or out-of-scope domain cannot list copies")
        if self.inventory_status != "present" and not self.scope_basis_ref:
            raise ValueError("not-present or out-of-scope domain requires supporting evidence")
        copy_ids = [copy.copy_class for copy in self.copies]
        if len(set(copy_ids)) != len(copy_ids):
            raise ValueError("copy classes must be unique within a data class")
        if self.legal_hold_decision in {"active", "pending"} and any(
            copy.decision not in {"legal_hold", "not_present"} for copy in self.copies
        ):
            raise ValueError("active or pending legal hold must cover every extant copy")
        if self.legal_hold_decision == "none" and any(
            copy.decision == "legal_hold" for copy in self.copies
        ):
            raise ValueError("copy cannot be held when class-level hold decision is none")
        return self


class ReviewManifest(StrictModel):
    format: Literal["computecredit-retention-disposition-review/1"]
    evidence_kind: Literal["synthetic", "institutional"]
    institution_ref: str
    deployment_ref: str
    prepared_on: date
    prepared_by_ref: str
    reviewed_on: date
    independent_reviewer_ref: str
    review_decision: Literal["open", "accepted", "rejected"]
    review_record_ref: str
    classes: list[DataClass] = Field(min_length=1)

    @field_validator("institution_ref", "deployment_ref", "prepared_by_ref", "independent_reviewer_ref", "review_record_ref")
    @classmethod
    def opaque_reference_only(cls, value):
        if not OPAQUE_REF.fullmatch(value):
            raise ValueError("references must be opaque ref: or synthetic: identifiers")
        return value

    @model_validator(mode="after")
    def check_review_chronology(self):
        if self.independent_reviewer_ref == self.prepared_by_ref:
            raise ValueError("preparer and independent reviewer must differ")
        if self.reviewed_on < self.prepared_on:
            raise ValueError("review cannot predate preparation")
        class_ids = [item.class_id for item in self.classes]
        if len(set(class_ids)) != len(class_ids):
            raise ValueError("data class identifiers must be unique")
        domain_ids = [item.domain_id for item in self.classes]
        if len(set(domain_ids)) != len(domain_ids):
            raise ValueError("data domain identifiers must be unique")
        missing_domains = REQUIRED_DATA_DOMAINS - set(domain_ids)
        if missing_domains:
            raise ValueError("required repository data domains are missing: " + ", ".join(sorted(missing_domains)))
        if any(item.policy_effective_on > self.reviewed_on for item in self.classes):
            raise ValueError("policy cannot take effect after the review date")
        for item in self.classes:
            for copy in item.copies:
                if copy.disposition_on < item.policy_effective_on:
                    raise ValueError("copy disposition predates the applicable policy")
                if copy.disposition_on > self.reviewed_on:
                    raise ValueError("copy disposition postdates the review")
                if copy.verified_on and copy.verified_on < copy.disposition_on:
                    raise ValueError("copy verification predates its disposition")
                if copy.verified_on and copy.verified_on > self.reviewed_on:
                    raise ValueError("copy verification postdates the review")
        if self.evidence_kind == "synthetic" and self.review_decision == "accepted":
            raise ValueError("synthetic evidence cannot declare institutional review acceptance")
        return self


def evaluate(raw: str) -> dict:
    value = ReviewManifest.model_validate_json(raw)
    return {
        "format": FORMAT,
        "status": (
            "REVIEW_OPEN" if value.review_decision == "open" else
            "DECLARED_ACCEPTANCE_REQUIRES_EXTERNAL_VALIDATION" if value.review_decision == "accepted" else
            "DECLARED_REJECTION_REQUIRES_EXTERNAL_VALIDATION"
        ),
        "declared_review_decision": value.review_decision,
        "evidence_kind": value.evidence_kind,
        "institution_ref": value.institution_ref,
        "deployment_ref": value.deployment_ref,
        "class_count": len(value.classes),
        "data_domains": sorted(item.domain_id for item in value.classes),
        "runtime_surface_links": {
            item.domain_id: sorted(item.runtime_surface_ids)
            for item in value.classes
        },
        "additional_surface_links": {
            item.domain_id: sorted(item.additional_surface_refs)
            for item in value.classes
        },
        "required_repository_domains_covered": sorted(REQUIRED_DATA_DOMAINS),
        "copy_count": sum(len(item.copies) for item in value.classes),
        "acceptance_scope": "DECLARED_REVIEW_ONLY; REFERENCES_NOT_AUTHENTICATED; NO_DELETION_EXECUTED",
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
        # Validation exceptions may contain rejected field values. Never echo
        # manifest content into terminal or CI logs.
        print(json.dumps({"format": FORMAT, "status": "INVALID", "error": "manifest could not be validated; inspect it in the authorized local environment", "acceptance_scope": "NO_DELETION_EXECUTED"}, indent=2, sort_keys=True))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
