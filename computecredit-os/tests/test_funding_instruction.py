import copy
import hashlib

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from apps.api.draws import canonical
from packages.servicing.disbursement_authorization import canonical_json
from packages.servicing.funding_instruction import instruction_statement, verify_funding_instruction


def _fixture():
    private = Ed25519PrivateKey.generate()
    public_hex = private.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    ).hex()
    key_id = hashlib.sha256(bytes.fromhex(public_hex)).hexdigest()[:16]
    authorization = {
        "review_id": "review-1", "status": "recorded", "approved_cents": 1000,
        "racks": [
            {"rack": "rack-a", "approved_cents": 600},
            {"rack": "rack-b", "approved_cents": 400},
        ],
    }
    statement = {
        "format": "computecredit-lender-funding-instruction/1",
        "evidence_classification": "PARTNER_AUTHORIZED",
        "facility_reference": "facility-1",
        "review_reference": "review-1",
        "source_system": "synthetic-bank",
        "instruction_reference": "wire-1",
        "issued_at": "2026-12-06T12:00:00Z",
        "currency": "USD",
        "amount_cents": 1000,
        "authorization_sha256": hashlib.sha256(canonical(authorization)).hexdigest(),
        "allocations": [
            {"rack": "rack-a", "amount_cents": 600},
            {"rack": "rack-b", "amount_cents": 400},
        ],
    }
    instruction = {**statement, "attestation": {
        "key_id": key_id, "signer_reference": "synthetic-signer", "signature": "0" * 128,
    }}
    instruction["attestation"]["signature"] = private.sign(canonical_json(instruction_statement(instruction))).hex()
    bundle = {"format": "computecredit-disbursement-authorization-trust/1", "keys": [{
        "key_id": key_id, "signer_reference": "synthetic-signer", "source_system": "synthetic-bank",
        "public_key_hex": public_hex, "status": "active",
    }]}
    pin = hashlib.sha256(canonical_json(bundle)).hexdigest()
    return instruction, bundle, pin, authorization


def test_signed_funding_instruction_binds_authorization_and_rack_cents():
    instruction, bundle, pin, authorization = _fixture()
    result = verify_funding_instruction(
        instruction, bundle, expected_bundle_sha256=pin,
        facility_id="facility-1", review_id="review-1", authorization=authorization,
    )
    assert result["amount_cents"] == 1000
    assert result["allocation_count"] == 2
    changed = copy.deepcopy(instruction)
    changed["allocations"][0]["amount_cents"] = 601
    with pytest.raises(ValueError, match="signature is invalid|total differs"):
        verify_funding_instruction(
            changed, bundle, expected_bundle_sha256=pin,
            facility_id="facility-1", review_id="review-1", authorization=authorization,
        )
    with pytest.raises(ValueError, match="authorization binding differs"):
        verify_funding_instruction(
            instruction, bundle, expected_bundle_sha256=pin,
            facility_id="facility-1", review_id="review-1",
            authorization={**authorization, "racks": [{"rack": "rack-a", "approved_cents": 1000}]},
        )
