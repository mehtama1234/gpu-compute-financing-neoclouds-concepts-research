#!/usr/bin/env python3
"""Check static production configuration without printing credentials.

This is a pre-deployment configuration check. It does not connect to services
or establish that an institution has accepted any production controls.
"""

import argparse
import json
import os
from pathlib import Path
import re
import sys

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from sqlalchemy.engine import make_url
from packages.servicing.authorization import load_pinned_trust_bundle
from packages.oracle.permission import load_pinned_trust_bundle as load_oracle_permission_trust_bundle
from packages.telemetry.source_attestation import (
    load_pinned_trust_bundle as load_telemetry_source_trust_bundle,
)

ROLES = ("CREDIT_OFFICER", "COLLATERAL_AGENT", "TRUSTEE")
MANUAL_GATES = (
    "identity-provider ownership, revocation, MFA, and outage procedure",
    "database grant review and evidence that runtime roles are not overprivileged",
    "cross-workspace isolation and object-substitution review in the deployed boundary",
    "signing-key custody, rotation, compromise response, and independently delivered trust material",
    "audit delivery, access review, and evidence completeness",
    "retention schedule, deletion authority, and verified deletion procedure",
    "backup isolation and a witnessed restore exercise",
    "incident response, containment, notification authority, and recovery exercise",
    "institution-specific production-control review and written acceptance",
)


def read_env_file(path: Path) -> dict[str, str]:
    """Read simple KEY=VALUE lines; never evaluate shell syntax."""
    values = {}
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("export "):
            stripped = stripped[7:].lstrip()
        if "=" not in stripped:
            raise ValueError(f"Invalid environment entry on line {number}")
        key, value = stripped.split("=", 1)
        key = key.strip()
        if not re.fullmatch(r"[A-Z][A-Z0-9_]*", key) or key in values:
            raise ValueError(f"Invalid or duplicate environment key on line {number}")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[key] = value
    return values


def _check(condition: bool, name: str, failures: list[str]) -> None:
    if not condition:
        failures.append(name)


