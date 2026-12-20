"""Unified offline institutional handoff verifier and CLI.

Verifies a content-addressed institutional handoff manifest spanning permissioned
rental oracle dossier replays and hash-chained, Ed25519-signed WORM audit archive
segments. Verifies exact file bytes, path containment, and signatures offline only;
does not establish authority, settlement, storage policy, or institutional acceptance.
"""

from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

from cryptography.exceptions import InvalidSignature

from apps.api.draws import canonical
from packages.oracle.permission import load_pinned_trust_bundle as load_permission_bundle
from packages.quant_kernel.wave2_tabletop import verify_tabletop_rehearsal
from packages.reviewer.rental_dossier_link import verify_rental_oracle_dossier_entry
from packages.reviewer.signing_trust import load_pinned_bundle, validate_bundle
from packages.reviewer.strict_json import loads as strict_json_loads
from packages.reviewer.worm_audit_archive import verify_worm_audit_chain

MANIFEST_FORMAT = "computecredit-institutional-handoff-manifest/1"
REPORT_FORMAT = "computecredit-institutional-handoff-report/1"
OPEN_EXTERNAL_GATES = (
    "historical_replays",
    "live_shadow_and_repeat_use",
    "production_control_acceptance",
    "partner_recovery_tabletop",
    "institution_used_permissioned_sale_oracle",
)
SCOPE = (
    "UNIFIED_OFFLINE_BYTE_AND_SIGNATURE_REPLAY_ONLY; "
    "DOES_NOT_ESTABLISH_AUTHORITY_SETTLEMENT_STORAGE_POLICY_OR_INSTITUTIONAL_ACCEPTANCE"
)
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def _require_sha256(value: object, label: str) -> str:
    if not isinstance(value, str) or not _SHA256_RE.fullmatch(value):
        raise ValueError(f"{label} must be a 64-character lowercase hexadecimal SHA-256 digest")
    return value


