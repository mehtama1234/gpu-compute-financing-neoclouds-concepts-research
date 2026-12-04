"""Append-only draw files. The evidence library and packet are scoped to one deal."""

from datetime import date
import hashlib
import json
from uuid import NAMESPACE_URL, uuid5
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select, tuple_
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.ext.asyncio import AsyncSession
from .db import Deal, DrawEvidence, DrawReview, db, utc
from .deals import find
from packages.draw_policy.review import DrawRequest, EvidenceInput, evaluate
from .security.audit import link_request_resource

router = APIRouter(prefix="/deals/{deal_id}")
SUMMARY = (
    "reference",
    "as_of",
    "policy",
    "fund_cents",
    "hold_cents",
    "requested_cents",
    "prepared_by",
    "packet_sha256",
)


def canonical(value):
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode()


def stable_id(model, deal_id, value):
    return str(
        uuid5(
            NAMESPACE_URL,
            f"{model.__tablename__}/{deal_id}/"
            + hashlib.sha256(canonical(value)).hexdigest(),
        )
    )


async def insert_once(session, model, deal_id, data, **fields):
    key = stable_id(model, deal_id, data)
    dialect = postgresql if session.get_bind().dialect.name == "postgresql" else sqlite
    stmt = dialect.insert(model).values(
        id=key, deal_id=deal_id, data=data, created_at=utc(), **fields
    )
    await session.execute(stmt.on_conflict_do_nothing(index_elements=["id"]))
    return await session.get(model, key)


def source(row):
    return {"id": row.id, **row.data}


async def save_source(session, deal_id, body, actor):
    data = body.model_dump(mode="json")
    start = data["text"].index(data["excerpt"])
    data.update(
        source_sha256=hashlib.sha256(data["text"].encode()).hexdigest(),
        span=[start, start + len(data["excerpt"])],
        recorded_by=actor,
    )
    return await insert_once(
        session,
        DrawEvidence,
        deal_id,
        data,
        rack=body.rack,
        order_ref=body.order,
        available_on=body.available_on,
    )


def summary(row):
    return {
        "id": row.id,
        "deal_id": row.deal_id,
        "recorded_at": row.created_at,
        **{k: row.data[k] for k in SUMMARY},
    }


async def prepare(session, deal_id, body, actor, follow_up=None):
    pairs = [(r.rack, r.order) for r in body.racks]
    stmt = select(DrawEvidence).where(
        DrawEvidence.deal_id == deal_id,
        DrawEvidence.available_on <= body.as_of,
        tuple_(DrawEvidence.rack, DrawEvidence.order_ref).in_(pairs),
    )
    data = evaluate(body, [source(x) for x in await session.scalars(stmt)])
    sources = data.pop("evidence")
    if follow_up:
        data["follow_up"] = follow_up
    data.update(prepared_by=actor, evidence_ids=[d["id"] for d in sources])
    data["packet_sha256"] = hashlib.sha256(
        canonical({"deal_id": deal_id, **data})
    ).hexdigest()
    row = await insert_once(session, DrawReview, deal_id, data)
    return {**summary(row), **row.data, "evidence": sources}


@router.post("/draw-evidence", status_code=201)
async def add_evidence(
    deal_id: str, body: EvidenceInput, request: Request, s: AsyncSession = Depends(db)
):
    await find(s, Deal, deal_id)
    saved = source(
        await save_source(s, deal_id, body, getattr(request.state, "actor", "local analyst"))
    )
    link_request_resource(
        s,
        request,
        action="record",
        resource_type="draw_evidence",
        resource_id=saved["id"],
    )
    link_request_resource(
        s,
        request,
        action="record_draw_evidence",
        resource_type="deal",
        resource_id=deal_id,
    )
    return saved


@router.post("/draws", status_code=201)
async def create(
    deal_id: str, body: DrawRequest, request: Request, s: AsyncSession = Depends(db)
):
    await find(s, Deal, deal_id)
    if body.as_of > utc().date():
        raise HTTPException(422, "Choose today or an earlier decision date")
    saved = await prepare(
        s, deal_id, body, getattr(request.state, "actor", "local analyst")
    )
    link_request_resource(
        s,
        request,
        action="create",
        resource_type="draw_review",
        resource_id=saved["id"],
    )
    link_request_resource(
        s,
        request,
        action="create_draw_review",
        resource_type="deal",
        resource_id=deal_id,
    )
    return saved


@router.get("/draws")
async def history(deal_id: str, s: AsyncSession = Depends(db)):
    await find(s, Deal, deal_id)
    rows = await s.scalars(
        select(DrawReview)
        .where(DrawReview.deal_id == deal_id)
        .order_by(DrawReview.created_at.desc(), DrawReview.id)
    )
    return [summary(row) for row in rows]


@router.get("/draws/{review_id}")
async def detail(deal_id: str, review_id: str, s: AsyncSession = Depends(db)):
    row = await s.get(DrawReview, review_id)
    if row is None or row.deal_id != deal_id:
        raise HTTPException(404, "Draw review not found for this deal")
    ids = row.data["evidence_ids"]
    refs = {
        x.id: source(x)
        for x in await s.scalars(
            select(DrawEvidence).where(
                DrawEvidence.deal_id == deal_id, DrawEvidence.id.in_(ids)
            )
        )
    }
    return {**summary(row), **row.data, "evidence": [refs[i] for i in ids]}
