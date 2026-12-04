"""Ed25519 cryptographic attestation & offline non-repudiation for sealed facility and ABS packages."""

from functools import lru_cache
from hashlib import sha256
import json
import os

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    PublicFormat,
)
from fastapi import APIRouter, HTTPException
from sqlalchemy import text

router = APIRouter(prefix="/attestations")


ROLES = ("credit_officer", "collateral_agent", "trustee")


@lru_cache(maxsize=16)
def _signing_key(role: str = "credit_officer") -> Ed25519PrivateKey:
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
    if os.getenv("COMPUTECREDIT_MODE") == "production":
        raise RuntimeError(
            f"ATTESTATION_PRIVATE_KEY_{role.upper()}_HEX is required in production"
        )
    return Ed25519PrivateKey.generate()


def public_key_info(role: str = "credit_officer") -> dict:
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
    """Fail production startup if any signer role is missing or shares a key."""
    if os.getenv("COMPUTECREDIT_MODE") != "production":
        return
    keys = [public_key_info(role) for role in ROLES]
    key_ids = [key["key_id"] for key in keys]
    if len(set(key_ids)) != len(ROLES):
        raise RuntimeError("Production attestation roles must use distinct signing keys")


def sign_digest(
    digest_hex: str, role: str, signer_subject_hash: str | None = None
) -> dict:
    key = _signing_key(role)
    info = public_key_info(role)
    message_value = f"{role}:{digest_hex}"
    if signer_subject_hash is not None:
        if len(signer_subject_hash) != 64 or any(
            c not in "0123456789abcdef" for c in signer_subject_hash
        ):
            raise ValueError("signer_subject_hash must be a SHA-256 hex digest")
        message_value += f":{signer_subject_hash}"
    message = message_value.encode("utf-8")
    sig = key.sign(message)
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
