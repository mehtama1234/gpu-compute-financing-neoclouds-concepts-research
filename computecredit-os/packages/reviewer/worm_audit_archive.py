"""Hash-chained, Ed25519-signed WORM audit-log segment builder and offline chain verifier.

This module chains saved access-audit exports into sequentially linked, Ed25519-signed
segments so an offline reviewer can verify segment integrity, sequence continuity,
workspace consistency, and signer trust against a pinned public-key trust bundle.
It verifies export bytes and signatures only; it cannot prove WORM storage configuration,
upstream collection completeness, or institutional acceptance.
"""

from __future__ import annotations

import argparse
import asyncio
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

from apps.api.security.attestation import sign_digest, verify_attestation
from packages.reviewer.access_audit_export import verify_pages
from packages.reviewer.signing_trust import (
    load_pinned_bundle,
    trust_for_attestation,
    validate_bundle,
)
from packages.reviewer.strict_json import loads as strict_json_loads

FORMAT = "computecredit-worm-audit-segment/1"
VERIFICATION_FORMAT = "computecredit-worm-audit-chain-verification/1"
EXPORT_FORMAT = "computecredit-access-audit-export/1"
SCOPE = (
    "HASH_CHAINED_AND_SIGNED_EXPORT_BYTES_ONLY; "
    "DOES_NOT_PROVE_WORM_STORAGE_CONFIGURATION_COMPLETENESS_OR_INSTITUTIONAL_ACCEPTANCE"
)
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_HEADER_KEYS = frozenset(
    {
        "format",
        "sequence",
        "previous_segment_sha256",
        "workspace_id",
        "record_count",
        "export_sha256",
    }
)
_VALID_EXPORT_STATUSES = frozenset(
    {
        "STRUCTURE_VALID",
        "STRUCTURE_VALID_WITH_SELF_EXPORT_PENDING",
    }
)


def _canonical(value: object) -> bytes:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def _run_sign_digest(digest_hex: str, *, role: str) -> dict:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(sign_digest(digest_hex, role=role))
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, sign_digest(digest_hex, role=role)).result()


def _extract_pages(audit_export: dict) -> list:
    if not isinstance(audit_export, dict):
        raise ValueError("audit_export must be a JSON object")
    keys = set(audit_export)
    if "pages" in audit_export:
        if keys == {"pages"}:
            return audit_export["pages"]
        if keys == {"format", "pages"}:
            if audit_export["format"] != EXPORT_FORMAT:
                raise ValueError(
                    f"Unsupported access audit export format: {audit_export['format']!r}"
                )
            return audit_export["pages"]
        raise ValueError(
            "audit_export with pages must contain only 'pages' (and optional 'format')"
        )
    if {"cursor", "records", "next_cursor"} <= keys:
        return [audit_export]
    raise ValueError(
        "audit_export must contain a 'pages' list or a single access-audit page"
    )


def _validate_audit_export(
    audit_export: dict, *, expected_workspace_id: str | None = None
) -> dict:
    pages = _extract_pages(audit_export)
    report = verify_pages(pages, expected_workspace_id=expected_workspace_id)
    if report.get("status") not in _VALID_EXPORT_STATUSES:
        detail = "; ".join(report.get("errors") or [])
        raise ValueError(
            f"Access audit export failed validation ({report.get('status')}): {detail}"
        )
    workspace_id = report.get("workspace_id")
    if not isinstance(workspace_id, str) or not workspace_id:
        raise ValueError("Access audit export must reference a workspace_id")
    return report


def build_worm_audit_segment(
    audit_export: dict,
    *,
    sequence: int,
    previous_segment_sha256: str | None = None,
    role: str = "trustee",
) -> dict:
    """Build and Ed25519-sign a hash-chained WORM audit segment from an audit export."""
    if type(sequence) is not int or sequence < 1:
        raise ValueError("sequence must be an integer >= 1")
    if sequence == 1:
        if previous_segment_sha256 is not None:
            raise ValueError("previous_segment_sha256 must be None when sequence == 1")
    else:
        if (
            not isinstance(previous_segment_sha256, str)
            or not _SHA256_RE.fullmatch(previous_segment_sha256)
        ):
            raise ValueError(
                "previous_segment_sha256 must be a 64-character lowercase hex SHA-256 digest when sequence > 1"
            )

    report = _validate_audit_export(audit_export)
    export_sha256 = sha256(_canonical(audit_export)).hexdigest()
    header = {
        "format": FORMAT,
        "sequence": sequence,
        "previous_segment_sha256": previous_segment_sha256,
        "workspace_id": report["workspace_id"],
        "record_count": report["record_count"],
        "export_sha256": export_sha256,
    }
    segment_sha256 = sha256(_canonical(header)).hexdigest()
    attestation = _run_sign_digest(segment_sha256, role=role)
    return {
        "header": header,
        "export": audit_export,
        "segment_sha256": segment_sha256,
        "attestation": attestation,
        "institutional_acceptance": False,
        "scope": SCOPE,
    }


