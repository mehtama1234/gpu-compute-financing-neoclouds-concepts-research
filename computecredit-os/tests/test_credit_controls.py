"""End-to-end tests for Goals 1, 2, and 3:
- Goal 1: Oracle-pinned resale_ltv Collateral Re-Mark -> LTV Breach -> RVI Shortfall Claim -> verify() replay
- Goal 2: Global UCC-1 Serial Double-Pledge Guard + Shared Colocation Host / Offtaker Contagion Graph
- Goal 3: Live Telemetry & Pre-RFS Critical-Path Delayed-Draw Gate -> Automatic Facility HOLD -> verify() replay
"""

from copy import deepcopy
from datetime import date, timedelta
from hashlib import sha256
import json
import pytest

from packages.reviewer.verify import verify
from apps.api.draws import canonical
from test_facility import facility, reserved_draw


def _seed_locked_oracle_print(client, family: str, sku: str, day: str, price: float):
    d = date.fromisoformat(day)
    trades = []
    for i in range(10):
        t_day = str(d - timedelta(days=i % 2))
        trades.append(
            dict(
                reference=f"{family}-{sku}-{day}-{i}",
                participant=f"desk-{i}",
                day=t_day,
                price=price,
                volume=12,
                arm_length=True,
                family=family,
                sku=sku,
            )
        )
    res = client.post(
        "/api/v1/oracle/ticks",
        json=dict(family=family, sku=sku, day=day, trades=trades, synthetic=True),
    )
    assert res.status_code == 201, res.text
    return res.json()


def test_goal1_collateral_remark_ltv_breach_rvi_claim_and_replay(client):
    base, _, _, _ = reserved_draw(client)
    day = str(date.today() - timedelta(days=20))

    # 1. Seed both rental_dscr and resale_ltv locked prints
    _seed_locked_oracle_print(client, "rental_dscr", "B200-TEST", day, 3.0)
    _seed_locked_oracle_print(client, "resale_ltv", "B200-TEST", day, 30.0)

    # 2. Rental index MUST be rejected for collateral re-mark
    bad = client.post(
        base + "/collateral-remarks",
        json=dict(
            reference="q3-invalid-rental",
            oracle_family="rental_dscr",
            sku="B200-TEST",
            oracle_day=day,
            unit_count=1,
            ltv_limit_pct=85.0,
        ),
    )
    assert bad.status_code == 422

    # 3. Valid resale_ltv re-mark triggers LTV breach + RVI shortfall claim
    remark = client.post(
        base + "/collateral-remarks",
        json=dict(
            reference="q3-b200-remark",
            oracle_family="resale_ltv",
            sku="B200-TEST",
            oracle_day=day,
            unit_count=1,
            ltv_limit_pct=85.0,
            sale_proceeds_cents=3000,
            rvi_floor_cents=4500,
            rvi_premium_cents=350,
            oem_warranty_active=True,
            has_index_lapse_exclusion=False,
        ),
    )
    assert remark.status_code == 201, remark.text
    rm = remark.json()
    assert rm["covenant_breached"] is True
    assert rm["economic_ltv_pct"] > 85.0
    assert rm["rvi_claim"]["edp_property_payout_cents"] == 0
    assert rm["rvi_claim"]["vendor_backstop_resale_payout_cents"] == 0
    assert rm["rvi_claim"]["rvi_payout_cents"] == 1500
    assert (
        rm["rvi_claim"]["rvi_protected_lender_loss_cents"]
        < rm["rvi_claim"]["unprotected_lender_loss_cents"]
    )

    # 4. Seal facility file and verify deterministic replay + tamper detection
    sealed_id = client.post(base + "/facility-files", json={}).json()["id"]
    packet = client.get(base + "/facility-files/" + sealed_id).json()
    summary = verify(packet)
    assert summary["collateral_remarks"] == 1

    tampered = deepcopy(packet)
    tampered["record"]["collateral_remarks"][0]["rvi_claim"]["rvi_payout_cents"] += 1
    with pytest.raises(ValueError, match="digest"):
        verify(tampered)


