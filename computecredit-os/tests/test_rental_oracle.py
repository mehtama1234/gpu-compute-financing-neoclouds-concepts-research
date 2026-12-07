from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
from copy import deepcopy

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from sqlalchemy import text

from apps.api.db import Session
from packages.oracle.permission import canonical_permission_bytes
from packages.reviewer.signing_trust import create_bundle
from packages.reviewer.verify_oracle import verify_oracle_bundle
from packages.reviewer.verify_rental_oracle_witness import verify_rental_oracle_witness


def test_permissioned_rental_observations_are_reviewed_published_and_replayed(
    client, monkeypatch, tmp_path
):
    grantor_private = Ed25519PrivateKey.from_private_bytes(b"\x61" * 32)
    grantor_public = grantor_private.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    grantor_key_id = sha256(grantor_public).hexdigest()[:16]
    permission_bundle = {
        "format": "computecredit-oracle-permission-trust/1",
        "keys": [{"key_id": grantor_key_id, "grantor_reference": "test-grantor",
                  "public_key_hex": grantor_public.hex(), "status": "active"}],
    }
    permission_bundle_path = tmp_path / "permission-trust.json"
    permission_bundle_raw = json.dumps(permission_bundle, sort_keys=True, separators=(",", ":")).encode()
    permission_bundle_path.write_bytes(permission_bundle_raw)
    permission_bundle_digest = sha256(permission_bundle_raw).hexdigest()
    monkeypatch.setenv("ORACLE_PERMISSION_TRUST_BUNDLE_PATH", str(permission_bundle_path))
    monkeypatch.setenv("ORACLE_PERMISSION_TRUST_BUNDLE_SHA256", permission_bundle_digest)
    monkeypatch.setenv("CUSTODIANS", json.dumps({
        "reviewer-one": "token-one", "reviewer-two": "token-two",
    }))

    today = datetime.now(timezone.utc).date()
    settlement_day = today - timedelta(days=1)
    observation_ids = []
    evidence_artifacts = {}
    permission_artifacts = {}
    for index in range(10):
        observed_on = settlement_day - timedelta(days=index % 2)
        evidence = f"rental contract and invoice fixture {index}\n".encode()
        evidence_digest = sha256(evidence).hexdigest()
        evidence_path = tmp_path / f"rental-evidence-{index}.txt"
        evidence_path.write_bytes(evidence)
        evidence_artifacts[evidence_digest] = evidence_path
        permission_raw = f"permission instrument fixture {index}\n".encode()
        permission_digest = sha256(permission_raw).hexdigest()
        permission_path = tmp_path / f"permission-{index}.txt"
        permission_path.write_bytes(permission_raw)
        permission_artifacts[permission_digest] = permission_path
        permission = {
            "grantor": "test-grantor",
            "permission_reference": f"test-permission-{index}",
            "permission_sha256": permission_digest,
            "covers_evidence_sha256": evidence_digest,
            "allowed_uses": ["retain", "anonymize", "index", "credit_decision"],
            "effective_on": str(today - timedelta(days=365)),
            "expires_on": str(today + timedelta(days=365)),
        }
        permission["attestation"] = {
            "key_id": grantor_key_id,
            "signer_reference": "test-grantor",
            "signature": grantor_private.sign(canonical_permission_bytes(permission)).hex(),
        }
        body = {
            "sku": "TEST-H100",
            "source_reference": f"rental-source-{index}",
            "observed_on": str(observed_on),
            "participant": f"participant-{index:04d}-independent",
            "price": f"{100 + index}.00",
            "volume": "10.000000",
            "arm_length": True,
            "share_permission": True,
            "evidence_reference": f"rental-contract-{index}",
            "evidence_sha256": evidence_digest,
            "permission_evidence": permission,
        }
        response = client.post("/api/v1/oracle/rental-observations", json=body)
        assert response.status_code == 201, response.text
        observation_id = response.json()["id"]
        observation_ids.append(observation_id)

        pending = client.post("/api/v1/oracle/rental-ticks", json={
            "sku": "TEST-H100", "day": str(settlement_day), "observation_ids": observation_ids,
        })
        if index == 9:
            assert pending.status_code == 409

        packet = client.get(
            f"/api/v1/oracle/rental-observations/{observation_id}",
            headers={"Authorization": "Bearer token-one"},
        )
        assert packet.status_code == 200
        for reviewer, token in (("reviewer-one", "token-one"), ("reviewer-two", "token-two")):
            reviewed = client.post(
                f"/api/v1/oracle/rental-observations/{observation_id}/review",
                headers={"Authorization": f"Bearer {token}"},
                json={"decision": "accept", "evidence_reference": f"review-{reviewer}-{index}"},
            )
            assert reviewed.status_code == 201, reviewed.text
            assert reviewed.json()["observation_sha256"] == packet.json()["observation_sha256"]

    settled = client.post("/api/v1/oracle/rental-ticks", json={
        "sku": "TEST-H100", "day": str(settlement_day), "observation_ids": observation_ids,
    })
    assert settled.status_code == 201, settled.text
    tick = settled.json()
    assert tick["synthetic"] is False
    assert tick["participants"] == 10
    assert tick["volume"] == 100
    assert tick["permission_attestation_status"] == "VERIFIED_FOR_ALL_SOURCES"

    published_bundle = client.get("/api/v1/oracle/indices/rental_dscr/TEST-H100/signed-bundle")
    assert published_bundle.status_code == 200, published_bundle.text
    witness_response = client.get(
        f"/api/v1/oracle/indices/rental_dscr/TEST-H100/rental-witness/{settlement_day}",
        headers={"Authorization": "Bearer token-one"},
    )
    assert witness_response.status_code == 200, witness_response.text
    platform_trust = create_bundle(client.get("/api/v1/attestations/public-keys").json())
    bundle_report = verify_oracle_bundle(published_bundle.json(), trust_bundle=platform_trust)
    assert bundle_report["data_status"] == "REVIEWED_RENTAL_OBSERVATIONS"
    report = verify_rental_oracle_witness(
        published_bundle.json(), witness_response.json(), trust_bundle=platform_trust,
        permission_trust_bundle=permission_bundle,
        permission_trust_bundle_sha256=permission_bundle_digest,
        evidence_artifacts=evidence_artifacts,
        permission_artifacts=permission_artifacts,
    )
    assert report["status"] == "VERIFIED_SIGNED_RENTAL_PRINT_AND_SOURCE_BYTES"
    assert report["participant_count"] == 10
    assert report["institutional_acceptance"] is False

    with pytest.raises(ValueError, match="Rental evidence bytes not supplied"):
        verify_rental_oracle_witness(
            published_bundle.json(), witness_response.json(), trust_bundle=platform_trust,
            permission_trust_bundle=permission_bundle,
            permission_trust_bundle_sha256=permission_bundle_digest,
            permission_artifacts=permission_artifacts,
        )
    modified = deepcopy(witness_response.json())
    modified["observations"][0]["data"]["input"]["price"] = "999.00"
    with pytest.raises(ValueError, match="Rental source evidence bindings differ"):
        verify_rental_oracle_witness(
            published_bundle.json(), modified, trust_bundle=platform_trust,
            permission_trust_bundle=permission_bundle,
            permission_trust_bundle_sha256=permission_bundle_digest,
            evidence_artifacts=evidence_artifacts,
            permission_artifacts=permission_artifacts,
        )
    modified = deepcopy(witness_response.json())
    modified["reviews"].pop()
    with pytest.raises(ValueError, match="two distinct accepted reviews"):
        verify_rental_oracle_witness(
            published_bundle.json(), modified, trust_bundle=platform_trust,
            permission_trust_bundle=permission_bundle,
            permission_trust_bundle_sha256=permission_bundle_digest,
            evidence_artifacts=evidence_artifacts,
            permission_artifacts=permission_artifacts,
        )

    async def reject_rewrite():
        async with Session() as session:
            try:
                await session.execute(text(
                    "UPDATE rental_market_observations SET sku='H200' WHERE id=:id"
                ), {"id": observation_ids[0]})
                await session.flush()
            except Exception:
                return True
            return False
    assert client.portal.call(reject_rewrite)
