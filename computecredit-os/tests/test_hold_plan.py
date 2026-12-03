from datetime import datetime, timezone, timedelta
from copy import deepcopy
from hashlib import sha256
from test_facility import facility, instruction
import pytest


def document(client, base, rack, kind, reference, fact, day, text):
    body = dict(
        rack=rack,
        order="OR-62",
        kind=kind,
        title=reference,
        issuer="Meridian "
        + ("customer" if kind.startswith("signed") else "operations"),
        issued_on=str(day),
        available_on=str(day),
        fact_date=str(fact),
        text=text,
        excerpt=text,
    )
    if kind == "signed_order":
        body["milestone"] = "shipment"
    response = client.post(base + "/draw-evidence", json=body)
    response.raise_for_status()
    return response.json()


def seed_holds(client):
    day = datetime.now(timezone.utc).date()
    base = facility(client)
    client.post(
        base + "/facility-opening",
        json=dict(
            as_of=str(day),
            redraw_policy="revolving",
            commitment_cents=100_000_000,
            outstanding_cents=0,
            external_reserved_cents=0,
            encumbered_racks=["Q-29"],
            source="Meridian opening statement ML-04, restricted serial Q-29 only",
        ),
    ).raise_for_status()
    for rack, days in [("Q-17", 1), ("Q-29", 6)]:
        document(
            client,
            base,
            rack,
            "signed_order",
            "CO-" + rack,
            day + timedelta(days=days),
            day,
            "Executed cutoff "
            + str(day + timedelta(days=days))
            + "; shipment milestone.",
        )
        document(
            client,
            base,
            rack,
            "shipment",
            "POD-" + rack,
            day,
            day,
            "Shipment confirmed " + str(day),
        )
        document(
            client,
            base,
            rack,
            "site_schedule",
            "SITE-" + rack,
            day + timedelta(days=4),
            day,
            "Ready for service on " + str(day + timedelta(days=4)),
        )
    parent = client.post(
        base + "/draws",
        json=dict(
            reference="Meridian tranche 62",
            as_of=str(day),
            racks=[
                dict(rack="Q-17", order="OR-62", requested_cents=75_000_000),
                dict(rack="Q-29", order="OR-62", requested_cents=40_000_000),
            ],
        ),
    ).json()
    route = base + "/draws/" + parent["id"]
    auth = client.get(route + "/authorization").json()
    assert auth["held_cents"] == 115_000_000
    client.post(route + "/authorization", json=instruction(auth)).raise_for_status()
    return base, route, day


def plan_input(deadline):
    return dict(
        deadline=deadline.isoformat(),
        assignments=[
            dict(
                rack="Q-17",
                owner="Kai",
                condition="Obtain executed extension covering forecast.",
            ),
            dict(
                rack="Q-29",
                owner="Ren",
                condition="Obtain secured party release and confirm whole-rack capacity.",
            ),
        ],
    )


