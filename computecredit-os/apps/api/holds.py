"""Officer-owned resolution of a recorded whole-rack hold."""

from datetime import timezone
from hashlib import sha256
from typing import Annotated
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import AwareDatetime, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .db import (
    DrawAuthorization,
    DrawReview,
    FacilityOpening,
    HoldPlan,
    OpeningRelease,
    ServicingEvent,
    db,
    utc,
)
from .draws import canonical, prepare
from .facility import identity, lock_deal, review_context
from .schema import RequestModel
from .security.audit import link_request_resource
from packages.draw_policy.review import DrawRequest

router = APIRouter(prefix="/deals/{deal_id}/draws/{review_id}")
Name = Annotated[str, Field(min_length=1, max_length=100)]
Description = Annotated[str, Field(min_length=1, max_length=2000)]


class Assignment(RequestModel):
    rack: Name
    owner: Name
    condition: Description


class Plan(RequestModel):
    deadline: AwareDatetime
    assignments: list[Assignment] = Field(min_length=1, max_length=100)


class Release(RequestModel):
    rack: Name
    reference: Name
    issuer: Name
    text: Description


async def held_decision(s, deal_id, review_id):
    await review_context(s, deal_id, review_id)
    auth = await s.get(DrawAuthorization, review_id)
    if not auth or not auth.data["held_cents"]:
        raise HTTPException(409, "Record an authorization with held racks first")
    return auth.data


@router.post("/hold-plan", status_code=201)
async def assign(
    deal_id: str,
    review_id: str,
    body: Plan,
    request: Request,
    s: AsyncSession = Depends(db),
):
    await lock_deal(s, deal_id)
    auth = await held_decision(s, deal_id, review_id)
    held = [line["rack"] for line in auth["racks"] if line["held_cents"]]
    rows = {a.rack: a.model_dump() for a in body.assignments}
    if set(held) != rows.keys() or len(rows) != len(body.assignments):
        raise HTTPException(422, "Assign each held rack exactly once")
    stamp = body.deadline.astimezone(timezone.utc)
    predecessor = auth.get("follow_up")
    if predecessor and stamp.isoformat() > predecessor["deadline"]:
        raise HTTPException(
            422, "A follow-up cannot extend the original funding deadline"
        )
    data = dict(
        parent_review_id=review_id,
        deadline=stamp.isoformat(),
        assignments=[rows[r] for r in held],
        officer=identity(request),
    )
    saved = await s.get(HoldPlan, review_id)
    if saved:
        if all(saved.data[k] == v for k, v in data.items()):
            link_request_resource(s, request, action="create_hold_plan", resource_type="hold_plan", resource_id=review_id)
            link_request_resource(s, request, action="create_hold_plan", resource_type="deal", resource_id=deal_id)
            return saved.data
        raise HTTPException(409, "This hold plan has already been fixed")
    recorded_at = utc()
    if stamp <= recorded_at:
        raise HTTPException(422, "Choose a future funding deadline")
    data["recorded_at"] = recorded_at.isoformat()
    s.add(HoldPlan(id=review_id, deal_id=deal_id, data=data))
    link_request_resource(s, request, action="create_hold_plan", resource_type="hold_plan", resource_id=review_id)
    link_request_resource(s, request, action="create_hold_plan", resource_type="deal", resource_id=deal_id)
    return data


@router.get("/hold-plan")
async def get_plan(deal_id: str, review_id: str, s: AsyncSession = Depends(db)):
    await review_context(s, deal_id, review_id)
    plan = await s.get(HoldPlan, review_id)
    return plan.data if plan else None


