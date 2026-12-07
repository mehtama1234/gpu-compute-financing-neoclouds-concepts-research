"""Create and independently replay a portable lifecycle custody evidence bundle."""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
import tempfile
import zipfile
import zlib

from apps.api.draws import canonical
from packages.reviewer.strict_json import loads as strict_json_loads

FORMAT = "computecredit-lifecycle-custody-evidence-bundle/1"
INPUT_FORMAT = "computecredit-lifecycle-custody-evidence-bundle-input/1"
MAX_MEMBER_BYTES = 80 * 1024 * 1024
MAX_BUNDLE_BYTES = 256 * 1024 * 1024
MAX_FILES = 4096
SHA256 = re.compile(r"^[a-f0-9]{64}$")

CUSTODY_PATH_FIELDS = (
    "dossier",
    "runtime_manifest",
    "retention_manifest",
    "trusted_public_keys",
    "trust_bundle",
    "disbursement_authorization_trust_bundle",
    "servicing_receipt_trust_bundle",
    "external_action_attestation",
    "external_action_trust_bundle",
    "institution_observation_attestation",
    "institution_observation_trust_bundle",
)
PIN_FIELDS = (
    "trust_bundle_sha256",
    "disbursement_authorization_trust_bundle_sha256",
    "servicing_receipt_trust_bundle_sha256",
    "decision_replay_trust_bundle_sha256",
    "external_action_trust_bundle_sha256",
    "institution_observation_trust_bundle_sha256",
)
ARTIFACT_OPTIONS = {
    "--facility-receipt",
    "--cash-receipt",
    "--facility-recovery-receipt",
    "--distribution-receipt",
    "--distribution-statement",
    "--cash-correction-evidence",
    "--cash-correction-authority-document",
    "--correction-scenario-cash-receipt",
    "--correction-scenario-distribution-receipt",
    "--correction-scenario-distribution-statement",
}
MANIFEST_SCOPE = "PORTABLE_BYTE_INTEGRITY_AND_REPLAY_INPUT_INVENTORY; COMPONENT_VERIFIERS_REMAIN_AUTHORITATIVE_FOR_REPLAY; NO_AUTHORITY_OR_STORAGE_TRUTH_INFERRED"


def _digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _manifest_digest(value: dict) -> str:
    core = {key: item for key, item in value.items() if key != "bundle_sha256"}
    return _digest(canonical(core))


def _safe_name(name: str) -> bool:
    path = PurePosixPath(name)
    return (
        name != ""
        and not path.is_absolute()
        and ".." not in path.parts
        and "\\" not in name
        and "\x00" not in name
    )


def _read_file(path_value, label: str) -> bytes:
    if not isinstance(path_value, str) or not path_value:
        raise ValueError(f"{label} must name a file")
    raw = Path(path_value).read_bytes()
    if len(raw) > MAX_MEMBER_BYTES:
        raise ValueError(f"{label} exceeds the portable evidence bundle member limit")
    return raw


