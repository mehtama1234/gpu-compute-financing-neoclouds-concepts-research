from datetime import date
import base64
from hashlib import sha256
import json

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from packages.oracle.decision_permission import (
    evaluate_credit_decision_permission,
    verify_credit_decision_permission_report,
)
from packages.oracle.permission import canonical_permission_bytes
from packages.oracle.permission import verify_permission_attestation
from packages.oracle.permission_revocation import (
    FORMAT,
    canonical_revocation_bytes,
    verify_permission_revocation,
)


def _trust():
    private = Ed25519PrivateKey.from_private_bytes(b"\x39" * 32)
    public = private.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    key_id = sha256(public).hexdigest()[:16]
    bundle = {
        "format": "computecredit-oracle-permission-trust/1",
        "keys": [{
            "key_id": key_id,
            "grantor_reference": "declared-grantor",
            "public_key_hex": public.hex(),
            "status": "active",
        }],
    }
    raw = json.dumps(bundle, sort_keys=True, separators=(",", ":")).encode()
    return private, key_id, bundle, raw


def _source(*, effective_on="2026-01-01", expires_on="2027-01-01", allowed_uses=None):
    private, key_id, bundle, trust_raw = _trust()
    evidence_digest = sha256(b"reported sale bytes").hexdigest()
    permission = {
        "grantor": "declared-grantor",
        "permission_reference": "permission-001",
        "permission_sha256": "a" * 64,
        "covers_evidence_sha256": evidence_digest,
        "allowed_uses": allowed_uses or ["retain", "anonymize", "index", "credit_decision"],
        "effective_on": effective_on,
        "expires_on": expires_on,
        "attestation": {
            "key_id": key_id,
            "signer_reference": "declared-grantor",
            "signature": "",
        },
    }
    permission["attestation"]["signature"] = private.sign(
        canonical_permission_bytes(permission)
    ).hex()
    verification = verify_permission_attestation(
        permission, bundle, expected_bundle_sha256=sha256(trust_raw).hexdigest()
    ) | {"trust_bundle_bytes_b64": base64.b64encode(trust_raw).decode("ascii")}
    return {
        "id": "observation-001",
        "synthetic": False,
        "permission_sha256": permission["permission_sha256"],
        "permission": permission,
        "permission_verification": verification,
        "evidence_sha256": evidence_digest,
    }


def _withdrawal(*, grantor="declared-grantor", uses=None, effective_on="2026-12-01"):
    private, key_id, bundle, trust_raw = _trust()
    claim = {
        "format": FORMAT,
        "grantor": grantor,
        "permission_sha256": "a" * 64,
        "revocation_reference": "withdrawal-001",
        "revoked_uses": uses or ["credit_decision"],
        "effective_on": effective_on,
        "reported_signed_on": "2026-11-30",
        "attestation": {
            "key_id": key_id,
            "signer_reference": grantor,
            "signature": "",
        },
    }
    if grantor != "declared-grantor":
        public = private.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
        bundle = {
            "format": "computecredit-oracle-permission-trust/1",
            "keys": [{
                "key_id": key_id,
                "grantor_reference": grantor,
                "public_key_hex": public.hex(),
                "status": "active",
            }],
        }
        trust_raw = json.dumps(bundle, sort_keys=True, separators=(",", ":")).encode()
    claim["attestation"]["signature"] = private.sign(canonical_revocation_bytes(claim)).hex()
    verification = verify_permission_revocation(
        claim, bundle, expected_bundle_sha256=sha256(trust_raw).hexdigest()
    ) | {"trust_bundle_bytes_b64": base64.b64encode(trust_raw).decode("ascii")}
    return {
        "claim": claim,
        "attestation_verification": verification,
    }


def test_credit_decision_permission_is_bound_to_date_source_and_use():
    decision_date = date(2026, 12, 7)
    active = _source()
    report = evaluate_credit_decision_permission([active], [], decision_date)
    assert report["status"] == "PERMITTED_FOR_CREDIT_DECISION"
    assert report["sources"][0]["permission_sha256"] == "a" * 64
    assert verify_credit_decision_permission_report(report) == report

    withdrawn = evaluate_credit_decision_permission(
        [active], [_withdrawal()], decision_date
    )
    assert withdrawn["status"] == "HOLD_PERMISSION_NOT_ESTABLISHED"
    assert withdrawn["blockers"] == ["observation-001:CREDIT_DECISION_USE_WITHDRAWN"]

    unrelated = evaluate_credit_decision_permission(
        [active], [_withdrawal(grantor="different-grantor")], decision_date
    )
    assert unrelated["status"] == "PERMITTED_FOR_CREDIT_DECISION"


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"effective_on": "2027-01-01"}, "PERMISSION_NOT_YET_EFFECTIVE"),
        ({"expires_on": "2026-12-06"}, "PERMISSION_EXPIRED"),
        ({"allowed_uses": ["retain", "anonymize", "index"]}, "CREDIT_DECISION_USE_NOT_DECLARED"),
    ],
)
def test_invalid_permission_dates_or_scope_hold_decision(changes, expected):
    source = _source()
    source["permission"].update(changes)
    report = evaluate_credit_decision_permission([source], [], date(2026, 12, 7))
    assert report["status"] == "HOLD_PERMISSION_NOT_ESTABLISHED"
    assert any(expected in blocker for blocker in report["blockers"])


def test_credit_decision_permission_report_rejects_tampering_and_marks_synthetic():
    report = evaluate_credit_decision_permission(
        [_source()], [], date(2026, 12, 7)
    )
    edited = {**report, "status": "SYNTHETIC_NOT_APPLICABLE"}
    with pytest.raises(ValueError, match="digest differs"):
        verify_credit_decision_permission_report(edited)

    synthetic = evaluate_credit_decision_permission(
        [{"id": "synthetic-obs", "synthetic": True}], [], date(2026, 12, 7)
    )
    assert synthetic["status"] == "SYNTHETIC_NOT_APPLICABLE"
    assert verify_credit_decision_permission_report(synthetic) == synthetic
