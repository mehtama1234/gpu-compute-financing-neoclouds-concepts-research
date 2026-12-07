"""Sign or verify a separate reviewer decision over a replay record."""

import argparse
from datetime import date
import hashlib
import json
import os
from pathlib import Path
import sys

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from apps.api.draws import canonical
from packages.reviewer.strict_json import loads as strict_json_loads

REVIEW_FORMAT = "computecredit-recovery-replay-review/1"
TRUST_FORMAT = "computecredit-recovery-replay-review-trust/1"
DECISIONS = {"confirmed", "disputed"}
SUPPORTED_RECORD_FORMATS = {
    "computecredit-recovery-oracle-replay-record/1",
    "computecredit-recovery-tabletop-replay-record/1",
}


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def load_record(path: Path) -> tuple[dict, str]:
    record = strict_json_loads(path.read_text(encoding="utf-8"))
    if not isinstance(record, dict) or record.get("format") not in SUPPORTED_RECORD_FORMATS:
        raise ValueError("Unsupported recovery replay record")
    record_hash = record.get("record_sha256")
    core = {key: value for key, value in record.items() if key != "record_sha256"}
    if not isinstance(record_hash, str) or digest(canonical(core)) != record_hash:
        raise ValueError("Recovery replay record digest is invalid")
    report = record.get("replay_report")
    if not isinstance(report, dict) or digest(canonical(report)) != record.get("replay_report_sha256"):
        raise ValueError("Recovery replay report digest is invalid")
    evaluation_date = record.get("permission_evaluation_date")
    history = report.get("permission_history_replay")
    if evaluation_date is not None:
        if not isinstance(evaluation_date, str):
            raise ValueError("Permission-history evaluation date is invalid")
        try:
            parsed_date = date.fromisoformat(evaluation_date)
        except ValueError as exc:
            raise ValueError("Permission-history evaluation date is invalid") from exc
        if parsed_date.isoformat() != evaluation_date or not isinstance(history, dict) or history.get("evaluation_date") != evaluation_date:
            raise ValueError("Permission-history evaluation date is not bound to its replay report")
    elif history is not None:
        raise ValueError("Permission-history replay report lacks its archived evaluation date")
    operator = record.get("operator_reference")
    if not isinstance(operator, str) or not operator.strip():
        raise ValueError("Replay record has no operator reference claim")
    return record, record_hash


def _review_body(record: dict, reviewer_reference: str, decision: str, rationale: str, key_id: str) -> dict:
    if decision not in DECISIONS:
        raise ValueError("Review decision must be confirmed or disputed")
    if not isinstance(reviewer_reference, str) or not reviewer_reference.strip():
        raise ValueError("Reviewer reference is required")
    if reviewer_reference == record["operator_reference"]:
        raise ValueError("Reviewer reference must differ from the replay operator reference")
    if not isinstance(rationale, str) or not rationale.strip() or len(rationale) > 4000:
        raise ValueError("Reviewer rationale must contain 1 to 4000 characters")
    return {
        "format": REVIEW_FORMAT,
        "decision": decision,
        "operator_reference": record["operator_reference"],
        "reviewer_reference": reviewer_reference,
        "record_sha256": record["record_sha256"],
        "replay_report_sha256": record["replay_report_sha256"],
        "rationale": rationale,
        "key_id": key_id,
        "algorithm": "Ed25519",
    }


def sign_record(
    record_path: Path, reviewer_reference: str, private_key_path: Path,
    output_path: Path, *, decision: str = "confirmed", rationale: str,
) -> dict:
    record, record_hash = load_record(record_path)
    private_stat = private_key_path.stat()
    if private_stat.st_mode & 0o077:
        raise ValueError("Reviewer private key must not be accessible to group or other users")
    try:
        key_bytes = bytes.fromhex(private_key_path.read_text(encoding="ascii").strip())
        key = Ed25519PrivateKey.from_private_bytes(key_bytes)
    except (UnicodeDecodeError, ValueError) as exc:
        raise ValueError("Reviewer private key must contain a 32-byte Ed25519 key in lowercase hex") from exc
    public_bytes = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    key_id = digest(public_bytes)[:16]
    body = _review_body(record, reviewer_reference, decision, rationale, key_id)
    signature = key.sign(f"{REVIEW_FORMAT}:{digest(canonical(body))}".encode("utf-8"))
    review = {**body, "signature_hex": signature.hex()}
    raw = (json.dumps(review, sort_keys=True, indent=2) + "\n").encode("utf-8")
    descriptor = os.open(output_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "wb") as output:
        output.write(raw)
        output.flush()
        os.fsync(output.fileno())
    return {
        "review_sha256": digest(raw),
        "record_sha256": record_hash,
        "decision": decision,
        "reviewer_reference": reviewer_reference,
        "scope": "PINNED_KEY_SIGNATURE_ONLY; HUMAN_IDENTITY_AND_INSTITUTIONAL_ACCEPTANCE_NOT_ESTABLISHED",
    }


