import json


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
        assert snapshot["signals"][1]["status"] == "BLOCKER"
