"""Validation and source-signature checks for lender funding instructions."""

from __future__ import annotations

from datetime import datetime
import hashlib
import re

from packages.servicing.disbursement_authorization import canonical_json, validate_trust_bundle

SHA256 = re.compile(r"^[0-9a-f]{64}$")
KEY_ID = re.compile(r"^[0-9a-f]{16}$")
SIGNATURE = re.compile(r"^[0-9a-f]{128}$")
MAX_CENTS = 9_000_000_000_000_000


def instruction_statement(instruction: object) -> dict:
    if not isinstance(instruction, dict) or set(instruction) != {
        "format", "evidence_classification", "facility_reference", "review_reference",
        "source_system", "instruction_reference", "issued_at", "currency",
        "amount_cents", "authorization_sha256", "allocations", "attestation",
    }:
        raise ValueError("invalid lender funding instruction fields")
    if instruction["format"] != "computecredit-lender-funding-instruction/1":
        raise ValueError("unknown lender funding instruction format")
    if instruction["evidence_classification"] not in {"SYNTHETIC_SCENARIO", "PARTNER_AUTHORIZED", "INSTITUTION_AUTHORIZED"}:
        raise ValueError("invalid funding instruction evidence classification")
    for field in ("facility_reference", "review_reference", "source_system", "instruction_reference"):
        value = instruction[field]
        if not isinstance(value, str) or not value.strip() or len(value) > 200:
            raise ValueError(f"invalid funding instruction {field}")
    if instruction["currency"] != "USD":
        raise ValueError("funding instruction currency must be USD")
    try:
        issued = datetime.fromisoformat(str(instruction["issued_at"]).replace("Z", "+00:00"))
        if issued.tzinfo is None or issued.utcoffset() is None:
            raise ValueError("instruction issue time requires a timezone")
    except (TypeError, ValueError) as exc:
        raise ValueError("invalid funding instruction issue time") from exc
    if not isinstance(instruction["amount_cents"], int) or isinstance(instruction["amount_cents"], bool) or not 0 < instruction["amount_cents"] <= MAX_CENTS:
        raise ValueError("invalid funding instruction amount")
    if not isinstance(instruction["authorization_sha256"], str) or not SHA256.fullmatch(instruction["authorization_sha256"]):
        raise ValueError("invalid funding instruction draw authorization digest")
    allocations = instruction["allocations"]
    if not isinstance(allocations, list) or not allocations or len(allocations) > 10000:
        raise ValueError("invalid funding instruction allocations")
    normalized, seen = [], set()
    for item in allocations:
        if not isinstance(item, dict) or set(item) != {"rack", "amount_cents"}:
            raise ValueError("invalid funding instruction allocation")
        rack, cents = item["rack"], item["amount_cents"]
        if not isinstance(rack, str) or not rack.strip() or len(rack) > 100 or rack in seen:
            raise ValueError("invalid or duplicate funding instruction rack")
        if not isinstance(cents, int) or isinstance(cents, bool) or not 0 < cents <= MAX_CENTS:
            raise ValueError("invalid funding instruction allocation amount")
        seen.add(rack)
        normalized.append({"rack": rack, "amount_cents": cents})
    normalized.sort(key=lambda row: row["rack"])
    if sum(row["amount_cents"] for row in normalized) != instruction["amount_cents"]:
        raise ValueError("funding instruction total differs from rack allocations")
    attestation = instruction["attestation"]
    if not isinstance(attestation, dict) or set(attestation) != {"key_id", "signer_reference", "signature"}:
        raise ValueError("invalid funding instruction attestation")
    if (not isinstance(attestation["key_id"], str) or not KEY_ID.fullmatch(attestation["key_id"])
        or not isinstance(attestation["signer_reference"], str) or not attestation["signer_reference"].strip()
        or not isinstance(attestation["signature"], str) or not SIGNATURE.fullmatch(attestation["signature"])):
        raise ValueError("invalid funding instruction attestation")
    return {key: value for key, value in instruction.items() if key != "attestation"} | {
        "issued_at": issued.isoformat().replace("+00:00", "Z"),
        "allocations": normalized,
    }


def verify_funding_instruction(instruction: dict, trust_bundle: dict, *, expected_bundle_sha256: str, facility_id: str, review_id: str, authorization: dict) -> dict:
    statement = instruction_statement(instruction)
    expected_authorization_sha256 = hashlib.sha256(canonical_json(authorization)).hexdigest()
    if (statement["facility_reference"] != facility_id or statement["review_reference"] != review_id
        or statement["authorization_sha256"] != expected_authorization_sha256):
        raise ValueError("funding instruction draw authorization binding differs")
    approved = {row["rack"]: row["approved_cents"] for row in authorization.get("racks", []) if row.get("approved_cents", 0) > 0}
    declared = {row["rack"]: row["amount_cents"] for row in statement["allocations"]}
    if declared != approved or statement["amount_cents"] != authorization.get("approved_cents"):
        raise ValueError("funding instruction allocations differ from authorized draw")
    trust_bundle = validate_trust_bundle(trust_bundle)
    # The caller loads this bundle from the exact-byte-pinned offline trust file.
    if not SHA256.fullmatch(expected_bundle_sha256 or ""):
        raise ValueError("funding instruction trust bundle pin is invalid")
    attestation = instruction["attestation"]
    matches = [key for key in trust_bundle["keys"] if key["key_id"] == attestation["key_id"]]
    if (len(matches) != 1 or matches[0]["status"] != "active"
        or matches[0]["signer_reference"] != attestation["signer_reference"]
        or matches[0]["source_system"] != statement["source_system"]):
        raise ValueError("funding instruction signer is not trusted for this source")
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(matches[0]["public_key_hex"])).verify(
            bytes.fromhex(attestation["signature"]), canonical_json(statement)
        )
    except (InvalidSignature, ValueError) as exc:
        raise ValueError("funding instruction signature is invalid") from exc
    return {
        "status": (
            "SYNTHETIC_FUNDING_INSTRUCTION_SIGNATURE_VERIFIED; NO EXTERNAL AUTHORITY OR PAYMENT ESTABLISHED"
            if statement["evidence_classification"] == "SYNTHETIC_SCENARIO"
            else "FUNDING_INSTRUCTION_SIGNATURE_VERIFIED; EXTERNAL AUTHORITY AND PAYMENT NOT ESTABLISHED"
        ),
        "instruction_sha256": hashlib.sha256(canonical_json(statement)).hexdigest(),
        "trust_bundle_sha256": expected_bundle_sha256,
        "instruction_reference": statement["instruction_reference"],
        "amount_cents": statement["amount_cents"],
        "allocation_count": len(statement["allocations"]),
    }