def _require_non_empty_str(value: object, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be a non-empty string")
    return value


def _resolve_inside(handoff_root: Path, rel_path: object, label: str) -> Path:
    if not isinstance(rel_path, str) or not rel_path.strip():
        raise ValueError(f"{label} must be a non-empty relative path string")
    candidate = Path(rel_path)
    if candidate.is_absolute():
        raise ValueError(f"{label} must be a relative path inside handoff_dir: {rel_path}")
    resolved = (handoff_root / candidate).resolve()
    if resolved == handoff_root or not resolved.is_relative_to(handoff_root):
        raise ValueError(f"{label} escapes handoff_dir: {rel_path}")
    if not resolved.is_file():
        raise ValueError(f"{label} does not exist as a file inside handoff_dir: {rel_path}")
    return resolved


def _read_verified_json_object(
    handoff_root: Path, rel_path: object, expected_sha256: object, label: str
) -> dict:
    digest = _require_sha256(expected_sha256, f"{label} sha256")
    resolved = _resolve_inside(handoff_root, rel_path, label)
    raw = resolved.read_bytes()
    actual = sha256(raw).hexdigest()
    if actual != digest:
        raise ValueError(f"{label} bytes do not match declared SHA-256 ({actual} != {digest})")
    try:
        parsed = strict_json_loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise ValueError(f"{label} is not valid strict UTF-8 JSON") from exc
    if not isinstance(parsed, dict):
        raise ValueError(f"{label} must be a JSON object")
    return parsed


def verify_institutional_handoff(
    manifest: dict,
    *,
    handoff_dir: Path,
    signing_trust_bundle: dict,
    signing_trust_bundle_sha256: str,
    permission_trust_bundle: dict | None = None,
    permission_trust_bundle_sha256: str | None = None,
) -> dict:
    """Verify a unified institutional handoff manifest offline against pinned trust bundles."""
    if not isinstance(manifest, dict):
        raise ValueError("Institutional handoff manifest must be a JSON object")
    if manifest.get("format") != MANIFEST_FORMAT:
        raise ValueError(f"Unsupported institutional handoff manifest format: {manifest.get('format')!r}")

    institution_ref = _require_non_empty_str(manifest.get("institution_ref"), "institution_ref")
    handoff_id = _require_non_empty_str(manifest.get("handoff_id"), "handoff_id")

    validate_bundle(signing_trust_bundle)
    verified_signing_sha = _require_sha256(signing_trust_bundle_sha256, "signing_trust_bundle_sha256")
    verified_permission_sha = (
        _require_sha256(permission_trust_bundle_sha256, "permission_trust_bundle_sha256")
        if permission_trust_bundle_sha256 is not None
        else None
    )

    handoff_root = Path(handoff_dir).resolve()
    if not handoff_root.is_dir():
        raise ValueError(f"handoff_dir is not an existing directory: {handoff_dir}")

    raw_rental_replays = manifest.get("rental_oracle_replays")
    if raw_rental_replays is not None and not isinstance(raw_rental_replays, list):
        raise ValueError("rental_oracle_replays must be a list when provided")
    rental_entries = raw_rental_replays or []

    raw_worm_segments = manifest.get("worm_audit_segments")
    if raw_worm_segments is not None and not isinstance(raw_worm_segments, list):
        raise ValueError("worm_audit_segments must be a list when provided")
    worm_entries = raw_worm_segments or []

    raw_tabletop_replays = manifest.get("wave2_tabletop_replays")
    if raw_tabletop_replays is not None and not isinstance(raw_tabletop_replays, list):
        raise ValueError("wave2_tabletop_replays must be a list when provided")
    tabletop_entries = raw_tabletop_replays or []

    if not rental_entries and not worm_entries and not tabletop_entries:
        raise ValueError(
            "Institutional handoff manifest must include at least one non-empty section "
            "(rental_oracle_replays, worm_audit_segments, or wave2_tabletop_replays)"
        )

    verified_section_count = 0
    rental_reports: list[dict] = []
    if rental_entries:
        if permission_trust_bundle is None or verified_permission_sha is None:
            raise ValueError(
                "permission_trust_bundle and permission_trust_bundle_sha256 are required "
                "when rental_oracle_replays is present"
            )
        for index, entry in enumerate(rental_entries):
            if not isinstance(entry, dict):
                raise ValueError(f"rental_oracle_replays[{index}] must be a JSON object")
            replay_result = verify_rental_oracle_dossier_entry(
                entry,
                archive_dir=handoff_root,
                trust_bundle=signing_trust_bundle,
                permission_trust_bundle=permission_trust_bundle,
                permission_trust_bundle_sha256=verified_permission_sha,
            )
            rental_reports.append(
                {
                    "bundle_sha256": replay_result["bundle_sha256"],
                    "witness_sha256": replay_result["witness_sha256"],
                    "tick_sha256": replay_result["tick_sha256"],
                    "replay_report_sha256": replay_result["replay_report_sha256"],
                }
            )
        verified_section_count += 1

    worm_audit_chain: dict | None = None
    if worm_entries:
        segments: list[dict] = []
        for index, item in enumerate(worm_entries):
            if not isinstance(item, dict):
                raise ValueError(
                    f"worm_audit_segments[{index}] must be an object with path and sha256"
                )
            segment = _read_verified_json_object(
                handoff_root,
                item.get("path"),
                item.get("sha256"),
                f"worm_audit_segments[{index}]",
            )
            segments.append(segment)
        worm_audit_chain = verify_worm_audit_chain(segments, trust_bundle=signing_trust_bundle)
        verified_section_count += 1

    tabletop_reports: list[dict] = []
    if tabletop_entries:
        for index, item in enumerate(tabletop_entries):
            if not isinstance(item, dict):
                raise ValueError(
                    f"wave2_tabletop_replays[{index}] must be an object with path and sha256"
                )
            rehearsal = _read_verified_json_object(
                handoff_root,
                item.get("path"),
                item.get("sha256"),
                f"wave2_tabletop_replays[{index}]",
            )
            verified_tabletop = verify_tabletop_rehearsal(
                rehearsal,
                trust_bundle=signing_trust_bundle,
            )
            tabletop_reports.append(verified_tabletop)
        verified_section_count += 1

    report = {
        "format": REPORT_FORMAT,
        "handoff_id": handoff_id,
        "institution_ref": institution_ref,
        "signing_trust_bundle_sha256": verified_signing_sha,
        "permission_trust_bundle_sha256": verified_permission_sha,
        "rental_oracle_replays": rental_reports,
        "worm_audit_chain": worm_audit_chain,
        "wave2_tabletop_replays": tabletop_reports,
        "verified_section_count": verified_section_count,
        "institutional_acceptance": False,
        "open_external_gates": list(OPEN_EXTERNAL_GATES),
        "scope": SCOPE,
    }
    handoff_report_sha256 = sha256(canonical(report)).hexdigest()
    return {**report, "handoff_report_sha256": handoff_report_sha256}


def _read_manifest_file(path: Path) -> dict:
    try:
        parsed = strict_json_loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise ValueError(f"Could not read valid JSON from {path}: {exc}") from exc
    if not isinstance(parsed, dict):
        raise ValueError(f"Expected a JSON object in {path}")
    return parsed


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path, help="path to institutional handoff manifest JSON")
    parser.add_argument(
        "--signing-trust-bundle",
        type=Path,
        required=True,
        help="path to pinned signing trust bundle JSON",
    )
    parser.add_argument(
        "--signing-trust-bundle-sha256",
        required=True,
        help="expected lowercase SHA-256 hex digest of the signing trust bundle file",
    )
    parser.add_argument(
        "--permission-trust-bundle",
        type=Path,
        default=None,
        help="path to pinned oracle permission trust bundle JSON",
    )
    parser.add_argument(
        "--permission-trust-bundle-sha256",
        default=None,
        help="expected lowercase SHA-256 hex digest of the permission trust bundle file",
    )
    parser.add_argument(
        "--handoff-dir",
        type=Path,
        default=None,
        help="root directory containing handoff artifacts (defaults to manifest parent directory)",
    )
    args = parser.parse_args(argv)
    try:
        signing_bundle, signing_sha = load_pinned_bundle(
            args.signing_trust_bundle, args.signing_trust_bundle_sha256
        )
        permission_bundle = None
        permission_sha = None
        if args.permission_trust_bundle is not None or args.permission_trust_bundle_sha256 is not None:
            if args.permission_trust_bundle is None or args.permission_trust_bundle_sha256 is None:
                raise ValueError(
                    "Both --permission-trust-bundle and --permission-trust-bundle-sha256 must be provided together"
                )
            permission_bundle, permission_sha = load_permission_bundle(
                args.permission_trust_bundle, args.permission_trust_bundle_sha256
            )
        manifest = _read_manifest_file(args.manifest)
        handoff_dir = args.handoff_dir if args.handoff_dir is not None else args.manifest.resolve().parent
        report = verify_institutional_handoff(
            manifest,
            handoff_dir=handoff_dir,
            signing_trust_bundle=signing_bundle,
            signing_trust_bundle_sha256=signing_sha,
            permission_trust_bundle=permission_bundle,
            permission_trust_bundle_sha256=permission_sha,
        )
    except (OSError, KeyError, TypeError, ValueError, InvalidSignature) as exc:
        print(f"INVALID: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
