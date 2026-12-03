from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
import pytest
from test_facility import reserved_draw, post_command, facility
from apps.api.draws import canonical
from packages.reviewer.verify import verify


def statement(ref, csv):
    day = datetime.now(timezone.utc).date().isoformat()
    return dict(
        reference=ref,
        period_start=day,
        period_end=day,
        csv_text="reference,rack,action,amount_cents\n" + csv,
    )


def test_facility_file_reconciles_and_escalates(client):
    base, _, url, _ = reserved_draw(client)
    raw = b"\xef\xbb\xbfCustomer pays monthly."
    client.post(
        base + "/ingest-documents",
        data={"kind": "offtake"},
        files={"file": ("order.txt", raw, "text/plain")},
    ).raise_for_status()
    for action, amount, ref in [
        ("book", 4000, "advance"),
        ("release", 2000, "release"),
        ("repay", 500, "repay"),
    ]:
        client.post(
            url, json=post_command(client, url, action, amount, ref)
        ).raise_for_status()
    doc = statement(
        "April extract",
        "advance,R,book,4000\nrepay,R,repay,499\nexternal,S,release,100\n",
    )
    endpoint = base + "/statements"
    saved = client.post(endpoint, json=doc)
    assert saved.status_code == 201, saved.text
    sid = saved.json()["id"]
    assert client.post(endpoint, json=doc).json()["id"] == sid
    assert (
        client.post(
            endpoint, json=dict(doc, csv_text=doc["csv_text"] + "a,B,release,3\n")
        ).status_code
        == 409
    )
    lines = client.get(endpoint).json()[0]["lines"]
    assert [(r["reference"], r["status"], r["affected_cents"]) for r in lines] == [
        ("advance", "matched", 0),
        ("external", "missing_ledger", 100),
        ("release", "missing_statement", 2000),
        ("repay", "amount_mismatch", 1),
    ]
    disp = endpoint + "/" + sid + "/disposition"
    body = dict(
        line_reference="repay",
        outcome="escalated",
        trigger="offtaker_default",
        evidence="Confirmed default notice ref C7",
        rationale="Officer confirmed the trigger independently.",
    )
    assert (
        client.post(disp, json=dict(body, line_reference="advance")).status_code == 422
    )
    result = client.post(disp, json=body)
    assert result.status_code == 200, result.text
    cid = result.json()["case_id"]
    assert (
        client.get("/api/v1/recovery/" + cid).json()["statement_exception"][
            "affected_cents"
        ]
        == 1
    )
    assert client.post(disp, json=body).json() == result.json()
    assert client.post(disp, json=dict(body, evidence="different")).status_code == 409
    for line in ("external", "release"):
        client.post(
            disp,
            json=dict(
                line_reference=line,
                outcome="explained",
                evidence="Servicer confirmation B",
                rationale="Documented timing difference",
            ),
        ).raise_for_status()
    radar = client.get("/api/v1/radar/" + base.split("/")[-1] + "/alerts").json()
    assert (
        next(
            x["status"]
            for x in radar["signals"]
            if x["name"] == "Servicing statement exceptions"
        )
        == "BLOCKER"
    )
    files = base + "/facility-files"
    saved = client.post(files, json={})
    assert saved.status_code == 201, saved.text
    path = files + "/" + saved.json()["id"]
    packet = client.get(path).json()
    source = packet["record"]["underwriting"][0]
    assert (
        source["digest"] == sha256(raw).hexdigest()
        and source["text_sha256"] != source["digest"]
    )
    assert verify(packet)["available_cents"] == 3500
    other = facility(client)
    assert client.get(path.replace(base, other)).status_code == 404
    assert client.post(disp.replace(base, other), json=body).status_code == 404
    client.post(
        url, json=post_command(client, url, "repay", 100, "later")
    ).raise_for_status()
    assert client.get(path).json() == packet
    new = client.post(files, json={}).json()
    assert verify(client.get(files + "/" + new["id"]).json())["available_cents"] == 3600
    modified = deepcopy(packet)
    modified["record"]["balances"]["available_cents"] += 1
    with pytest.raises(ValueError, match="digest"):
        verify(modified)
    modified["sha256"] = sha256(canonical(modified["record"])).hexdigest()
    with pytest.raises(ValueError, match="balance"):
        verify(modified)


@pytest.mark.parametrize(
    "rows",
    [
        "x,R,book,1\nx,R,book,1",
        "x,R,book,1.50",
        "x,R,unknown,3",
        "x,,repay,4",
        "x,R,repay,-2",
        "x,R,book,1,extra",
    ],
)
def test_reject_bad_csv(client, rows):
    base = facility(client)
    assert (
        client.post(base + "/statements", json=statement("invalid", rows)).status_code
        == 422
    )
    assert client.get(base + "/statements").json() == []


def test_wrong_action_and_empty_period(client):
    base, _, url, _ = reserved_draw(client)
    client.post(
        url, json=post_command(client, url, "book", 99, "one")
    ).raise_for_status()
    d = statement("wrong type", "one,R,release,99\n")
    client.post(base + "/statements", json=d).raise_for_status()
    line = client.get(base + "/statements").json()[0]["lines"][0]
    assert line["status"] == "classification_mismatch" and line["affected_cents"] == 99
    d = dict(
        statement("closed period", ""),
        period_start="2001-01-01",
        period_end="2001-01-01",
    )
    client.post(base + "/statements", json=d).raise_for_status()
    assert client.get(base + "/statements").json()[0]["lines"] == []


