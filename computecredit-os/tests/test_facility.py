from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import pytest


def facility(client):
    r = client.post(
        "/api/v1/deals",
        json=dict(
            name="Capacity test",
            principal=1000,
            annual_revenue=1000,
            tenor_months=12,
            rate=0.1,
        ),
    )
    assert r.status_code == 201
    return "/api/v1/deals/" + r.json()["id"]


def opening():
    return dict(
        as_of="2020-01-01",
        commitment_cents=10000,
        outstanding_cents=2000,
        external_reserved_cents=1000,
        encumbered_racks=["PRIOR"],
        source="Opening ledger p. 4",
    )


def draw(client, base, ref, racks):
    for rack, amount in racks:
        for kind, fact in [
            ("signed_order", "2020-03-01"),
            ("shipment", "2020-01-02"),
            ("site_schedule", "2020-02-15"),
        ]:
            body = dict(
                kind=kind,
                rack=rack,
                order="ORDER",
                fact_date=fact,
                issued_on="2020-01-02",
                available_on="2020-01-02",
                text="fact " + fact,
                excerpt=fact,
                title=kind,
                issuer="Issuer",
            )
            if kind == "signed_order":
                body["milestone"] = "shipment"
            assert client.post(base + "/draw-evidence", json=body).status_code == 201
    r = client.post(
        base + "/draws",
        json=dict(
            reference=ref,
            as_of="2020-02-01",
            racks=[dict(rack=k, order="ORDER", requested_cents=v) for k, v in racks],
        ),
    )
    assert r.status_code == 201
    return base + "/draws/" + r.json()["id"] + "/authorization"


def instruction(p, hold=False):
    return dict(
        preview_hash=p["preview_hash"],
        hold_all=hold,
        rationale="Verified source and opening ledger.",
    )


def test_opening_allocation_retries_and_history(client):
    base = facility(client)
    url = draw(client, base, "One", [("prior", 100), ("BIG", 7100), ("FIT", 7000)])
    assert client.get(url).json()["status"] == "unconfigured"
    assert (
        client.post(
            base + "/facility-opening", json=dict(opening(), outstanding_cents=12000)
        ).status_code
        == 422
    )
    assert client.post(base + "/facility-opening", json=opening()).status_code == 201
    assert (
        client.post(
            base + "/facility-opening", json=dict(opening(), commitment_cents=9999)
        ).status_code
        == 409
    )
    p = client.get(url).json()
    assert [l["approved_cents"] for l in p["racks"]] == [0, 0, 7000]
    cmd = instruction(p)
    record = client.post(url, json=cmd).json()
    assert (
        record["approved_cents"],
        record["held_cents"],
        record["available_after_cents"],
    ) == (7000, 7200, 0)
    assert client.post(url, json=cmd).json() == record == client.get(url).json()
    assert client.post(url, json=dict(cmd, hold_all=True)).status_code == 409
    later = draw(client, base, "Two", [("fit", 7000)])
    current = client.get(later).json()
    assert "already encumbered" in current["racks"][0]["reason"]
    assert current["prior_reserved_cents"] == 7000
    assert client.get(url).json() == record
    assert client.get(url.replace(base, facility(client))).status_code == 404


@pytest.mark.parametrize("same_review", [False, True])
def test_simultaneous_officers_cannot_double_reserve(client, same_review):
    base = facility(client)
    client.post(base + "/facility-opening", json=opening()).raise_for_status()
    a = draw(client, base, "A", [("A", 5000)])
    b = a if same_review else draw(client, base, "B", [("B", 5000)])
    barrier = Barrier(2)

    def submit(item):
        url, cmd = item
        barrier.wait(timeout=10)
        return client.post(url, json=cmd)

    cmds = [(url, instruction(client.get(url).json())) for url in (a, b)]
    with ThreadPoolExecutor(2) as pool:
        responses = list(pool.map(submit, cmds))
    assert sorted(r.status_code for r in responses) == (
        [200, 200] if same_review else [200, 409]
    )
    current = client.get(draw(client, base, "C", [("C", 1500)])).json()
    assert current["available_before_cents"] == 2000
    assert current["approved_cents"] == 1500
    if not same_review:
        loser = next(
            url for (url, _), r in zip(cmds, responses) if r.status_code == 409
        )
        assert client.get(loser).json()["approved_cents"] == 0


def test_officer_hold_preserves_capacity(client):
    base = facility(client)
    client.post(base + "/facility-opening", json=opening()).raise_for_status()
    url = draw(client, base, "Hold", [("H", 5701)])
    p = client.get(url).json()
    decision = client.post(url, json=instruction(p, True)).json()
    assert decision["held_cents"] == 5701 and decision["approved_cents"] == 0
    assert decision["available_after_cents"] == 7000
    assert decision["racks"][0]["reason"].startswith("Officer hold")
    retry = client.get(draw(client, base, "Retry", [("H", 5701)])).json()
    assert retry["approved_cents"] == 5701