def verify_worm_audit_chain(segments: list[dict], *, trust_bundle: dict) -> dict:
    """Offline verification of a hash-chained, Ed25519-signed WORM audit archive."""
    validate_bundle(trust_bundle)
    if not isinstance(segments, list) or not segments:
        raise ValueError("segments must be a non-empty list")

    expected_previous: str | None = None
    workspace_id: str | None = None
    total_records = 0
    head_segment_sha256: str | None = None

    for idx, segment in enumerate(segments, start=1):
        prefix = f"segment {idx}"
        if not isinstance(segment, dict):
            raise ValueError(f"{prefix} must be a JSON object")

        header = segment.get("header")
        audit_export = segment.get("export")
        segment_sha256 = segment.get("segment_sha256")
        attestation = segment.get("attestation")

        if not isinstance(header, dict) or set(header) != _HEADER_KEYS:
            raise ValueError(f"{prefix} header is missing required fields or has unexpected keys")
        if header["format"] != FORMAT:
            raise ValueError(f"{prefix} has unsupported format {header['format']!r}")
        if type(header["sequence"]) is not int or header["sequence"] != idx:
            raise ValueError(
                f"{prefix} sequence {header['sequence']!r} does not match expected position {idx}"
            )
        if header["previous_segment_sha256"] != expected_previous:
            raise ValueError(
                f"{prefix} previous_segment_sha256 does not link to the prior segment"
            )

        report = _validate_audit_export(audit_export, expected_workspace_id=workspace_id)
        if header["workspace_id"] != report["workspace_id"]:
            raise ValueError(f"{prefix} header workspace_id differs from export workspace_id")
        if workspace_id is None:
            workspace_id = report["workspace_id"]
        elif header["workspace_id"] != workspace_id:
            raise ValueError(f"{prefix} belongs to a different workspace")

        if type(header["record_count"]) is not int or header["record_count"] != report["record_count"]:
            raise ValueError(f"{prefix} header record_count differs from export record_count")

        actual_export_sha256 = sha256(_canonical(audit_export)).hexdigest()
        if header["export_sha256"] != actual_export_sha256:
            raise ValueError(f"{prefix} export_sha256 does not match export payload")

        actual_segment_sha256 = sha256(_canonical(header)).hexdigest()
        if not isinstance(segment_sha256, str) or segment_sha256 != actual_segment_sha256:
            raise ValueError(f"{prefix} segment_sha256 does not match canonical header")

        if not isinstance(attestation, dict):
            raise ValueError(f"{prefix} attestation must be a JSON object")
        trust_for_attestation(attestation, trust_bundle)
        verify_attestation(segment_sha256, attestation, trust_bundle=trust_bundle)

        expected_previous = segment_sha256
        head_segment_sha256 = segment_sha256
        total_records += report["record_count"]

    return {
        "format": VERIFICATION_FORMAT,
        "workspace_id": workspace_id,
        "segment_count": len(segments),
        "total_records": total_records,
        "head_segment_sha256": head_segment_sha256,
        "institutional_acceptance": False,
        "scope": SCOPE,
    }


def _read_segment_file(path: Path) -> dict:
    try:
        value = strict_json_loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise ValueError(f"Could not read valid JSON from {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object in {path}")
    return value


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    verify_parser = subparsers.add_parser(
        "verify",
        help="verify a hash-chained, Ed25519-signed sequence of WORM audit segments",
    )
    verify_parser.add_argument(
        "segments",
        nargs="+",
        type=Path,
        help="ordered WORM audit segment JSON files (SEG1.json [SEG2.json ...])",
    )
    verify_parser.add_argument(
        "--trust-bundle",
        type=Path,
        required=True,
        help="path to pinned signing trust bundle JSON",
    )
    verify_parser.add_argument(
        "--trust-bundle-sha256",
        required=True,
        help="expected lowercase SHA-256 hex digest of the signing trust bundle file",
    )
    args = parser.parse_args(argv)
    try:
        trust_bundle, bundle_sha256 = load_pinned_bundle(
            args.trust_bundle, args.trust_bundle_sha256
        )
        segments = [_read_segment_file(path) for path in args.segments]
        report = verify_worm_audit_chain(segments, trust_bundle=trust_bundle)
        report["trust_bundle_sha256"] = bundle_sha256
    except (OSError, KeyError, TypeError, ValueError) as exc:
        print(f"INVALID: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
