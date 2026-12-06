import asyncio
from copy import deepcopy
import hashlib
from types import SimpleNamespace

import pytest

from apps.api.draws import canonical
from apps.api.security.attestation import ROLES, public_key_info, sign_digest
from apps.api.recovery import sign_proceeds_receipt_review
from packages.reviewer.signing_trust import create_bundle
from packages.reviewer.verify import verify_recovery_receipt_review_attestation


def signed_review():
    review = {
        "review_version": 2,
        "workspace_id": "institution-001",
        "reviewer_role": "officer",
        "verified_by": "custodian-reviewer-02",
        "recorded_by": "custodian-disposition-01",
        "receipt_reference": "RECEIPT-001",
        "amount_cents": 125_000,
        "evidence_sha256": "a" * 64,
        "settled_at": "2026-12-05T12:00:00+00:00",
        "verified_at": "2026-12-06T12:00:00+00:00",
    }
    digest = hashlib.sha256(canonical(review)).hexdigest()
    review["statement_sha256"] = digest
    review["review_attestation"] = asyncio.run(
        sign_digest(
            digest,
            "credit_officer",
            hashlib.sha256(review["verified_by"].encode()).hexdigest(),
        )
    )
    bundle = create_bundle({"keys": [public_key_info(role) for role in ROLES]})
    return review, bundle


def test_recovery_receipt_review_requires_pinned_trust_and_matches_workspace():
    review, bundle = signed_review()
    with pytest.raises(ValueError, match="requires a signing trust bundle"):
        verify_recovery_receipt_review_attestation(review, "institution-001", None)
    with pytest.raises(ValueError, match="workspace binding differs"):
        verify_recovery_receipt_review_attestation(review, "institution-002", bundle)
    assert verify_recovery_receipt_review_attestation(
        review, "institution-001", bundle
    ) == "CRYPTOGRAPHICALLY_VALID; TRUSTED_KEY_ACTIVE"


def test_production_receipt_review_signature_binds_authenticated_context(monkeypatch):
    import apps.api.security.attestation as attestation_module

    monkeypatch.setenv("COMPUTECREDIT_MODE", "production")
    signed = {}

    async def record_sign(digest, role, signer_subject_hash):
        signed.update(
            digest=digest, role=role, signer_subject_hash=signer_subject_hash
        )
        return {"signed_digest": digest}

    monkeypatch.setattr(attestation_module, "sign_digest", record_sign)
    review = {"receipt_reference": "RECEIPT-001", "amount_cents": 125_000}
    request = SimpleNamespace(
        state=SimpleNamespace(workspace_id="institution-001", role="officer")
    )
    result = asyncio.run(
        sign_proceeds_receipt_review(review, "custodian-reviewer-02", request)
    )
    statement = {
        key: value
        for key, value in result.items()
        if key not in {"statement_sha256", "review_attestation"}
    }
    assert result["review_version"] == 2
    assert result["workspace_id"] == "institution-001"
    assert result["reviewer_role"] == "officer"
    assert result["statement_sha256"] == hashlib.sha256(canonical(statement)).hexdigest()
    assert signed == {
        "digest": result["statement_sha256"],
        "role": "credit_officer",
        "signer_subject_hash": hashlib.sha256(
            b"custodian-reviewer-02"
        ).hexdigest(),
    }


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda review: review.update(amount_cents=125_001), "statement digest differs"),
        (lambda review: review.update(reviewer_role="analyst"), "role is not authorized"),
    ],
)
def test_recovery_receipt_review_rejects_tampered_claims(change, message):
    review, bundle = signed_review()
    tampered = deepcopy(review)
    change(tampered)
    with pytest.raises(ValueError, match=message):
        verify_recovery_receipt_review_attestation(
            tampered, "institution-001", bundle
        )
