"""Validate and summarize a lender replay study without importing source records.

The input is intended for local handling. It contains aggregate measures,
pseudonymous references, and evidence digests only; it never authenticates
authorization, source systems, reviewers, or institutional acceptance.
"""

import argparse
from datetime import date
import json
from pathlib import Path
import re
import statistics
import sys
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StringConstraints,
    field_validator,
    model_validator,
)

FORMAT = "computecredit-lender-pilot-measurement/1"
SHA256 = re.compile(r"^[0-9a-f]{64}$")
ParticipantRef = Annotated[
    str,
    StringConstraints(min_length=1, max_length=100, pattern=r"^participant:[A-Za-z0-9._:-]+$"),
]


class OpaqueReference(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reference: str = Field(min_length=1, max_length=500)
    sha256: str

    @field_validator("reference")
    @classmethod
    def no_path_or_identity(cls, value):
        if not (value.startswith("protected://") or value.startswith("ref:")):
            raise ValueError("references must use protected:// or ref: identifiers")
        if ".." in value.split("/") or "\\" in value or "@" in value:
            raise ValueError("references cannot contain paths or email addresses")
        return value

    @field_validator("sha256")
    @classmethod
    def valid_digest(cls, value):
        if not SHA256.fullmatch(value):
            raise ValueError("sha256 must be 64 lowercase hexadecimal characters")
        return value


class Measures(BaseModel):
    model_config = ConfigDict(extra="forbid")

    elapsed_review_seconds: StrictInt | None = Field(default=None, ge=0, le=31_536_000)
    analyst_seconds: StrictInt | None = Field(default=None, ge=0, le=31_536_000)
    false_holds: StrictInt | None = Field(default=None, ge=0, le=10_000)
    missed_exceptions: StrictInt | None = Field(default=None, ge=0, le=10_000)
    reviewer_citation_gaps: StrictInt | None = Field(default=None, ge=0, le=10_000)
    funding_condition_changes: StrictInt | None = Field(default=None, ge=0, le=10_000)
    borrower_evidence_requests: StrictInt | None = Field(default=None, ge=0, le=10_000)
    borrower_resubmissions: StrictInt | None = Field(default=None, ge=0, le=10_000)
    borrower_evidence_seconds: StrictInt | None = Field(default=None, ge=0, le=31_536_000)


class Reproduction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    attempted: StrictBool
    rack_calls_match: StrictBool | None = None
    exposure_match: StrictBool | None = None
    required_actions_match: StrictBool | None = None
    source_citations_match: StrictBool | None = None
    before_deadline: StrictBool | None = None

    @model_validator(mode="after")
    def complete_attempt(self):
        results = (
            self.rack_calls_match,
            self.exposure_match,
            self.required_actions_match,
            self.source_citations_match,
            self.before_deadline,
        )
        if self.attempted and any(result is None for result in results):
            raise ValueError("an attempted replay requires every comparison result")
        if not self.attempted and any(result is not None for result in results):
            raise ValueError("an unattempted replay cannot contain comparison results")
        return self

    @property
    def reproduced_before_deadline(self):
        return self.attempted and all(
            result is True
            for result in (
                self.rack_calls_match,
                self.exposure_match,
                self.required_actions_match,
                self.source_citations_match,
                self.before_deadline,
            )
        )


class ReviewRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    review_ref: str = Field(min_length=1, max_length=100, pattern=r"^(review|ref):[A-Za-z0-9._:-]+$")
    review_type: Literal["clean_draw", "delay", "waiver"]
    completeness: Literal["complete", "incomplete"]
    baseline: Measures
    pilot: Measures
    draw_packet: OpaqueReference
    baseline_source: OpaqueReference
    pilot_source: OpaqueReference
    reproduction: Reproduction
    independent_replay: OpaqueReference | None = None

    @model_validator(mode="after")
    def replay_artifact_binding(self):
        if self.reproduction.attempted != (self.independent_replay is not None):
            raise ValueError(
                "attempted reviews require a replay artifact; unattempted reviews cannot cite one"
            )
        if self.completeness == "complete":
            missing = [
                name
                for name in METRICS
                if getattr(self.baseline, name) is None or getattr(self.pilot, name) is None
            ]
            if missing:
                raise ValueError(
                    "complete reviews require baseline and pilot values for every metric: "
                    + ", ".join(missing)
                )
            if not self.reproduction.attempted:
                raise ValueError("complete reviews require an attempted independent replay")
        return self


class AuthorizedParticipant(BaseModel):
    model_config = ConfigDict(extra="forbid")

    participant_ref: ParticipantRef
    role: Literal["institution_owner", "preparer", "independent_reviewer", "data_custodian"]


class StudyAuthorization(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evidence: OpaqueReference
    approved_on: date
    expires_on: date
    retention_until: date
    purpose: Literal["historical_draw_delay_waiver_replay"]
    scope: list[
        Literal[
            "decision_packet_metadata",
            "baseline_workflow_measures",
            "pilot_workflow_measures",
            "independent_replay_results",
        ]
    ] = Field(min_length=4, max_length=4)
    processing: Literal["institution_controlled_local", "approved_sanitized_transfer"]
    owner_ref: str = Field(min_length=1, max_length=100, pattern=r"^participant:[A-Za-z0-9._:-]+$")
    participants: list[AuthorizedParticipant] = Field(min_length=3, max_length=20)

    @model_validator(mode="after")
    def complete_scope(self):
        if len(self.scope) != len(set(self.scope)) or set(self.scope) != {
            "decision_packet_metadata",
            "baseline_workflow_measures",
            "pilot_workflow_measures",
            "independent_replay_results",
        }:
            raise ValueError("authorization scope must cover each required study data category once")
        participant_refs = [participant.participant_ref for participant in self.participants]
        participant_roles = [participant.role for participant in self.participants]
        if len(participant_refs) != len(set(participant_refs)):
            raise ValueError("authorized participant references must be unique")
        required_roles = {"institution_owner", "preparer", "independent_reviewer"}
        if not required_roles.issubset(participant_roles):
            raise ValueError("authorization must include owner, preparer, and independent reviewer roles")
        if len(participant_roles) != len(set(participant_roles)):
            raise ValueError("each approved participant must have one unique study role")
        owner = next(
            (p for p in self.participants if p.role == "institution_owner"), None
        )
        if owner is None or owner.participant_ref != self.owner_ref:
            raise ValueError("authorization owner reference must match the institution owner")
        preparer = next(p for p in self.participants if p.role == "preparer")
        reviewer = next(p for p in self.participants if p.role == "independent_reviewer")
        if preparer.participant_ref == reviewer.participant_ref:
            raise ValueError("preparer and independent reviewer must be different participants")
        if self.expires_on < self.approved_on:
            raise ValueError("authorization expiry precedes approval")
        if self.retention_until < self.approved_on:
            raise ValueError("retention end precedes approval")
        return self


class PilotMeasurement(BaseModel):
    model_config = ConfigDict(extra="forbid")

    format: Literal["computecredit-lender-pilot-measurement/1"]
    classification: Literal["SYNTHETIC_SCENARIO", "AUTHORIZED_INSTITUTIONAL_RECORDS"]
    study_ref: str = Field(min_length=1, max_length=100, pattern=r"^(study|ref):[A-Za-z0-9._:-]+$")
    institution_ref: str = Field(min_length=1, max_length=100, pattern=r"^institution:[A-Za-z0-9._:-]+$")
    captured_on: date
    authorization: StudyAuthorization | None = None
    reviews: list[ReviewRecord] = Field(min_length=3, max_length=1000)

    @model_validator(mode="after")
    def scope_and_authorization(self):
        ids = [review.review_ref for review in self.reviews]
        if len(ids) != len(set(ids)):
            raise ValueError("review references must be unique")
        kinds = {review.review_type for review in self.reviews}
        if kinds != {"clean_draw", "delay", "waiver"}:
            raise ValueError("study must include clean draw, delay, and waiver reviews")
        if self.classification == "AUTHORIZED_INSTITUTIONAL_RECORDS":
            if self.authorization is None:
                raise ValueError("authorized records require a structured authorization scope")
            if not self.authorization.evidence.reference.startswith("protected://"):
                raise ValueError("authorized records require a protected authorization reference")
            if not self.authorization.approved_on <= self.captured_on <= self.authorization.expires_on:
                raise ValueError("study capture date is outside the authorization period")
            if self.authorization.retention_until < self.captured_on:
                raise ValueError("study capture falls after the approved retention period")
            if any(
                not reference.reference.startswith("protected://")
                for review in self.reviews
                for reference in (
                    review.draw_packet,
                    review.baseline_source,
                    review.pilot_source,
                    *([review.independent_replay] if review.independent_replay else []),
                )
            ):
                raise ValueError("authorized study sources require protected references")
        if self.classification == "SYNTHETIC_SCENARIO" and self.authorization is not None:
            raise ValueError("synthetic scenarios cannot declare institutional authorization")
        if self.classification == "SYNTHETIC_SCENARIO" and any(
            not reference.reference.startswith("ref:")
            for review in self.reviews
            for reference in (
                review.draw_packet,
                review.baseline_source,
                review.pilot_source,
                *([review.independent_replay] if review.independent_replay else []),
            )
        ):
            raise ValueError("synthetic study sources must use ref: placeholders")
        return self


METRICS = tuple(Measures.model_fields)


def summarize(packet: PilotMeasurement):
    records = packet.reviews
    denominator = len(records)
    reproduced = sum(item.reproduction.reproduced_before_deadline for item in records)
    result = {
        "format": FORMAT,
        "study_ref": packet.study_ref,
        "institution_ref": packet.institution_ref,
        "captured_on": packet.captured_on.isoformat(),
        "classification": packet.classification,
        "authorization_reference": (
            packet.authorization.evidence.reference if packet.authorization else None
        ),
        "authorized_processing": (
            packet.authorization.processing if packet.authorization else None
        ),
        "authorized_participant_count": (
            len(packet.authorization.participants) if packet.authorization else 0
        ),
        "authorized_participant_roles": (
            sorted(p.role for p in packet.authorization.participants)
            if packet.authorization
            else []
        ),
        "authorization_expires_on": (
            packet.authorization.expires_on.isoformat() if packet.authorization else None
        ),
        "retention_until": (
            packet.authorization.retention_until.isoformat() if packet.authorization else None
        ),
        "review_count": denominator,
        "incomplete_review_count": sum(item.completeness == "incomplete" for item in records),
        "reproduced_before_deadline_count": reproduced,
        "reproducibility_rate": reproduced / denominator,
        "review_artifact_links": [
            {
                "review_ref": record.review_ref,
                "review_type": record.review_type,
                "draw_packet_reference": record.draw_packet.reference,
                "draw_packet_sha256": record.draw_packet.sha256,
                "baseline_source_reference": record.baseline_source.reference,
                "baseline_source_sha256": record.baseline_source.sha256,
                "pilot_source_reference": record.pilot_source.reference,
                "pilot_source_sha256": record.pilot_source.sha256,
                "independent_replay_reference": (
                    record.independent_replay.reference
                    if record.independent_replay
                    else None
                ),
                "independent_replay_sha256": (
                    record.independent_replay.sha256
                    if record.independent_replay
                    else None
                ),
            }
            for record in records
        ],
        "metric_summaries": {},
        "scope": "DECLARED_MEASURES_AND_REFERENCES_ONLY; NO_SOURCE_AUTHENTICATION_OR_ACCEPTANCE",
        "institutional_acceptance": False,
    }
    for name in METRICS:
        summary = {}
        for process in ("baseline", "pilot"):
            observed = [
                getattr(getattr(record, process), name)
                for record in records
                if getattr(getattr(record, process), name) is not None
            ]
            summary[process] = {
                "observed_count": len(observed),
                "median": statistics.median(observed) if observed else None,
            }
        paired_deltas = [
            getattr(record.pilot, name) - getattr(record.baseline, name)
            for record in records
            if getattr(record.pilot, name) is not None
            and getattr(record.baseline, name) is not None
        ]
        summary["paired_pilot_minus_baseline"] = {
            "observed_count": len(paired_deltas),
            "median": statistics.median(paired_deltas) if paired_deltas else None,
        }
        result["metric_summaries"][name] = summary
    return result


def verify(path):
    packet = PilotMeasurement.model_validate_json(Path(path).read_text(encoding="utf-8"))
    return summarize(packet)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("packet", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.packet), indent=2, sort_keys=True))
    except Exception as exc:
        print(f"Lender pilot measurement rejected: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
