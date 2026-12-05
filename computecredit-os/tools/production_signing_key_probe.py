#!/usr/bin/env python3
"""Operator-invoked KMS signing capability check for production role keys.

This performs GetPublicKey and Sign calls for all configured role keys using
ambient AWS workload credentials. Each signature covers a fresh random probe
message, is verified locally, and is discarded. KMS records the operation in
its normal audit trail. Never run it until the deployment owner authorizes the
specific account, workload identity, and control-review window.
"""

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import secrets

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat, load_der_public_key

from tools.production_preflight import read_env_file

ROLES = ("CREDIT_OFFICER", "COLLATERAL_AGENT", "TRUSTEE")
KEY_ARN = re.compile(r"arn:([a-z0-9-]+):kms:([a-z0-9-]+):(\d{12}):key/([0-9a-f-]{36})\Z")
KEY_SPEC = "ECC_NIST_EDWARDS25519"
SIGNING_ALGORITHM = "ED25519_SHA_512"


def _base(status: str, *, detail: str, checks: dict | None = None) -> dict:
    return {
        "format": "computecredit-production-kms-signing-probe/1",
        "evidence_classification": "OPERATOR_RUN_REPOSITORY_DIAGNOSTIC",
        "status": status,
        "checks": checks or {},
        "detail": detail,
        "checked_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "scope": "KMS_PUBLIC_KEY_AND_DISPOSABLE_SIGN_VERIFY; DOES_NOT_PROVE_WORKLOAD_IDENTITY_POLICY_LEAST_PRIVILEGE_SIGNER_AUTHORITY_OR_INSTITUTIONAL_ACCEPTANCE",
        "institutional_acceptance": False,
    }


def _validate_key(client, key_arn: str, message: bytes) -> str:
    key = client.get_public_key(KeyId=key_arn)
    if (
        key.get("KeyId") != key_arn
        or key.get("KeySpec") != KEY_SPEC
        or key.get("KeyUsage") != "SIGN_VERIFY"
        or SIGNING_ALGORITHM not in key.get("SigningAlgorithms", [])
    ):
        raise ValueError("KMS public-key metadata does not match the configured role")
    public_key = load_der_public_key(key["PublicKey"])
    if not isinstance(public_key, Ed25519PublicKey):
        raise ValueError("KMS public key is not Ed25519")
    public_bytes = public_key.public_bytes(Encoding.Raw, PublicFormat.Raw)
    signed = client.sign(
        KeyId=key_arn,
        Message=message,
        MessageType="RAW",
        SigningAlgorithm=SIGNING_ALGORITHM,
    )
    if signed.get("KeyId") not in (None, key_arn):
        raise ValueError("KMS signing response references a different key")
    public_key.verify(signed["Signature"], message)
    return sha256(public_bytes).hexdigest()


def probe(env: dict[str, str], *, client_factory=None) -> dict:
    if client_factory is None:
        import boto3

        client_factory = lambda region: boto3.client("kms", region_name=region)
    if any(env.get(f"ATTESTATION_PRIVATE_KEY_{role}_HEX", "").strip() for role in ROLES) or env.get("ATTESTATION_PRIVATE_KEY_HEX", "").strip():
        return _base("BLOCKED", detail="application signing private keys must not be configured")

    key_arns = {}
    for role in ROLES:
        key_arn = env.get(f"ATTESTATION_KMS_KEY_ID_{role}", "").strip()
        match = KEY_ARN.fullmatch(key_arn)
        if not match:
            return _base("BLOCKED", detail=f"a valid immutable KMS key ARN is missing for {role.lower()}")
        key_arns[role] = (key_arn, match.group(2))
    if len({arn for arn, _region in key_arns.values()}) != len(ROLES):
        return _base("BLOCKED", detail="signing roles must use distinct KMS key ARNs")

    clients = {}
    checks = {}
    public_key_fingerprints = {}
    for role, (key_arn, region) in key_arns.items():
        try:
            if region not in clients:
                clients[region] = client_factory(region)
            client = clients[region]
            public_key_fingerprints[role] = _validate_key(
                client, key_arn, secrets.token_bytes(32)
            )
            checks[role.lower()] = {
                "status": "PASS",
                "key_reference_sha256": sha256(key_arn.encode("utf-8")).hexdigest(),
            }
        except Exception:
            # SDK exceptions can contain account or request details; never emit them.
            checks[role.lower()] = {
                "status": "FAIL",
                "key_reference_sha256": sha256(key_arn.encode("utf-8")).hexdigest(),
                "detail": "key lookup, signing, or local signature verification failed",
            }
    fingerprints_by_role = {}
    for role, fingerprint in public_key_fingerprints.items():
        fingerprints_by_role.setdefault(fingerprint, []).append(role)
    for duplicate_roles in fingerprints_by_role.values():
        if len(duplicate_roles) > 1:
            for role in duplicate_roles:
                check = checks[role.lower()]
                check["status"] = "FAIL"
                check["detail"] = "configured signing roles returned a duplicate public key"
    failed = any(item["status"] != "PASS" for item in checks.values())
    return _base(
        "FAIL" if failed else "PASS",
        detail="one or more configured KMS role checks failed" if failed else "all configured role keys signed and verified a disposable challenge",
        checks=checks,
    )


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, help="simple KEY=VALUE file; values are never printed")
    args = parser.parse_args(argv)
    try:
        env = dict(os.environ)
        if args.env_file:
            env.update(read_env_file(args.env_file))
    except (OSError, UnicodeDecodeError, ValueError):
        report = _base("BLOCKED", detail="environment file could not be read")
    else:
        report = probe(env)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
