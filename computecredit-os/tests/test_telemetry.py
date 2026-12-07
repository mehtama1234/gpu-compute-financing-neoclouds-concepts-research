import json
import hashlib
from datetime import datetime, timedelta, timezone
from pathlib import Path
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from packages.telemetry.source_attestation import canonical_observation_bytes
from packages.reviewer.verify import main as verify_main, verify
from packages.reviewer.strict_json import loads as strict_json_loads


def test_stream_reflects_committed_reading(client, monkeypatch):
    monkeypatch.setenv("CUSTODIANS", json.dumps({"collector": "test-sensor"}))
    deal = client.post(
        "/api/v1/deals",
        json={
            "name": "Integration telemetry",
            "principal": 1e6,
            "annual_revenue": 450000,
            "tenor_months": 36,
            "rate": 0.06,
        },
    ).json()
    base = "/api/v1/radar/" + deal["id"]
    reading = {
        "utilization": 55,
        "runway": 8,
        "dscr": 0.9,
        "ltv": 92,
        "limit": 80,
        "arrears": True,
        "serial_drift": False,
        "deferral": True,
    }
    assert client.post(base + "/telemetry", json=reading).status_code == 401
    assert (
        client.post(
            base + "/telemetry",
            json=reading,
            headers={"Authorization": "Bearer test-sensor"},
        ).status_code
        == 201
    )
    with client.websocket_connect(base + "/stream") as stream:
        snapshot = stream.receive_json()
        assert snapshot["utilization"] == 55
        assert next(
            signal["status"]
            for signal in snapshot["signals"]
            if signal["name"] == "Offtaker runway"
        ) == "BLOCKER"


