"""Validate an opaque-reference institutional identity-lifecycle review."""

from __future__ import annotations

import argparse
from datetime import date
import json
from pathlib import Path
import re
import sys
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from packages.reviewer.strict_json import loads as strict_json_loads

FORMAT = "computecredit-identity-lifecycle-review/1"
OPAQUE_REF = re.compile(r"^(?:ref|synthetic):[A-Za-z0-9._:/-]{1,180}$")
REQUIRED_CASES = frozenset({
    "joiner", "mover", "leaver", "grant_withdrawal", "signing_key_rotation",
    "gateway_outage", "mfa_account_recovery", "human_separation", "audit_session_inventory",
})
REVOCATION_CASES = frozenset({"mover", "leaver", "grant_withdrawal", "signing_key_rotation"})


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class CaseResult(StrictModel):
    case_id: Literal[
        "joiner", "mover", "leaver", "grant_withdrawal", "signing_key_rotation",
        "gateway_outage", "mfa_account_recovery", "human_separation", "audit_session_inventory",
    ]
    outcome: Literal["not_run", "pass", "fail", "inconclusive"]
    observed_on: date | None = None
    observer_ref: str | None = None
    evidence_ref: str | None = None
    measured_revocation_delay_seconds: int | None = Field(default=None, ge=0, le=86400)

    @field_validator("observer_ref", "evidence_ref")
    @classmethod
    def opaque_optional_reference_only(cls, value):
        if value is not None and not OPAQUE_REF.fullmatch(value):
            raise ValueError("references must be opaque ref: or synthetic: identifiers")
        return value

    @model_validator(mode="after")
    def require_result_evidence(self):
        if self.outcome in {"pass", "fail", "inconclusive"} and not all((self.observed_on, self.observer_ref, self.evidence_ref)):
            raise ValueError("executed identity case requires a dated observer and evidence reference")
        if self.outcome == "not_run" and any((self.observed_on, self.observer_ref, self.evidence_ref, self.measured_revocation_delay_seconds)):
            raise ValueError("not-run identity case cannot contain execution evidence")
        if self.case_id in REVOCATION_CASES and self.outcome == "pass" and self.measured_revocation_delay_seconds is None:
            raise ValueError("passing revocation case requires a measured delay")
        if self.case_id not in REVOCATION_CASES and self.measured_revocation_delay_seconds is not None:
            raise ValueError("revocation delay is only valid for a revocation case")
        return self


class Finding(StrictModel):
    finding_ref: str
    severity: Literal["low", "moderate", "high", "critical"]
    owner_ref: str
    opened_on: date
    due_on: date
    status: Literal["open", "closed"]
    closure_ref: str | None = None
    closed_on: date | None = None
    verifier_ref: str | None = None

    @field_validator("finding_ref", "owner_ref", "closure_ref", "verifier_ref")
    @classmethod
    def opaque_finding_reference_only(cls, value):
        if value is not None and not OPAQUE_REF.fullmatch(value):
            raise ValueError("references must be opaque ref: or synthetic: identifiers")
        return value

    @model_validator(mode="after")
    def check_closure_record(self):
        if self.due_on < self.opened_on:
            raise ValueError("finding due date cannot predate its opening")
        if self.status == "open" and any((self.closure_ref, self.closed_on, self.verifier_ref)):
            raise ValueError("open finding cannot contain closure fields")
        if self.status == "closed" and not all((self.closure_ref, self.closed_on, self.verifier_ref)):
            raise ValueError("closed finding requires closure evidence, date, and verifier")
        if self.closed_on and self.closed_on < self.opened_on:
            raise ValueError("finding closure cannot predate opening")
        return self


