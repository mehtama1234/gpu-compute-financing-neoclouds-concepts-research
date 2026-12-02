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
    client.post(base+"/ingest-documents", data={"kind":"offtake"}, files={"file":("order.txt",raw,"text/plain")}).raise_for_status()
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
    assert source["digest"] == sha256(raw).hexdigest() and source["text_sha256"] != source["digest"]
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
