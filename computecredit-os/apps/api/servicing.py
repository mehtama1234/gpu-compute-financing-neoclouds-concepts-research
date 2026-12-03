"""Reconcile frozen authorizations and subsequent principal movements."""

from hashlib import sha256
from typing import Annotated, Literal
from fastapi import HTTPException
from pydantic import Field
from sqlalchemy import literal, select, union_all
from .db import DrawAuthorization, ServicingEvent
from .draws import canonical
from .schema import RequestModel


class Posting(RequestModel):
    rack: str = Field(min_length=1, max_length=100)
    action: Literal["book", "release", "repay"]
    amount_cents: Annotated[int, Field(strict=True, gt=0, le=9_000_000_000_000_000)]
    reference: str = Field(min_length=1, max_length=160)
    version: str = Field(pattern="^[a-f0-9]{64}$")


def redraw_policy(opening):
    return opening.get("redraw_policy", "non_revolving")


async def ledger(s, deal_id, base):
    # One database snapshot across both inputs, including during an officer's refresh.
    rows = (
        await s.execute(
            union_all(
                select(
                    literal("authorization"),
                    DrawAuthorization.id,
                    DrawAuthorization.data,
                ).where(DrawAuthorization.deal_id == deal_id),
                select(
                    literal("posting"), ServicingEvent.review_id, ServicingEvent.data
                ).where(ServicingEvent.deal_id == deal_id),
            )
        )
    ).all()
    positions = {}
    reviews = []
    events = []
    for kind, review, data in rows:
        if kind == "posting":
            events.append(data)
            continue
        reviews.append(review)
        for line in data["racks"]:
            if line["approved_cents"]:
                positions[(review, line["rack"])] = dict(
                    rack=line["rack"],
                    reserved_cents=line["approved_cents"],
                    outstanding_cents=0,
                    repaid_cents=0,
                )
    events.sort(key=lambda event: event["sequence"])
    for event in events:
        positions[(event["review_id"], event["rack"])] = event["rack_after"]
    reserved = sum(p["reserved_cents"] for p in positions.values())
    booked = sum(p["outstanding_cents"] for p in positions.values())
    retired = (
        sum(p["repaid_cents"] for p in positions.values())
        if redraw_policy(base) == "non_revolving"
        else 0
    )
    available = (
        base["commitment_cents"]
        - base["external_reserved_cents"]
        - base["outstanding_cents"]
        - reserved
        - booked
        - retired
    )
    balances = dict(
        available_cents=available,
        ledger_reserved_cents=reserved,
        ledger_outstanding_cents=booked,
        retired_cents=retired,
        total_outstanding_cents=base["outstanding_cents"] + booked,
        total_reserved_cents=base["external_reserved_cents"] + reserved,
    )
    version = sha256(canonical([deal_id, sorted(reviews), len(events)])).hexdigest()
    return positions, events, balances, version


def movement(body, rack, facility, policy):
    amount = body.amount_cents
    bucket = "outstanding_cents" if body.action == "repay" else "reserved_cents"
    if amount > rack[bucket]:
        raise HTTPException(
            409, "Amount exceeds the current rack balance for this action."
        )
    rack_after = rack.copy()
    facility_after = facility.copy()
    rack_after[bucket] -= amount
    if body.action == "repay":
        facility_after["ledger_outstanding_cents"] -= amount
        facility_after["total_outstanding_cents"] -= amount
        rack_after["repaid_cents"] += amount
        if policy == "non_revolving":
            facility_after["retired_cents"] += amount
        else:
            facility_after["available_cents"] += amount
    else:
        facility_after["total_reserved_cents"] -= amount
        facility_after["ledger_reserved_cents"] -= amount
        if body.action == "book":
            rack_after["outstanding_cents"] += amount
            facility_after["ledger_outstanding_cents"] += amount
            facility_after["total_outstanding_cents"] += amount
        else:
            facility_after["available_cents"] += amount
    return rack_after, facility_after
