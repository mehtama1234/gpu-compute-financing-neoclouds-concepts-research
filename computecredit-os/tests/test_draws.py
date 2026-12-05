import hashlib
import json
import subprocess
import sys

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


def test_independent_replay_compares_decision_source_citations(client, tmp_path):
    deals = client.get("/api/v1/deals").json()
    aster = next(deal for deal in deals if "Aster" in deal["name"])
    base = f"/api/v1/deals/{aster['id']}"
    summary = next(
        item
        for item in client.get(base + "/draws").json()
        if item.get("prepared_by") == "demo fixture"
    )
    original = client.get(base + f"/draws/{summary['id']}").json()
    expected_citations = {
        rack["rack"]: {
            evidence_id
            for check in rack["checks"]
            for evidence_id in check["evidence_ids"]
        }
        for rack in original["racks"]
    }
    target_rack = next(
        rack for rack, citations in expected_citations.items() if len(citations) > 1
    )
    replay_racks = []
    for rack in original["racks"]:
        citations = sorted(expected_citations[rack["rack"]])
        if rack["rack"] == target_rack:
            citations = citations[1:]
        replay_racks.append(
            {
                "rack": rack["rack"],
                "call": rack["call"],
                "rationale": f"The dated synthetic sources support {rack['call']} for {rack['rack']}.",
                "required_actions": sorted(
                    check["name"] for check in rack["checks"] if not check["passed"]
                ),
                "cited_evidence_ids": citations,
            }
        )

    response = client.post(
        base + f"/draws/{summary['id']}/independent-review",
        json={
            "racks": replay_racks,
            "fund_cents": original["fund_cents"],
            "hold_cents": original["hold_cents"],
        },
    )

    assert response.status_code == 201, response.text
    replay = response.json()
    assert replay["comparison_version"] == 3
    assert replay["matches_original"] is False
    assert replay["differences"] == [
        {"rack": target_rack, "field": "cited_evidence_ids"}
    ]
    assert replay["racks"][0]["rationale"].startswith("The dated synthetic sources")

    sealed = client.post(base + "/facility-files", json={})
    assert sealed.status_code == 201, sealed.text
    artifact = client.get(
        base + f"/facility-files/{sealed.json()['id']}"
    ).json()
    artifact_path = tmp_path / "citation-replay-facility.json"
    artifact_path.write_text(json.dumps(artifact), encoding="utf-8")
    command = [sys.executable, "-m", "packages.reviewer.verify", str(artifact_path)]
    verified = subprocess.run(command, capture_output=True, text=True)
    assert verified.returncode == 0, verified.stderr
    assert json.loads(verified.stdout)["independent_replays"] >= 1

    from packages.reviewer.verify import verify_independent_replays

    sealed_draw = next(
        draw
        for draw in artifact["record"]["draws"]
        if draw["id"] == summary["id"]
    )
    verify_independent_replays(sealed_draw)
    tampered = json.loads(json.dumps(artifact))
    tampered_draw = next(
        draw
        for draw in tampered["record"]["draws"]
        if draw["id"] == summary["id"]
    )
    sealed_replay = next(
        item
        for item in tampered_draw.get("independent_replays", [])
        if item["id"] == replay["id"]
    )
    sealed_replay["data"]["differences"] = []
    sealed_replay["data"]["matches_original"] = True
    with pytest.raises(ValueError, match="Independent replay comparison outcome differs"):
        verify_independent_replays(tampered_draw)
    rationale_tampered_draw = json.loads(json.dumps(sealed_draw))
    rationale_tampered_draw["independent_replays"][0]["data"]["racks"][0][
        "rationale"
    ] = "   "
    with pytest.raises(ValueError, match="rationale is missing or invalid"):
        verify_independent_replays(rationale_tampered_draw)


def test_preparer_rationale_is_revealed_after_blind_replay_and_sealed(client):
    from packages.reviewer.verify import verify_independent_replays

    deals = client.get("/api/v1/deals").json()
    deal = next(item for item in deals if "Aster" in item["name"])
    base = f"/api/v1/deals/{deal['id']}"
    rationale = "The rack remains on hold because no dated support is recorded."
    prepared = client.post(
        base + "/draws",
        json={
            "reference": "Rationale seal regression",
            "as_of": "2020-11-20",
            "racks": [
                {
                    "rack": "RATIONALE-01",
                    "order": "ORDER-01",
                    "requested_cents": 100,
                    "rationale": rationale,
                }
            ],
        },
    )
    assert prepared.status_code == 201, prepared.text
    packet = prepared.json()
    assert packet["racks"][0]["preparer_rationale"] == rationale

    replay = client.post(
        base + f"/draws/{packet['id']}/independent-review",
        json={
            "racks": [
                {
                    "rack": "RATIONALE-01",
                    "call": "HOLD",
                    "rationale": "No qualifying evidence supports release.",
                    "required_actions": sorted(
                        check["name"]
                        for check in packet["racks"][0]["checks"]
                        if not check["passed"]
                    ),
                    "cited_evidence_ids": [],
                }
            ],
            "fund_cents": 0,
            "hold_cents": 100,
        },
    )
    assert replay.status_code == 201, replay.text
    assert replay.json()["preparer_rationales"] == {"RATIONALE-01": rationale}

    sealed = client.post(base + "/facility-files", json={})
    assert sealed.status_code == 201, sealed.text
    artifact = client.get(base + f"/facility-files/{sealed.json()['id']}").json()
    sealed_draw = next(
        draw
        for draw in artifact["record"]["draws"]
        if draw["id"] == packet["id"]
    )
    verify_independent_replays(sealed_draw)

    altered = json.loads(json.dumps(sealed_draw))
    altered["independent_replays"][0]["data"]["preparer_rationales"][
        "RATIONALE-01"
    ] = "Substituted after review."
    with pytest.raises(
        ValueError, match="Independent replay preparer rationale link differs"
    ):
        verify_independent_replays(altered)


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
