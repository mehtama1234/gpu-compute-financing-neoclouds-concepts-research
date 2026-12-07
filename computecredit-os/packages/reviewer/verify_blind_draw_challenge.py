"""Validate a source-only synthetic draw challenge without evaluating calls."""

import argparse
from datetime import date
import hashlib
import json
from pathlib import Path
import sys
from typing import Literal

from pydantic import Field, model_validator

from apps.api.schema import RequestModel
from packages.draw_policy.review import DrawRequest, EvidenceInput, RackLine
from packages.reviewer.strict_json import loads as strict_json_loads

FORMAT = "computecredit-blind-draw-challenge/1"


class ChallengeRequest(RequestModel):
    reference: str = Field(min_length=1, max_length=100)
    as_of: date
    policy: Literal["rack-draw/2"]
    racks: list[RackLine] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def validate_draw_request(self):
        DrawRequest(reference=self.reference, as_of=self.as_of, racks=self.racks)
        return self


class BlindDrawChallenge(RequestModel):
    format: Literal["computecredit-blind-draw-challenge/1"]
    evidence_classification: Literal["SYNTHETIC_SCENARIO"]
    scenario_label: str = Field(min_length=1, max_length=160)
    facility_reference: str | None = Field(default=None, min_length=1, max_length=160)
    draw_request: ChallengeRequest
    sources: list[EvidenceInput] = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def validate_source_scope(self):
        request_pairs = {
            (line.rack, line.order) for line in self.draw_request.racks
        }
        source_pairs = {(source.rack, source.order) for source in self.sources}
        if not source_pairs.issubset(request_pairs):
            raise ValueError("Challenge sources include an out-of-scope rack or order")
        if any(source.synthetic is not True for source in self.sources):
            raise ValueError("Every challenge source must be explicitly synthetic")
        missing_pairs = request_pairs - source_pairs
        if missing_pairs:
            raise ValueError("Every requested rack/order pair needs a source packet")
        return self


def validate(path: Path) -> dict:
    raw = path.read_bytes()
    try:
        payload = strict_json_loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Challenge must be valid UTF-8 JSON") from exc
    challenge = BlindDrawChallenge.model_validate(payload)
    return {
        "format": FORMAT,
        "evidence_classification": challenge.evidence_classification,
        "challenge_sha256": hashlib.sha256(raw).hexdigest(),
        "facility_reference": challenge.facility_reference,
        "rack_count": len(challenge.draw_request.racks),
        "source_count": len(challenge.sources),
        "outcome_fields_present": False,
        "decision_evaluated": False,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate challenge input structure without evaluating a draw decision."
    )
    parser.add_argument("challenge", type=Path)
    args = parser.parse_args(argv)
    try:
        report = validate(args.challenge)
    except (OSError, ValueError) as exc:
        print(f"Invalid challenge: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
