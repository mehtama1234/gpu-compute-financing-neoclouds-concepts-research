import base64
import json
import os
import re
import secrets
import time
from datetime import datetime, timezone
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from fastapi import Header, HTTPException, Request
from sqlalchemy import delete, text
from sqlalchemy.exc import IntegrityError
from ..db import CustodianAssertionUse, Session

CUSTODIAN_AUDIENCE = "computecredit-custodian"
WORKSPACE_AUDIENCE = "computecredit-workspace"
WORKSPACE_ROLES = {
    "reader",
    "analyst",
    "officer",
    "settlement",
    "credit_officer",
    "collateral_agent",
    "trustee",
    "admin",
}
WORKSPACE_RESOURCE_ACTIONS = {
    "workspace": frozenset({"create_deal"}),
    "deal": frozenset(
        {
            "list_facility_files",
            "seal_facility_file",
            "read_draws",
            "create_draw",
            "start_independent_draw_review",
            "record_independent_draw_review",
            "attach_draw_evidence",
            "create_hold_plan",
            "release_opening",
            "redecide_draw",
            "authorize_draw",
            "post_servicing",
            "record_facility_opening",
            "read_statements",
            "import_statement",
            "dispose_statement",
            "open_recovery",
            "provision_vault",
            "simulate_breach",
            "read_breaches",
            "record_cure",
            "escalate_default",
            "read_deal",
            "read_red_flags",
            "ingest_documents",
            "simulate_structure",
            "read_collateral_remarks",
            "record_collateral_remark",
            "read_exposure",
            "add_assets",
            "read_step_in_readiness",
            "configure_backup_operator",
            "bind_step_in_policy",
            "read_draw_gates",
            "evaluate_draw_gate",
            "read_alerts",
            "read_critical_path",
            "configure_critical_path",
            "record_invoice",
            "record_telemetry",
            "stream_radar",
            "read_risk_transfer_quote",
            "include_in_abs_pool",
            "review_draw_disbursement_replay",
            "import_draw_funding_instruction",
        }
    ),
    "facility_file": frozenset({"read", "cosign"}),
    "recovery_case": frozenset(
        {
            "read",
            "record_disposition",
            "approve_escrow",
            "release_vault",
            "advance_step",
            "record_observation",
            "verify_proceeds_receipt",
            "record_replay_review",
        }
    ),
    "abs_pool": frozenset({"read", "verify", "collect", "export", "cosign"}),
    "oracle_index": frozenset(
        {
            "read",
            "export",
            "read_recovery_witness",
            "publish_recovery_print",
            "publish_synthetic_print",
        }
    ),
    "oracle_permission": frozenset({"read_history", "revoke"}),
    "recovery_observation": frozenset({"read", "review", "settle"}),
}


def _production_assertion_keys():
    try:
        static_credentials = json.loads(os.environ.get("CUSTODIANS") or "{}")
    except json.JSONDecodeError as exc:
        raise RuntimeError("CUSTODIANS must not be configured in production") from exc
    if not isinstance(static_credentials, dict) or static_credentials:
        raise RuntimeError("Static CUSTODIANS credentials are disabled in production")
    issuer = os.environ.get("IDENTITY_ASSERTION_ISSUER", "").strip()
    if not issuer:
        raise RuntimeError("IDENTITY_ASSERTION_ISSUER is required in production")
    workspace_id = os.environ.get("COMPUTECREDIT_WORKSPACE_ID", "").strip()
    if not workspace_id or len(workspace_id) > 128:
        raise RuntimeError("COMPUTECREDIT_WORKSPACE_ID is required in production")
    try:
        keys = json.loads(os.environ.get("IDENTITY_ASSERTION_PUBLIC_KEYS") or "{}")
        if not isinstance(keys, dict) or not keys:
            raise ValueError("No public keys configured")
        decoded = {}
        for key_id, encoded in keys.items():
            raw = bytes.fromhex(encoded)
            if not key_id or len(raw) != 32:
                raise ValueError("Invalid key id or Ed25519 public key length")
            Ed25519PublicKey.from_public_bytes(raw)
            decoded[key_id] = raw
    except (TypeError, ValueError) as exc:
        raise RuntimeError(
            "IDENTITY_ASSERTION_PUBLIC_KEYS must map key IDs to 32-byte Ed25519 public keys"
        ) from exc
    return issuer, workspace_id, decoded


