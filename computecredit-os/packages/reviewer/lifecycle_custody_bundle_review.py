"""Sign or verify an independent decision over an offline custody bundle replay."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from apps.api.draws import canonical
from packages.reviewer.strict_json import loads as strict_json_loads

REVIEW_FORMAT = "computecredit-lifecycle-custody-bundle-review/1"
TRUST_FORMAT = "computecredit-lifecycle-custody-bundle-review-trust/1"
DECISIONS = {"confirmed", "disputed"}
SHA256 = re.compile(r"^[0-9a-f]{64}$")
HEX_SIGNATURE = re.compile(r"^[0-9a-f]{128}$")


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _report(bundle_path: Path, report_path: Path) -> tuple[dict, str]:
    """Require report bytes and replay result to agree with a fresh offline replay."""
    from packages.reviewer.lifecycle_dossier_custody_bundle import verify_bundle

    report_raw = report_path.read_bytes()
    report = strict_json_loads(report_raw.decode("utf-8"))
    if not isinstance(report, dict) or report.get("status") != "BUNDLE_BYTES_VERIFIED_AND_CUSTODY_REPLAYED":
        raise ValueError("Custody replay report is not a successful bundle replay")
    report_hash = report.get("sha256")
    report_core = {key: value for key, value in report.items() if key != "sha256"}
    if not isinstance(report_hash, str) or digest(canonical(report_core)) != report_hash:
        raise ValueError("Custody replay report self-digest is invalid")
    replayed = verify_bundle(bundle_path)
    if canonical(replayed) != canonical(report):
        raise ValueError("Custody replay report differs from a fresh offline replay")
    return report, report_hash


def _body(bundle_path: Path, report: dict, report_sha256: str, reviewer: str,
          operator: str, decision: str, rationale: str, reviewed_at: str, key_id: str) -> dict:
    if decision not in DECISIONS:
        raise ValueError("Review decision must be confirmed or disputed")
    if not isinstance(operator, str) or not operator.strip() or len(operator) > 160:
        raise ValueError("Bundle operator reference is required")
    if not isinstance(reviewer, str) or not reviewer.strip() or len(reviewer) > 160:
        raise ValueError("Reviewer reference is required")
    if reviewer == operator:
        raise ValueError("Reviewer and bundle operator references must differ")
    if not isinstance(rationale, str) or not rationale.strip() or len(rationale) > 4000:
        raise ValueError("Reviewer rationale must contain 1 to 4000 characters")
    try:
        parsed = datetime.fromisoformat(reviewed_at.replace("Z", "+00:00"))
    except (AttributeError, ValueError) as exc:
        raise ValueError("Review time must be a timezone-aware ISO date-time") from exc
    if parsed.tzinfo is None:
        raise ValueError("Review time must include a timezone")
    return {
        "format": REVIEW_FORMAT,
        "decision": decision,
        "operator_reference": operator,
        "reviewer_reference": reviewer,
        "bundle_sha256": digest(bundle_path.read_bytes()),
        "replay_report_sha256": report_sha256,
        "manifest_sha256": report["manifest_sha256"],
        "custody_report_sha256": digest(canonical(report["custody_report"])),
        "reviewed_at": parsed.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
        "rationale": rationale,
        "key_id": key_id,
        "algorithm": "Ed25519",
    }


def sign_review(bundle_path: Path, report_path: Path, reviewer: str,
                private_key_path: Path, output_path: Path, *, operator: str,
                decision: str, rationale: str, reviewed_at: str | None = None) -> dict:
    report, report_sha = _report(bundle_path, report_path)
    private_stat = private_key_path.stat()
    if private_stat.st_mode & 0o077:
        raise ValueError("Reviewer private key must not be accessible to group or other users")
    try:
        raw_key = bytes.fromhex(private_key_path.read_text(encoding="ascii").strip())
        key = Ed25519PrivateKey.from_private_bytes(raw_key)
    except (UnicodeDecodeError, ValueError) as exc:
        raise ValueError("Reviewer private key must contain a 32-byte Ed25519 key in hex") from exc
    public = key.public_key().public_bytes_raw()
    key_id = digest(public)[:16]
    body = _body(
        bundle_path, report, report_sha, reviewer, operator, decision, rationale,
        reviewed_at or datetime.now(timezone.utc).isoformat(), key_id,
    )
    signature = key.sign(f"{REVIEW_FORMAT}:{digest(canonical(body))}".encode())
    value = {**body, "signature_hex": signature.hex()}
    raw = (json.dumps(value, sort_keys=True, indent=2) + "\n").encode()
    fd = os.open(output_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    return {
        "status": "OFFLINE_CUSTODY_BUNDLE_REVIEW_SIGNED",
        "review_sha256": digest(raw),
        "bundle_sha256": body["bundle_sha256"],
        "replay_report_sha256": report_sha,
        "decision": decision,
        "reviewer_reference": reviewer,
        "scope": "PINNED_REVIEW_KEY_AND_EXACT_BUNDLE_REPLAY_ONLY; IDENTITY_AUTHORITY_AND_INSTITUTIONAL_ACCEPTANCE_NOT_ESTABLISHED",
    }


def verify_review(bundle_path: Path, report_path: Path, review_path: Path,
                  trust_path: Path, trust_sha256: str) -> dict:
    report, report_sha = _report(bundle_path, report_path)
    trust_raw = trust_path.read_bytes()
    if digest(trust_raw) != trust_sha256:
        raise ValueError("Reviewer trust bundle differs from the supplied byte pin")
    trust = strict_json_loads(trust_raw.decode("utf-8"))
    if not isinstance(trust, dict) or trust.get("format") != TRUST_FORMAT or set(trust) != {"format", "keys"}:
        raise ValueError("Unsupported lifecycle custody reviewer trust bundle")
    if not isinstance(trust["keys"], list):
        raise ValueError("Reviewer trust keys must be a list")
    refs, ids = [], set()
    for entry in trust["keys"]:
        if not isinstance(entry, dict) or set(entry) != {"reviewer_reference", "key_id", "public_key_hex", "status"}:
            raise ValueError("Reviewer trust entry has missing or unsupported fields")
        ref, key_id, public_hex = entry["reviewer_reference"], entry["key_id"], entry["public_key_hex"]
        if not isinstance(ref, str) or not ref.strip() or ref in refs:
            raise ValueError("Reviewer trust references must be unique non-empty strings")
        refs.append(ref)
        if entry["status"] not in {"active", "retired", "revoked"}:
            raise ValueError("Reviewer trust key status is invalid")
        if not isinstance(public_hex, str) or not re.fullmatch(r"[0-9a-f]{64}", public_hex):
            raise ValueError("Reviewer public key must be 32-byte lowercase hex")
        public = bytes.fromhex(public_hex)
        expected_key_id = digest(public)[:16]
        if key_id != expected_key_id or key_id in ids:
            raise ValueError("Reviewer trust key ID is invalid or duplicated")
        ids.add(key_id)
    review = strict_json_loads(review_path.read_text(encoding="utf-8"))
    required = {
        "format", "decision", "operator_reference", "reviewer_reference", "bundle_sha256",
        "replay_report_sha256", "manifest_sha256", "custody_report_sha256", "reviewed_at",
        "rationale", "key_id", "algorithm", "signature_hex",
    }
    if not isinstance(review, dict) or set(review) != required:
        raise ValueError("Reviewer attestation has missing or unsupported fields")
    bundle_sha = digest(bundle_path.read_bytes())
    if review["format"] != REVIEW_FORMAT or review["decision"] not in DECISIONS:
        raise ValueError("Unsupported reviewer attestation or decision")
    expected = {
        "bundle_sha256": bundle_sha,
        "replay_report_sha256": report_sha,
        "manifest_sha256": report["manifest_sha256"],
        "custody_report_sha256": digest(canonical(report["custody_report"])),
    }
    if any(review.get(field) != value for field, value in expected.items()):
        raise ValueError("Reviewer attestation is bound to a different bundle or replay report")
    if not isinstance(review["rationale"], str) or not review["rationale"].strip() or len(review["rationale"]) > 4000:
        raise ValueError("Reviewer rationale must contain 1 to 4000 characters")
    if review["operator_reference"] == review["reviewer_reference"]:
        raise ValueError("Reviewer and bundle operator references must differ")
    try:
        stamp = datetime.fromisoformat(review["reviewed_at"].replace("Z", "+00:00"))
    except (AttributeError, ValueError) as exc:
        raise ValueError("Review time must be a timezone-aware ISO date-time") from exc
    if stamp.tzinfo is None:
        raise ValueError("Review time must include a timezone")
    matching = [item for item in trust["keys"] if item["reviewer_reference"] == review["reviewer_reference"]]
    if len(matching) != 1 or matching[0]["status"] != "active":
        raise ValueError("Reviewer reference is not uniquely active in the pinned trust bundle")
    key_entry = matching[0]
    if review["key_id"] != key_entry["key_id"] or review["algorithm"] != "Ed25519":
        raise ValueError("Reviewer attestation key does not match its pinned trust entry")
    signature = review["signature_hex"]
    if not isinstance(signature, str) or not HEX_SIGNATURE.fullmatch(signature):
        raise ValueError("Reviewer signature must be 64-byte lowercase hex")
    body = {key: value for key, value in review.items() if key != "signature_hex"}
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(key_entry["public_key_hex"])).verify(
            bytes.fromhex(signature), f"{REVIEW_FORMAT}:{digest(canonical(body))}".encode()
        )
    except (InvalidSignature, ValueError) as exc:
        raise ValueError("Reviewer signature is invalid") from exc
    return {
        "status": "OFFLINE_CUSTODY_BUNDLE_REVIEW_VERIFIED",
        "decision": review["decision"],
        "reviewer_reference": review["reviewer_reference"],
        "operator_reference": review["operator_reference"],
        **expected,
        "review_sha256": digest(review_path.read_bytes()),
        "trust_bundle_sha256": trust_sha256,
        "scope": "PINNED_REVIEW_KEY_AND_EXACT_BUNDLE_REPLAY_ONLY; IDENTITY_AUTHORITY_AND_INSTITUTIONAL_ACCEPTANCE_NOT_ESTABLISHED",
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    sign = commands.add_parser("sign")
    sign.add_argument("bundle", type=Path)
    sign.add_argument("replay_report", type=Path)
    sign.add_argument("reviewer_reference")
    sign.add_argument("operator_reference")
    sign.add_argument("private_key", type=Path)
    sign.add_argument("output", type=Path)
    sign.add_argument("--decision", choices=sorted(DECISIONS), default="confirmed")
    sign.add_argument("--rationale", required=True)
    verify = commands.add_parser("verify")
    verify.add_argument("bundle", type=Path)
    verify.add_argument("replay_report", type=Path)
    verify.add_argument("review", type=Path)
    verify.add_argument("trust_bundle", type=Path)
    verify.add_argument("trust_bundle_sha256")
    args = parser.parse_args(argv)
    try:
        if args.command == "sign":
            result = sign_review(
                args.bundle, args.replay_report, args.reviewer_reference,
                args.private_key, args.output, operator=args.operator_reference,
                decision=args.decision, rationale=args.rationale,
            )
        else:
            result = verify_review(
                args.bundle, args.replay_report, args.review, args.trust_bundle,
                args.trust_bundle_sha256,
            )
    except (OSError, UnicodeDecodeError, KeyError, TypeError, ValueError, RuntimeError) as exc:
        print(f"INVALID: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
