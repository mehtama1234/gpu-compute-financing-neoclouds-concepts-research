import os
import json
import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


class FixtureKeyService:
    def __init__(self):
        self.kek = AESGCM.generate_key(bit_length=256)

    def generate_data_key(self, KeyId, KeySpec, EncryptionContext):
        data = os.urandom(32)
        nonce = os.urandom(12)
        return {
            "Plaintext": data,
            "CiphertextBlob": nonce
            + AESGCM(self.kek).encrypt(nonce, data, EncryptionContext["deal"].encode()),
        }

    def decrypt(self, CiphertextBlob, EncryptionContext):
        blob = CiphertextBlob
        return {
            "Plaintext": AESGCM(self.kek).decrypt(
                blob[:12], blob[12:], EncryptionContext["deal"].encode()
            )
        }


def test_dual_control_and_audit(client, monkeypatch, tmp_path):
    from datetime import datetime, timezone

    snapshot = tmp_path / "screening.json"
    snapshot.write_text(
        json.dumps(
            {
                "snapshot_fetched_at": datetime.now(timezone.utc).isoformat(),
                "results": [{"name": "Listed fixture"}],
            }
        )
    )
    monkeypatch.setenv("CSL_SNAPSHOT", str(snapshot))
    from apps.api import recovery

    fake = FixtureKeyService()
    monkeypatch.setattr(recovery, "kms", lambda: fake)
    monkeypatch.setenv("KMS_KEY_ID", "test")
    monkeypatch.setenv(
        "CUSTODIANS",
        json.dumps({"one": "test-one", "two": "test-two", "operator": "test-operator"}),
    )
    header = lambda who: {"Authorization": "Bearer test-" + who}
    root = "/api/v1/recovery/"
    deal = client.get("/api/v1/deals").json()[0]["id"]
    case = client.post(
        root + deal + "/trigger", json={"trigger": "borrower_default"}
    ).json()["case_id"]
    vault = client.post(
        root + deal + "/vault",
        json={"credentials": "sentinel-credential", "operator": "operator"},
        headers=header("one"),
    ).json()["vault_id"]
    base = root + case

    def step(n, **extra):
        return client.post(
            base + "/advance-step",
            headers=header("one"),
            json={"expected_step": n, "evidence": "test evidence", **extra},
        )

    assert step(0).status_code == 200
    assert step(0).status_code == 409
    assert client.post(base + "/approve-escrow").status_code == 401
    assert (
        client.post(base + "/approve-escrow", headers=header("one")).status_code == 200
    )
    assert (
        client.post(base + "/approve-escrow", headers=header("one")).status_code == 409
    )
    release = base + "/release/" + vault
    assert client.post(release, headers=header("operator")).status_code == 403
    assert (
        client.post(base + "/approve-escrow", headers=header("two")).status_code == 200
    )
    assert client.post(release, headers=header("one")).status_code == 403
    assert (
        client.post(release, headers=header("operator")).content
        == b"sentinel-credential"
    )
    assert client.post(release, headers=header("operator")).status_code == 409
    assert step(1).status_code == 200 and step(2).status_code == 200
    assert step(3).status_code == 409
    screen = dict(
        buyer="Test buyer",
        destination="US",
        end_use="Simulation",
        evidence_reference="Reviewed record",
        restricted_party_match=False,
        unresolved_red_flags=False,
        authorization_verified=True,
    )
    assert (
        step(3, screening=screen, floor=4500000, proceeds=3300000).json()["packet"][
            "rvi"
        ]["shortfall"]
        == 1200000
    )
    case_details = client.get(base).json()
    serials = [asset["serial"] for asset in case_details["serials"]]
    disposition = dict(
        expected_step=4,
        reference="RECOVERY-REALIZATION-1",
        serials=serials,
        proceeds_cents=100000,
        evidence="Servicer settlement confirmation SC-1",
        rationale="Verified collateral proceeds applied to the outstanding facility.",
    )
    recorded = client.post(
        base + "/disposition", headers=header("one"), json=disposition
    )
    assert recorded.status_code == 201, recorded.text
    result = recorded.json()
    assert (
        result["facility_after"]["available_cents"]
        == result["facility_before"]["available_cents"] + 100000
    )
    assert (
        client.post(
            base + "/disposition", headers=header("one"), json=disposition
        ).json()
        == result
    )
    assert (
        client.post(
            base + "/disposition",
            headers=header("one"),
            json=dict(disposition, rationale="changed"),
        ).status_code
        == 409
    )
    from copy import deepcopy
    from hashlib import sha256
    from apps.api.draws import canonical
    from packages.reviewer.verify import verify

    facility_files = "/api/v1/deals/" + deal + "/facility-files"
    file_response = client.post(facility_files, json={})
    assert file_response.status_code == 201, file_response.text
    sealed = client.get(
        facility_files + "/"
        + file_response.json()["id"]
    ).json()
    assert (
        verify(sealed)["available_cents"]
        == result["facility_before"]["available_cents"]
    )
    tampered = deepcopy(sealed)
    sealed_case = next(item for item in tampered["record"]["recovery"] if item["case_id"] == case)
    sealed_case["disposition"]["command"]["evidence"] = (
        "changed evidence"
    )
    tampered["sha256"] = sha256(canonical(tampered["record"])).hexdigest()
    with pytest.raises(ValueError, match="Recovery disposition differs"):
        verify(tampered)
    from apps.api.db import engine
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError

    async def verify_storage():
        async with engine.connect() as conn:
            stored = await conn.scalar(
                text("SELECT ciphertext FROM escrow_vault WHERE id=:id"), {"id": vault}
            )
            assert b"sentinel-credential" not in stored
            with pytest.raises(DBAPIError):
                await conn.execute(
                    text("DELETE FROM recovery_audit WHERE case_id=:id"), {"id": case}
                )

    client.portal.call(verify_storage)