def verify_review(record_path: Path, review_path: Path, trust_path: Path, trust_sha256: str) -> dict:
    record, record_hash = load_record(record_path)
    trust_raw = trust_path.read_bytes()
    if digest(trust_raw) != trust_sha256:
        raise ValueError("Reviewer trust bundle differs from the supplied pin")
    trust = strict_json_loads(trust_raw.decode("utf-8"))
    if not isinstance(trust, dict) or trust.get("format") != TRUST_FORMAT or set(trust) != {"format", "keys"}:
        raise ValueError("Unsupported reviewer trust bundle")
    if not isinstance(trust["keys"], list):
        raise ValueError("Reviewer trust keys must be a list")
    references = [item.get("reviewer_reference") for item in trust["keys"] if isinstance(item, dict)]
    if len(references) != len(trust["keys"]) or len(references) != len(set(references)):
        raise ValueError("Reviewer trust references must be unique")
    key_ids = set()
    for item in trust["keys"]:
        if set(item) != {"reviewer_reference", "key_id", "public_key_hex", "status"}:
            raise ValueError("Reviewer trust entry has missing or unsupported fields")
        if item["status"] not in {"active", "retired", "revoked"}:
            raise ValueError("Reviewer trust key status is invalid")
        public_hex = item["public_key_hex"]
        if not isinstance(public_hex, str) or len(public_hex) != 64 or any(c not in "0123456789abcdef" for c in public_hex):
            raise ValueError("Reviewer public key must be 32-byte lowercase hex")
        if item["key_id"] != digest(bytes.fromhex(public_hex))[:16]:
            raise ValueError("Reviewer trust key ID does not match its public key")
        if item["key_id"] in key_ids:
            raise ValueError("Reviewer trust bundle must use distinct keys for each reviewer")
        key_ids.add(item["key_id"])
    review = strict_json_loads(review_path.read_text(encoding="utf-8"))
    expected_fields = {
        "format", "decision", "operator_reference", "reviewer_reference",
        "record_sha256", "replay_report_sha256", "rationale", "key_id",
        "algorithm", "signature_hex",
    }
    if not isinstance(review, dict) or set(review) != expected_fields:
        raise ValueError("Reviewer attestation has missing or unsupported fields")
    if review["format"] != REVIEW_FORMAT or review["decision"] not in DECISIONS:
        raise ValueError("Unsupported reviewer attestation or decision")
    if review["record_sha256"] != record_hash or review["replay_report_sha256"] != record["replay_report_sha256"]:
        raise ValueError("Reviewer attestation is bound to a different replay record")
    if review["operator_reference"] != record["operator_reference"] or review["reviewer_reference"] == record["operator_reference"]:
        raise ValueError("Reviewer and operator references do not establish distinct declared roles")
    matching = [item for item in trust["keys"] if item.get("reviewer_reference") == review["reviewer_reference"]]
    if len(matching) != 1 or matching[0].get("status") != "active":
        raise ValueError("Reviewer reference is not uniquely active in the pinned trust bundle")
    key_entry = matching[0]
    if set(key_entry) != {"reviewer_reference", "key_id", "public_key_hex", "status"}:
        raise ValueError("Reviewer trust entry has missing or unsupported fields")
    public_hex = key_entry["public_key_hex"]
    if not isinstance(public_hex, str) or len(public_hex) != 64 or any(c not in "0123456789abcdef" for c in public_hex):
        raise ValueError("Reviewer public key must be 32-byte lowercase hex")
    public_bytes = bytes.fromhex(public_hex)
    key_id = digest(public_bytes)[:16]
    if key_entry["key_id"] != key_id or review["key_id"] != key_id or review["algorithm"] != "Ed25519":
        raise ValueError("Reviewer attestation key does not match the pinned trust entry")
    signature_hex = review["signature_hex"]
    if not isinstance(signature_hex, str) or len(signature_hex) != 128 or any(c not in "0123456789abcdef" for c in signature_hex):
        raise ValueError("Reviewer signature must be 64-byte lowercase hex")
    body = {key: value for key, value in review.items() if key != "signature_hex"}
    try:
        Ed25519PublicKey.from_public_bytes(public_bytes).verify(
            bytes.fromhex(signature_hex),
            f"{REVIEW_FORMAT}:{digest(canonical(body))}".encode("utf-8"),
        )
    except (InvalidSignature, ValueError) as exc:
        raise ValueError("Reviewer signature is invalid") from exc
    return {
        "verified": True,
        "decision": review["decision"],
        "operator_reference": review["operator_reference"],
        "reviewer_reference": review["reviewer_reference"],
        "record_sha256": record_hash,
        "replay_report_sha256": record["replay_report_sha256"],
        "trust_bundle_sha256": trust_sha256,
        "scope": "PINNED_KEY_SIGNATURE_ONLY; HUMAN_IDENTITY_AND_INSTITUTIONAL_ACCEPTANCE_NOT_ESTABLISHED",
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    sign = subparsers.add_parser("sign")
    sign.add_argument("record", type=Path)
    sign.add_argument("reviewer_reference")
    sign.add_argument("private_key", type=Path)
    sign.add_argument("output", type=Path)
    sign.add_argument("--decision", choices=sorted(DECISIONS), default="confirmed")
    sign.add_argument("--rationale", required=True)
    verify = subparsers.add_parser("verify")
    verify.add_argument("record", type=Path)
    verify.add_argument("review", type=Path)
    verify.add_argument("trust_bundle", type=Path)
    verify.add_argument("trust_bundle_sha256")
    args = parser.parse_args(argv)
    try:
        if args.command == "sign":
            result = sign_record(
                args.record, args.reviewer_reference, args.private_key, args.output,
                decision=args.decision, rationale=args.rationale,
            )
        else:
            result = verify_review(args.record, args.review, args.trust_bundle, args.trust_bundle_sha256)
    except (OSError, KeyError, TypeError, ValueError) as exc:
        print(f"INVALID: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
