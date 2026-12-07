"""Ed25519 cryptographic attestation & offline non-repudiation for sealed facility and ABS packages."""

from functools import lru_cache
from hashlib import sha256
import asyncio
import json
import os
import re

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    PublicFormat,
    load_der_public_key,
)
from fastapi import APIRouter, HTTPException
from sqlalchemy import text

router = APIRouter(prefix="/attestations")


ROLES = ("credit_officer", "collateral_agent", "trustee")
KMS_KEY_SPEC = "ECC_NIST_EDWARDS25519"
KMS_SIGNING_ALGORITHM = "ED25519_SHA_512"


@lru_cache(maxsize=16)
def _signing_key(role: str = "credit_officer") -> Ed25519PrivateKey:
    if role not in ROLES:
        raise ValueError("Unsupported attestation signer role")
    if os.getenv("COMPUTECREDIT_MODE") == "production":
        raise RuntimeError("Local signing keys are disabled in production")
    raw_hex = os.getenv(f"ATTESTATION_PRIVATE_KEY_{role.upper()}_HEX", "").strip()
    if not raw_hex and role == "credit_officer":
        raw_hex = os.getenv("ATTESTATION_PRIVATE_KEY_HEX", "").strip()
    if raw_hex:
        try:
            key_bytes = bytes.fromhex(raw_hex)
            return Ed25519PrivateKey.from_private_bytes(key_bytes)
        except ValueError as exc:
            raise RuntimeError(
                f"ATTESTATION_PRIVATE_KEY_{role.upper()}_HEX must contain a valid Ed25519 private key"
            ) from exc
    return Ed25519PrivateKey.generate()


def _kms_key_id(role: str) -> str:
    if role not in ROLES:
        raise ValueError("Unsupported attestation signer role")
    key_id = os.getenv(f"ATTESTATION_KMS_KEY_ID_{role.upper()}", "").strip()
    if not key_id:
        raise RuntimeError(
            f"ATTESTATION_KMS_KEY_ID_{role.upper()} is required for production signing"
        )
    if not re.fullmatch(
        r"arn:[a-z0-9-]+:kms:[a-z0-9-]+:\d{12}:key/[0-9a-f-]{36}", key_id
    ):
        raise RuntimeError(
            f"ATTESTATION_KMS_KEY_ID_{role.upper()} must be an immutable KMS key ARN"
        )
    return key_id


@lru_cache(maxsize=4)
def _kms_client(region: str):
    import boto3

    return boto3.client("kms", region_name=region)


@lru_cache(maxsize=16)
def _kms_public_key_info(role: str, key_id: str) -> dict:
    try:
        region = key_id.split(":")[3]
        response = _kms_client(region).get_public_key(KeyId=key_id)
        if (
            response.get("KeyId") != key_id
            or response.get("KeySpec") != KMS_KEY_SPEC
            or response.get("KeyUsage") != "SIGN_VERIFY"
            or KMS_SIGNING_ALGORITHM not in response.get("SigningAlgorithms", [])
        ):
            raise ValueError("KMS key is not configured for Ed25519 signing")
        key = load_der_public_key(response["PublicKey"])
        if not isinstance(key, Ed25519PublicKey):
            raise ValueError("KMS returned a non-Ed25519 public key")
        pub_bytes = key.public_bytes(Encoding.Raw, PublicFormat.Raw)
    except Exception:
        raise RuntimeError(
            f"Could not load the configured KMS signing key for {role}"
        ) from None
    pub_hex = pub_bytes.hex()
    return {
        "role": role,
        "algorithm": "Ed25519",
        "key_id": sha256(pub_bytes).hexdigest()[:16],
        "public_key_hex": pub_hex,
    }


def public_key_info(role: str = "credit_officer") -> dict:
    if os.getenv("COMPUTECREDIT_MODE") == "production":
        return _kms_public_key_info(role, _kms_key_id(role))
    pub_bytes = _signing_key(role).public_key().public_bytes(
        encoding=Encoding.Raw, format=PublicFormat.Raw
    )
    pub_hex = pub_bytes.hex()
    return dict(
        role=role,
        algorithm="Ed25519",
        key_id=sha256(pub_bytes).hexdigest()[:16],
        public_key_hex=pub_hex,
    )


def validate_signing_key_config() -> None:
    """Fail production startup unless each role has a distinct Ed25519 KMS key."""
    if os.getenv("COMPUTECREDIT_MODE") != "production":
        return
    for role in ROLES:
        if os.getenv(f"ATTESTATION_PRIVATE_KEY_{role.upper()}_HEX", "").strip():
            raise RuntimeError(
                "Production signing private keys must not be supplied as application configuration"
            )
    if os.getenv("ATTESTATION_PRIVATE_KEY_HEX", "").strip():
        raise RuntimeError(
            "Production signing private keys must not be supplied as application configuration"
        )
    configured = [_kms_key_id(role) for role in ROLES]
    if len(set(configured)) != len(ROLES):
        raise RuntimeError("Production attestation roles must use distinct KMS key IDs")
    keys = [public_key_info(role) for role in ROLES]
    key_ids = [key["key_id"] for key in keys]
    if len(set(key_ids)) != len(ROLES):
        raise RuntimeError("Production attestation roles must use distinct signing keys")


