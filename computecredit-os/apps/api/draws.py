"""Append-only draw files. The evidence library and packet are scoped to one deal."""

from datetime import date, datetime, timezone
import hashlib
import json
from uuid import NAMESPACE_URL, uuid5
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field, model_validator
from sqlalchemy import select, tuple_
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.ext.asyncio import AsyncSession
from .db import (
    Deal,
    DrawEvidence,
    DrawReplayReview,
    DrawReplaySession,
    DrawReview,
    AccessAuditEvent,
    AccessAuditResourceLink,
    db,
    utc,
)
from .deals import find
from packages.draw_policy.review import DrawRequest, EvidenceInput, evaluate
from .schema import RequestModel
from .security.audit import link_request_resource
from .security.attestation import sign_digest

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


class ReplayRack(RequestModel):
    rack: str = Field(min_length=1, max_length=100)
    call: str = Field(pattern="^(FUND|HOLD)$")
    rationale: str = Field(min_length=1, max_length=4000)
    required_actions: list[str] = Field(default_factory=list, max_length=50)
    cited_evidence_ids: list[str] = Field(default_factory=list, max_length=200)

    @model_validator(mode="after")
    def unique_citations(self):
        if len(self.cited_evidence_ids) != len(set(self.cited_evidence_ids)):
            raise ValueError("Each evidence source may be cited only once per rack")
        return self


class IndependentReplay(RequestModel):
    racks: list[ReplayRack] = Field(min_length=1, max_length=100)
    fund_cents: int = Field(ge=0, le=9_000_000_000_000_000)
    hold_cents: int = Field(ge=0, le=9_000_000_000_000_000)

    @model_validator(mode="after")
    def unique_racks(self):
        if len({item.rack.casefold() for item in self.racks}) != len(self.racks):
            raise ValueError("Each rack may appear once in the independent replay")
        return self


def canonical(value):
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode()


def replay_packet_payload(review_id, deal_id, review_data, evidence):
    """Build the frozen, outcome-redacted view delivered to a second officer."""
    synthetic_flags = [item.get("synthetic", False) for item in evidence]
    if not synthetic_flags:
        source_status = "no_source_evidence"
    elif all(synthetic_flags):
        source_status = "synthetic_fixture"
    elif any(synthetic_flags):
        source_status = "mixed_synthetic_and_unverified"
    else:
        source_status = "provenance_unverified"
    return {
        "review_id": review_id,
        "deal_id": deal_id,
        "reference": review_data["reference"],
        "as_of": review_data["as_of"],
        "policy": review_data["policy"],
        "deadline_at": review_data.get("deadline_at"),
        "deadline_source_status": (
            "operator_supplied_unverified"
            if review_data.get("deadline_at")
            else "not_supplied"
        ),
        "source_status": source_status,
        "racks": [
            {key: item[key] for key in ("rack", "order", "requested_cents")}
            for item in review_data["racks"]
        ],
        "evidence": [
            {key: value for key, value in item.items() if key != "recorded_by"}
            for item in evidence
        ],
        "instruction": "Submit an independent rack call, exposure, required actions, and cited evidence before comparing with the original decision. A source not marked synthetic is not thereby authenticated or verified.",
    }


def stable_id(model, deal_id, value):
    return str(
        uuid5(
            NAMESPACE_URL,
            f"{model.__tablename__}/{deal_id}/"
            + hashlib.sha256(canonical(value)).hexdigest(),
        )
    )


