from hashlib import sha256
from sqlalchemy.exc import SQLAlchemyError


def test_health_liveness_and_database_readiness(client):
    assert client.get("/health").json() == {"status": "ok"}
    ready = client.get("/health/ready")
    assert ready.status_code == 200
    assert ready.json() == {"status": "ok"}


def test_database_readiness_fails_closed_without_exposing_connection_errors(
    client, monkeypatch
):
    from apps.api import main

    class UnavailableSession:
        async def __aenter__(self):
            raise SQLAlchemyError("sensitive connection detail")

        async def __aexit__(self, *_args):
            return False

    monkeypatch.setattr(main, "Session", UnavailableSession)
    ready = client.get("/health/ready")
    assert ready.status_code == 503
    assert ready.json() == {"status": "not_ready"}
    assert "sensitive" not in ready.text


def test_database_readiness_rejects_outdated_schema(client, monkeypatch):
    from apps.api import main

    class OutdatedSchemaSession:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        async def scalar(self, _statement):
            return "0016"

    monkeypatch.setattr(main, "Session", OutdatedSchemaSession)
    ready = client.get("/health/ready")
    assert ready.status_code == 503
    assert ready.json() == {"status": "not_ready"}


def test_deal_flow(client):
    pre = "/api/v1"
    r = client.post(
        pre + "/deals",
        json=dict(
            name="Verification",
            principal=1e8,
            annual_revenue=48e6,
            tenor_months=36,
            rate=0.065,
        ),
    )
    assert r.status_code == 201
    base = pre + "/deals/" + r.json()["id"]
    assert client.get(base).json()["name"] == "Verification"
    text = b"Provider retains surplus proceeds. Three months of fees."

    def upload(kind, data):
        return client.post(
            base + "/ingest-documents",
            files={"file": ("terms.txt", data)},
            data={"kind": kind},
        )

    doc = upload("colocation", text).json()
    assert doc["digest"] == sha256(text).hexdigest() and len(doc["findings"]) == 32
    for f in doc["findings"]:
        if f["span"]:
            assert doc["text"][slice(*f["span"])] == f["excerpt"]
    assert upload("colocation", text).json() == doc
    flags = upload("offtake", b"Customer may offset charges").json()["findings"]
    assert len(flags) == 12 and flags[0]["status"] == "BLOCKER"
    bom = upload(
        "bom",
        b'[{"item":"server","invoice":112.5,"fair":100,"warranty_transferable":true}]',
    )
    assert bom.json()["findings"][0]["markup_pct"] == 12.5
    assert len(client.get(base + "/red-flags").json()) == 3
    rows = client.post(base + "/simulate-structure", json={}).json()
    assert (
        len(rows) == 5 and rows[0]["dscr"] == 1.29 and rows[0]["cancelled_dscr"] == 0.58
    )


def test_collateral(client):
    base = "/api/v1/collateral/"
    b = dict(
        sku="H100",
        first_shipment="2020-01-01",
        as_of="2021-01-01",
        oem_tier="tier1",
        rack_kw=40,
        principal=80,
        comps=[
            dict(
                sku="H100",
                oem_tier="tier1",
                rack_kw=40,
                technology_months=12,
                cleared_usd=p,
                source="fixture",
            )
            for p in (80, 100, 120)
        ],
    )
    result = client.post(base + "residual-bands", json=b).json()
    assert result["technology_months"] == 12 and result["rows"][0]["moderate"] == 100
    assert result["rows"][1]["moderate"] is None
    assert (
        client.post(
            base + "stress-test",
            json={"collateral_usd": 100, "haircuts_pct": [29, 5, 0, 0, 0]},
        ).json()[0]["value"]
        == 71
    )
    assert (
        client.post(
            base + "size-rvi", json={"balloon": 100, "conservative": 80}
        ).json()["shortfall"]
        == 20
    )


def test_radar_and_quote(client):
    pre = "/api/v1"
    d = next(x for x in client.get(pre + "/deals").json() if "Cinder" in x["name"])
    base = pre + "/radar/" + d["id"]
    assert client.get(base + "/critical-path").json()["late"]
    alerts = client.get(base + "/alerts").json()
    assert alerts["signals"][-1] == {
        "name": "Servicing statement exceptions",
        "status": "UNKNOWN",
    }
    assert len(alerts["signals"]) == 9
    assert next(
        signal["status"]
        for signal in alerts["signals"]
        if signal["name"] == "Days-to-pay drift"
    ) == "BLOCKER"
    with client.websocket_connect(base + "/stream") as ws:
        streamed = ws.receive_json()
        assert streamed["signals"] == alerts["signals"]
        assert (
            streamed["telemetry_freshness"]["status"]
            == alerts["telemetry_freshness"]["status"]
        )
        assert streamed["deal_id"] == alerts["deal_id"]
    r = client.post(
        pre + "/oracle/risk-transfer/quote",
        json=dict(product="All-Risk EDP", deal_id=d["id"], limit=70, insured_value=100),
    )
    assert len(r.json()["issues"]) == 2
    assert client.get(pre + "/recovery/" + d["case_id"]).json()["step"] == 0