async def sign_digest(
    digest_hex: str, role: str, signer_subject_hash: str | None = None
) -> dict:
    if role not in ROLES:
        raise ValueError("Unsupported attestation signer role")
    info = public_key_info(role)
    message_value = f"{role}:{digest_hex}"
    if signer_subject_hash is not None:
        if len(signer_subject_hash) != 64 or any(
            c not in "0123456789abcdef" for c in signer_subject_hash
        ):
            raise ValueError("signer_subject_hash must be a SHA-256 hex digest")
        message_value += f":{signer_subject_hash}"
    message = message_value.encode("utf-8")
    if os.getenv("COMPUTECREDIT_MODE") == "production":
        key_id = _kms_key_id(role)
        try:
            signed = await asyncio.to_thread(
                _kms_client(key_id.split(":")[3]).sign,
                KeyId=key_id,
                Message=message,
                MessageType="RAW",
                SigningAlgorithm=KMS_SIGNING_ALGORITHM,
            )
            sig = signed["Signature"]
        except Exception:
            raise RuntimeError(f"KMS signing failed for {role}") from None
    else:
        sig = _signing_key(role).sign(message)
    result = dict(
        algorithm=info["algorithm"],
        key_id=info["key_id"],
        public_key_hex=info["public_key_hex"],
        signer_role=role,
        signed_digest=digest_hex,
        signature_hex=sig.hex(),
    )
    if signer_subject_hash is not None:
        result["signer_subject_hash"] = signer_subject_hash
    return result


async def sign_reviewer_claim(
    claim: dict, reviewer: str, request, route: str, signer_role: str = "credit_officer"
) -> dict:
    """Sign an authenticated production reviewer claim for offline attribution."""
    if os.getenv("COMPUTECREDIT_MODE") != "production":
        return claim
    from .access import WRITE_ROLE_POLICIES

    workspace_id = getattr(request.state, "workspace_id", None)
    reviewer_role = getattr(request.state, "role", None)
    if (
        not isinstance(workspace_id, str)
        or not workspace_id
        or reviewer_role not in WRITE_ROLE_POLICIES.get(route, frozenset())
    ):
        raise HTTPException(403, "Reviewer workspace context is invalid")
    from apps.api.draws import canonical

    signed_claim = {
        **claim,
        "review_version": 2,
        "workspace_id": workspace_id,
        "reviewer_role": reviewer_role,
    }
    statement_digest = sha256(canonical(signed_claim)).hexdigest()
    signed_claim["statement_sha256"] = statement_digest
    signed_claim["review_attestation"] = await sign_digest(
        statement_digest,
        role=signer_role,
        signer_subject_hash=sha256(reviewer.encode("utf-8")).hexdigest(),
    )
    return signed_claim


def production_cosigner_subject_hash(
    request,
    signer_role: str,
    existing_attestations: list[dict],
    original_actor: str | None = None,
) -> str | None:
    """Bind production cosignatures to a matching, distinct authenticated subject."""
    if os.getenv("COMPUTECREDIT_MODE") != "production":
        return None
    actor = getattr(request.state, "actor", None)
    workspace_role = getattr(request.state, "role", None)
    if not actor or workspace_role != signer_role:
        raise HTTPException(403, "Workspace role must match the requested signer role")
    if any(
        a.get("signer_role") != "trustee" and not a.get("signer_subject_hash")
        for a in existing_attestations
    ):
        raise HTTPException(
            409,
            "Existing signer identity is unbound; create a new package before cosigning",
        )
    subject_hash = sha256(actor.encode("utf-8")).hexdigest()
    if original_actor and subject_hash == sha256(original_actor.encode("utf-8")).hexdigest():
        raise HTTPException(409, "Cosigner must be distinct from the original signer")
    if any(a.get("signer_subject_hash") == subject_hash for a in existing_attestations):
        raise HTTPException(409, "Cosigner must be distinct from prior signers")
    return subject_hash