def utc_aware(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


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
    if not body.synthetic:
        data.pop("synthetic", None)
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
    rationales = {line.rack: line.rationale for line in body.racks if line.rationale}
    for line in data["racks"]:
        if line["rack"] in rationales:
            line["preparer_rationale"] = rationales[line["rack"]]
    sources = data.pop("evidence")
    if body.deadline_at:
        data["deadline_at"] = body.deadline_at.isoformat()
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
async def history(
    deal_id: str, request: Request, s: AsyncSession = Depends(db)
):
    await find(s, Deal, deal_id)
    rows = await s.scalars(
        select(DrawReview)
        .where(DrawReview.deal_id == deal_id)
        .order_by(DrawReview.created_at.desc(), DrawReview.id)
    )
    rows = list(rows)
    actor = getattr(request.state, "actor", "local analyst")
    # Local demo access stays compatible with seeded walkthroughs; production
    # deployments hide decision outcomes from every non-preparer.
    production_workspace = getattr(request.state, "workspace_id", None) is not None
    result = []
    for row in rows:
        item = summary(row)
        if production_workspace and actor != row.data.get("prepared_by"):
            for field in ("fund_cents", "hold_cents", "prepared_by", "packet_sha256"):
                item.pop(field, None)
        result.append(item)
    return result


@router.get("/draws/{review_id}")
async def detail(
    deal_id: str,
    review_id: str,
    s: AsyncSession = Depends(db),
    request: Request = None,  # type: ignore[assignment]
):
    row = await s.get(DrawReview, review_id)
    if row is None or row.deal_id != deal_id:
        raise HTTPException(404, "Draw review not found for this deal")
    actor = getattr(getattr(request, "state", None), "actor", "local analyst")
    production_workspace = (
        getattr(getattr(request, "state", None), "workspace_id", None) is not None
    )
    if production_workspace and actor != row.data.get("prepared_by"):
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


@router.get("/draws/{review_id}/replay-packet")
async def replay_packet(
    deal_id: str,
    review_id: str,
    request: Request,
    s: AsyncSession = Depends(db),
):
    """Return frozen inputs and sources without disclosing the original call."""
    row = await s.get(DrawReview, review_id)
    if row is None or row.deal_id != deal_id:
        raise HTTPException(404, "Draw review not found for this deal")
    production_workspace = getattr(request.state, "workspace_id", None) is not None
    replay_session = None
    if production_workspace:
        reviewer = getattr(request.state, "actor", None)
        if reviewer == row.data.get("prepared_by"):
            raise HTTPException(409, "The original preparer cannot access the independent replay packet")
        replay_session = await s.scalar(
            select(DrawReplaySession).where(
                DrawReplaySession.review_id == review_id,
                DrawReplaySession.reviewer == reviewer,
            )
        )
        if replay_session is None:
            raise HTTPException(409, "Start the replay session before viewing the frozen packet")
    ids = row.data["evidence_ids"]
    refs = {
        item.id: source(item)
        for item in await s.scalars(
            select(DrawEvidence).where(
                DrawEvidence.deal_id == deal_id, DrawEvidence.id.in_(ids)
            )
        )
    }
    packet = replay_packet_payload(
        review_id, deal_id, row.data, [refs[item_id] for item_id in ids]
    )
    if replay_session is not None:
        packet_digest = hashlib.sha256(canonical(packet)).hexdigest()
        link_request_resource(
            s,
            request,
            action="read_independent_draw_packet",
            resource_type="draw_replay_packet",
            resource_id=f"{review_id}:{packet_digest}",
        )
    return packet


@router.post("/draws/{review_id}/replay-session", status_code=201)
async def start_replay_session(
    deal_id: str,
    review_id: str,
    request: Request,
    s: AsyncSession = Depends(db),
):
    """Capture the first server-side timestamp for one principal's replay."""
    row = await s.get(DrawReview, review_id)
    if row is None or row.deal_id != deal_id:
        raise HTTPException(404, "Draw review not found for this deal")
    reviewer = getattr(request.state, "actor", "local reviewer")
    if reviewer == row.data.get("prepared_by"):
        raise HTTPException(409, "The original preparer cannot start the independent replay")
    saved = await s.scalar(
        select(DrawReplaySession).where(
            DrawReplaySession.review_id == review_id,
            DrawReplaySession.reviewer == reviewer,
        )
    )
    if saved is None:
        started_at = utc()
        data = {
            "review_id": review_id,
            "reviewer": reviewer,
            "started_at": started_at.isoformat(),
            "deadline_at": row.data.get("deadline_at"),
            "timing_source": "server_timestamp_on_first_session_request",
        }
        session_id = stable_id(DrawReplaySession, deal_id, data)
        dialect = (
            postgresql
            if s.get_bind().dialect.name == "postgresql"
            else sqlite
        )
        inserted_id = await s.scalar(
            dialect.insert(DrawReplaySession)
            .values(
                id=session_id,
                deal_id=deal_id,
                review_id=review_id,
                reviewer=reviewer,
                started_at=started_at,
                data=data,
                created_at=started_at,
            )
            .on_conflict_do_nothing(index_elements=["review_id", "reviewer"])
            .returning(DrawReplaySession.id)
        )
        if inserted_id is None:
            saved = await s.scalar(
                select(DrawReplaySession).where(
                    DrawReplaySession.review_id == review_id,
                    DrawReplaySession.reviewer == reviewer,
                )
            )
            if saved is None:
                raise HTTPException(409, "Replay session could not be started")
        else:
            saved = await s.get(DrawReplaySession, inserted_id)
            if saved is None:
                raise HTTPException(409, "Replay session could not be started")
    link_request_resource(
        s,
        request,
        action="start_independent_draw_review",
        resource_type="draw_replay_session",
        resource_id=saved.id,
    )
    link_request_resource(
        s,
        request,
        action="start_independent_draw_review",
        resource_type="draw_review",
        resource_id=review_id,
    )
    link_request_resource(
        s,
        request,
        action="start_independent_draw_review",
        resource_type="deal",
        resource_id=deal_id,
    )
    return {"id": saved.id, **saved.data}


@router.get("/draws/{review_id}/replay-session")
async def own_replay_session(
    deal_id: str,
    review_id: str,
    request: Request,
    s: AsyncSession = Depends(db),
):
    row = await s.get(DrawReview, review_id)
    if row is None or row.deal_id != deal_id:
        raise HTTPException(404, "Draw review not found for this deal")
    reviewer = getattr(request.state, "actor", "local reviewer")
    saved = await s.scalar(
        select(DrawReplaySession).where(
            DrawReplaySession.review_id == review_id,
            DrawReplaySession.reviewer == reviewer,
        )
    )
    return (
        {"recorded": False}
        if saved is None
        else {"id": saved.id, "recorded": True, **saved.data}
    )


@router.post("/draws/{review_id}/independent-review", status_code=201)
async def record_independent_review(
    deal_id: str,
    review_id: str,
    body: IndependentReplay,
    request: Request,
    s: AsyncSession = Depends(db),
):
    row = await s.get(DrawReview, review_id)
    if row is None or row.deal_id != deal_id:
        raise HTTPException(404, "Draw review not found for this deal")
    reviewer = getattr(request.state, "actor", "local reviewer")
    if reviewer == row.data.get("prepared_by"):
        raise HTTPException(409, "The original preparer cannot submit the independent replay")
    previous = await s.scalar(
        select(DrawReplayReview).where(
            DrawReplayReview.review_id == review_id,
            DrawReplayReview.reviewer == reviewer,
        )
    )
    if previous:
        raise HTTPException(409, "This reviewer has already submitted a replay")

    replay_session = await s.scalar(
        select(DrawReplaySession).where(
            DrawReplaySession.review_id == review_id,
            DrawReplaySession.reviewer == reviewer,
        )
    )
    production_workspace = getattr(request.state, "workspace_id", None) is not None
    if production_workspace and replay_session is None:
        raise HTTPException(409, "Start the replay session before submitting the review")

    expected = {item["rack"]: item for item in row.data["racks"]}
    submitted = {item.rack: item.model_dump() for item in body.racks}
    if set(expected) != set(submitted):
        raise HTTPException(422, "Submit exactly one call for every rack in the frozen packet")
    frozen_source_rows = list(
        await s.scalars(
            select(DrawEvidence).where(
                DrawEvidence.deal_id == deal_id,
                DrawEvidence.id.in_(row.data["evidence_ids"]),
            )
        )
    )
    frozen_sources_by_id = {item.id: item for item in frozen_source_rows}
    if set(frozen_sources_by_id) != set(row.data["evidence_ids"]):
        raise HTTPException(409, "Frozen evidence set is incomplete")
    frozen_sources = [
        frozen_sources_by_id[evidence_id] for evidence_id in row.data["evidence_ids"]
    ]
    packet_viewed_at = None
    review_packet_sha256 = None
    if production_workspace:
        packet = replay_packet_payload(
            review_id, deal_id, row.data, [source(item) for item in frozen_sources]
        )
        review_packet_sha256 = hashlib.sha256(canonical(packet)).hexdigest()
        viewed_packet = await s.scalar(
            select(AccessAuditResourceLink)
            .where(
                AccessAuditResourceLink.workspace_id == request.state.workspace_id,
                AccessAuditResourceLink.principal == reviewer,
                AccessAuditResourceLink.action == "read_independent_draw_packet",
                AccessAuditResourceLink.resource_type == "draw_replay_packet",
                AccessAuditResourceLink.resource_id
                == f"{review_id}:{review_packet_sha256}",
                AccessAuditResourceLink.occurred_at >= replay_session.started_at,
            )
            .order_by(AccessAuditResourceLink.occurred_at, AccessAuditResourceLink.request_id)
        )
        if viewed_packet is None:
            raise HTTPException(409, "View the frozen packet before submitting the review")
        view_outcome = await s.scalar(
            select(AccessAuditEvent).where(
                AccessAuditEvent.request_id == viewed_packet.request_id,
                AccessAuditEvent.workspace_id == request.state.workspace_id,
                AccessAuditEvent.principal == reviewer,
                AccessAuditEvent.method == "GET",
                AccessAuditEvent.decision == "ALLOW",
                AccessAuditEvent.response_status == 200,
            )
        )
        if view_outcome is None:
            raise HTTPException(409, "A successful audited packet view is required")
        packet_viewed_at = utc_aware(viewed_packet.occurred_at)
    source_ids_by_rack = {}
    for source_row in frozen_sources:
        source_ids_by_rack.setdefault(source_row.rack, set()).add(source_row.id)
    for rack, item in submitted.items():
        citations = set(item["cited_evidence_ids"])
        rack_source_ids = source_ids_by_rack.get(rack, set())
        if not citations.issubset(rack_source_ids):
            raise HTTPException(
                422, "Citations must come from that rack in the frozen decision packet"
            )
        if rack_source_ids and not citations:
            raise HTTPException(
                422, "Cite at least one frozen source for each rack with supporting evidence"
            )

    expected_fund = sum(
        item["requested_cents"] for item in expected.values() if item["call"] == "FUND"
    )
    expected_total = sum(item["requested_cents"] for item in expected.values())
    expected_hold = expected_total - expected_fund
    replay_fund = sum(
        expected[rack]["requested_cents"]
        for rack, item in submitted.items()
        if item["call"] == "FUND"
    )
    replay_hold = expected_total - replay_fund
    if body.fund_cents != replay_fund or body.hold_cents != replay_hold:
        raise HTTPException(
            422, "Exposure totals must match the independent rack calls"
        )
    expected_actions = {
        rack: sorted(
            check["name"] for check in item["checks"] if not check["passed"]
        )
        for rack, item in expected.items()
    }
    expected_citations = {
        rack: {
            evidence_id
            for check in item["checks"]
            for evidence_id in check.get("evidence_ids", [])
        }
        for rack, item in expected.items()
    }
    differences = []
    for rack, actual in submitted.items():
        if actual["call"] != expected[rack]["call"]:
            differences.append({"rack": rack, "field": "call"})
        if sorted(actual["required_actions"]) != expected_actions[rack]:
            differences.append({"rack": rack, "field": "required_actions"})
        if set(actual["cited_evidence_ids"]) != expected_citations[rack]:
            differences.append({"rack": rack, "field": "cited_evidence_ids"})
    if replay_fund != expected_fund:
        differences.append({"field": "fund_cents"})
    if replay_hold != expected_hold:
        differences.append({"field": "hold_cents"})

    submitted_at = utc()
    started_at = replay_session.started_at if replay_session else None
    if started_at is not None and started_at.tzinfo is None:
        started_at = started_at.replace(tzinfo=timezone.utc)
    elapsed_seconds = (
        round(max(0.0, (submitted_at - started_at).total_seconds()), 3)
        if started_at is not None
        else None
    )
    deadline_at = row.data.get("deadline_at")
    completed_before_deadline = None
    if deadline_at:
        deadline = datetime.fromisoformat(deadline_at.replace("Z", "+00:00"))
        completed_before_deadline = submitted_at <= deadline
    data = {
        "review_id": review_id,
        "comparison_version": 5 if production_workspace else 3,
        "reviewer": reviewer,
        "submitted_at": submitted_at.isoformat(),
        "session_id": replay_session.id if replay_session else None,
        "session_started_at": started_at.isoformat() if started_at else None,
        "elapsed_seconds": elapsed_seconds,
        "deadline_at": deadline_at,
        "deadline_source_status": (
            "operator_supplied_unverified" if deadline_at else "not_supplied"
        ),
        "completed_before_deadline": completed_before_deadline,
        "racks": [submitted[rack] for rack in expected],
        "preparer_rationales": {
            rack: item["preparer_rationale"]
            for rack, item in expected.items()
            if item.get("preparer_rationale")
        },
        "fund_cents": replay_fund,
        "hold_cents": replay_hold,
        "matches_original": not differences,
        "differences": differences,
        "original_packet_sha256": row.data["packet_sha256"],
    }
    if production_workspace:
        data.update(
            packet_viewed_at=packet_viewed_at.isoformat(),
            review_packet_sha256=review_packet_sha256,
            workspace_id=request.state.workspace_id,
            reviewer_role=request.state.role,
        )
        signer_subject_hash = hashlib.sha256(reviewer.encode("utf-8")).hexdigest()
        statement_digest = hashlib.sha256(canonical(data)).hexdigest()
        data["review_attestation"] = await sign_digest(
            statement_digest,
            "credit_officer",
            signer_subject_hash,
        )
    record_id = stable_id(DrawReplayReview, deal_id, data)
    dialect = (
        postgresql
        if s.get_bind().dialect.name == "postgresql"
        else sqlite
    )
    inserted_id = await s.scalar(
        dialect.insert(DrawReplayReview)
        .values(
            id=record_id,
            deal_id=deal_id,
            review_id=review_id,
            reviewer=reviewer,
            session_id=replay_session.id if replay_session else None,
            data=data,
            created_at=utc(),
        )
        .on_conflict_do_nothing(index_elements=["review_id", "reviewer"])
        .returning(DrawReplayReview.id)
    )
    if inserted_id is None:
        raise HTTPException(409, "This reviewer has already submitted a replay")
    link_request_resource(
        s,
        request,
        action="record_independent_draw_review",
        resource_type="draw_replay_review",
        resource_id=record_id,
    )
    link_request_resource(
        s,
        request,
        action="record_independent_draw_review",
        resource_type="draw_review",
        resource_id=review_id,
    )
    link_request_resource(
        s,
        request,
        action="record_independent_draw_review",
        resource_type="deal",
        resource_id=deal_id,
    )
    return {"id": record_id, **data}


@router.get("/draws/{review_id}/independent-review")
async def own_independent_review(
    deal_id: str,
    review_id: str,
    request: Request,
    s: AsyncSession = Depends(db),
):
    """Let a reviewer retrieve only their own previously submitted replay."""
    row = await s.get(DrawReview, review_id)
    if row is None or row.deal_id != deal_id:
        raise HTTPException(404, "Draw review not found for this deal")
    reviewer = getattr(request.state, "actor", "local reviewer")
    saved = await s.scalar(
        select(DrawReplayReview).where(
            DrawReplayReview.review_id == review_id,
            DrawReplayReview.reviewer == reviewer,
        )
    )
    return (
        {"recorded": False}
        if saved is None
        else {"id": saved.id, "recorded": True, **saved.data}
    )
