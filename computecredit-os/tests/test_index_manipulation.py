from datetime import date, timedelta
import pytest
from apps.api.oracle import Window, settle
from fastapi import HTTPException


def trades():
    day = date(2025, 1, 3)
    return {
        "family": "rental_dscr",
        "sku": "TEST",
        "day": str(day),
        "synthetic": True,
        "trades": [
            dict(
                reference=str(i),
                participant=str(i),
                family="rental_dscr",
                sku="TEST",
                day=str(day - timedelta(days=i % 3)),
                price=3.6 if i == 9 else 3,
                volume=800 if i == 9 else 220,
                arm_length=True,
            )
            for i in range(10)
        ],
    }


def test_attack():
    b = Window(**trades())
    result = settle(b)
    assert result["value"] == 3.06 and result["max_share_pct"] == 10
    assert round((result["value"] / 3 - 1) * 100, 6) == 2


def test_first_print_and_families(client):
    b = trades()
    response = client.post("/api/v1/oracle/ticks", json=b)
    assert response.status_code == 201
    assert response.json()["synthetic"] is True
    b["trades"][0]["price"] = 99
    assert client.post("/api/v1/oracle/ticks", json=b).status_code == 409
    assert client.get("/api/v1/oracle/indices/resale_ltv/TEST").json() == []
    assert (
        client.get("/api/v1/oracle/indices/rental_dscr/TEST").json()[0]["value"] == 3.06
    )


def test_observed_trade_windows_are_rejected_without_reviewed_ingestion(client):
    body = trades()
    body.pop("synthetic")
    assert client.post("/api/v1/oracle/ticks", json=body).status_code == 422
    body["synthetic"] = False
    response = client.post("/api/v1/oracle/ticks", json=body)
    assert response.status_code == 422
    assert "permissioned, independently reviewed" in response.json()["detail"]


def test_thin_and_mixed():
    b = trades()
    b["trades"].pop()
    with pytest.raises(HTTPException):
        settle(Window(**b))
    b = trades()
    b["trades"][0]["family"] = "resale_ltv"
    with pytest.raises(HTTPException):
        settle(Window(**b))
