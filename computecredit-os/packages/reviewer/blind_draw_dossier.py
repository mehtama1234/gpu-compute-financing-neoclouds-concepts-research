"""Create and verify portable, signed synthetic blind-draw replay dossiers."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import zlib
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile, ZipInfo

from packages.reviewer.blind_draw_review import (
    _canonical_json,
    _digest,
    _strict_json_loads,
    compare,
    load_pinned_trust_bundle,
    validate_trust_bundle,
)

FORMAT = "computecredit-blind-draw-replay-dossier/1"
COMPONENTS = (
    "challenge.json",
    "answer-key.json",
    "reviewer-response.json",
    "trust-bundle.json",
    "comparison.json",
)
MAX_ARCHIVE_BYTES = 16 * 1024 * 1024


def _json_bytes(value: dict) -> bytes:
    return (json.dumps(value, sort_keys=True, indent=2) + "\n").encode("utf-8")


def create_dossier(
    challenge_path: Path,
    answer_key_path: Path,
    answer_key_sha256: str,
    reviewer_response_path: Path,
    trust_bundle_path: Path,
    trust_bundle_sha256: str,
    output_path: Path,
) -> dict:
    _, trust_sha = load_pinned_trust_bundle(
        trust_bundle_path, trust_bundle_sha256
    )
    with tempfile.TemporaryDirectory(prefix="computecredit-blind-draw-") as temporary:
        report_path = Path(temporary) / "comparison.json"
        compare(
            challenge_path,
            answer_key_path,
            answer_key_sha256,
            reviewer_response_path,
            report_path,
            trust_bundle_path,
            trust_sha,
        )
        components = {
            "challenge.json": challenge_path.read_bytes(),
            "answer-key.json": answer_key_path.read_bytes(),
            "reviewer-response.json": reviewer_response_path.read_bytes(),
            "trust-bundle.json": trust_bundle_path.read_bytes(),
            "comparison.json": report_path.read_bytes(),
        }
    if sum(len(value) for value in components.values()) > MAX_ARCHIVE_BYTES:
        raise ValueError("Replay dossier exceeds the 16 MiB size limit")
    challenge = _strict_json_loads(components["challenge.json"].decode("utf-8"))
    source_digests = [
        hashlib.sha256(_canonical_json(source)).hexdigest()
        for source in challenge["sources"]
    ]
    manifest = {
        "format": FORMAT,
        "evidence_classification": "SYNTHETIC_SCENARIO",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "facility_reference": challenge.get("facility_reference"),
        "policy": challenge["draw_request"]["policy"],
        "challenge_sha256": _digest(components["challenge.json"]),
        "source_record_sha256": source_digests,
        "components_sha256": {name: _digest(raw) for name, raw in components.items()},
        "scope": "SYNTHETIC_REPLAY; SIGNED_KEY_CONTROL_ONLY; NOT_HUMAN_IDENTITY_OR_INDEPENDENCE",
    }
    output_fd = os.open(output_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(output_fd, "w+b") as archive_file:
            with ZipFile(archive_file, "w", compression=ZIP_DEFLATED) as archive:
                for name, raw in sorted({**components, "manifest.json": _json_bytes(manifest)}.items()):
                    info = ZipInfo(name)
                    info.compress_type = ZIP_DEFLATED
                    info.external_attr = 0o600 << 16
                    archive.writestr(info, raw)
    except OSError:
        output_path.unlink(missing_ok=True)
        raise
    return {
        "format": FORMAT,
        "evidence_classification": "SYNTHETIC_SCENARIO",
        "archive_sha256": _digest(output_path.read_bytes()),
        "trust_bundle_sha256": trust_sha,
        "component_count": len(components),
        "institutional_evidence": False,
    }


def verify_dossier(archive_path: Path, trust_bundle_sha256: str) -> dict:
    if archive_path.stat().st_size > MAX_ARCHIVE_BYTES:
        raise ValueError("Replay dossier exceeds the 16 MiB size limit")
    archive_bytes = archive_path.read_bytes()
    if len(archive_bytes) > MAX_ARCHIVE_BYTES:
        raise ValueError("Replay dossier exceeds the 16 MiB size limit")
    expected_names = set(COMPONENTS) | {"manifest.json"}
    try:
        with ZipFile(archive_path, "r") as archive:
            infos = archive.infolist()
            names = [item.filename for item in infos]
            if len(names) != len(expected_names) or set(names) != expected_names:
                raise ValueError("Replay dossier has missing, duplicate, or unsupported members")
            if any(item.file_size > MAX_ARCHIVE_BYTES for item in infos):
                raise ValueError("Replay dossier member exceeds the size limit")
            if sum(item.file_size for item in infos) > MAX_ARCHIVE_BYTES:
                raise ValueError("Replay dossier uncompressed size exceeds the limit")
            members = {item.filename: archive.read(item) for item in infos}
    except (
        OSError,
        EOFError,
        BadZipFile,
        RuntimeError,
        NotImplementedError,
        zlib.error,
    ) as exc:
        raise ValueError("Replay dossier is not a readable ZIP archive") from exc
    try:
        manifest = _strict_json_loads(members["manifest.json"].decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise ValueError("Replay dossier manifest is not valid UTF-8 JSON") from exc
    if not isinstance(manifest, dict) or manifest.get("format") != FORMAT:
        raise ValueError("Unsupported blind-draw replay dossier format")
    if manifest.get("evidence_classification") != "SYNTHETIC_SCENARIO":
        raise ValueError("Replay dossier must remain explicitly synthetic")
    manifest_fields = {
        "format", "evidence_classification", "created_at", "policy",
        "challenge_sha256", "source_record_sha256", "components_sha256", "scope",
    }
    if set(manifest) not in {
        frozenset(manifest_fields),
        frozenset(manifest_fields | {"facility_reference"}),
    }:
        raise ValueError("Replay dossier manifest has missing or unsupported fields")
    digests = manifest["components_sha256"]
    if not isinstance(digests, dict) or set(digests) != set(COMPONENTS):
        raise ValueError("Replay dossier component manifest is incomplete")
    for name in COMPONENTS:
        if _digest(members[name]) != digests[name]:
            raise ValueError(f"Replay dossier component digest mismatch: {name}")
    if _digest(members["challenge.json"]) != manifest["challenge_sha256"]:
        raise ValueError("Replay dossier challenge digest mismatch")
    if _digest(members["trust-bundle.json"]) != trust_bundle_sha256:
        raise ValueError("Replay dossier trust bundle differs from the external pin")
    try:
        challenge = _strict_json_loads(members["challenge.json"].decode("utf-8"))
        answer_key = _strict_json_loads(members["answer-key.json"].decode("utf-8"))
        bundle = _strict_json_loads(members["trust-bundle.json"].decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise ValueError("Replay dossier contains malformed JSON") from exc
    validate_trust_bundle(bundle)
    pinned = _digest(members["trust-bundle.json"])
    if not isinstance(challenge, dict) or not isinstance(answer_key, dict):
        raise ValueError("Replay dossier challenge and answer key must be JSON objects")
    if challenge.get("draw_request", {}).get("policy") != manifest["policy"]:
        raise ValueError("Replay dossier policy does not match the challenge")
    if challenge.get("facility_reference") != manifest.get("facility_reference"):
        raise ValueError("Replay dossier facility reference does not match the challenge")
    actual_sources = [
        hashlib.sha256(_canonical_json(source)).hexdigest()
        for source in challenge.get("sources", [])
    ]
    if actual_sources != manifest["source_record_sha256"]:
        raise ValueError("Replay dossier source digests do not match the challenge")
    expected_answer_key_sha = _digest(members["answer-key.json"])
    if answer_key.get("trust_bundle_sha256") != pinned:
        raise ValueError("Answer key is not bound to this pinned trust bundle")

    with tempfile.TemporaryDirectory(prefix="computecredit-blind-draw-verify-") as temporary:
        directory = Path(temporary)
        for name, raw in members.items():
            if name != "manifest.json":
                (directory / name).write_bytes(raw)
        (directory / "answer-key.json").chmod(0o600)
        regenerated_report = directory / "regenerated-comparison.json"
        compare(
            directory / "challenge.json",
            directory / "answer-key.json",
            expected_answer_key_sha,
            directory / "reviewer-response.json",
            regenerated_report,
            directory / "trust-bundle.json",
            trust_bundle_sha256,
        )
        recorded = _strict_json_loads(members["comparison.json"].decode("utf-8"))
        regenerated = _strict_json_loads(regenerated_report.read_text(encoding="utf-8"))
        if recorded != regenerated:
            raise ValueError("Replay dossier comparison does not match offline replay")
    return {
        "format": FORMAT,
        "verified": True,
        "evidence_classification": "SYNTHETIC_SCENARIO",
        "archive_sha256": _digest(archive_bytes),
        "challenge_sha256": manifest["challenge_sha256"],
        "source_count": len(actual_sources),
        "signatures_verified": True,
        "trusted_key_attribution": "PINNED_KEY_REFERENCE_ONLY",
        "reviewer_independence": "NOT_ESTABLISHED",
        "reviewer_matches_preparer": recorded["matches"],
        "difference_count": len(recorded["differences"]),
        "institutional_evidence": False,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    package = subparsers.add_parser("package")
    package.add_argument("challenge", type=Path)
    package.add_argument("--answer-key", required=True, type=Path)
    package.add_argument("--answer-key-sha256", required=True)
    package.add_argument("--reviewer-response", required=True, type=Path)
    package.add_argument("--trust-bundle", required=True, type=Path)
    package.add_argument("--trust-bundle-sha256", required=True)
    package.add_argument("--output", required=True, type=Path)
    verify = subparsers.add_parser("verify")
    verify.add_argument("archive", type=Path)
    verify.add_argument("--trust-bundle-sha256", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "package":
            result = create_dossier(
                args.challenge,
                args.answer_key,
                args.answer_key_sha256,
                args.reviewer_response,
                args.trust_bundle,
                args.trust_bundle_sha256,
                args.output,
            )
        else:
            result = verify_dossier(args.archive, args.trust_bundle_sha256)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"Blind-draw dossier error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