class ReviewManifest(StrictModel):
    format: Literal["computecredit-identity-lifecycle-review/1"]
    evidence_kind: Literal["synthetic", "institutional"]
    institution_ref: str
    deployment_ref: str
    prepared_on: date
    prepared_by_ref: str
    reviewed_on: date
    independent_reviewer_ref: str
    maximum_revocation_delay_seconds: int = Field(ge=0, le=86400)
    review_decision: Literal["open", "accepted", "rejected"]
    accepted_on: date | None = None
    acceptor_ref: str | None = None
    review_record_ref: str
    cases: list[CaseResult] = Field(min_length=1, max_length=20)
    findings: list[Finding] = Field(default_factory=list, max_length=500)

    @field_validator(
        "institution_ref", "deployment_ref", "prepared_by_ref", "independent_reviewer_ref",
        "acceptor_ref", "review_record_ref",
    )
    @classmethod
    def opaque_reference_only(cls, value):
        if value is not None and not OPAQUE_REF.fullmatch(value):
            raise ValueError("references must be opaque ref: or synthetic: identifiers")
        return value

    @model_validator(mode="after")
    def check_coverage_and_acceptance(self):
        if self.independent_reviewer_ref == self.prepared_by_ref:
            raise ValueError("preparer and independent reviewer must differ")
        if self.reviewed_on < self.prepared_on:
            raise ValueError("review cannot predate preparation")
        case_ids = [case.case_id for case in self.cases]
        if len(case_ids) != len(set(case_ids)):
            raise ValueError("identity lifecycle cases must be unique")
        missing = REQUIRED_CASES - set(case_ids)
        if missing:
            raise ValueError("required identity lifecycle cases are missing: " + ", ".join(sorted(missing)))
        if any(case.observed_on and not self.prepared_on <= case.observed_on <= self.reviewed_on for case in self.cases):
            raise ValueError("identity case date must fall within the review period")
        if any(
            case.outcome == "pass"
            and case.measured_revocation_delay_seconds is not None
            and case.measured_revocation_delay_seconds > self.maximum_revocation_delay_seconds
            for case in self.cases
        ):
            raise ValueError("passing revocation case exceeds the institution-declared maximum")
        finding_refs = [finding.finding_ref for finding in self.findings]
        if len(finding_refs) != len(set(finding_refs)):
            raise ValueError("finding references must be unique")
        if any(finding.opened_on < self.prepared_on or finding.opened_on > self.reviewed_on for finding in self.findings):
            raise ValueError("finding date must fall within the review period")
        if any(finding.closed_on and finding.closed_on > self.reviewed_on for finding in self.findings):
            raise ValueError("finding closure cannot postdate the review")
        if self.review_decision == "accepted":
            if self.evidence_kind == "synthetic":
                raise ValueError("synthetic evidence cannot declare institutional review acceptance")
            if any(case.outcome != "pass" for case in self.cases):
                raise ValueError("identity review cannot be accepted unless every required case passes")
            if any(finding.status != "closed" for finding in self.findings):
                raise ValueError("identity review cannot be accepted with open findings")
            if not self.accepted_on or not self.acceptor_ref or self.accepted_on < self.reviewed_on:
                raise ValueError("acceptance requires a dated institution acceptor after review")
            if self.acceptor_ref in {self.prepared_by_ref, self.independent_reviewer_ref}:
                raise ValueError("preparer, reviewer, and acceptor must be distinct")
        elif self.accepted_on or self.acceptor_ref:
            raise ValueError("non-accepted review cannot include acceptance fields")
        return self


def evaluate(raw: str) -> dict:
    parsed = strict_json_loads(raw)
    value = ReviewManifest.model_validate_json(json.dumps(parsed, allow_nan=False))
    delays = {
        item.case_id: item.measured_revocation_delay_seconds
        for item in value.cases if item.measured_revocation_delay_seconds is not None
    }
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
        "prepared_on": value.prepared_on.isoformat(),
        "reviewed_on": value.reviewed_on.isoformat(),
        "review_decision": value.review_decision,
        "required_case_count": len(REQUIRED_CASES),
        "case_outcomes": {case.case_id: case.outcome for case in sorted(value.cases, key=lambda item: item.case_id)},
        "revocation_delay_measurements_seconds": delays,
        "maximum_revocation_delay_seconds": value.maximum_revocation_delay_seconds,
        "open_finding_count": sum(finding.status == "open" for finding in value.findings),
        "closed_finding_count": sum(finding.status == "closed" for finding in value.findings),
        "acceptance_scope": "DECLARED_REVIEW_ONLY; REFERENCES_NOT_AUTHENTICATED; GATEWAY_BEHAVIOR_AND_HUMAN_ACCEPTANCE_NOT_AUTHENTICATED",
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
            "error": "identity review manifest could not be validated; inspect it in the authorized local environment",
            "acceptance_scope": "NO_IDENTITY_CONTROL_EVIDENCE_AUTHENTICATED",
        }, indent=2, sort_keys=True))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