def test_goal2_double_pledge_guard_and_contagion_graph(client, monkeypatch):
    monkeypatch.setenv("CUSTODIANS", json.dumps({"collector": "test-sensor"}))
    base_a = facility(client)
    base_b = facility(client)
    deal_a = base_a.split("/")[-1]
    deal_b = base_b.split("/")[-1]

    asset_a = dict(
        serial="SN-H100-SHARED-001",
        sku="H100",
        oem="Dell",
        rack="R-1",
        colocation_host="Equinix-DA11",
        offtaker="FrontierLab-Alpha",
        ucc1_filing="UCC-2026-A1",
    )
    assert client.post(base_a + "/assets", json=asset_a).status_code == 201

    # Double-pledge same serial on Facility B MUST be blocked with 409
    dup = client.post(base_b + "/assets", json=asset_a)
    assert dup.status_code == 409
    assert deal_a in dup.text

    # Register distinct serial on Facility B in the SAME colocation host & offtaker
    asset_b = dict(
        asset_a, serial="SN-H100-SHARED-002", rack="R-2", ucc1_filing="UCC-2026-B1"
    )
    assert client.post(base_b + "/assets", json=asset_b).status_code == 201

    # Trigger utility arrears on Facility A -> contagion must propagate to Facility B
    res = client.post(
        f"/api/v1/radar/{deal_a}/telemetry",
        headers={"Authorization": "Bearer test-sensor"},
        json=dict(
            utilization=82.0,
            runway=18.0,
            dscr=1.4,
            ltv=65.0,
            limit=80.0,
            arrears=True,
            serial_drift=False,
            deferral=False,
        ),
    )
    assert res.status_code == 201, res.text

    graph = client.get("/api/v1/portfolio/exposure-graph").json()
    assert any(
        a["vector"] == "shared_colocation_host"
        and a["entity"] == "Equinix-DA11"
        and deal_b in a["exposed_deals"]
        for a in graph["contagion_alerts"]
    )
    from apps.api import portfolio

    original_graph = portfolio.build_exposure_graph
    scoped_ids = set()

    async def capture_scoped_graph(session, *, deal_ids=None):
        scoped_ids.update(deal_ids or set())
        return await original_graph(session, deal_ids=deal_ids)

    monkeypatch.setattr(portfolio, "build_exposure_graph", capture_scoped_graph)
    exp_b = client.get(base_b + "/exposure").json()
    assert scoped_ids == {deal_a, deal_b}
    assert len(exp_b["contagion_alerts"]) == 1


def test_goal3_telemetry_draw_gate_holds_authorization_and_replays(client, monkeypatch):
    monkeypatch.setenv("CUSTODIANS", json.dumps({"collector": "test-sensor"}))
    base = facility(client)
    deal_id = base.split("/")[-1]

    # Configure opening position
    client.post(
        base + "/facility-opening",
        json=dict(
            as_of="2020-11-20",
            redraw_policy="revolving",
            commitment_cents=500000,
            outstanding_cents=0,
            external_reserved_cents=0,
            encumbered_racks=[],
            source="Opening statement",
        ),
    ).raise_for_status()

    # Add passing draw evidence for rack R-GATE
    for kind, title, fact, milestone, text in [
        ("signed_order", "Order", "2020-11-30", "shipment", "R-GATE eligible at shipment"),
        ("shipment", "Dispatch", "2020-11-18", None, "R-GATE shipped"),
        ("site_schedule", "RFS", "2020-11-22", None, "R-GATE ready"),
    ]:
        client.post(
            base + "/draw-evidence",
            json=dict(
                rack="R-GATE",
                order="ORD-1",
                kind=kind,
                title=title,
                issuer="Issuer",
                issued_on="2020-11-18",
                available_on="2020-11-18",
                fact_date=fact,
                milestone=milestone,
                text=text,
                excerpt=text,
            ),
        ).raise_for_status()

    draw = client.post(
        base + "/draws",
        json=dict(
            reference="Gate Draw",
            as_of="2020-11-20",
            racks=[dict(rack="R-GATE", order="ORD-1", requested_cents=100000)],
        ),
    ).json()
    assert draw["fund_cents"] == 100000

    # Slip critical path past cutoff AND drop utilization below 69.79% breakeven
    client.post(
        f"/api/v1/radar/{deal_id}/critical-path",
        json=dict(
            start="2026-01-01",
            outside_delivery_cutoff_date="2026-05-31",
            days=[90, 30, 25, 20],  # 165 days -> breaches 150-day cutoff
            standby_usd_per_day=14000,
        ),
    ).raise_for_status()
    client.post(
        f"/api/v1/radar/{deal_id}/telemetry",
        headers={"Authorization": "Bearer test-sensor"},
        json=dict(
            utilization=55.0,
            runway=18.0,
            dscr=0.9,
            ltv=70.0,
            limit=80.0,
            arrears=False,
            serial_drift=False,
            deferral=False,
        ),
    ).raise_for_status()

    gate = client.post(
        f"/api/v1/radar/{deal_id}/evaluate-draw-gate",
        json=dict(reference="gate-substation-slip"),
    )
    assert gate.status_code == 201, gate.text
    g = gate.json()
    assert g["gate_call"] == "HOLD"
    assert g["days_late"] > 0
    assert any("69.79%" in r for r in g["reasons"])

    # Facility preview MUST now hold the otherwise-eligible rack due to telemetry gate
    prev = client.get(f"{base}/draws/{draw['id']}/authorization").json()
    assert prev["approved_cents"] == 0
    assert prev["held_cents"] == 100000
    assert "Telemetry draw gate hold" in prev["racks"][0]["reason"]

    # Seal facility file and confirm verify() replays draw_gates cleanly
    sealed_id = client.post(base + "/facility-files", json={}).json()["id"]
    packet = client.get(base + "/facility-files/" + sealed_id).json()
    assert verify(packet)["draw_gates"] == 1
    tampered = deepcopy(packet)
    tampered_gate = tampered["record"]["draw_gates"][0]
    tampered_gate["monitoring"]["telemetry_freshness"]["status"] = "FRESH"
    tampered["sha256"] = sha256(canonical(tampered["record"])).hexdigest()
    with pytest.raises(ValueError, match="Draw gate telemetry freshness status differs"):
        verify(tampered)