def test_deadline_resolution(client, monkeypatch):
    from packages.reviewer.verify import verify
    from apps.api.draws import canonical
    from apps.api import facility as facility_api, holds, draws, facility_file

    base, route, day = seed_holds(client)
    deadline = datetime.now(timezone.utc) + timedelta(minutes=30)
    plan = plan_input(deadline)
    assert (
        client.post(
            route + "/hold-plan", json=dict(plan, assignments=plan["assignments"][:1])
        ).status_code
        == 422
    )
    client.post(route + "/hold-plan", json=plan).raise_for_status()
    client.post(route + "/hold-plan", json=plan).raise_for_status()
    assert (
        client.post(
            route + "/hold-plan", json=plan_input(deadline + timedelta(hours=1))
        ).status_code
        == 409
    )
    amend = document(
        client,
        base,
        "Q-17",
        "signed_extension",
        "AM-17",
        day + timedelta(days=8),
        day,
        "Both parties executed an extension through " + str(day + timedelta(days=8)),
    )
    stale = client.post(route + "/redecision", json={}).json()
    child = base + "/draws/" + stale["id"]
    before = client.get(child + "/authorization").json()
    release = dict(
        rack="Q-29",
        issuer="Meridian secured party",
        reference="REL-29",
        text="Release the ML-04 restriction on Q-29. No principal or cash movement.",
    )
    client.post(route + "/opening-release", json=release).raise_for_status()
    client.post(route + "/opening-release", json=release).raise_for_status()
    assert (
        client.post(
            route + "/opening-release", json=dict(release, text="another instruction")
        ).status_code
        == 409
    )
    assert (
        client.post(child + "/authorization", json=instruction(before)).status_code
        == 409
    )
    preview = client.get(child + "/authorization").json()
    assert preview["racks"][1]["blockers"] == ["Insufficient whole-rack capacity"]
    monkeypatch.setattr(
        facility_api, "utc", lambda: deadline + timedelta(microseconds=1)
    )
    expired = client.post(child + "/authorization", json=instruction(preview))
    assert expired.status_code == 409 and "deadline" in expired.json()["detail"]
    monkeypatch.undo()
    auth = client.post(child + "/authorization", json=instruction(preview)).json()
    assert (
        auth["approved_cents"],
        auth["held_cents"],
        auth["available_after_cents"],
    ) == (75_000_000, 40_000_000, 25_000_000)
    state = client.get(child + "/servicing").json()
    post = dict(
        version=state["version"],
        rack="Q-17",
        action="book",
        amount_cents=75_000_000,
        reference="BOOK-17",
    )
    monkeypatch.setattr(facility_api, "utc", lambda: deadline + timedelta(seconds=1))
    assert client.post(child + "/servicing", json=post).status_code == 409
    monkeypatch.undo()
    receipt = client.post(child + "/servicing", json=post).json()
    assert (
        receipt["facility_after"]["available_cents"]
        == receipt["facility_before"]["available_cents"]
        == 25_000_000
    )
    monkeypatch.setattr(holds, "utc", lambda: deadline + timedelta(seconds=1))
    at_deadline = client.get(route + "/hold-outcome").json()
    assert at_deadline["closed"] and (
        at_deadline["booked_cents"],
        at_deadline["held_cents"],
        at_deadline["available_cents"],
    ) == (75_000_000, 40_000_000, 25_000_000)
    next_day = deadline + timedelta(days=1)
    for module in (draws, holds, facility_api, facility_file):
        monkeypatch.setattr(module, "utc", lambda: next_day)
    late = document(
        client,
        base,
        "Q-29",
        "borrower_schedule_free",
        "INV-29-LATE",
        next_day.date(),
        next_day.date(),
        "Borrower reports Q-29 is free.",
    )
    revised = client.post(route + "/redecision", json={}).json()
    assert (
        late["id"] in revised["evidence_ids"]
        and late["id"] not in client.get(child).json()["evidence_ids"]
    )
    assert amend["id"] in stale["evidence_ids"]
    monkeypatch.setattr(facility_api, "utc", lambda: deadline + timedelta(seconds=1))
    other = base + "/draws/" + revised["id"] + "/authorization"
    assert (
        client.post(other, json=instruction(client.get(other).json())).status_code
        == 409
    )
    monkeypatch.setattr(facility_api, "utc", lambda: next_day)
    repay = dict(
        post,
        version=client.get(child + "/servicing").json()["version"],
        action="repay",
        amount_cents=10_000_000,
        reference="NEXT-DAY-REPAY",
    )
    assert (
        client.post(child + "/servicing", json=repay).json()["facility_after"][
            "available_cents"
        ]
        == 35_000_000
    )
    assert client.get(route + "/hold-outcome").json() == at_deadline
    files = base + "/facility-files"
    snapshot = client.get(files + "/" + client.post(files, json={}).json()["id"]).json()
    assert verify(snapshot)["available_cents"] == 35_000_000
    altered = deepcopy(snapshot)
    altered["record"]["opening_releases"][0]["text"] = "Wrong serial."
    altered["sha256"] = sha256(canonical(altered["record"])).hexdigest()
    with pytest.raises(ValueError, match="release evidence"):
        verify(altered)