def verify_attestation(
    digest_hex: str,
    attestation: dict,
    trusted_pubkeys: set[str] | None = None,
    trust_bundle: dict | None = None,
) -> dict:
    if attestation.get("algorithm") != "Ed25519":
        raise ValueError("Unsupported attestation algorithm")
    if attestation.get("signed_digest") != digest_hex:
        raise ValueError("Attestation digest mismatch")
    pub_hex = attestation.get("public_key_hex", "")
    if trusted_pubkeys is not None and pub_hex not in trusted_pubkeys:
        raise ValueError("Attestation public key is not in trusted key set")
    trust_status = None
    if trust_bundle is not None:
        from packages.reviewer.signing_trust import trust_for_attestation

        trust_status = trust_for_attestation(attestation, trust_bundle)
    pub_bytes = bytes.fromhex(pub_hex)
    if sha256(pub_bytes).hexdigest()[:16] != attestation.get("key_id"):
        raise ValueError("Attestation key_id does not match public key")
    role = attestation.get("signer_role", "")
    subject_hash = attestation.get("signer_subject_hash")
    message_value = f"{role}:{digest_hex}"
    if subject_hash is not None:
        if not isinstance(subject_hash, str) or len(subject_hash) != 64 or any(
            c not in "0123456789abcdef" for c in subject_hash
        ):
            raise ValueError("Invalid signer subject hash")
        message_value += f":{subject_hash}"
    message = message_value.encode("utf-8")
    try:
        Ed25519PublicKey.from_public_bytes(pub_bytes).verify(
            bytes.fromhex(attestation["signature_hex"]), message
        )
    except (InvalidSignature, ValueError, KeyError) as exc:
        raise ValueError("Invalid Ed25519 attestation signature") from exc
    return dict(
        verified=True,
        key_id=attestation["key_id"],
        signer_role=role,
        public_key_hex=pub_hex,
        signer_subject_hash=subject_hash,
        trust_status=trust_status,
    )


def verify_quorum(
    digest_hex: str,
    attestations: list[dict],
    required_roles: set[str] | None = None,
    min_signers: int = 2,
    trusted_pubkeys: set[str] | None = None,
    trust_bundle: dict | None = None,
) -> dict:
    if not isinstance(attestations, list):
        raise ValueError("Attestations must be a list")
    seen_roles: set[str] = set()
    seen_key_ids: set[str] = set()
    seen_subject_hashes: set[str] = set()
    verified_signers: list[dict] = []
    for att in attestations:
        res = verify_attestation(
            digest_hex,
            att,
            trusted_pubkeys=trusted_pubkeys,
            trust_bundle=trust_bundle,
        )
        role = res["signer_role"]
        if not role:
            raise ValueError("Attestation missing signer_role")
        if role in seen_roles:
            raise ValueError(f"Duplicate signer role in quorum: {role}")
        if res["key_id"] in seen_key_ids:
            raise ValueError(f"Duplicate signing key_id in quorum: {res['key_id']}")
        subject_hash = res.get("signer_subject_hash")
        if subject_hash is not None:
            if subject_hash in seen_subject_hashes:
                raise ValueError("Duplicate signer identity in quorum")
            seen_subject_hashes.add(subject_hash)
        seen_roles.add(role)
        seen_key_ids.add(res["key_id"])
        verified_signers.append(res)
    if len(seen_roles) < min_signers:
        raise ValueError(
            f"Quorum not met: {len(seen_roles)} distinct signer(s), need at least {min_signers}"
        )
    if required_roles is not None:
        missing = sorted(set(required_roles) - seen_roles)
        if missing:
            raise ValueError(
                f"Quorum missing required role(s): {', '.join(missing)}"
            )
    return dict(
        verified=True,
        quorum_met=True,
        signer_count=len(verified_signers),
        roles=sorted(seen_roles),
        key_ids=sorted(seen_key_ids),
        signers=verified_signers,
    )


async def load_cosignatures(
    s, target_type: str, target_id: str, digest: str
) -> list[dict]:
    rows = await s.execute(
        text(
            "SELECT attestation_json FROM attestation_cosignatures "
            "WHERE target_type = :target_type AND target_id = :target_id AND digest = :digest "
            "ORDER BY seq ASC"
        ),
        {"target_type": target_type, "target_id": target_id, "digest": digest},
    )
    return [json.loads(r[0]) for r in rows.fetchall()]


async def save_cosignature(
    s,
    target_type: str,
    target_id: str,
    digest: str,
    signer_role: str,
    seq: int,
    attestation: dict,
) -> None:
    await s.execute(
        text(
            "INSERT INTO attestation_cosignatures "
            "(target_type, target_id, digest, signer_role, seq, attestation_json) "
            "VALUES (:target_type, :target_id, :digest, :signer_role, :seq, :attestation_json)"
        ),
        {
            "target_type": target_type,
            "target_id": target_id,
            "digest": digest,
            "signer_role": signer_role,
            "seq": seq,
            "attestation_json": json.dumps(attestation, sort_keys=True),
        },
    )
    await s.flush()


@router.get("/public-keys")
def list_public_keys():
    return {"keys": [public_key_info(r) for r in ROLES]}