@pytest.mark.parametrize("origin", ["opening", "reservation"])
def test_replay_mica_encumbrance_conflict(client, origin):
    from test_facility import draw, opening, instruction

    base = facility(client)
    op = opening()
    op["encumbered_racks"] = ["M1"] if origin == "opening" else []
    client.post(base + "/facility-opening", json=op).raise_for_status()
    if origin == "reservation":
        prior = draw(client, base, "Prior", [("M1", 5000)])
        client.post(
            prior, json=instruction(client.get(prior).json())
        ).raise_for_status()
    claim = client.post(
        base + "/draw-evidence",
        json=dict(
            kind="borrower_schedule_free",
            rack="M1",
            order="ORDER",
            fact_date="2020-01-15",
            issued_on="2020-01-15",
            available_on="2020-01-15",
            title="Borrower inventory",
            issuer="Borrower",
            text="Row M1: unencumbered",
            excerpt="M1: unencumbered",
        ),
    )
    claim.raise_for_status()
    url = draw(client, base, "Mica dispute", [("M1", 8000)])
    preview = client.get(url).json()
    line = preview["racks"][0]
    assert line["held_cents"] == 8000 and line["approved_cents"] == 0
    assert line["blockers"] == [
        "Active encumbrance",
        "Insufficient whole-rack capacity",
    ]
    (conflict,) = line["conflicts"]
    (source,) = conflict["governing"]
    assert source["id"] == (
        "opening/" + base.split("/")[-1]
        if origin == "opening"
        else "authorization/" + prior.split("/")[-2] + "/M1"
    )
    (competing,) = conflict["competing"]
    assert (
        competing["id"] == claim.json()["id"]
        and competing["excerpt"] == "M1: unencumbered"
    )
    client.post(url, json=instruction(preview)).raise_for_status()
    files = base + "/facility-files"
    frozen = client.post(files, json={}).json()["id"]
    packet = client.get(files + "/" + frozen).json()
    verify(packet)
    auth = next(
        a
        for a in packet["record"]["authorizations"]
        if a["review_id"] == url.split("/")[-2]
    )
    auth["racks"][0]["conflicts"][0]["governing"][0]["id"] = "wrong-source"
    packet["sha256"] = sha256(canonical(packet["record"])).hexdigest()
    with pytest.raises(ValueError, match="Authorization source attribution differs"):
        verify(packet)


def test_original_v1_packet_digest_replays():
    import json
    from pathlib import Path

    fixture = Path(__file__).parent / "fixtures" / "legacy-rack-draw-v1.json"
    assert verify(json.loads(fixture.read_text()))["draws"] == 1


@pytest.mark.parametrize("policy,increment", [("revolving", 100), ("non_revolving", 0)])
def test_cash_confirmation_corrects_only_the_difference(client, policy, increment):
    from concurrent.futures import ThreadPoolExecutor

    base, _, ledger, _ = reserved_draw(client, policy)
    for action, amount, ref in [("book", 4000, "advance"), ("repay", 500, "cash")]:
        client.post(
            ledger, json=post_command(client, ledger, action, amount, ref)
        ).raise_for_status()
    available = client.get(ledger).json()["facility"]["available_cents"]
    statements = base + "/statements"
    files = base + "/facility-files"

    def seal():
        return client.get(files + "/" + client.post(files, json={}).json()["id"]).json()

    def compare(name, cash):
        doc = statement(name, f"advance,R,book,4000\ncash,R,repay,{cash}\n")
        return client.post(statements, json=doc).json()["id"]

    def resolve(sid, **overrides):
        body = dict(
            line_reference="cash",
            outcome="corrected",
            evidence="Bank wire 971",
            rationale="Settled cash exceeds posted principal.",
            confirmation_text="Bank confirms 600 cents paid against cash on rack R.",
        )
        return client.post(
            statements + "/" + sid + "/disposition", json={**body, **overrides}
        )

    first = compare("First", 600)
    duplicate = compare("Second import", 600)
    assert resolve(compare("Wrong direction", 499)).status_code == 422
    assert resolve(compare("Exceeds outstanding", 5000)).status_code == 409
    assert len(client.get(ledger).json()["history"]) == 2
    frozen = seal()
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(resolve, [first, duplicate]))
    assert sorted(x.status_code for x in results) == [200, 409]
    winner = [first, duplicate][
        next(i for i, x in enumerate(results) if x.status_code == 200)
    ]
    receipt = resolve(winner).json()
    assert receipt == next(x.json() for x in results if x.status_code == 200)
    assert resolve(winner, evidence="Different wire").status_code == 409
    assert (receipt["available_before_cents"], receipt["available_after_cents"]) == (
        available,
        available + increment,
    )
    events = client.get(ledger).json()["history"]
    assert (
        len(events) == 3
        and events[-1]["amount_cents"] == 100
        and events[-1]["rack_after"]["outstanding_cents"] == 3400
    )
    assert verify(frozen)["available_cents"] == available
    assert client.get(files + "/" + frozen["id"]).json() == frozen
    revised = compare("After posting", 600)
    imported = next(s for s in client.get(statements).json() if s["id"] == revised)
    assert len(imported["lines"]) == 2 and all(
        l["status"] == "matched" for l in imported["lines"]
    )
    packet = seal()
    assert verify(packet)["available_cents"] == available + increment
    rec = next(s for s in packet["record"]["statements"] if s["id"] == winner)
    cash = next(l for l in rec["lines"] if l["reference"] == "cash")
    assert cash["ledger"]["amount_cents"] == 500 and cash["affected_cents"] == 100
    cash["disposition"]["confirmation_text"] = "Another cash receipt"
    packet["sha256"] = sha256(canonical(packet["record"])).hexdigest()
    with pytest.raises(ValueError, match="correction"):
        verify(packet)
