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

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import Encoding, PrivateFormat, NoEncryption, PublicFormat
from pydantic import Field, StrictInt, StringConstraints, field_validator, model_validator

from apps.api.schema import RequestModel
from packages.reviewer.verify_blind_draw_challenge import (
    BlindDrawChallenge,
    validate as validate_challenge,
)

RESPONSE_FORMAT = "computecredit-blind-draw-response/1"
KEY_FORMAT = "computecredit-blind-draw-answer-key/1"
REPORT_FORMAT = "computecredit-blind-draw-comparison/1"
TRUST_FORMAT = "computecredit-blind-draw-trust/1"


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
    attestation: dict | None = None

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


def _reject_duplicate_json_keys(pairs):
    values = {}
    for key, value in pairs:
        if key in values:
            raise ValueError(f"Duplicate JSON object key: {key}")
        values[key] = value
    return values


def _reject_nonstandard_json_constant(value):
    raise ValueError(f"Non-standard JSON number: {value}")


def _strict_json_loads(value):
    return json.loads(
        value,
        object_pairs_hook=_reject_duplicate_json_keys,
        parse_constant=_reject_nonstandard_json_constant,
    )


def validate_trust_bundle(trust_bundle: dict) -> dict:
    if not isinstance(trust_bundle, dict) or trust_bundle.get("format") != TRUST_FORMAT:
        raise ValueError("Unsupported blind-draw trust bundle")
    if set(trust_bundle) != {"format", "keys"}:
        raise ValueError("Blind-draw trust bundle has unsupported fields")
    keys = trust_bundle.get("keys")
    if (
        not isinstance(keys, list)
        or len(keys) != 2
        or not all(isinstance(item, dict) for item in keys)
    ):
        raise ValueError("Blind-draw trust bundle must contain exactly two role keys")
    if {item.get("respondent_role") for item in keys} != {"PREPARER", "INDEPENDENT_REVIEWER"}:
        raise ValueError("Blind-draw trust bundle must contain one key for each response role")
    key_ids = set()
    references = set()
    for item in keys:
        if set(item) != {
            "respondent_role", "respondent_reference", "key_id", "public_key_hex", "status"
        }:
            raise ValueError("Trust bundle key has missing or unsupported fields")
        if item.get("respondent_role") not in {"PREPARER", "INDEPENDENT_REVIEWER"}:
            raise ValueError("Trust bundle contains an unsupported response role")
        reference = item.get("respondent_reference")
        public_hex = item.get("public_key_hex")
        key_id = item.get("key_id")
        if (
            not isinstance(reference, str)
            or not reference
            or len(reference) > 160
            or reference in references
        ):
            raise ValueError("Trust bundle respondent references must be unique and nonempty")
        references.add(reference)
        if item.get("status") not in {"active", "revoked"}:
            raise ValueError("Trust bundle key status must be active or revoked")
        if not isinstance(public_hex, str) or len(public_hex) != 64 or any(
            char not in "0123456789abcdef" for char in public_hex
        ):
            raise ValueError("Trust bundle key must use lowercase Ed25519 hex")
        try:
            public_bytes = bytes.fromhex(public_hex)
        except (TypeError, ValueError) as exc:
            raise ValueError("Trust bundle key must be valid Ed25519 hex") from exc
        if (
            len(public_bytes) != 32
            or not isinstance(key_id, str)
            or len(key_id) != 16
            or _digest(public_bytes)[:16] != key_id
        ):
            raise ValueError("Trust bundle key ID does not match its 32-byte Ed25519 key")
        if key_id in key_ids:
            raise ValueError("Preparer and reviewer must use distinct signing keys")
        key_ids.add(key_id)
    return trust_bundle


def load_pinned_trust_bundle(path: Path, expected_sha256: str) -> tuple[dict, str]:
    raw = path.read_bytes()
    actual = _digest(raw)
    if actual != expected_sha256:
        raise ValueError("Blind-draw trust bundle digest differs from the supplied pin")
    try:
        trust_bundle = _strict_json_loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise ValueError("Blind-draw trust bundle must be valid UTF-8 JSON") from exc
    validate_trust_bundle(trust_bundle)
    return trust_bundle, actual


