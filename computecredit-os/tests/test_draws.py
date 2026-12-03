import hashlib

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from pydantic import ValidationError

from packages.draw_policy.review import DrawRequest, EvidenceInput, evaluate


def test_saved_draw_and_executed_amendment(client):
    deals = client.get("/api/v1/deals").json()
    aster = next(d for d in deals if "Aster" in d["name"])
    base = "/api/v1/deals/" + aster["id"]
    summary = client.get(base + "/draws").json()[0]
    path = base + "/draws/" + summary["id"]
    original = client.get(path).json()
    assert [original[k] for k in ("requested_cents", "fund_cents", "hold_cents")] == [
        200_000_000,
        125_000_000,
        75_000_000,
    ]
    assert [r["call"] for r in original["racks"]] == ["FUND", "HOLD"]
    (conflict,) = original["racks"][1]["conflicts"]
    assert conflict["rule"] == "executed_cutoff_governs"
    assert [s["claim"] for s in conflict["competing"]] == ["2026-12-15"]
    assert conflict["governing"][0]["claim"].startswith("2026-11-30")
    assert conflict["governing"][0]["id"] != conflict["competing"][0]["id"]
    sources = {s["id"]: s for s in original["evidence"]}
    for rack in original["racks"]:
        for check in rack["checks"]:
            for sid in check["evidence_ids"]:
                doc = sources[sid]
                assert (doc["rack"], doc["order"]) == (rack["rack"], rack["order"])
                start, end = doc["span"]
                assert doc["text"][start:end] == doc["excerpt"]
                assert (
                    hashlib.sha256(doc["text"].encode()).hexdigest()
                    == doc["source_sha256"]
                )
    other = next(d for d in deals if d["id"] != aster["id"])
    assert (
        client.get(f"/api/v1/deals/{other['id']}/draws/{original['id']}").status_code
        == 404
    )
    # Use historical dates so this test is reproducible on any CI clock.
    req = {
        "reference": "Historical replay",
        "as_of": "2020-11-20",
        "racks": [
            {k: r[k] for k in ("rack", "order", "requested_cents")}
            for r in original["racks"]
        ],
    }
    for s in original["evidence"]:
        body = {k: s[k] for k in EvidenceInput.model_fields}
        for k in ("issued_on", "available_on", "fact_date", "text", "excerpt"):
            body[k] = body[k].replace("2026", "2020")
        assert client.post(base + "/draw-evidence", json=body).status_code == 201

    def review():
        response = client.post(base + "/draws", json=req)
        assert response.status_code == 201, response.text
        return response.json()

    before = review()
    assert before["hold_cents"] == 75_000_000
    amendment = dict(
        rack="A-02",
        order="AST-17",
        kind="signed_extension",
        title="Executed amendment",
        issuer="Customer and SPV",
        issued_on="2020-11-20",
        available_on="2020-11-21",
        fact_date="2020-12-15",
        text="Revised cutoff is 15 December.",
        excerpt="15 December",
    )
    assert client.post(base + "/draw-evidence", json=amendment).status_code == 201
    assert review()["id"] == before["id"]
    req["as_of"] = "2020-11-21"
    after = review()
    assert (after["fund_cents"], after["hold_cents"]) == (200_000_000, 0)
    assert review()["id"] == after["id"]
    assert client.get(base + "/draws/" + before["id"]).json() == before
    assert client.get(path).json() == original
    req["racks"][1]["order"] = "OTHER"
    missing = review()
    assert missing["hold_cents"] == 75_000_000
    assert not any(d["rack"] == "A-02" for d in missing["evidence"])


def test_policy_boundaries():
    line = {"rack": "R", "order": "O", "requested_cents": 37}
    req = DrawRequest(reference="X", as_of="2020-04-05", racks=[line])

    def source(kind, fact, milestone=None):
        return dict(
            id=kind + fact,
            kind=kind,
            rack="R",
            order="O",
            issued_on="2020-04-04",
            available_on="2020-04-04",
            fact_date=fact,
            milestone=milestone,
        )

    docs = [
        source("signed_order", "2020-04-07", "acceptance"),
        source("shipment", "2020-04-01"),
        source("site_schedule", "2020-04-06"),
    ]
    assert evaluate(req, docs)["hold_cents"] == 37
    accepted = source("acceptance", "2020-04-03")
    assert evaluate(req, docs + [accepted])["fund_cents"] == 37
    superseded = source("site_schedule", "2020-05-01")
    informal = [source("extension_email", day) for day in ("2020-05-01", "2020-06-01")]
    assert evaluate(req, docs + [accepted, superseded, *informal])["fund_cents"] == 37
    assert (
        evaluate(req, docs + [accepted, source("acceptance", "2020-04-02")])[
            "hold_cents"
        ]
        == 37
    )
    conflicting = evaluate(req, docs + [accepted, source("acceptance", "2020-04-02")])[
        "racks"
    ][0]["conflicts"]
    tie = next(c for c in conflicting if c["rule"] == "same_issue_unresolved")
    assert not tie["governing"] and len(tie["competing"]) == 2
    older = dict(superseded, issued_on="2020-04-01")
    newer = evaluate(req, docs + [older])["racks"][0]["conflicts"][0]
    assert (
        newer["rule"] == "latest_issue_governs"
        and newer["competing"][0]["id"] == older["id"]
    )
    actual = evaluate(req, docs + [older, accepted])["racks"][0]["conflicts"][0]
    assert (
        actual["rule"] == "actual_acceptance_governs" and len(actual["competing"]) == 2
    )
    docs[0]["milestone"] = "shipment"
    docs[2]["fact_date"] = "2020-04-04"
    assert evaluate(req, docs)["hold_cents"] == 37
    for bad in (0, -1, 1.2, "10", True):
        with pytest.raises(ValidationError):
            DrawRequest(
                reference="X", as_of=req.as_of, racks=[dict(line, requested_cents=bad)]
            )
    with pytest.raises(ValidationError):
        DrawRequest(reference="X", as_of=req.as_of, racks=[line, dict(line, rack="r")])


@pytest.mark.parametrize("table", ["draw_reviews", "draw_evidence"])
def test_persisted_draw_records_reject_mutation(client, table):
    from apps.api.db import engine

    async def attempt(statement):
        async with engine.begin() as conn:
            await conn.execute(text(statement))

    for statement in [f"UPDATE {table} SET id = id", f"DELETE FROM {table}"]:
        with pytest.raises(DBAPIError):
            client.portal.call(attempt, statement)


def test_source_preserves_verbatim_whitespace():
    body = dict(
        rack="R",
        order="O",
        kind="shipment",
        title="Receipt",
        issuer="OEM",
        issued_on="2020-04-01",
        available_on="2020-04-01",
        fact_date="2020-04-01",
        text="  🚚 dispatch\n  shipped  \n",
        excerpt="  shipped  ",
    )
    doc = EvidenceInput(**body)
    assert doc.text == body["text"] and doc.excerpt == body["excerpt"]
    with pytest.raises(ValidationError):
        EvidenceInput(**dict(body, excerpt="missing passage"))