def validate_custodian_auth_config():
    """Fail production startup unless a public-key identity bridge is configured."""
    if os.getenv("COMPUTECREDIT_MODE") == "production":
        _production_assertion_keys()


def _decode_segment(segment: str) -> bytes:
    return base64.b64decode(
        segment + "=" * (-len(segment) % 4), altchars=b"-_", validate=True
    )


def _reject_duplicate_json_keys(pairs):
    claims = {}
    for key, value in pairs:
        if key in claims:
            raise ValueError("Duplicate JSON object key")
        claims[key] = value
    return claims


def _decode_json_object(segment: str):
    value = json.loads(
        _decode_segment(segment), object_pairs_hook=_reject_duplicate_json_keys
    )
    if not isinstance(value, dict):
        raise ValueError("JWT segment must be a JSON object")
    return value


def _validate_ed25519_jwt_header(header: dict) -> str:
    """Accept only the JOSE fields this verifier implements."""
    if (
        set(header) != {"alg", "typ", "kid"}
        or header.get("alg") != "EdDSA"
        or header.get("typ") != "JWT"
        or not isinstance(header.get("kid"), str)
        or not header["kid"].strip()
        or len(header["kid"]) > 128
    ):
        raise ValueError("Unsupported assertion header")
    return header["kid"]


def _verified_custodian_claims(assertion: str) -> tuple[str, str, int]:
    try:
        if len(assertion) > 8192:
            raise ValueError("Assertion is too large")
        header_segment, claims_segment, signature_segment = assertion.split(".")
        header = _decode_json_object(header_segment)
        claims = _decode_json_object(claims_segment)
        issuer, workspace_id, keys = _production_assertion_keys()
        key_id = _validate_ed25519_jwt_header(header)
        public_key = keys[key_id]
        Ed25519PublicKey.from_public_bytes(public_key).verify(
            _decode_segment(signature_segment),
            f"{header_segment}.{claims_segment}".encode("ascii"),
        )
        if not isinstance(claims, dict):
            raise ValueError("Invalid assertion claims")
        now = int(time.time())
        issued_at, expires_at, not_before = (
            claims.get("iat"),
            claims.get("exp"),
            claims.get("nbf"),
        )
        audience = claims.get("aud")
        audiences = [audience] if isinstance(audience, str) else audience
        if (
            claims.get("iss") != issuer
            or claims.get("workspace_id") != workspace_id
            or not isinstance(audiences, list)
            or CUSTODIAN_AUDIENCE not in audiences
            or not isinstance(claims.get("sub"), str)
            or not claims["sub"].strip()
            or len(claims["sub"]) > 128
            or not isinstance(claims.get("jti"), str)
            or len(claims["jti"]) < 16
            or len(claims["jti"]) > 128
            or not isinstance(issued_at, int)
            or isinstance(issued_at, bool)
            or not isinstance(expires_at, int)
            or isinstance(expires_at, bool)
            or issued_at > now + 30
            or (
                not_before is not None
                and (
                    not isinstance(not_before, int)
                    or isinstance(not_before, bool)
                    or not_before > now + 30
                )
            )
            or (not_before is not None and not_before > expires_at)
            or expires_at <= now
            or expires_at <= issued_at
            or expires_at - issued_at > 300
        ):
            raise ValueError("Invalid assertion claims")
        roles = claims.get("roles")
        amr = claims.get("amr")
        if not isinstance(roles, list) or "custodian" not in roles:
            raise PermissionError("Custodian role is required")
        if not isinstance(amr, list) or "mfa" not in amr:
            raise PermissionError("MFA is required")
        return claims["sub"].strip(), claims["jti"], expires_at
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from exc
    except (InvalidSignature, KeyError, TypeError, ValueError, json.JSONDecodeError):
        raise HTTPException(401, "A valid custodian assertion is required") from None