def test_draw_gate_holds_missing_and_stale_telemetry_but_replays_freshness(
    client, monkeypatch, tmp_path, capsys
):
    monkeypatch.setenv("COMPUTECREDIT_TELEMETRY_MAX_AGE_SECONDS", "3600")
    monkeypatch.setenv("CUSTODIANS", json.dumps({"collector": "test-sensor"}))
    trust_path = Path(__file__).parent / "fixtures/telemetry-source-trust.synthetic.json"
    monkeypatch.setenv("TELEMETRY_SOURCE_TRUST_BUNDLE_PATH", str(trust_path))
    monkeypatch.setenv(
        "TELEMETRY_SOURCE_TRUST_BUNDLE_SHA256",
        hashlib.sha256(trust_path.read_bytes()).hexdigest(),
    )
    deal = client.post(
        "/api/v1/deals",
        json={
            "name": "Telemetry freshness rehearsal",
            "principal": 1000000,
            "annual_revenue": 450000,
            "tenor_months": 36,
            "rate": 0.06,
        },
    ).json()
    base = "/api/v1/radar/" + deal["id"]
    headers = {"Authorization": "Bearer test-sensor"}

    missing = client.post(
        base + "/evaluate-draw-gate", json={"reference": "missing-reading"}
    ).json()
    assert missing["gate_call"] == "HOLD"
    assert missing["monitoring"]["telemetry_freshness"]["status"] == "MISSING"

    observed_at = datetime.now(timezone.utc)
    reading = {
        "utilization": 82,
        "runway": 18,
        "dscr": 1.2,
        "ltv": 70,
        "limit": 80,
        "arrears": False,
        "serial_drift": False,
        "deferral": False,
        "observed_at": observed_at.isoformat(),
        "source_reference": "SYNTHETIC-TEST-FEED",
        "source_observation_id": "obs-synthetic-fresh-01",
    }
    source_key = Ed25519PrivateKey.from_private_bytes(bytes([8]) * 32)
    key_id = hashlib.sha256(
        source_key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    ).hexdigest()[:16]
    observation_claim = {
        **{key: value for key, value in reading.items() if key != "source_attestation"},
        "facility_reference": deal["id"],
    }
    reading["source_attestation"] = {
        "key_id": key_id,
        "signature": source_key.sign(canonical_observation_bytes(observation_claim)).hex(),
    }
    assert (
        client.post(base + "/telemetry", headers=headers, json=reading).status_code
        == 201
    )
    assert (
        client.post(base + "/telemetry", headers=headers, json=reading).status_code
        == 409
    )
    fresh = client.post(
        base + "/evaluate-draw-gate", json={"reference": "fresh-reading"}
    ).json()
    assert fresh["monitoring"]["telemetry_freshness"]["status"] == "FRESH"
    assert fresh["monitoring"]["telemetry_source_status"] == "SOURCE_SIGNATURE_VERIFIED"
    assert fresh["monitoring"]["telemetry_observation"]["claim"]["source_observation_id"] == reading["source_observation_id"]
    assert fresh["gate_call"] == "PASS"

    reading["observed_at"] = (observed_at - timedelta(hours=2)).isoformat()
    reading["source_observation_id"] = "obs-synthetic-stale-01"
    observation_claim = {
        **{key: value for key, value in reading.items() if key != "source_attestation"},
        "facility_reference": deal["id"],
    }
    reading["source_attestation"] = {
        "key_id": key_id,
        "signature": source_key.sign(canonical_observation_bytes(observation_claim)).hex(),
    }
    assert (
        client.post(base + "/telemetry", headers=headers, json=reading).status_code
        == 201
    )
    stale = client.post(
        base + "/evaluate-draw-gate", json={"reference": "stale-reading"}
    ).json()
    assert stale["monitoring"]["telemetry_freshness"]["status"] == "STALE"
    assert stale["gate_call"] == "HOLD"
    assert any("freshness status is STALE" in reason for reason in stale["reasons"])

    other_deal = client.post(
        "/api/v1/deals",
        json={
            "name": "Telemetry replay boundary rehearsal",
            "principal": 1000000,
            "annual_revenue": 450000,
            "tenor_months": 36,
            "rate": 0.06,
        },
    ).json()
    replay = client.post(
        f"/api/v1/radar/{other_deal['id']}/telemetry",
        headers=headers,
        json=reading,
    )
    assert replay.status_code == 422
    assert replay.json()["detail"] == "Telemetry source signature is invalid"

    # The same upstream event ID is valid in another facility's namespace when
    # that facility signs its own claim. Reusing that ID within one facility is
    # still rejected by the application check and composite database index.
    other_facility_reading = dict(reading)
    other_facility_claim = {
        **{key: value for key, value in reading.items() if key != "source_attestation"},
        "facility_reference": other_deal["id"],
    }
    other_facility_reading["source_attestation"] = {
        "key_id": key_id,
        "signature": source_key.sign(
            canonical_observation_bytes(other_facility_claim)
        ).hex(),
    }
    other_facility_url = f"/api/v1/radar/{other_deal['id']}/telemetry"
    assert client.post(
        other_facility_url,
        headers=headers,
        json=other_facility_reading,
    ).status_code == 201
    duplicate_other_facility = client.post(
        other_facility_url,
        headers=headers,
        json=other_facility_reading,
    )
    assert duplicate_other_facility.status_code == 409

    facility_files = "/api/v1/deals/" + deal["id"] + "/facility-files"
    sealed_id = client.post(facility_files, json={}).json()["id"]
    packet = client.get(facility_files + "/" + sealed_id).json()
    trust_bundle = strict_json_loads(trust_path.read_text(encoding="utf-8"))
    trust_digest = hashlib.sha256(trust_path.read_bytes()).hexdigest()
    original_result = verify(
        packet,
        telemetry_source_trust_bundle=trust_bundle,
        telemetry_source_trust_bundle_sha256=trust_digest,
    )
    assert original_result["draw_gates"] == 3

    rotated = json.loads(json.dumps(trust_bundle))
    rotated["keys"][0]["status"] = "retired"
    replacement_key = Ed25519PrivateKey.from_private_bytes(bytes([9]) * 32)
    replacement_public = replacement_key.public_key().public_bytes(
        Encoding.Raw, PublicFormat.Raw
    )
    rotated["keys"].append(
        {
            "key_id": hashlib.sha256(replacement_public).hexdigest()[:16],
            "source_reference": "SYNTHETIC-TEST-FEED",
            "public_key_hex": replacement_public.hex(),
            "status": "active",
        }
    )
    rotated_bytes = (
        json.dumps(rotated, sort_keys=True, separators=(",", ":")) + "\n"
    ).encode()
    rotated_digest = hashlib.sha256(rotated_bytes).hexdigest()
    with pytest.raises(ValueError, match="Telemetry source attestation failed"):
        verify(
            packet,
            telemetry_source_trust_bundle=rotated,
            telemetry_source_trust_bundle_sha256=rotated_digest,
        )
    rotated_result = verify(
        packet,
        telemetry_source_trust_bundle=rotated,
        telemetry_source_trust_bundle_sha256=rotated_digest,
        allow_retired_telemetry_source_keys=True,
    )
    assert {item["status"] for item in rotated_result["telemetry_source_verifications"]} == {
        "SOURCE_SIGNATURE_VERIFIED_RETIRED_KEY"
    }
    packet_path = tmp_path / "facility.json"
    packet_path.write_text(json.dumps(packet), encoding="utf-8")
    rotated_trust_path = tmp_path / "telemetry-trust-rotated.json"
    rotated_trust_path.write_bytes(rotated_bytes)
    assert verify_main(
        [
            str(packet_path),
            "--telemetry-source-trust-bundle",
            str(rotated_trust_path),
            "--telemetry-source-trust-bundle-sha256",
            rotated_digest,
            "--allow-retired-telemetry-source-keys",
        ]
    ) == 0
    assert "SOURCE_SIGNATURE_VERIFIED_RETIRED_KEY" in capsys.readouterr().out

    revoked = json.loads(json.dumps(rotated))
    revoked["keys"][0]["status"] = "revoked"
    revoked_bytes = (
        json.dumps(revoked, sort_keys=True, separators=(",", ":")) + "\n"
    ).encode()
    with pytest.raises(ValueError, match="Telemetry source attestation failed"):
        verify(
            packet,
            telemetry_source_trust_bundle=revoked,
            telemetry_source_trust_bundle_sha256=hashlib.sha256(
                revoked_bytes
            ).hexdigest(),
            allow_retired_telemetry_source_keys=True,
        )
