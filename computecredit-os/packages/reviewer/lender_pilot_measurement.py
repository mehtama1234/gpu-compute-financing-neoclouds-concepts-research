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
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    field_validator,
    model_validator,
)

FORMAT = "computecredit-lender-pilot-measurement/1"
SHA256 = re.compile(r"^[0-9a-f]{64}$")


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
    baseline_source: OpaqueReference
    pilot_source: OpaqueReference
    reproduction: Reproduction


class PilotMeasurement(BaseModel):
    model_config = ConfigDict(extra="forbid")

    format: Literal["computecredit-lender-pilot-measurement/1"]
    classification: Literal["SYNTHETIC_SCENARIO", "AUTHORIZED_INSTITUTIONAL_RECORDS"]
    study_ref: str = Field(min_length=1, max_length=100, pattern=r"^(study|ref):[A-Za-z0-9._:-]+$")
    institution_ref: str = Field(min_length=1, max_length=100, pattern=r"^institution:[A-Za-z0-9._:-]+$")
    captured_on: date
    authorization: OpaqueReference | None = None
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
            if self.authorization is None or not self.authorization.reference.startswith("protected://"):
                raise ValueError("authorized records require a protected authorization reference")
            if any(
                not reference.reference.startswith("protected://")
                for review in self.reviews
                for reference in (review.baseline_source, review.pilot_source)
            ):
                raise ValueError("authorized study sources require protected references")
        if self.classification == "SYNTHETIC_SCENARIO" and self.authorization is not None:
            raise ValueError("synthetic scenarios cannot declare institutional authorization")
        if self.classification == "SYNTHETIC_SCENARIO" and any(
            not reference.reference.startswith("ref:")
            for review in self.reviews
            for reference in (review.baseline_source, review.pilot_source)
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
        "authorization_reference": packet.authorization.reference if packet.authorization else None,
        "review_count": denominator,
        "incomplete_review_count": sum(item.completeness == "incomplete" for item in records),
        "reproduced_before_deadline_count": reproduced,
        "reproducibility_rate": reproduced / denominator,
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