def _workspace_resource_grants(value):
    if value is None:
        return frozenset()
    if not isinstance(value, list) or len(value) > 1000:
        raise ValueError("Invalid workspace resource grants")
    grants = set()
    for grant in value:
        if not isinstance(grant, dict) or set(grant) != {
            "resource_type",
            "resource_id",
            "actions",
        }:
            raise ValueError("Invalid workspace resource grant")
        resource_type = grant["resource_type"]
        resource_id = grant["resource_id"]
        actions = grant["actions"]
        if (
            not isinstance(resource_type, str)
            or resource_type not in WORKSPACE_RESOURCE_ACTIONS
            or not isinstance(resource_id, str)
            or not resource_id.strip()
            or resource_id != resource_id.strip()
            or resource_id == "*"
            or len(resource_id) > 128
            or not isinstance(actions, list)
            or not actions
            or len(actions) > len(WORKSPACE_RESOURCE_ACTIONS[resource_type])
            or any(
                not isinstance(action, str)
                or action not in WORKSPACE_RESOURCE_ACTIONS[resource_type]
                for action in actions
            )
            or len(set(actions)) != len(actions)
        ):
            raise ValueError("Invalid workspace resource grant")
        grants.update((resource_type, resource_id, action) for action in actions)
    return frozenset(grants)


def verified_workspace_identity_provenance(
    assertion: str,
) -> tuple[
    str,
    str,
    frozenset[tuple[str, str, str]],
    str,
    str | None,
    str | None,
    str | None,
    str | None,
]:
    """Verify an assertion and return privacy-preserving OIDC provenance."""
    try:
        if len(assertion) > 8192:
            raise ValueError("Assertion is too large")
        header_segment, claims_segment, signature_segment = assertion.split(".")
        header = _decode_json_object(header_segment)
        claims = _decode_json_object(claims_segment)
        issuer, workspace_id, keys = _production_assertion_keys()
        key_id = _validate_ed25519_jwt_header(header)
        public_key = keys[key_id]
        Ed25519PublicKey.from_public_bytes(public_key).verify(
            _decode_segment(signature_segment),
            f"{header_segment}.{claims_segment}".encode("ascii"),
        )
        if not isinstance(claims, dict):
            raise ValueError("Invalid assertion claims")
        now = int(time.time())
        issued_at, expires_at, not_before = (
            claims.get("iat"),
            claims.get("exp"),
            claims.get("nbf"),
        )
        audience = claims.get("aud")
        audiences = [audience] if isinstance(audience, str) else audience
        subject = claims.get("sub")
        role = claims.get("role")
        amr = claims.get("amr")
        if (
            claims.get("iss") != issuer
            or claims.get("workspace_id") != workspace_id
            or not isinstance(audiences, list)
            or WORKSPACE_AUDIENCE not in audiences
            or not isinstance(subject, str)
            or not subject.strip()
            or len(subject) > 128
            or not isinstance(role, str)
            or role not in WORKSPACE_ROLES
            or not isinstance(claims.get("jti"), str)
            or len(claims["jti"]) < 16
            or len(claims["jti"]) > 128
            or not isinstance(issued_at, int)
            or isinstance(issued_at, bool)
            or not isinstance(expires_at, int)
            or isinstance(expires_at, bool)
            or issued_at > now + 30
            or (
                not_before is not None
                and (
                    not isinstance(not_before, int)
                    or isinstance(not_before, bool)
                    or not_before > now + 30
                )
            )
            or (not_before is not None and not_before > expires_at)
            or expires_at <= now
            or expires_at <= issued_at
            or expires_at - issued_at > 300
            or not isinstance(amr, list)
            or "mfa" not in amr
        ):
            raise ValueError("Invalid workspace assertion claims")
        grants = _workspace_resource_grants(claims.get("resource_grants"))
        identity_policy_sha256 = claims.get("identity_policy_sha256")
        identity_groups_sha256 = claims.get("identity_groups_sha256")
        oidc_signing_key_id = claims.get("oidc_signing_key_id")
        oidc_id_token_sha256 = claims.get("oidc_id_token_sha256")
        provenance = (
            identity_policy_sha256,
            identity_groups_sha256,
            oidc_signing_key_id,
            oidc_id_token_sha256,
        )
        if any(value is not None for value in provenance) and (
            not isinstance(identity_policy_sha256, str)
            or not re.fullmatch(r"[0-9a-f]{64}", identity_policy_sha256)
            or not isinstance(identity_groups_sha256, str)
            or not re.fullmatch(r"[0-9a-f]{64}", identity_groups_sha256)
            or not isinstance(oidc_signing_key_id, str)
            or not oidc_signing_key_id
            or len(oidc_signing_key_id) > 256
            or not isinstance(oidc_id_token_sha256, str)
            or not re.fullmatch(r"[0-9a-f]{64}", oidc_id_token_sha256)
        ):
            raise ValueError("Invalid identity provenance claims")
        return (
            subject.strip(), role, grants, claims["jti"],
            identity_policy_sha256, identity_groups_sha256,
            oidc_signing_key_id, oidc_id_token_sha256,
        )
    except (InvalidSignature, KeyError, TypeError, ValueError, json.JSONDecodeError):
        raise HTTPException(401, "A valid workspace assertion is required") from None