def generate_review_keypair(
    role: str, respondent_reference: str, private_path: Path, public_path: Path
) -> dict:
    if role not in {"PREPARER", "INDEPENDENT_REVIEWER"}:
        raise ValueError("Unsupported blind-draw response role")
    if not respondent_reference:
        raise ValueError("A pseudonymous respondent reference is required")
    if private_path.exists() or public_path.exists():
        raise FileExistsError("Private key or public entry already exists")
    key = Ed25519PrivateKey.generate()
    private_bytes = key.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
    public_bytes = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    entry = {
        "respondent_role": role,
        "respondent_reference": respondent_reference,
        "key_id": _digest(public_bytes)[:16],
        "public_key_hex": public_bytes.hex(),
        "status": "active",
    }
    private_fd = os.open(private_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(private_fd, "wb") as output:
            output.write(private_bytes.hex().encode("ascii") + b"\n")
            output.flush()
            os.fsync(output.fileno())
        public_fd = os.open(public_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
        with os.fdopen(public_fd, "wb") as output:
            output.write((json.dumps(entry, sort_keys=True, indent=2) + "\n").encode("utf-8"))
            output.flush()
            os.fsync(output.fileno())
    except OSError:
        private_path.unlink(missing_ok=True)
        raise
    return {"respondent_role": role, "key_id": entry["key_id"], "private_key_mode_octal": "0o600"}


def create_trust_bundle(preparer_entry: dict, reviewer_entry: dict) -> dict:
    if preparer_entry.get("respondent_role") != "PREPARER":
        raise ValueError("Preparer public entry must use the PREPARER role")
    if reviewer_entry.get("respondent_role") != "INDEPENDENT_REVIEWER":
        raise ValueError("Reviewer public entry must use the INDEPENDENT_REVIEWER role")
    bundle = {"format": TRUST_FORMAT, "keys": [preparer_entry, reviewer_entry]}
    return validate_trust_bundle(bundle)


def sign_response(response_path: Path, private_key_path: Path, output_path: Path) -> dict:
    """Sign an unchanged response with a separately held raw Ed25519 private key."""
    _, parsed = _load_response(response_path)
    if parsed.attestation is not None:
        raise ValueError("Response is already signed; preserve it as an immutable record")
    response = parsed.model_dump(mode="json", exclude={"attestation"})
    raw_key = private_key_path.read_bytes()
    try:
        key_bytes = bytes.fromhex(raw_key.decode("ascii").strip())
        private_key = Ed25519PrivateKey.from_private_bytes(key_bytes)
    except (UnicodeDecodeError, ValueError) as exc:
        raise ValueError("Private key file must contain a 32-byte Ed25519 key in lowercase hex") from exc
    public_bytes = private_key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    digest = _digest(_canonical_json(response))
    role = parsed.respondent_role
    message = f"{RESPONSE_FORMAT}:{role}:{digest}".encode("utf-8")
    response["attestation"] = {
        "algorithm": "Ed25519",
        "key_id": _digest(public_bytes)[:16],
        "public_key_hex": public_bytes.hex(),
        "signer_role": role,
        "signed_digest": digest,
        "signature_hex": private_key.sign(message).hex(),
    }
    raw = (json.dumps(response, indent=2, sort_keys=True) + "\n").encode("utf-8")
    descriptor = os.open(output_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "wb") as output:
        output.write(raw)
        output.flush()
        os.fsync(output.fileno())
    return {
        "response_sha256": _digest(raw),
        "attestation_key_id": response["attestation"]["key_id"],
    }


def verify_response_signature(response: DrawResponse, trust_bundle: dict) -> dict:
    """Verify a signed response against a role/reference-bound public-key bundle."""
    validate_trust_bundle(trust_bundle)
    keys = trust_bundle["keys"]
    attestation = response.attestation
    if not isinstance(attestation, dict):
        raise ValueError("Response is missing its Ed25519 attestation")
    if set(attestation) != {
        "algorithm", "key_id", "public_key_hex", "signer_role", "signed_digest", "signature_hex"
    }:
        raise ValueError("Response attestation has missing or unsupported fields")
    matching = [item for item in keys if item.get("respondent_role") == response.respondent_role]
    if len(matching) != 1:
        raise ValueError("Trust bundle has ambiguous response role")
    trusted = matching[0]
    if trusted.get("status") != "active":
        raise ValueError("Response signing key is not active")
    if trusted.get("respondent_reference") != response.respondent_reference:
        raise ValueError("Response reference does not match its pinned trust entry")
    unsigned = response.model_dump(mode="json", exclude={"attestation"})
    digest = _digest(_canonical_json(unsigned))
    public_hex = attestation.get("public_key_hex", "")
    signature_hex = attestation.get("signature_hex", "")
    if not isinstance(signature_hex, str) or len(signature_hex) != 128 or any(
        char not in "0123456789abcdef" for char in signature_hex
    ):
        raise ValueError("Response signature must be 64-byte lowercase Ed25519 hex")
    try:
        public_bytes = bytes.fromhex(public_hex)
        if len(public_bytes) != 32:
            raise ValueError
        if _digest(public_bytes)[:16] != attestation.get("key_id"):
            raise ValueError("Attestation key ID does not match public key")
        if (
            trusted.get("key_id") != attestation.get("key_id")
            or trusted.get("public_key_hex") != public_hex
            or attestation.get("signer_role") != response.respondent_role
            or attestation.get("signed_digest") != digest
            or attestation.get("algorithm") != "Ed25519"
        ):
            raise ValueError("Response attestation does not match its pinned trust entry")
        Ed25519PublicKey.from_public_bytes(public_bytes).verify(
            bytes.fromhex(attestation["signature_hex"]),
            f"{RESPONSE_FORMAT}:{response.respondent_role}:{digest}".encode("utf-8"),
        )
    except (InvalidSignature, ValueError, KeyError, TypeError) as exc:
        raise ValueError("Invalid Ed25519 response attestation") from exc
    return {"verified": True, "key_id": attestation["key_id"], "role": response.respondent_role}


def _load_response(path: Path) -> tuple[bytes, DrawResponse]:
    raw = path.read_bytes()
    try:
        payload = _strict_json_loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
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
    challenge_path: Path,
    preparer_response_path: Path,
    answer_key_path: Path,
    trust_bundle_path: Path | None = None,
    trust_bundle_sha256: str | None = None,
) -> dict:
    challenge_summary = validate_challenge(challenge_path)
    challenge_sha = challenge_summary["challenge_sha256"]
    raw, challenge = _load_challenge(challenge_path)
    response_raw, response = _load_response(preparer_response_path)
    if response.respondent_role != "PREPARER":
        raise ValueError("Preparation requires a PREPARER response")
    _validate_response_for_challenge(response, challenge, challenge_sha)
    trust_sha256 = None
    if trust_bundle_path is not None or trust_bundle_sha256 is not None:
        if trust_bundle_path is None or trust_bundle_sha256 is None:
            raise ValueError("A trust bundle path and SHA-256 pin are both required")
        trust_bundle, trust_sha256 = load_pinned_trust_bundle(
            trust_bundle_path, trust_bundle_sha256
        )
        verify_response_signature(response, trust_bundle)
    prepared_at = datetime.now(timezone.utc)
    if response.locked_at > prepared_at:
        raise ValueError("Preparer response lock time must precede answer-key creation")
    preparer_response = _strict_json_loads(response_raw.decode("utf-8"))
    key = {
        "format": KEY_FORMAT,
        "evidence_classification": "SYNTHETIC_SCENARIO",
        "challenge_sha256": challenge_sha,
        "challenge_input_sha256": _digest(raw),
        "preparer_response_sha256": _digest(_canonical_json(preparer_response)),
        "prepared_at": prepared_at.isoformat(),
        "preparer_response": preparer_response,
    }
    if trust_sha256 is not None:
        key["trust_bundle_sha256"] = trust_sha256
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
        "trusted_key_attribution_verified": trust_sha256 is not None,
        "institutional_evidence": False,
    }