@router.post("/opening-release", status_code=201)
async def release(
    deal_id: str,
    review_id: str,
    body: Release,
    request: Request,
    s: AsyncSession = Depends(db),
):
    await lock_deal(s, deal_id)
    auth = await held_decision(s, deal_id, review_id)
    opening = await s.get(FacilityOpening, deal_id)
    if body.rack not in [
        r["rack"] for r in auth["racks"] if r["held_cents"]
    ] or body.rack.casefold() not in {
        r.casefold() for r in opening.data["encumbered_racks"]
    }:
        raise HTTPException(422, "Select a held rack listed on the opening statement")
    data = dict(
        **body.model_dump(),
        parent_review_id=review_id,
        officer=identity(request),
        opening_source=opening.data["source"],
    )
    old = await s.scalar(
        select(OpeningRelease).where(
            OpeningRelease.deal_id == deal_id,
            OpeningRelease.rack_key == body.rack.casefold(),
        )
    )
    if old:
        if all(old.data[k] == v for k, v in data.items()):
            link_request_resource(s, request, action="release_opening_encumbrance", resource_type="opening_release", resource_id=f"{deal_id}:{body.rack.casefold()}")
            link_request_resource(s, request, action="release_opening_encumbrance", resource_type="deal", resource_id=deal_id)
            return old.data
        raise HTTPException(409, "This opening encumbrance already has a release")
    data.update(
        recorded_at=utc().isoformat(),
        source_sha256=sha256(body.text.encode()).hexdigest(),
    )
    s.add(OpeningRelease(deal_id=deal_id, rack_key=body.rack.casefold(), data=data))
    link_request_resource(s, request, action="release_opening_encumbrance", resource_type="opening_release", resource_id=f"{deal_id}:{body.rack.casefold()}")
    link_request_resource(s, request, action="release_opening_encumbrance", resource_type="deal", resource_id=deal_id)
    return data


@router.post("/redecision", status_code=201)
async def reconsider(
    deal_id: str, review_id: str, request: Request, s: AsyncSession = Depends(db)
):
    await lock_deal(s, deal_id)
    auth = await held_decision(s, deal_id, review_id)
    plan = await s.get(HoldPlan, review_id)
    if not plan:
        raise HTTPException(
            409, "Set owners, conditions and deadline before redecision"
        )
    parent = await s.get(DrawReview, review_id)
    request_data = DrawRequest(
        reference=parent.data["reference"],
        as_of=utc().date(),
        deadline_at=plan.data["deadline"],
        racks=[
            {k: r[k] for k in ("rack", "order", "requested_cents")}
            for r in auth["racks"]
            if r["held_cents"]
        ],
    )
    saved = await prepare(
        s,
        deal_id,
        request_data,
        identity(request),
        dict(
            parent_review_id=review_id,
            deadline=plan.data["deadline"],
            plan_sha256=sha256(canonical(plan.data)).hexdigest(),
        ),
    )
    link_request_resource(s, request, action="redecide_draw", resource_type="draw_review", resource_id=saved["id"])
    link_request_resource(s, request, action="redecide_draw", resource_type="deal", resource_id=deal_id)
    return saved


@router.get("/hold-outcome")
async def outcome(deal_id: str, review_id: str, s: AsyncSession = Depends(db)):
    original = await held_decision(s, deal_id, review_id)
    plan = await s.get(HoldPlan, review_id)
    if not plan:
        raise HTTPException(404, "Hold plan not found")
    now = utc().isoformat()
    cutoff = min(now, plan.data["deadline"])
    opening = (await s.get(FacilityOpening, deal_id)).data
    available = (
        opening["commitment_cents"]
        - opening["external_reserved_cents"]
        - opening["outstanding_cents"]
    )
    held_racks = {a["rack"] for a in plan.data["assignments"]}
    calls = {
        r["rack"]: dict(r, review_id=review_id)
        for r in original["racks"]
        if r["rack"] in held_racks
    }
    lineage = {review_id}
    latest_id = review_id
    auths = await s.scalars(
        select(DrawAuthorization).where(DrawAuthorization.deal_id == deal_id)
    )
    for event in sorted((row.data for row in auths), key=lambda e: e["recorded_at"]):
        if event["recorded_at"] > cutoff:
            continue
        available -= event["approved_cents"]
        if event.get("follow_up", {}).get("parent_review_id") in lineage:
            latest_id = event["review_id"]
            lineage.add(latest_id)
            calls.update(
                {r["rack"]: dict(r, review_id=latest_id) for r in event["racks"]}
            )
    booked = 0
    for row in await s.scalars(
        select(ServicingEvent).where(ServicingEvent.deal_id == deal_id)
    ):
        event = row.data
        if event["recorded_at"] <= cutoff:
            available += (
                event["facility_after"]["available_cents"]
                - event["facility_before"]["available_cents"]
            )
            if (
                row.review_id in lineage
                and event["rack"] in held_racks
                and event["action"] == "book"
            ):
                booked += event["amount_cents"]
    return dict(
        deadline=plan.data["deadline"],
        closed=now >= plan.data["deadline"],
        review_id=latest_id,
        held_cents=sum(l["held_cents"] for l in calls.values()),
        booked_cents=booked,
        available_cents=available,
        racks=list(calls.values()),
    )
