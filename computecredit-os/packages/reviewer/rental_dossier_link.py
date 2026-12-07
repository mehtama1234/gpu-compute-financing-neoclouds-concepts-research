"""Content-addressed dossier linkage verifier for permissioned rental oracle prints."""

from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import re

from apps.api.draws import canonical
from packages.reviewer.strict_json import loads as strict_json_loads
from packages.reviewer.verify_rental_oracle_witness import verify_rental_oracle_witness

FORMAT = "computecredit-rental-dossier-replay/1"
SCOPE = (
    "CONTENT_ADDRESSED_RENTAL_DOSSIER_REPLAY_ONLY; "
    "DOES_NOT_ESTABLISH_AUTHORITY_SERVICE_DELIVERY_OR_INSTITUTIONAL_ACCEPTANCE"
)
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def _require_sha256(value: object, label: str) -> str:
    if not isinstance(value, str) or not _SHA256_RE.fullmatch(value):
        raise ValueError(f"{label} must be a 64-character lowercase hexadecimal SHA-256 digest")
    return value


def _resolve_inside(archive_root: Path, rel_path: object, label: str) -> Path:
    if not isinstance(rel_path, str) or not rel_path.strip():
        raise ValueError(f"{label} must be a non-empty relative path string")
    candidate = Path(rel_path)
    if candidate.is_absolute():
        raise ValueError(f"{label} must be a relative path inside archive_dir: {rel_path}")
    resolved = (archive_root / candidate).resolve()
    if resolved == archive_root or not resolved.is_relative_to(archive_root):
        raise ValueError(f"{label} escapes archive_dir: {rel_path}")
    if not resolved.is_file():
        raise ValueError(f"{label} does not exist as a file inside archive_dir: {rel_path}")
    return resolved


def _read_verified_bytes(archive_root: Path, rel_path: object, expected_sha256: object, label: str) -> tuple[Path, bytes, str]:
    digest = _require_sha256(expected_sha256, f"{label} sha256")
    resolved = _resolve_inside(archive_root, rel_path, label)
    raw = resolved.read_bytes()
    actual = sha256(raw).hexdigest()
    if actual != digest:
        raise ValueError(f"{label} bytes do not match declared SHA-256 ({actual} != {digest})")
    return resolved, raw, digest


def _parse_json_object(raw: bytes, label: str) -> dict:
    try:
        parsed = strict_json_loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise ValueError(f"{label} is not valid strict UTF-8 JSON") from exc
    if not isinstance(parsed, dict):
        raise ValueError(f"{label} must be a JSON object")
    return parsed


def _parse_optional_date(value: object) -> date | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("permission_evaluated_on must be an ISO YYYY-MM-DD string or null")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("permission_evaluated_on must use a valid YYYY-MM-DD date") from exc
    if parsed.isoformat() != value:
        raise ValueError("permission_evaluated_on must use canonical YYYY-MM-DD form")
    return parsed


def verify_rental_oracle_dossier_entry(
    entry: dict,
    *,
    archive_dir: Path,
    trust_bundle: dict,
    permission_trust_bundle: dict,
    permission_trust_bundle_sha256: str,
) -> dict:
    """Verify a content-addressed rental oracle dossier entry inside archive_dir."""
    if not isinstance(entry, dict):
        raise ValueError("Rental oracle dossier entry must be a JSON object")

    archive_root = Path(archive_dir).resolve()
    if not archive_root.is_dir():
        raise ValueError(f"archive_dir is not an existing directory: {archive_dir}")

    permission_history = entry.get("permission_history", False)
    if not isinstance(permission_history, bool):
        raise ValueError("permission_history must be a boolean")

    evaluated_on = _parse_optional_date(entry.get("permission_evaluated_on"))

    evidence_files = entry.get("evidence_files")
    if not isinstance(evidence_files, dict):
        raise ValueError("evidence_files must be a mapping of sha256 -> relative path")

    permission_files = entry.get("permission_files")
    if not isinstance(permission_files, dict):
        raise ValueError("permission_files must be a mapping of sha256 -> relative path")

    revocation_files = entry.get("permission_revocation_files", [])
    if not isinstance(revocation_files, list):
        raise ValueError("permission_revocation_files must be a list of {path, sha256} objects")

    if evaluated_on is not None and not (permission_history or revocation_files):
        raise ValueError("permission_evaluated_on requires permission_history or permission_revocation_files")

    # Verify exact SHA-256 of bundle and witness bytes BEFORE parsing JSON.
    _, bundle_raw, bundle_sha256 = _read_verified_bytes(
        archive_root, entry.get("bundle_path"), entry.get("bundle_sha256"), "bundle_path"
    )
    _, witness_raw, witness_sha256 = _read_verified_bytes(
        archive_root, entry.get("witness_path"), entry.get("witness_sha256"), "witness_path"
    )

    # Verify exact SHA-256 of every evidence file and permission file.
    resolved_evidence: dict[str, Path] = {}
    for expected_digest, rel_path in evidence_files.items():
        resolved_path, _, verified_digest = _read_verified_bytes(
            archive_root, rel_path, expected_digest, f"evidence_files[{expected_digest}]"
        )
        resolved_evidence[verified_digest] = resolved_path

    resolved_permissions: dict[str, Path] = {}
    for expected_digest, rel_path in permission_files.items():
        resolved_path, _, verified_digest = _read_verified_bytes(
            archive_root, rel_path, expected_digest, f"permission_files[{expected_digest}]"
        )
        resolved_permissions[verified_digest] = resolved_path

    # Verify exact SHA-256 of every revocation file BEFORE parsing JSON.
    revocation_entries: list[dict] = []
    for index, item in enumerate(revocation_files):
        if not isinstance(item, dict):
            raise ValueError(f"permission_revocation_files[{index}] must be an object with path and sha256")
        _, rev_raw, rev_digest = _read_verified_bytes(
            archive_root,
            item.get("path"),
            item.get("sha256"),
            f"permission_revocation_files[{index}]",
        )
        rev_claim = _parse_json_object(rev_raw, f"permission_revocation_files[{index}]")
        revocation_entries.append({"sha256": rev_digest, "claim": rev_claim})

    bundle = _parse_json_object(bundle_raw, "bundle_path")
    witness = _parse_json_object(witness_raw, "witness_path")

    report = verify_rental_oracle_witness(
        bundle,
        witness,
        trust_bundle=trust_bundle,
        permission_trust_bundle=permission_trust_bundle,
        permission_trust_bundle_sha256=permission_trust_bundle_sha256,
        evidence_artifacts=resolved_evidence,
        permission_artifacts=resolved_permissions,
        allow_missing_artifacts=False,
        permission_history=permission_history,
        permission_evaluated_on=evaluated_on,
        permission_revocations=revocation_entries or None,
    )

    return {
        "format": FORMAT,
        "bundle_sha256": bundle_sha256,
        "witness_sha256": witness_sha256,
        "tick_sha256": report["tick_sha256"],
        "replay_report": report,
        "replay_report_sha256": sha256(canonical(report)).hexdigest(),
        "institutional_acceptance": False,
        "scope": SCOPE,
    }