def evaluate(env: dict[str, str]) -> dict:
    failures = []
    _check(env.get("COMPUTECREDIT_MODE") == "production", "COMPUTECREDIT_MODE must be production", failures)
    workspace = env.get("COMPUTECREDIT_WORKSPACE_ID", "").strip()
    _check(bool(workspace) and len(workspace) <= 128, "configured workspace ID is missing or invalid", failures)
    try:
        telemetry_max_age_seconds = int(
            env.get("COMPUTECREDIT_TELEMETRY_MAX_AGE_SECONDS", "86400")
        )
        _check(
            telemetry_max_age_seconds > 0,
            "telemetry freshness window must be a positive integer number of seconds",
            failures,
        )
    except (TypeError, ValueError):
        telemetry_max_age_seconds = None
        failures.append(
            "telemetry freshness window must be a positive integer number of seconds"
        )

    parsed_urls = {}
    for name in ("APPLICATION_DATABASE_URL", "MIGRATION_DATABASE_URL"):
        value = env.get(name, "").strip()
        _check(bool(value), f"{name} is required", failures)
        if value:
            try:
                parsed_urls[name] = make_url(value)
            except Exception:
                failures.append(f"{name} is not a valid SQLAlchemy URL")
    if len(parsed_urls) == 2:
        app_url = parsed_urls["APPLICATION_DATABASE_URL"]
        migration_url = parsed_urls["MIGRATION_DATABASE_URL"]
        _check(
            app_url.get_backend_name() in {"postgresql"}
            and migration_url.get_backend_name() in {"postgresql"},
            "both database URLs must target PostgreSQL",
            failures,
        )
        _check(
            bool(app_url.username)
            and bool(migration_url.username)
            and app_url.username != migration_url.username,
            "application and migration URLs must use distinct named roles",
            failures,
        )
        _check(
            bool(app_url.database)
            and app_url.database == migration_url.database,
            "application and migration URLs must target the same named database",
            failures,
        )

    _check(bool(env.get("IDENTITY_ASSERTION_ISSUER", "").strip()), "identity assertion issuer is required", failures)
    try:
        keys = json.loads(env.get("IDENTITY_ASSERTION_PUBLIC_KEYS", ""))
        _check(isinstance(keys, dict) and bool(keys), "identity assertion public keys must be a nonempty object", failures)
        if isinstance(keys, dict):
            for key_id, encoded in keys.items():
                raw = bytes.fromhex(encoded) if isinstance(encoded, str) else b""
                _check(bool(key_id) and len(raw) == 32, "identity assertion keys must be named 32-byte Ed25519 public keys", failures)
                if len(raw) == 32:
                    Ed25519PublicKey.from_public_bytes(raw)
    except (TypeError, ValueError, json.JSONDecodeError):
        failures.append("identity assertion public keys are malformed")

    servicing_trust_path = env.get(
        "SERVICING_AUTHORIZATION_TRUST_BUNDLE_PATH", ""
    ).strip()
    servicing_trust_pin = env.get(
        "SERVICING_AUTHORIZATION_TRUST_BUNDLE_SHA256", ""
    ).strip()
    if bool(servicing_trust_path) != bool(servicing_trust_pin):
        failures.append(
            "servicing authorization trust bundle path and SHA-256 must be configured together"
        )
    elif servicing_trust_path:
        try:
            load_pinned_trust_bundle(Path(servicing_trust_path), servicing_trust_pin)
        except (OSError, UnicodeDecodeError, ValueError, json.JSONDecodeError):
            failures.append("servicing authorization trust bundle or pin is invalid")

    oracle_permission_trust_path = env.get(
        "ORACLE_PERMISSION_TRUST_BUNDLE_PATH", ""
    ).strip()
    oracle_permission_trust_pin = env.get(
        "ORACLE_PERMISSION_TRUST_BUNDLE_SHA256", ""
    ).strip()
    if bool(oracle_permission_trust_path) != bool(oracle_permission_trust_pin):
        failures.append(
            "oracle permission trust bundle path and SHA-256 must be configured together"
        )
    elif oracle_permission_trust_path:
        try:
            load_oracle_permission_trust_bundle(
                Path(oracle_permission_trust_path), oracle_permission_trust_pin
            )
        except (OSError, UnicodeDecodeError, ValueError, json.JSONDecodeError):
            failures.append("oracle permission trust bundle or pin is invalid")

    telemetry_source_trust_path = env.get(
        "TELEMETRY_SOURCE_TRUST_BUNDLE_PATH", ""
    ).strip()
    telemetry_source_trust_pin = env.get(
        "TELEMETRY_SOURCE_TRUST_BUNDLE_SHA256", ""
    ).strip()
    telemetry_source_trust_digest = None
    if not telemetry_source_trust_path and not telemetry_source_trust_pin:
        failures.append("telemetry source trust bundle and SHA-256 pin are required")
    elif bool(telemetry_source_trust_path) != bool(telemetry_source_trust_pin):
        failures.append(
            "telemetry source trust bundle path and SHA-256 must be configured together"
        )
    else:
        try:
            _, telemetry_source_trust_digest = load_telemetry_source_trust_bundle(
                Path(telemetry_source_trust_path), telemetry_source_trust_pin
            )
        except (OSError, UnicodeDecodeError, ValueError, json.JSONDecodeError):
            failures.append("telemetry source trust bundle or pin is invalid")

    static_credentials = env.get("CUSTODIANS", "").strip()
    try:
        decoded_credentials = json.loads(static_credentials or "{}")
        _check(decoded_credentials == {}, "static CUSTODIANS credentials must be disabled", failures)
    except json.JSONDecodeError:
        failures.append("CUSTODIANS must be empty or an empty JSON object")

    signing_ids = []
    for role in ROLES:
        value = env.get(f"ATTESTATION_KMS_KEY_ID_{role}", "").strip()
        _check(bool(value), f"KMS signing key ID for {role.lower()} is required", failures)
        if value:
            _check(
                bool(
                    re.fullmatch(
                        r"arn:[a-z0-9-]+:kms:[a-z0-9-]+:\d{12}:key/[0-9a-f-]{36}",
                        value,
                    )
                ),
                f"KMS signing key for {role.lower()} must use a full immutable key ARN",
                failures,
            )
            signing_ids.append(value)
    if len(signing_ids) == len(ROLES):
        _check(len(set(signing_ids)) == len(ROLES), "signing roles must use distinct KMS key ARNs", failures)
    if any(
        env.get(f"ATTESTATION_PRIVATE_KEY_{role}_HEX", "").strip()
        for role in ROLES
    ) or env.get("ATTESTATION_PRIVATE_KEY_HEX", "").strip():
        failures.append("application signing private keys must not be configured in production")

    origins = [origin.strip() for origin in env.get("WEB_ORIGINS", "").split(",") if origin.strip()]
    _check(bool(origins), "WEB_ORIGINS must explicitly list allowed origins", failures)
    _check(
        not any("localhost" in origin.lower() or "127.0.0.1" in origin for origin in origins),
        "WEB_ORIGINS must not contain local development origins",
        failures,
    )

    for var_name, min_val in (
        ("UVICORN_WORKERS", 1),
        ("DATABASE_POOL_SIZE", 1),
        ("DATABASE_MAX_OVERFLOW", 0),
        ("DATABASE_POOL_TIMEOUT", 1),
        ("DATABASE_POOL_RECYCLE", 60),
    ):
        raw = env.get(var_name)
        if raw is not None and raw != "":
            try:
                parsed = int(raw)
                _check(
                    parsed >= min_val,
                    f"{var_name} must be an integer >= {min_val}",
                    failures,
                )
            except ValueError:
                failures.append(f"{var_name} must be an integer >= {min_val}")

    log_format = env.get("LOG_FORMAT")
    if log_format is not None and log_format != "":
        _check(
            log_format in {"json", "text"},
            "LOG_FORMAT must be 'json' or 'text'",
            failures,
        )

    return {
        "format": "computecredit-production-preflight/1",
        "status": "CONFIGURATION_READY_FOR_CONTROL_REVIEW" if not failures else "CONFIGURATION_BLOCKED",
        "checks": {
            "static_configuration": "PASS" if not failures else "FAIL",
            "manual_control_gates": "OPEN",
        },
        "telemetry_freshness_max_age_seconds": telemetry_max_age_seconds,
        "telemetry_source_trust_bundle_sha256": telemetry_source_trust_digest,
        "configuration_failures": failures,
        "manual_control_gates": [
            {"gate": gate, "status": "REQUIRES_DEPLOYMENT_EVIDENCE_AND_INSTITUTIONAL_REVIEW"}
            for gate in MANUAL_GATES
        ],
        "scope": "STATIC_CONFIGURATION_ONLY; NO_SERVICE_CONNECTIONS; NOT_PRODUCTION_ACCEPTANCE",
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, help="simple KEY=VALUE file; values are never printed")
    args = parser.parse_args(argv)
    try:
        env = dict(os.environ)
        if args.env_file:
            env.update(read_env_file(args.env_file))
        report = evaluate(env)
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        report = {
            "format": "computecredit-production-preflight/1",
            "status": "CONFIGURATION_BLOCKED",
            "configuration_failures": [str(exc)],
            "manual_control_gates": [
                {"gate": gate, "status": "REQUIRES_DEPLOYMENT_EVIDENCE_AND_INSTITUTIONAL_REVIEW"}
                for gate in MANUAL_GATES
            ],
            "scope": "STATIC_CONFIGURATION_ONLY; NO_SERVICE_CONNECTIONS; NOT_PRODUCTION_ACCEPTANCE",
        }
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["status"] == "CONFIGURATION_READY_FOR_CONTROL_REVIEW" else 1


if __name__ == "__main__":
    raise SystemExit(main())