def _load_challenge(path: Path) -> tuple[bytes, BlindDrawChallenge]:
    raw = path.read_bytes()
    payload = _strict_json_loads(raw.decode("utf-8"))
    return raw, BlindDrawChallenge.model_validate(payload)


def compare(
    challenge_path: Path,
    answer_key_path: Path,
    expected_answer_key_sha256: str,
    reviewer_response_path: Path,
    report_path: Path,
    trust_bundle_path: Path | None = None,
    trust_bundle_sha256: str | None = None,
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
        key = _strict_json_loads(key_raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise ValueError("Answer key must be valid UTF-8 JSON") from exc
    accepted_key_fields = {
        "format", "evidence_classification", "challenge_sha256",
        "challenge_input_sha256", "preparer_response_sha256", "prepared_at",
        "preparer_response",
    }
    if set(key) not in {frozenset(accepted_key_fields), frozenset(accepted_key_fields | {"trust_bundle_sha256"})}:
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

    signature_status = None
    key_trust_sha = key.get("trust_bundle_sha256")
    if trust_bundle_path is not None or trust_bundle_sha256 is not None or key_trust_sha is not None:
        if trust_bundle_path is None or trust_bundle_sha256 is None:
            raise ValueError("Signed responses require a trust bundle path and SHA-256 pin")
        if key_trust_sha != trust_bundle_sha256:
            raise ValueError("Trust bundle pin differs from the one used for answer-key preparation")
        trust_bundle, trust_sha = load_pinned_trust_bundle(trust_bundle_path, trust_bundle_sha256)
        signature_status = {
            "preparer": verify_response_signature(preparer, trust_bundle),
            "reviewer": verify_response_signature(reviewer, trust_bundle),
            "trust_bundle_sha256": trust_sha,
            "identity_scope": "PINNED_KEY_REFERENCE_ONLY; HUMAN_IDENTITY_AND_INDEPENDENCE_NOT_ESTABLISHED",
        }

    left = {(row.rack, row.order): row for row in preparer.racks}
    right = {(row.rack, row.order): row for row in reviewer.racks}
    differences = []
    for key_pair in left:
        for field in (
            "call", "exposure_cents", "required_actions", "cited_source_indices", "rationale"
        ):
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
    if signature_status is not None:
        report["signatures"] = signature_status
    report_raw = _write_private(report_path, report)
    return {
        "format": REPORT_FORMAT,
        "evidence_classification": "SYNTHETIC_SCENARIO",
        "report_sha256": _digest(report_raw),
        "matches": report["matches"],
        "difference_count": len(differences),
        "report_mode_octal": oct(stat.S_IMODE(report_path.stat().st_mode)),
        "trusted_key_attribution_verified": signature_status is not None,
        "institutional_evidence": False,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Prepare, sign, and compare challenge-bound synthetic draw decisions."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    keygen_parser = subparsers.add_parser("keygen")
    keygen_parser.add_argument("--role", required=True, choices=["PREPARER", "INDEPENDENT_REVIEWER"])
    keygen_parser.add_argument("--respondent-reference", required=True)
    keygen_parser.add_argument("--private-key", required=True, type=Path)
    keygen_parser.add_argument("--public-entry", required=True, type=Path)
    sign_parser = subparsers.add_parser("sign")
    sign_parser.add_argument("response", type=Path)
    sign_parser.add_argument("--private-key", required=True, type=Path)
    sign_parser.add_argument("--output", required=True, type=Path)
    trust_parser = subparsers.add_parser("trust-bundle")
    trust_parser.add_argument("--preparer-public", required=True, type=Path)
    trust_parser.add_argument("--reviewer-public", required=True, type=Path)
    trust_parser.add_argument("--output", required=True, type=Path)
    prepare_parser = subparsers.add_parser("prepare")
    prepare_parser.add_argument("challenge", type=Path)
    prepare_parser.add_argument("--preparer-response", required=True, type=Path)
    prepare_parser.add_argument("--answer-key", required=True, type=Path)
    prepare_parser.add_argument("--trust-bundle", type=Path)
    prepare_parser.add_argument("--trust-bundle-sha256")
    prepare_parser.add_argument("--allow-unsigned-synthetic", action="store_true")
    compare_parser = subparsers.add_parser("compare")
    compare_parser.add_argument("challenge", type=Path)
    compare_parser.add_argument("--answer-key", required=True, type=Path)
    compare_parser.add_argument("--answer-key-sha256", required=True)
    compare_parser.add_argument("--reviewer-response", required=True, type=Path)
    compare_parser.add_argument("--report", required=True, type=Path)
    compare_parser.add_argument("--trust-bundle", type=Path)
    compare_parser.add_argument("--trust-bundle-sha256")
    compare_parser.add_argument("--allow-unsigned-synthetic", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.command == "keygen":
            result = generate_review_keypair(
                args.role, args.respondent_reference, args.private_key, args.public_entry
            )
        elif args.command == "sign":
            result = sign_response(args.response, args.private_key, args.output)
        elif args.command == "trust-bundle":
            bundle = create_trust_bundle(
                _strict_json_loads(args.preparer_public.read_text(encoding="utf-8")),
                _strict_json_loads(args.reviewer_public.read_text(encoding="utf-8")),
            )
            raw = _write_private(args.output, bundle)
            result = {"format": TRUST_FORMAT, "trust_bundle_sha256": _digest(raw)}
        elif args.command == "prepare":
            if not args.trust_bundle and not args.allow_unsigned_synthetic:
                raise ValueError("Signed responses are required; unsigned mode must be requested explicitly")
            result = prepare(
                args.challenge,
                args.preparer_response,
                args.answer_key,
                args.trust_bundle,
                args.trust_bundle_sha256,
            )
        else:
            if not args.trust_bundle and not args.allow_unsigned_synthetic:
                raise ValueError("Signed responses are required; unsigned mode must be requested explicitly")
            result = compare(
                args.challenge,
                args.answer_key,
                args.answer_key_sha256,
                args.reviewer_response,
                args.report,
                args.trust_bundle,
                args.trust_bundle_sha256,
            )
    except (OSError, ValueError) as exc:
        print(f"Blind draw review error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
