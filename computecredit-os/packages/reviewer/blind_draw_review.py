"""Prepare and compare synthetic blind-draw responses without publishing answers."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
from typing import Annotated, Literal

from pydantic import Field, StrictInt, StringConstraints, field_validator, model_validator

from apps.api.schema import RequestModel
from packages.reviewer.verify_blind_draw_challenge import (
    BlindDrawChallenge,
    validate as validate_challenge,
)

RESPONSE_FORMAT = "computecredit-blind-draw-response/1"
KEY_FORMAT = "computecredit-blind-draw-answer-key/1"
REPORT_FORMAT = "computecredit-blind-draw-comparison/1"


class RackResponse(RequestModel):
    rack: str = Field(min_length=1, max_length=100)
    order: str = Field(min_length=1, max_length=100)
    requested_cents: StrictInt = Field(gt=0, le=100_000_000_000_000)
    call: Literal["FUND", "HOLD"]
    exposure_cents: StrictInt = Field(ge=0, le=100_000_000_000_000)
    required_actions: list[
        Annotated[
            str,
            StringConstraints(strip_whitespace=True, min_length=1, max_length=500),
        ]
    ] = Field(max_length=50)
    cited_source_indices: list[StrictInt] = Field(min_length=1, max_length=500)
    rationale: str = Field(min_length=1, max_length=4000)

    @field_validator("cited_source_indices")
    @classmethod
    def unique_source_indices(cls, value):
        if len(value) != len(set(value)):
            raise ValueError("Each source may be cited only once per rack")
        if any(index < 0 for index in value):
            raise ValueError("Source indices must be non-negative")
        return value


class DrawResponse(RequestModel):
    format: Literal["computecredit-blind-draw-response/1"]
    evidence_classification: Literal["SYNTHETIC_SCENARIO"]
    challenge_sha256: str = Field(pattern="^[0-9a-f]{64}$")
    respondent_reference: str = Field(min_length=1, max_length=160)
    respondent_role: Literal["PREPARER", "INDEPENDENT_REVIEWER"]
    locked_at: datetime
    policy: Literal["rack-draw/2"]
    racks: list[RackResponse] = Field(min_length=1, max_length=100)

    @field_validator("locked_at")
    @classmethod
    def require_timezone(cls, value):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("locked_at must include a UTC offset")
        return value

    @model_validator(mode="after")
    def validate_derived_totals(self):
        if len({row.rack.casefold() for row in self.racks}) != len(self.racks):
            raise ValueError("Each rack may appear once in a response")
        for row in self.racks:
            expected = row.requested_cents if row.call == "FUND" else 0
            if row.exposure_cents != expected:
                raise ValueError("Rack exposure must match the submitted FUND/HOLD call")
        return self


def _digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _canonical_json(value: dict) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


def _load_response(path: Path) -> tuple[bytes, DrawResponse]:
    raw = path.read_bytes()
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Response must be valid UTF-8 JSON") from exc
    return raw, DrawResponse.model_validate(payload)


def _validate_response_for_challenge(
    response: DrawResponse, challenge: BlindDrawChallenge, challenge_sha256: str
) -> None:
    if response.challenge_sha256 != challenge_sha256:
        raise ValueError("Response is bound to a different challenge digest")
    if response.policy != challenge.draw_request.policy:
        raise ValueError("Response policy does not match the challenge")
    expected = {
        (row.rack, row.order): row.requested_cents
        for row in challenge.draw_request.racks
    }
    supplied = {(row.rack, row.order): row for row in response.racks}
    if set(supplied) != set(expected):
        raise ValueError("Response racks do not match the challenge")
    for key, amount in expected.items():
        row = supplied[key]
        if row.requested_cents != amount:
            raise ValueError(f"Requested amount changed for rack {row.rack}")
        for index in row.cited_source_indices:
            if index >= len(challenge.sources):
                raise ValueError(f"Source index is out of bounds for rack {row.rack}")
            source = challenge.sources[index]
            if (source.rack, source.order) != key:
                raise ValueError(f"Citation belongs to a different rack: {row.rack}")


def _write_private(path: Path, payload: dict) -> bytes:
    raw = (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode("utf-8")
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "wb") as output:
        output.write(raw)
        output.flush()
        os.fsync(output.fileno())
    return raw


def prepare(
    challenge_path: Path, preparer_response_path: Path, answer_key_path: Path
) -> dict:
    challenge_summary = validate_challenge(challenge_path)
    challenge_sha = challenge_summary["challenge_sha256"]
    raw, challenge = _load_challenge(challenge_path)
    response_raw, response = _load_response(preparer_response_path)
    if response.respondent_role != "PREPARER":
        raise ValueError("Preparation requires a PREPARER response")
    _validate_response_for_challenge(response, challenge, challenge_sha)
    prepared_at = datetime.now(timezone.utc)
    if response.locked_at > prepared_at:
        raise ValueError("Preparer response lock time must precede answer-key creation")
    preparer_response = json.loads(response_raw.decode("utf-8"))
    key = {
        "format": KEY_FORMAT,
        "evidence_classification": "SYNTHETIC_SCENARIO",
        "challenge_sha256": challenge_sha,
        "challenge_input_sha256": _digest(raw),
        "preparer_response_sha256": _digest(_canonical_json(preparer_response)),
        "prepared_at": prepared_at.isoformat(),
        "preparer_response": preparer_response,
    }
    private_raw = _write_private(answer_key_path, key)
    mode = stat.S_IMODE(answer_key_path.stat().st_mode)
    return {
        "format": KEY_FORMAT,
        "evidence_classification": "SYNTHETIC_SCENARIO",
        "challenge_sha256": challenge_sha,
        "answer_key_sha256": _digest(private_raw),
        "answer_key_mode_octal": oct(mode),
        "rack_count": len(challenge.draw_request.racks),
        "decision_evaluated": False,
        "institutional_evidence": False,
    }


def _load_challenge(path: Path) -> tuple[bytes, BlindDrawChallenge]:
    raw = path.read_bytes()
    payload = json.loads(raw.decode("utf-8"))
    return raw, BlindDrawChallenge.model_validate(payload)


def compare(
    challenge_path: Path,
    answer_key_path: Path,
    expected_answer_key_sha256: str,
    reviewer_response_path: Path,
    report_path: Path,
) -> dict:
    challenge_summary = validate_challenge(challenge_path)
    challenge_sha = challenge_summary["challenge_sha256"]
    _, challenge = _load_challenge(challenge_path)
    answer_key_mode = stat.S_IMODE(answer_key_path.stat().st_mode)
    if answer_key_mode & 0o077:
        raise ValueError("Answer key must not be readable or writable by group or other users")
    key_raw = answer_key_path.read_bytes()
    answer_key_sha256 = _digest(key_raw)
    if answer_key_sha256 != expected_answer_key_sha256:
        raise ValueError("Answer key digest differs from the value recorded at preparation")
    try:
        key = json.loads(key_raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Answer key must be valid UTF-8 JSON") from exc
    if set(key) != {
        "format", "evidence_classification", "challenge_sha256",
        "challenge_input_sha256", "preparer_response_sha256", "prepared_at",
        "preparer_response",
    }:
        raise ValueError("Answer key has missing or unsupported fields")
    if key["format"] != KEY_FORMAT or key["evidence_classification"] != "SYNTHETIC_SCENARIO":
        raise ValueError("Unsupported or non-synthetic answer key")
    if key["challenge_sha256"] != challenge_sha or key["challenge_input_sha256"] != challenge_sha:
        raise ValueError("Answer key is bound to a different challenge")
    preparer = DrawResponse.model_validate(key["preparer_response"])
    if preparer.respondent_role != "PREPARER":
        raise ValueError("Answer key does not contain a preparer response")
    try:
        prepared_at = datetime.fromisoformat(key["prepared_at"])
    except (TypeError, ValueError) as exc:
        raise ValueError("Answer key prepared_at must be an ISO timestamp") from exc
    if prepared_at.tzinfo is None or prepared_at.utcoffset() is None:
        raise ValueError("Answer key prepared_at must include a UTC offset")
    if prepared_at > datetime.now(timezone.utc):
        raise ValueError("Answer key prepared_at cannot be in the future")
    if preparer.locked_at > prepared_at:
        raise ValueError("Preparer response must be locked before the answer key is created")
    _validate_response_for_challenge(preparer, challenge, challenge_sha)
    if key["preparer_response_sha256"] != _digest(_canonical_json(key["preparer_response"])):
        raise ValueError("Preparer response digest does not match the answer key")

    reviewer_raw, reviewer = _load_response(reviewer_response_path)
    if reviewer.respondent_role != "INDEPENDENT_REVIEWER":
        raise ValueError("Comparison requires an INDEPENDENT_REVIEWER response")
    if reviewer.respondent_reference == preparer.respondent_reference:
        raise ValueError("Preparer and reviewer references must differ")
    if reviewer.locked_at <= prepared_at or reviewer.locked_at > datetime.now(timezone.utc):
        raise ValueError("Reviewer response must be locked after the preparer answer key is created")
    _validate_response_for_challenge(reviewer, challenge, challenge_sha)

    left = {(row.rack, row.order): row for row in preparer.racks}
    right = {(row.rack, row.order): row for row in reviewer.racks}
    differences = []
    for key_pair in left:
        for field in ("call", "exposure_cents", "required_actions", "cited_source_indices"):
            if getattr(left[key_pair], field) != getattr(right[key_pair], field):
                differences.append({"rack": key_pair[0], "field": field})
    report = {
        "format": REPORT_FORMAT,
        "evidence_classification": "SYNTHETIC_SCENARIO",
        "challenge_sha256": challenge_sha,
        "answer_key_sha256": answer_key_sha256,
        "preparer_response_sha256": key["preparer_response_sha256"],
        "reviewer_response_sha256": _digest(reviewer_raw),
        "preparer_fund_cents": sum(r.exposure_cents for r in preparer.racks),
        "reviewer_fund_cents": sum(r.exposure_cents for r in reviewer.racks),
        "preparer_hold_cents": sum(r.requested_cents - r.exposure_cents for r in preparer.racks),
        "reviewer_hold_cents": sum(r.requested_cents - r.exposure_cents for r in reviewer.racks),
        "matches": not differences,
        "differences": differences,
        "scope": "SYNTHETIC_MECHANICS_ONLY; DOES_NOT_ESTABLISH_REVIEWER_IDENTITY_OR_INSTITUTIONAL_USE",
    }
    report_raw = _write_private(report_path, report)
    return {
        "format": REPORT_FORMAT,
        "evidence_classification": "SYNTHETIC_SCENARIO",
        "report_sha256": _digest(report_raw),
        "matches": report["matches"],
        "difference_count": len(differences),
        "report_mode_octal": oct(stat.S_IMODE(report_path.stat().st_mode)),
        "institutional_evidence": False,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Prepare a private synthetic answer key or compare a locked reviewer response."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    prepare_parser = subparsers.add_parser("prepare")
    prepare_parser.add_argument("challenge", type=Path)
    prepare_parser.add_argument("--preparer-response", required=True, type=Path)
    prepare_parser.add_argument("--answer-key", required=True, type=Path)
    compare_parser = subparsers.add_parser("compare")
    compare_parser.add_argument("challenge", type=Path)
    compare_parser.add_argument("--answer-key", required=True, type=Path)
    compare_parser.add_argument("--answer-key-sha256", required=True)
    compare_parser.add_argument("--reviewer-response", required=True, type=Path)
    compare_parser.add_argument("--report", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "prepare":
            result = prepare(args.challenge, args.preparer_response, args.answer_key)
        else:
            result = compare(
                args.challenge,
                args.answer_key,
                args.answer_key_sha256,
                args.reviewer_response,
                args.report,
            )
    except (OSError, ValueError) as exc:
        print(f"Blind draw review error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