def verified_workspace_identity_context(
    assertion: str,
) -> tuple[str, str, frozenset[tuple[str, str, str]], str]:
    """Compatibility verifier returning principal, role, grants, and jti."""
    return verified_workspace_identity_provenance(assertion)[:4]


def verified_workspace_identity(assertion: str) -> tuple[str, str]:
    """Compatibility helper for callers needing only principal and role."""
    subject, role, _, _ = verified_workspace_identity_context(assertion)
    return subject, role


async def custodian(
    request: Request,
    authorization: str = Header(default=""),
    x_custodian_assertion: str = Header(default=""),
):
    if os.getenv("COMPUTECREDIT_MODE") == "production":
        try:
            _production_assertion_keys()
        except RuntimeError as exc:
            raise HTTPException(503, "Production custodian identity is not configured") from exc
        if not x_custodian_assertion:
            raise HTTPException(401, "A custodian assertion is required")
        subject, jti, expires_at = _verified_custodian_claims(x_custodian_assertion)
        if getattr(request.state, "actor", None) != subject:
            raise HTTPException(
                403,
                "Workspace and custodian assertions must identify the same principal",
            )
        now = datetime.now(timezone.utc)
        try:
            async with Session() as session:
                async with session.begin():
                    if session.get_bind().dialect.name == "postgresql":
                        await session.execute(
                            text("SELECT public.expire_custodian_assertion_uses()")
                        )
                    else:
                        await session.execute(
                            delete(CustodianAssertionUse).where(
                                CustodianAssertionUse.expires_at <= now
                            )
                        )
                    session.add(
                        CustodianAssertionUse(
                            jti=jti,
                            subject=subject,
                            expires_at=datetime.fromtimestamp(expires_at, timezone.utc),
                        )
                    )
                    await session.flush()
        except IntegrityError as exc:
            raise HTTPException(401, "Custodian assertion has already been used") from exc
        return subject
    prefix, _, token = authorization.partition(" ")
    if prefix == "Bearer" and token:
        for actor, secret in json.loads(os.environ.get("CUSTODIANS") or "{}").items():
            if secrets.compare_digest(token, secret):
                return actor
    raise HTTPException(401, "A custodian credential is required")


def seal(plaintext: bytes, deal_id: str, kms, key_id):
    aad = deal_id.encode()
    key = kms.generate_data_key(
        KeyId=key_id, KeySpec="AES_256", EncryptionContext={"deal": deal_id}
    )
    nonce = os.urandom(12)
    return nonce + AESGCM(key["Plaintext"]).encrypt(nonce, plaintext, aad), key[
        "CiphertextBlob"
    ]


def unseal(ciphertext, wrapped, deal_id, kms):
    key = kms.decrypt(CiphertextBlob=wrapped, EncryptionContext={"deal": deal_id})[
        "Plaintext"
    ]
    return AESGCM(key).decrypt(ciphertext[:12], ciphertext[12:], deal_id.encode())