def create_bundle(input_spec_path: Path, output_path: Path) -> dict:
    """Pack exact files referenced by an input spec into a deterministic ZIP."""
    if input_spec_path.stat().st_size > 2 * 1024 * 1024:
        raise ValueError("custody bundle input spec exceeds the size limit")
    spec = strict_json_loads(input_spec_path.read_text(encoding="utf-8"))
    if not isinstance(spec, dict) or spec.get("format") != INPUT_FORMAT:
        raise ValueError("unsupported custody bundle input format")
    if set(spec) != {"format", "custody_inputs", "verification_inputs"}:
        raise ValueError("custody bundle input has unknown or missing top-level fields")
    custody = spec["custody_inputs"]
    verification = spec["verification_inputs"]
    if not isinstance(custody, dict) or not isinstance(verification, dict):
        raise ValueError("custody and verification inputs must be objects")
    if not {"dossier", "runtime_manifest", "retention_manifest"} <= set(custody):
        raise ValueError("dossier and runtime/retention manifests are required")
    if set(custody) - set(CUSTODY_PATH_FIELDS + ("institution_observation_evidence",)):
        raise ValueError("custody bundle input contains an unsupported custody input")
    allowed_verification = {
        "pins",
        "trusted_public_keys",
        "trust_bundle",
        "disbursement_authorization_trust_bundle",
        "servicing_receipt_trust_bundle",
        "artifact_inputs",
        "recovery_cash_replay_records",
        "recovery_cash_replay_inputs",
    }
    if set(verification) - allowed_verification:
        raise ValueError("custody bundle input contains an unsupported verification input")
    pins = verification.get("pins", {})
    if not isinstance(pins, dict) or set(pins) - set(PIN_FIELDS):
        raise ValueError("verification trust pins are malformed")
    for name, pin in pins.items():
        if not isinstance(pin, str) or not SHA256.fullmatch(pin):
            raise ValueError(f"{name} must be a lowercase SHA-256 digest")

    contents: dict[str, bytes] = {}
    source_paths = {input_spec_path.resolve()}

    def file_ref(path_value, label: str) -> dict:
        if not isinstance(path_value, str) or not path_value:
            raise ValueError(f"{label} must name a file")
        source_path = Path(path_value)
        if not source_path.is_absolute():
            source_path = input_spec_path.parent / source_path
        source_paths.add(source_path.resolve())
        raw = _read_file(str(source_path), label)
        digest = _digest(raw)
        member = f"artifacts/{digest}"
        contents.setdefault(member, raw)
        return {"member": member, "sha256": digest}

    custody_refs = {}
    for name, value in custody.items():
        custody_refs[name] = file_ref(value, f"custody input {name}")
    verification_refs = {"pins": dict(pins)}
    for name in ("trusted_public_keys", "trust_bundle", "disbursement_authorization_trust_bundle", "servicing_receipt_trust_bundle"):
        if name in verification:
            verification_refs[name] = file_ref(verification[name], f"verification input {name}")
    for pin_name, file_name in (
        ("trust_bundle_sha256", "trust_bundle"),
        ("disbursement_authorization_trust_bundle_sha256", "disbursement_authorization_trust_bundle"),
        ("servicing_receipt_trust_bundle_sha256", "servicing_receipt_trust_bundle"),
        ("external_action_trust_bundle_sha256", "external_action_trust_bundle"),
        ("institution_observation_trust_bundle_sha256", "institution_observation_trust_bundle"),
    ):
        if pin_name in pins and file_name in {**custody_refs, **verification_refs}:
            ref = {**custody_refs, **verification_refs}[file_name]
            if pins[pin_name] != ref["sha256"]:
                raise ValueError(f"{pin_name} does not match its bundled trust bytes")

    artifact_inputs = verification.get("artifact_inputs", [])
    if not isinstance(artifact_inputs, list):
        raise ValueError("artifact_inputs must be a list")
    artifact_refs = []
    for index, item in enumerate(artifact_inputs):
        if not isinstance(item, dict) or set(item) != {"option", "reference"}:
            raise ValueError("artifact input must contain exactly option and reference")
        option = item["option"]
        if option not in ARTIFACT_OPTIONS:
            raise ValueError("artifact input uses an unsupported custody CLI option")
        if not isinstance(item["reference"], str) or "=" not in item["reference"]:
            raise ValueError("artifact input must use SHA256=PATH")
        expected_digest, source_path = item["reference"].split("=", 1)
        if not SHA256.fullmatch(expected_digest):
            raise ValueError("artifact input digest is malformed")
        ref = file_ref(source_path, f"artifact input {index}")
        if ref["sha256"] != expected_digest:
            raise ValueError("artifact input bytes do not match the supplied digest")
        artifact_refs.append({"option": option, **ref})
    verification_refs["artifact_inputs"] = artifact_refs

    replay_records = verification.get("recovery_cash_replay_records", [])
    if not isinstance(replay_records, list):
        raise ValueError("recovery cash replay records must be a list")
    verification_refs["recovery_cash_replay_records"] = [
        file_ref(value, f"recovery replay record {index}")
        for index, value in enumerate(replay_records)
    ]
    replay_inputs = verification.get("recovery_cash_replay_inputs", [])
    if not isinstance(replay_inputs, list):
        raise ValueError("recovery cash replay inputs must be a list")
    replay_input_refs = []
    for index, item in enumerate(replay_inputs):
        if not isinstance(item, dict) or set(item) != {"role", "path"}:
            raise ValueError("recovery replay input must contain exactly role and path")
        if not isinstance(item["role"], str) or not item["role"] or "=" in item["role"]:
            raise ValueError("recovery replay input role is invalid")
        replay_input_refs.append({"role": item["role"], **file_ref(item["path"], f"recovery replay input {index}")})
    verification_refs["recovery_cash_replay_inputs"] = replay_input_refs

    if len(contents) > MAX_FILES:
        raise ValueError("custody bundle contains too many evidence files")
    total_size = sum(map(len, contents.values()))
    if total_size > MAX_BUNDLE_BYTES:
        raise ValueError("custody bundle exceeds the total evidence size limit")

    manifest = {
        "format": FORMAT,
        "evidence_classification": "INHERITED_FROM_COMPONENTS; NO_EVIDENCE_UPGRADE",
        "custody_inputs": custody_refs,
        "verification_inputs": verification_refs,
        "artifacts": [
            {"path": name, "sha256": _digest(raw), "size_bytes": len(raw)}
            for name, raw in sorted(contents.items())
        ],
        "scope": MANIFEST_SCOPE,
    }
    manifest["bundle_sha256"] = _manifest_digest(manifest)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_output = output_path.with_name(output_path.name + ".tmp")
    if output_path.resolve() in source_paths or temporary_output.resolve() in source_paths:
        raise ValueError("custody bundle output path must differ from every input file")
    with zipfile.ZipFile(temporary_output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        _write_zip_member(archive, "bundle.json", json.dumps(manifest, sort_keys=True, indent=2).encode() + b"\n")
        for name, raw in sorted(contents.items()):
            _write_zip_member(archive, name, raw)
    if temporary_output.stat().st_size > MAX_BUNDLE_BYTES:
        temporary_output.unlink(missing_ok=True)
        raise ValueError("compressed custody bundle exceeds the size limit")
    temporary_output.replace(output_path)
    return {
        "format": FORMAT,
        "status": "PORTABLE_BUNDLE_CREATED_REPLAY_NOT_YET_PERFORMED",
        "bundle_sha256": _digest(output_path.read_bytes()),
        "manifest_sha256": manifest["bundle_sha256"],
        "artifact_count": len(contents),
        "size_bytes": output_path.stat().st_size,
        "scope": manifest["scope"],
    }


def _write_zip_member(archive: zipfile.ZipFile, name: str, raw: bytes) -> None:
    info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = 0o100600 << 16
    archive.writestr(info, raw)


def _load_bundle(path: Path) -> tuple[dict, dict[str, bytes], str]:
    if path.stat().st_size > MAX_BUNDLE_BYTES:
        raise ValueError("custody bundle exceeds the compressed size limit")
    with zipfile.ZipFile(path) as archive:
        infos = archive.infolist()
        names = [item.filename for item in infos]
        if len(names) != len(set(names)):
            raise ValueError("custody bundle contains duplicate archive paths")
        if len(infos) > MAX_FILES + 1 or "bundle.json" not in names:
            raise ValueError("custody bundle file inventory is invalid")
        if any(not _safe_name(name) for name in names):
            raise ValueError("custody bundle contains an unsafe archive path")
        if sum(item.file_size for item in infos) > MAX_BUNDLE_BYTES:
            raise ValueError("custody bundle exceeds the expanded size limit")
        if any((item.external_attr >> 16) & 0o170000 == 0o120000 for item in infos):
            raise ValueError("custody bundle may not contain symbolic links")
        manifest_info = archive.getinfo("bundle.json")
        if manifest_info.file_size > 2 * 1024 * 1024:
            raise ValueError("custody bundle manifest exceeds the size limit")
        manifest = strict_json_loads(archive.read("bundle.json").decode("utf-8"))
        if (
            not isinstance(manifest, dict)
            or manifest.get("format") != FORMAT
            or set(manifest) != {
                "format", "evidence_classification", "custody_inputs",
                "verification_inputs", "artifacts", "scope", "bundle_sha256",
            }
            or manifest.get("evidence_classification") != "INHERITED_FROM_COMPONENTS; NO_EVIDENCE_UPGRADE"
            or manifest.get("scope") != MANIFEST_SCOPE
        ):
            raise ValueError("unsupported custody bundle format")
        if manifest.get("bundle_sha256") != _manifest_digest(manifest):
            raise ValueError("custody bundle manifest digest differs")
        expected_entries = manifest.get("artifacts")
        if not isinstance(expected_entries, list) or len(expected_entries) > MAX_FILES:
            raise ValueError("custody bundle artifact inventory is invalid")
        expected = {}
        for item in expected_entries:
            if not isinstance(item, dict) or set(item) != {"path", "sha256", "size_bytes"}:
                raise ValueError("custody bundle artifact entry is malformed")
            name = item["path"]
            if name in expected or not _safe_name(name) or not SHA256.fullmatch(item["sha256"]):
                raise ValueError("custody bundle artifact path or digest is invalid")
            if name == "bundle.json" or name != f"artifacts/{item['sha256']}":
                raise ValueError("custody bundle artifact path is not content addressed")
            expected[name] = item
        if set(names) != {"bundle.json", *expected}:
            raise ValueError("custody bundle contains missing or unreferenced files")
        content = {}
        for name, item in expected.items():
            info = archive.getinfo(name)
            raw = archive.read(name)
            if len(raw) != item["size_bytes"] or _digest(raw) != item["sha256"]:
                raise ValueError("custody bundle evidence digest or byte count differs")
            content[name] = raw
    return manifest, content, _digest(path.read_bytes())


def verify_bundle(path: Path) -> dict:
    manifest, content, bundle_digest = _load_bundle(path)
    custody = manifest.get("custody_inputs")
    verification = manifest.get("verification_inputs")
    if not isinstance(custody, dict) or not isinstance(verification, dict):
        raise ValueError("custody bundle input maps are malformed")
    allowed_custody = set(CUSTODY_PATH_FIELDS + ("institution_observation_evidence",))
    if set(custody) - allowed_custody:
        raise ValueError("custody bundle contains an unsupported custody input")
    allowed_verification = {
        "pins", "trusted_public_keys", "trust_bundle",
        "disbursement_authorization_trust_bundle", "servicing_receipt_trust_bundle",
        "artifact_inputs", "recovery_cash_replay_records", "recovery_cash_replay_inputs",
    }
    required_verification = {
        "pins", "artifact_inputs", "recovery_cash_replay_records", "recovery_cash_replay_inputs",
    }
    if set(verification) - allowed_verification or not required_verification <= set(verification):
        raise ValueError("custody bundle verification input inventory is incomplete or unsupported")
    pins = verification.get("pins")
    if not isinstance(pins, dict) or set(pins) - set(PIN_FIELDS):
        raise ValueError("custody bundle trust pins are malformed")
    for name, value in pins.items():
        if not isinstance(value, str) or not SHA256.fullmatch(value):
            raise ValueError(f"custody bundle trust pin {name} is malformed")

    referenced_members: set[str] = set()

    def materialize(ref: dict, root: Path, extra_fields: set[str] | None = None) -> Path:
        expected_fields = {"member", "sha256"} | (extra_fields or set())
        if not isinstance(ref, dict) or set(ref) != expected_fields:
            raise ValueError("custody bundle file reference is malformed")
        if not isinstance(ref["member"], str) or not isinstance(ref["sha256"], str) or not SHA256.fullmatch(ref["sha256"]):
            raise ValueError("custody bundle file reference is malformed")
        raw = content.get(ref["member"])
        if raw is None or _digest(raw) != ref["sha256"]:
            raise ValueError("custody bundle file reference does not match its artifact")
        referenced_members.add(ref["member"])
        destination = root / ref["member"]
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(raw)
        return destination

    argv = []
    with tempfile.TemporaryDirectory(prefix="computecredit-custody-bundle-") as temp:
        root = Path(temp)
        for field in ("dossier", "runtime_manifest", "retention_manifest"):
            if field not in custody:
                raise ValueError(f"custody bundle omits required input: {field}")
        argv.extend(str(materialize(custody[name], root)) for name in ("dossier", "runtime_manifest", "retention_manifest"))
        custody_options = {
            "trusted_public_keys": "--trusted-public-keys",
            "trust_bundle": "--trust-bundle",
            "disbursement_authorization_trust_bundle": "--disbursement-authorization-trust-bundle",
            "servicing_receipt_trust_bundle": "--servicing-receipt-trust-bundle",
            "external_action_attestation": "--external-action-attestation",
            "external_action_trust_bundle": "--external-action-trust-bundle",
            "institution_observation_attestation": "--institution-observation-attestation",
            "institution_observation_trust_bundle": "--institution-observation-trust-bundle",
        }
        for name, option in custody_options.items():
            if name in custody:
                argv.extend((option, str(materialize(custody[name], root))))
        if "institution_observation_evidence" in custody:
            ref = custody["institution_observation_evidence"]
            path_value = materialize(ref, root)
            argv.extend(("--institution-observation-evidence", f"{ref['sha256']}={path_value}"))
        pins = verification.get("pins", {})
        if not isinstance(pins, dict):
            raise ValueError("custody bundle trust pin map is malformed")
        pin_options = {name: "--" + name.replace("_", "-") for name in PIN_FIELDS}
        for name, option in pin_options.items():
            if name in pins:
                argv.extend((option, pins[name]))
        for name in ("trusted_public_keys", "trust_bundle", "disbursement_authorization_trust_bundle", "servicing_receipt_trust_bundle"):
            if name in verification and name not in custody:
                argv.extend((custody_options[name], str(materialize(verification[name], root))))
        artifact_inputs = verification.get("artifact_inputs", [])
        if not isinstance(artifact_inputs, list):
            raise ValueError("custody bundle artifact input list is malformed")
        for item in artifact_inputs:
            if (
                not isinstance(item, dict)
                or set(item) != {"option", "member", "sha256"}
                or item.get("option") not in ARTIFACT_OPTIONS
            ):
                raise ValueError("custody bundle artifact input is malformed")
            path_value = materialize(item, root, {"option"})
            argv.extend((item["option"], f"{item['sha256']}={path_value}"))
        records = verification.get("recovery_cash_replay_records", [])
        for ref in records:
            if not isinstance(ref, dict) or set(ref) != {"member", "sha256"}:
                raise ValueError("custody bundle recovery replay record reference is malformed")
            argv.extend(("--recovery-cash-replay-record", str(materialize(ref, root))))
        replay_inputs = verification.get("recovery_cash_replay_inputs", [])
        for item in replay_inputs:
            if not isinstance(item, dict) or set(item) != {"role", "member", "sha256"}:
                raise ValueError("custody bundle recovery replay input reference is malformed")
            path_value = materialize(item, root, {"role"})
            argv.extend(("--recovery-cash-replay-input", f"{item['role']}={path_value}"))

        from packages.reviewer.lifecycle_dossier_custody import main as custody_main

        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            status = custody_main(argv)
        try:
            custody_report = json.loads(output.getvalue())
        except json.JSONDecodeError as exc:
            raise ValueError("custody verifier returned a malformed report") from exc
        if status != 0:
            raise ValueError("bundled custody inputs did not reconcile")

    if referenced_members != set(content):
        raise ValueError("custody bundle contains evidence that is not linked to an input role")

    report = {
        "format": FORMAT,
        "status": "BUNDLE_BYTES_VERIFIED_AND_CUSTODY_REPLAYED",
        "bundle_sha256": bundle_digest,
        "manifest_sha256": manifest["bundle_sha256"],
        "artifact_count": len(content),
        "custody_report": custody_report,
        "scope": "BUNDLED_BYTES_HASHED_AND_EXISTING_OFFLINE_CUSTODY_VERIFIER_REPLAYED; REPORTS_INHERIT_COMPONENT_EVIDENCE_LIMITS",
    }
    report["sha256"] = _digest(canonical(report))
    return report


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    create = subparsers.add_parser("create", help="create a portable custody evidence bundle")
    create.add_argument("input_spec", type=Path)
    create.add_argument("bundle", type=Path)
    verify = subparsers.add_parser("verify", help="verify and replay a portable custody evidence bundle")
    verify.add_argument("bundle", type=Path)
    args = parser.parse_args(argv)
    try:
        report = create_bundle(args.input_spec, args.bundle) if args.command == "create" else verify_bundle(args.bundle)
        print(json.dumps(report, indent=2, sort_keys=True))
        return 0
    except (OSError, UnicodeDecodeError, ValueError, zipfile.BadZipFile, KeyError, TypeError, RuntimeError, EOFError, zlib.error) as exc:
        print(json.dumps({"format": FORMAT, "status": "INVALID_OR_UNRECONCILED", "error": str(exc)}, indent=2, sort_keys=True))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
