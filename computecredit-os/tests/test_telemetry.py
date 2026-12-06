import json
from datetime import datetime, timedelta, timezone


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
    client, monkeypatch
):
    monkeypatch.setenv("COMPUTECREDIT_TELEMETRY_MAX_AGE_SECONDS", "3600")
    monkeypatch.setenv("CUSTODIANS", json.dumps({"collector": "test-sensor"}))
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
    }
    assert (
        client.post(base + "/telemetry", headers=headers, json=reading).status_code
        == 201
    )
    fresh = client.post(
        base + "/evaluate-draw-gate", json={"reference": "fresh-reading"}
    ).json()
    assert fresh["monitoring"]["telemetry_freshness"]["status"] == "FRESH"
    assert fresh["monitoring"]["telemetry_source_status"] == "DECLARED_UNVERIFIED"
    assert fresh["gate_call"] == "PASS"

    reading["observed_at"] = (observed_at - timedelta(hours=2)).isoformat()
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
