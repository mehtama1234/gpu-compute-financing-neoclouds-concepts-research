"""Portable public-key trust bundles for offline ComputeCredit verification.

Trust bundles contain public keys only. Their status is an operator decision;
reviewers must pin the exact file digest through a separate trusted channel.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import sys

from apps.api.security.attestation import ROLES
from packages.reviewer.strict_json import loads as strict_json_loads

FORMAT = "computecredit-signing-trust-bundle/1"
STATUSES = {"active", "retired", "revoked"}
MAX_BUNDLE_BYTES = 1024 * 1024


def _validate_entries(keys):
    if not isinstance(keys, list) or not keys or len(keys) > 100:
        raise ValueError("Trust bundle must contain between 1 and 100 keys")
    seen = set()
    active_roles = set()
    for item in keys:
        if not isinstance(item, dict):
            raise ValueError("Trust bundle key entry must be an object")
        role = item.get("role")
        public_hex = item.get("public_key_hex")
        status = item.get("status")
        if role not in ROLES:
            raise ValueError("Trust bundle contains an unsupported signer role")
        if item.get("algorithm") != "Ed25519":
            raise ValueError("Trust bundle contains an unsupported key algorithm")
        if not isinstance(public_hex, str) or len(public_hex) != 64:
            raise ValueError("Trust bundle public key must be 32-byte Ed25519 hex")
        if any(char not in "0123456789abcdef" for char in public_hex):
            raise ValueError("Trust bundle public key must use lowercase hex")
        try:
            public_bytes = bytes.fromhex(public_hex)
        except ValueError as exc:
            raise ValueError("Trust bundle public key is not valid hex") from exc
        if len(public_bytes) != 32:
            raise ValueError("Trust bundle public key must be 32 bytes")
        key_id = hashlib.sha256(public_bytes).hexdigest()[:16]
        if item.get("key_id") != key_id:
            raise ValueError("Trust bundle key_id does not match public key")
        if status not in STATUSES:
            raise ValueError("Trust bundle key status must be active, retired, or revoked")
        if key_id in seen:
            raise ValueError("Trust bundle contains a duplicate key_id")
        seen.add(key_id)
        if status == "active":
            if role in active_roles:
                raise ValueError(f"Trust bundle has multiple active keys for role {role}")
            active_roles.add(role)
    if active_roles != set(ROLES):
        raise ValueError("Trust bundle must have one active key for each signer role")
    return keys


def create_bundle(public_keys):
    """Create an initial trust bundle from the public-keys API response."""
    source_keys = public_keys.get("keys") if isinstance(public_keys, dict) else None
    if not isinstance(source_keys, list):
        raise ValueError("Public-key export must contain a keys list")
    entries = []
    for item in source_keys:
        if not isinstance(item, dict):
            raise ValueError("Public-key export contains an invalid entry")
        entries.append(
            {
                "role": item.get("role"),
                "algorithm": item.get("algorithm"),
                "key_id": item.get("key_id"),
                "public_key_hex": item.get("public_key_hex"),
                "status": "active",
            }
        )
    _validate_entries(entries)
    return {"format": FORMAT, "keys": entries}


def rotate_bundle(bundle, replacement_keys):
    """Retire each active key and install one replacement per signing role."""
    validate_bundle(bundle)
    additions = create_bundle(replacement_keys)["keys"]
    old_ids = {item["key_id"] for item in bundle["keys"]}
    if any(item["key_id"] in old_ids for item in additions):
        raise ValueError("Rotation must use new keys for every signer role")
    keys = [
        {**item, "status": "retired"} if item["status"] == "active" else dict(item)
        for item in bundle["keys"]
    ]
    keys.extend(additions)
    _validate_entries(keys)
    return {"format": FORMAT, "keys": keys}


def revoke_key(bundle, key_id):
    """Revoke a retained key after replacement keys are active."""
    validate_bundle(bundle)
    found = False
    keys = []
    for item in bundle["keys"]:
        if item["key_id"] == key_id:
            if item["status"] == "active":
                raise ValueError("Rotate an active signing key before revoking it")
            if item["status"] == "revoked":
                raise ValueError("Signing key is already revoked")
            found = True
            keys.append({**item, "status": "revoked"})
        else:
            keys.append(dict(item))
    if not found:
        raise ValueError("Signing key is not in the trust bundle")
    _validate_entries(keys)
    return {"format": FORMAT, "keys": keys}


def validate_bundle(bundle):
    if not isinstance(bundle, dict) or bundle.get("format") != FORMAT:
        raise ValueError("Unsupported signing trust bundle format")
    _validate_entries(bundle.get("keys"))
    return bundle


def load_pinned_bundle(path: Path, expected_sha256: str):
    """Read and validate a bundle only when its exact bytes match a pin."""
    raw = path.read_bytes()
    if len(raw) > MAX_BUNDLE_BYTES:
        raise ValueError("Signing trust bundle exceeds the size limit")
    actual = hashlib.sha256(raw).hexdigest()
    if not isinstance(expected_sha256, str) or len(expected_sha256) != 64:
        raise ValueError("A SHA-256 pin is required for the signing trust bundle")
    if any(char not in "0123456789abcdef" for char in expected_sha256):
        raise ValueError("Signing trust bundle pin must be lowercase SHA-256 hex")
    if actual != expected_sha256:
        raise ValueError("Signing trust bundle digest differs from the supplied pin")
    try:
        bundle = strict_json_loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Signing trust bundle is not valid UTF-8 JSON") from exc
    validate_bundle(bundle)
    return bundle, actual


def trust_for_attestation(attestation, trust_bundle):
    """Enforce role, key identity and lifecycle status from a pinned bundle."""
    validate_bundle(trust_bundle)
    key_id = attestation.get("key_id")
    role = attestation.get("signer_role")
    public_key_hex = attestation.get("public_key_hex")
    matches = [item for item in trust_bundle["keys"] if item["key_id"] == key_id]
    if not matches:
        raise ValueError("Attestation key_id is not in the signing trust bundle")
    entry = matches[0]
    if entry["role"] != role:
        raise ValueError("Attestation signer role does not match trusted key role")
    if entry["public_key_hex"] != public_key_hex:
        raise ValueError("Attestation public key differs from signing trust bundle")
    if entry["status"] == "revoked":
        raise ValueError("Attestation uses a revoked signing key")
    return entry["status"]


def _read_json(path):
    try:
        value = strict_json_loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Could not read valid JSON from {path}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object in {path}")
    return value


def _write_bundle(path, bundle):
    validate_bundle(bundle)
    raw = (json.dumps(bundle, sort_keys=True, indent=2) + "\n").encode("utf-8")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    fd = os.open(path, flags, 0o600)
    with os.fdopen(fd, "wb") as output:
        output.write(raw)
    return hashlib.sha256(raw).hexdigest()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    create = subparsers.add_parser("create", help="create an initial bundle from public keys")
    create.add_argument("public_keys", type=Path, help="JSON exported from /attestations/public-keys")
    create.add_argument("--output", type=Path, required=True)
    rotate = subparsers.add_parser("rotate", help="retire active keys and add replacements")
    rotate.add_argument("bundle", type=Path)
    rotate.add_argument("replacement_keys", type=Path)
    rotate.add_argument("--output", type=Path, required=True)
    revoke = subparsers.add_parser("revoke", help="revoke a retired key in a new bundle")
    revoke.add_argument("bundle", type=Path)
    revoke.add_argument("key_id")
    revoke.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "create":
            result = create_bundle(_read_json(args.public_keys))
        elif args.command == "rotate":
            result = rotate_bundle(_read_json(args.bundle), _read_json(args.replacement_keys))
        else:
            result = revoke_key(_read_json(args.bundle), args.key_id)
        digest = _write_bundle(args.output, result)
    except (OSError, KeyError, TypeError, ValueError) as exc:
        print(f"INVALID: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"format": result["format"], "key_count": len(result["keys"]), "sha256": digest}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
