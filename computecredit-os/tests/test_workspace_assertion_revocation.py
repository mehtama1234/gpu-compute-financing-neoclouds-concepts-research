from datetime import datetime, timedelta, timezone

import pytest

from tools.revoke_workspace_assertion import prepare_record


def test_revocation_input_stores_only_digest_and_approved_references():
    from hashlib import sha256

    record = prepare_record(
        {
            "jti": "gateway-issued-assertion-123456",
            "workspace_id": "institution-a",
            "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=3)).isoformat(),
            "revoked_by": "operator-ref-7",
            "evidence_ref": "ticket:SEC-1234",
        }
    )
    assert record["jti_sha256"] == sha256(
        "gateway-issued-assertion-123456".encode()
    ).hexdigest()
    assert "jti" not in record
    assert "gateway-issued-assertion-123456" not in repr(record)


@pytest.mark.parametrize(
    "changes",
    [
        {"jti": "short"},
        {"workspace_id": ""},
        {"expires_at": datetime.now(timezone.utc).isoformat()},
        {"revoked_by": ""},
        {"evidence_ref": "ticket with spaces"},
        {"unexpected": "ignored"},
    ],
)
def test_revocation_input_rejects_incomplete_or_expired_records(changes):
    payload = {
        "jti": "gateway-issued-assertion-123456",
        "workspace_id": "institution-a",
        "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=3)).isoformat(),
        "revoked_by": "operator-ref-7",
        "evidence_ref": "ticket:SEC-1234",
    }
    payload.update(changes)
    with pytest.raises(ValueError, match="invalid revocation record"):
        prepare_record(payload)


def test_revocation_input_rejects_naive_expiration():
    payload = {
        "jti": "gateway-issued-assertion-123456",
        "workspace_id": "institution-a",
        "expires_at": "2027-01-01T00:00:00",
        "revoked_by": "operator-ref-7",
        "evidence_ref": "ticket:SEC-1234",
    }
    with pytest.raises(ValueError, match="invalid revocation record"):
        prepare_record(payload)
