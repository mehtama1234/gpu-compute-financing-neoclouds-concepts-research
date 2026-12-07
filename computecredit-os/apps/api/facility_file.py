"""Seal a transaction-consistent, portable facility record for a second reviewer."""

from hashlib import sha256
import os
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy import and_, column, select, table, text
from sqlalchemy.ext.asyncio import AsyncSession
from .db import (
    Deal,
    Document,
    Asset,
    Bom,
    Policy,
    DrawReview,
    DrawReplayReview,
    DrawReplaySession,
    AccessAuditAttempt,
    AccessAuditEvent,
    AccessAuditResourceLink,
    DrawAuthorization,
    Case,
    FacilityFile,
    HoldPlan,
    OpeningRelease,
    RecoveryDisposition,
    RecoverySaleObservation,
    RecoveryObservationReview,
    FacilityOpening,
    Print,
    RviReceiptReview,
    ServicingReceiptReview,
    ServicingReceiptReviewEvent,
    DrawDisbursementStatement,
    DrawDisbursementReplayReview,
    DrawFundingInstruction,
    Event,
    db,
    utc,
)
from .deals import find
from .draws import canonical, detail
from .facility import identity
from .servicing import ledger
from .reconciliation import statements
from .radar import snapshot
from .recovery import _details as recovery_details
from .schema import RequestModel
from .security.audit import link_request_resource

router = APIRouter(prefix="/deals/{deal_id}/facility-files")


class CosignFacilityFileRequest(RequestModel):
    role: Literal["collateral_agent", "trustee"]
    note: str | None = Field(default=None, max_length=500)


@router.post("", status_code=201)
async def seal(deal_id: str, request: Request, s: AsyncSession = Depends(db)):
    await s.execute(
        text(
            "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ"
            if s.get_bind().dialect.name == "postgresql"
            else "BEGIN"
        )
    )
    deal = await find(s, Deal, deal_id)
    from .portfolio import build_exposure_graph, related_exposure_deal_ids
    from .security.access import require_resource_grant

    graph_deal_ids = await related_exposure_deal_ids(s, deal_id)
    for related_id in sorted(graph_deal_ids - {deal_id}):
        require_resource_grant(
            request,
            "deal",
            related_id,
            "read_exposure",
            hide_existence=True,
        )

    async def records(model):
        return list(
            await s.scalars(
                select(model).where(model.deal_id == deal_id).order_by(model.id)
            )
        )

    opening = await s.get(FacilityOpening, deal_id)
    postings = []
    balances = None
    if opening:
        _, postings, balances, _ = await ledger(s, deal_id, opening.data)
        receipt_reviews = list(
            await s.scalars(
                select(ServicingReceiptReview).where(
                    ServicingReceiptReview.deal_id == deal_id
                )
            )
        )
        reviews_by_reference = {
            review.posting_reference: review.data for review in receipt_reviews
        }
        review_event_rows = list(await s.scalars(
            select(ServicingReceiptReviewEvent)
            .where(ServicingReceiptReviewEvent.deal_id == deal_id)
            .order_by(ServicingReceiptReviewEvent.posting_reference, ServicingReceiptReviewEvent.sequence)
        ))
        review_events_by_reference: dict[str, list[dict]] = {}
        for review_event in review_event_rows:
            review_events_by_reference.setdefault(review_event.posting_reference, []).append(review_event.data)
        postings = [
            {
                **posting,
                **(
                    {"receipt_review": reviews_by_reference[posting["reference"]]}
                    if posting.get("reference") in reviews_by_reference
                    else {}
                ),
                **(
                    {"receipt_review_history": review_events_by_reference[posting["reference"]]}
                    if posting.get("reference") in review_events_by_reference
                    else {}
                ),
            }
            for posting in postings
        ]
    cases = []
    disposition_rows = await records(RecoveryDisposition)
    dispositions = {
        d.case_id: {**d.data, "reference": d.reference}
        for d in disposition_rows
    }
    disposition_ids = {d.case_id: d.id for d in disposition_rows}
    for case in await records(Case):
        c = await recovery_details(case.id, s)
        c["disposition"] = dispositions.get(case.id)
        disposition_id = disposition_ids.get(case.id)
        sale_rows = list(await s.scalars(
            select(RecoverySaleObservation)
            .where(RecoverySaleObservation.disposition_id == disposition_id)
            .order_by(RecoverySaleObservation.sku, RecoverySaleObservation.id)
        )) if disposition_id else []
        sale_reviews = {}
        if sale_rows:
            review_rows = await s.scalars(
                select(RecoveryObservationReview)
                .where(RecoveryObservationReview.observation_id.in_({row.id for row in sale_rows}))
                .order_by(RecoveryObservationReview.observation_id, RecoveryObservationReview.reviewer)
            )
            for review_row in review_rows:
                sale_reviews.setdefault(review_row.observation_id, []).append({
                    "id": review_row.id,
                    "observation_id": review_row.observation_id,
                    "reviewer": review_row.reviewer,
                    "decision": review_row.decision,
                    "ts": review_row.ts.isoformat(),
                    "data": review_row.data,
                })
        exported_sale_observations = [
            {
                "observation": {
                    "id": row.id,
                    "disposition_id": row.disposition_id,
                    "sku": row.sku,
                    "sale_day": row.sale_day.isoformat(),
                    "serials": row.data["serials"],
                    "quantity": row.quantity,
                    "proceeds_cents": row.proceeds_cents,
                    "participant": row.participant,
                    "data": row.data,
                    "synthetic": row.synthetic,
                },
                "reviews": sale_reviews.get(row.id, []),
            }
            for row in sale_rows
        ]
        # Keep historic sealed facility bytes stable when no sale observations
        # exist; the optional section appears only once it has real records.
        if exported_sale_observations or c.get("replay_reviews"):
            # The stable row ID is needed to join real sale observations to
            # this disposition. Keep legacy facility exports byte-identical
            # when there are no observations to bind.
            c["disposition"]["id"] = disposition_id
            c["sale_observations"] = exported_sale_observations
        c["deadline"] = c["deadline"].isoformat()
        events = list(
            await s.scalars(
                select(Event)
                .where(Event.case_id == case.id)
                .order_by(Event.ts, Event.id)
            )
        )
        c["history"] = []
        for event in events:
            event_data = dict(event.data)
            review = event_data.get("receipt_review")
            if (
                event_data.get("action") == "recovery proceeds receipt reviewed"
                and isinstance(review, dict)
                and review.get("access_request_id")
            ):
                request_id = review["access_request_id"]
                audit_link = await s.scalar(
                    select(AccessAuditResourceLink).where(
                        AccessAuditResourceLink.request_id == request_id,
                        AccessAuditResourceLink.action == "verify_proceeds_receipt",
                        AccessAuditResourceLink.resource_type == "recovery_case",
                        AccessAuditResourceLink.resource_id == case.id,
                    )
                )
                attempt = await s.get(AccessAuditAttempt, request_id)
                outcome = await s.scalar(
                    select(AccessAuditEvent).where(
                        AccessAuditEvent.request_id == request_id
                    )
                )
                review = dict(review)
                review["access_audit"] = {
                    "resource_link": (
                        {
                            "request_id": audit_link.request_id,
                            "workspace_id": audit_link.workspace_id,
                            "principal": audit_link.principal,
                            "action": audit_link.action,
                            "resource_type": audit_link.resource_type,
                            "resource_id": audit_link.resource_id,
                            "occurred_at": audit_link.occurred_at.isoformat(),
                        }
                        if audit_link
                        else None
                    ),
                    "attempt": (
                        {
                            "request_id": attempt.request_id,
                            "workspace_id": attempt.workspace_id,
                            "principal": attempt.principal,
                            "method": attempt.method,
                            "resource": attempt.resource,
                            "decision": attempt.decision,
                            "policy_version": attempt.policy_version,
                            "occurred_at": attempt.occurred_at.isoformat(),
                        }
                        if attempt
                        else None
                    ),
                    "outcome": (
                        {
                            "request_id": outcome.request_id,
                            "workspace_id": outcome.workspace_id,
                            "principal": outcome.principal,
                            "method": outcome.method,
                            "resource": outcome.resource,
                            "decision": outcome.decision,
                            "response_status": outcome.response_status,
                            "policy_version": outcome.policy_version,
                            "occurred_at": outcome.occurred_at.isoformat(),
                        }
                        if outcome
                        else None
                    ),
                }
                event_data["receipt_review"] = review
            if (
                event_data.get("action") == "offline recovery replay review registered"
                and event_data.get("access_request_id")
            ):
                request_id = event_data["access_request_id"]
                audit_link = await s.scalar(
                    select(AccessAuditResourceLink).where(
                        AccessAuditResourceLink.request_id == request_id,
                        AccessAuditResourceLink.action == "record_replay_review",
                        AccessAuditResourceLink.resource_type == "recovery_case",
                        AccessAuditResourceLink.resource_id == case.id,
                    )
                )
                attempt = await s.get(AccessAuditAttempt, request_id)
                outcome = await s.scalar(
                    select(AccessAuditEvent).where(
                        AccessAuditEvent.request_id == request_id
                    )
                )
                event_data["access_audit"] = {
                    "resource_link": (
                        {
                            "request_id": audit_link.request_id,
                            "workspace_id": audit_link.workspace_id,
                            "principal": audit_link.principal,
                            "action": audit_link.action,
                            "resource_type": audit_link.resource_type,
                            "resource_id": audit_link.resource_id,
                            "occurred_at": audit_link.occurred_at.isoformat(),
                        }
                        if audit_link
                        else None
                    ),
                    "attempt": (
                        {
                            "request_id": attempt.request_id,
                            "workspace_id": attempt.workspace_id,
                            "principal": attempt.principal,
                            "method": attempt.method,
                            "resource": attempt.resource,
                            "decision": attempt.decision,
                            "policy_version": attempt.policy_version,
                            "occurred_at": attempt.occurred_at.isoformat(),
                        }
                        if attempt
                        else None
                    ),
                    "outcome": (
                        {
                            "request_id": outcome.request_id,
                            "workspace_id": outcome.workspace_id,
                            "principal": outcome.principal,
                            "method": outcome.method,
                            "resource": outcome.resource,
                            "decision": outcome.decision,
                            "response_status": outcome.response_status,
                            "policy_version": outcome.policy_version,
                            "occurred_at": outcome.occurred_at.isoformat(),
                        }
                        if outcome
                        else None
                    ),
                }
            c["history"].append(
                {"recorded_at": event.ts.isoformat(), **event_data}
            )
        cases.append(c)
    draws = []
    for review in await records(DrawReview):
        d = await detail(deal_id, review.id, s)
        d["recorded_at"] = d["recorded_at"].isoformat()
        replays = await s.scalars(
            select(DrawReplayReview)
            .where(DrawReplayReview.review_id == review.id)
            .order_by(DrawReplayReview.created_at, DrawReplayReview.id)
        )
        d["independent_replays"] = []
        for replay in replays:
            session = (
                await s.get(DrawReplaySession, replay.session_id)
                if replay.session_id
                else None
            )
            audit_link = await s.scalar(
                select(AccessAuditResourceLink).where(
                    AccessAuditResourceLink.resource_type == "draw_replay_review",
                    AccessAuditResourceLink.resource_id == replay.id,
                    AccessAuditResourceLink.action == "record_independent_draw_review",
                )
            )
            audit_trace = None
            packet_access = None
            if audit_link:
                attempt = await s.get(AccessAuditAttempt, audit_link.request_id)
                outcome = await s.scalar(
                    select(AccessAuditEvent).where(
                        AccessAuditEvent.request_id == audit_link.request_id
                    )
                )
                audit_trace = {
                    "resource_link": {
                        "request_id": audit_link.request_id,
                        "workspace_id": audit_link.workspace_id,
                        "principal": audit_link.principal,
                        "action": audit_link.action,
                        "resource_type": audit_link.resource_type,
                        "resource_id": audit_link.resource_id,
                        "occurred_at": audit_link.occurred_at.isoformat(),
                    },
                    "attempt": (
                        {
                            "request_id": attempt.request_id,
                            "workspace_id": attempt.workspace_id,
                            "principal": attempt.principal,
                            "method": attempt.method,
                            "resource": attempt.resource,
                            "decision": attempt.decision,
                            "policy_version": attempt.policy_version,
                            "occurred_at": attempt.occurred_at.isoformat(),
                        }
                        if attempt
                        else None
                    ),
                    "outcome": (
                        {
                            "request_id": outcome.request_id,
                            "workspace_id": outcome.workspace_id,
                            "principal": outcome.principal,
                            "method": outcome.method,
                            "resource": outcome.resource,
                            "decision": outcome.decision,
                            "response_status": outcome.response_status,
                            "policy_version": outcome.policy_version,
                            "occurred_at": outcome.occurred_at.isoformat(),
                        }
                        if outcome
                        else None
                    ),
                }
            if replay.data.get("review_packet_sha256"):
                packet_link = await s.scalar(
                    select(AccessAuditResourceLink)
                    .where(
                        AccessAuditResourceLink.action == "read_independent_draw_packet",
                        AccessAuditResourceLink.resource_type == "draw_replay_packet",
                        AccessAuditResourceLink.resource_id
                        == f"{review.id}:{replay.data['review_packet_sha256']}",
                        AccessAuditResourceLink.principal == replay.reviewer,
                    )
                    .order_by(
                        AccessAuditResourceLink.occurred_at,
                        AccessAuditResourceLink.request_id,
                    )
                )
                if packet_link:
                    packet_attempt = await s.get(
                        AccessAuditAttempt, packet_link.request_id
                    )
                    packet_outcome = await s.scalar(
                        select(AccessAuditEvent).where(
                            AccessAuditEvent.request_id == packet_link.request_id
                        )
                    )
                    packet_access = {
                        "resource_link": {
                            "request_id": packet_link.request_id,
                            "workspace_id": packet_link.workspace_id,
                            "principal": packet_link.principal,
                            "action": packet_link.action,
                            "resource_type": packet_link.resource_type,
                            "resource_id": packet_link.resource_id,
                            "occurred_at": packet_link.occurred_at.isoformat(),
                        },
                        "attempt": (
                            {
                                "request_id": packet_attempt.request_id,
                                "workspace_id": packet_attempt.workspace_id,
                                "principal": packet_attempt.principal,
                                "method": packet_attempt.method,
                                "resource": packet_attempt.resource,
                                "decision": packet_attempt.decision,
                                "policy_version": packet_attempt.policy_version,
                                "occurred_at": packet_attempt.occurred_at.isoformat(),
                            }
                            if packet_attempt
                            else None
                        ),
                        "outcome": (
                            {
                                "request_id": packet_outcome.request_id,
                                "workspace_id": packet_outcome.workspace_id,
                                "principal": packet_outcome.principal,
                                "method": packet_outcome.method,
                                "resource": packet_outcome.resource,
                                "decision": packet_outcome.decision,
                                "response_status": packet_outcome.response_status,
                                "policy_version": packet_outcome.policy_version,
                                "occurred_at": packet_outcome.occurred_at.isoformat(),
                            }
                            if packet_outcome
                            else None
                        ),
                    }
            d["independent_replays"].append(
                {
                    "id": replay.id,
                    "row_review_id": replay.review_id,
                    "row_reviewer": replay.reviewer,
                    "row_session_id": replay.session_id,
                    "created_at": replay.created_at.isoformat(),
                    "data": replay.data,
                    "access_audit": audit_trace,
                    "packet_access": packet_access,
                    "session": (
                        {
                            "id": session.id,
                            "row_review_id": session.review_id,
                            "row_reviewer": session.reviewer,
                            "created_at": session.created_at.isoformat(),
                            "started_at": session.started_at.isoformat(),
                            "data": session.data,
                        }
                        if session
                        else None
                    ),
                }
            )
        draws.append(d)
    record = dict(
        format="computecredit-facility/1",
        sealed_at=utc().isoformat(),
        sealed_by=identity(request),
        workspace_id=getattr(request.state, "workspace_id", None),
        facility={**deal.data, "id": deal.id, "name": deal.name},
        underwriting=[
            {
                **d.data,
                "id": d.id,
                "digest": d.digest,
                "text_sha256": sha256(d.data["text"].encode()).hexdigest()
                if "text" in d.data
                else None,
            }
            for d in await records(Document)
        ],
        collateral=[{**a.data, "serial": a.serial} for a in await records(Asset)],
        bill_of_materials=[b.data for b in await records(Bom)],
        insurance=[p.data for p in await records(Policy)],
        draws=draws,
        opening=opening.data if opening else None,
        authorizations=[a.data for a in await records(DrawAuthorization)],
        hold_plans=[p.data for p in await records(HoldPlan)],
        opening_releases=[r.data for r in await records(OpeningRelease)],
        servicing=postings,
        draw_disbursement_statements=[
            {"id": row.id, "deal_id": row.deal_id, "review_id": row.review_id, **row.data}
            for row in await records(DrawDisbursementStatement)
        ],
        draw_disbursement_replay_reviews=[
            {
                "id": row.id,
                "deal_id": row.deal_id,
                "review_id": row.review_id,
                "statement_id": row.statement_id,
                "reviewer": row.reviewer,
                **row.data,
            }
            for row in await records(DrawDisbursementReplayReview)
        ],
        draw_funding_instructions=[
            {"id": row.id, "deal_id": row.deal_id, "review_id": row.review_id,
             "instruction_reference": row.instruction_reference, **row.data}
            for row in await records(DrawFundingInstruction)
        ],
        balances=balances,
        statements=await statements(s, deal_id),
        monitoring=await snapshot(deal_id, s),
        recovery=cases,
    )
    from .db import CollateralRemark, DrawGateSnapshot

    rvi_reviews = await records(RviReceiptReview)
    rvi_reviews_by_reference = {
        review.remark_reference: review.data for review in rvi_reviews
    }
    remark_rows = await records(CollateralRemark)
    remark_skus = {remark.data.get("sku") for remark in remark_rows}
    oracle_prints = {
        (print_row.sku, print_row.day): {
            "family": print_row.family,
            "sku": print_row.sku,
            "day": print_row.day,
            **print_row.data,
        }
        for print_row in await s.scalars(
            select(Print).where(
                Print.family == "resale_ltv", Print.sku.in_(remark_skus)
            )
        )
    } if remark_skus else {}
    remarks = []
    for remark in remark_rows:
        key = (remark.data.get("sku"), remark.data.get("oracle_day"))
        oracle_print = oracle_prints.get(key)
        remarks.append(
            {
                "id": remark.id,
                **remark.data,
                **({"oracle_print": oracle_print} if oracle_print else {}),
                **(
                    {"receipt_review": rvi_reviews_by_reference[remark.reference]}
                    if remark.reference in rvi_reviews_by_reference
                    else {}
                ),
            }
        )
    gates = [{"id": g.id, **g.data} for g in await records(DrawGateSnapshot)]
    if remarks:
        record["collateral_remarks"] = remarks
    if gates:
        record["draw_gates"] = gates
    graph = await build_exposure_graph(s, deal_ids=graph_deal_ids)
    deal_contagion = [
        a
        for a in graph["contagion_alerts"]
        if deal_id in a["exposed_deals"] or deal_id in a["source_deals"]
    ]
    if deal_contagion:
        record["portfolio_exposure"] = {
            "shared_colocation_hosts": [
                x for x in graph["shared_colocation_hosts"] if deal_id in x["deal_ids"]
            ],
            "shared_offtakers": [
                x for x in graph["shared_offtakers"] if deal_id in x["deal_ids"]
            ],
            "contagion_alerts": deal_contagion,
        }
    from .security.attestation import sign_digest

    digest = sha256(canonical(record)).hexdigest()
    signer_subject_hash = (
        sha256(record["sealed_by"].encode("utf-8")).hexdigest()
        if os.getenv("COMPUTECREDIT_MODE") == "production"
        else None
    )
    attestation = await sign_digest(
        digest,
        role="credit_officer",
        signer_subject_hash=signer_subject_hash,
    )
    attestations = [attestation]
    quorum_status = "PENDING_COSIGN"
    row = FacilityFile(
        deal_id=deal_id,
        data={
            "record": record,
            "sha256": digest,
            "attestation": attestation,
            "attestations": attestations,
            "quorum_status": quorum_status,
        },
    )
    s.add(row)
    await s.flush()
    link_request_resource(s, request, action="seal_facility_file", resource_type="facility_file", resource_id=row.id)
    link_request_resource(s, request, action="seal_facility_file", resource_type="deal", resource_id=deal_id)
    return {
        "id": row.id,
        "sha256": digest,
        "attestation": attestation,
        "attestations": attestations,
        "quorum_status": quorum_status,
    }


@router.get("")
async def index(deal_id: str, s: AsyncSession = Depends(db)):
    await find(s, Deal, deal_id)
    # Read metadata without transferring complete facility files.
    signatures = table(
        "attestation_cosignatures",
        column("target_type"), column("target_id"), column("digest"), column("signer_role"),
    )
    digest = FacilityFile.data["sha256"].as_string()
    sealed_at = FacilityFile.data["record"]["sealed_at"].as_string()
    rows = await s.execute(
        select(
            FacilityFile.id, digest, sealed_at,
            FacilityFile.data["attestation"]["signer_role"].as_string(),
            signatures.c.signer_role,
        )
        .outerjoin(signatures, and_(
            signatures.c.target_type == "facility_file",
            signatures.c.target_id == FacilityFile.id,
            signatures.c.digest == digest,
        ))
        .where(FacilityFile.deal_id == deal_id)
        .order_by(sealed_at.desc(), FacilityFile.id)
    )
    files = {}
    roles = {}
    for file_id, sha, timestamp, original_role, cosigner in rows:
        roles.setdefault(file_id, set()).update(role for role in (original_role, cosigner) if role)
        files[file_id] = dict(
            id=file_id, sha256=sha, sealed_at=timestamp,
            quorum_status="ATTESTED_FINAL" if len(roles[file_id]) >= 2 else "PENDING_COSIGN",
        )
    return list(files.values())


@router.get("/{file_id}")
async def download(
    deal_id: str, file_id: str, request: Request, s: AsyncSession = Depends(db)
):
    from .security.attestation import load_cosignatures

    row = await s.get(FacilityFile, file_id)
    if not row or row.deal_id != deal_id:
        raise HTTPException(404, "Facility file not found")
    link_request_resource(
        s, request, action="read", resource_type="facility_file", resource_id=file_id
    )
    base_atts = list(
        row.data.get("attestations")
        or ([row.data["attestation"]] if row.data.get("attestation") else [])
    )
    stored_cosigns = await load_cosignatures(
        s, "facility_file", row.id, row.data["sha256"]
    )
    seen = {a.get("signer_role") for a in base_atts if a.get("signer_role")}
    attestations = [*base_atts, *[c for c in stored_cosigns if c.get("signer_role") not in seen]]
    distinct_roles = {
        a.get("signer_role") for a in attestations if a.get("signer_role")
    }
    quorum_status = (
        "ATTESTED_FINAL"
        if len(distinct_roles) >= 2
        else row.data.get("quorum_status", "PENDING_COSIGN")
    )
    return {
        "id": row.id,
        **row.data,
        "attestations": attestations,
        "quorum_status": quorum_status,
    }


@router.post("/{file_id}/cosign")
async def cosign(
    deal_id: str,
    file_id: str,
    body: CosignFacilityFileRequest,
    request: Request,
    s: AsyncSession = Depends(db),
):
    from .security.attestation import (
        load_cosignatures,
        production_cosigner_subject_hash,
        save_cosignature,
        sign_digest,
    )

    row = await s.get(FacilityFile, file_id)
    if not row or row.deal_id != deal_id:
        raise HTTPException(404, "Facility file not found")

    digest = row.data["sha256"]
    base_atts = list(
        row.data.get("attestations")
        or ([row.data["attestation"]] if row.data.get("attestation") else [])
    )
    stored_cosigns = await load_cosignatures(s, "facility_file", row.id, digest)
    existing = [*base_atts, *stored_cosigns]
    if any(a.get("signer_role") == body.role for a in existing):
        raise HTTPException(
            409, f"Role '{body.role}' has already co-signed this facility file"
        )

    subject_hash = production_cosigner_subject_hash(
        request,
        body.role,
        existing,
        original_actor=row.data["record"].get("sealed_by"),
    )
    cosig = await sign_digest(
        digest, role=body.role, signer_subject_hash=subject_hash
    )
    cosig["signed_at"] = utc().isoformat()
    if body.note is not None:
        cosig["note"] = body.note

    await save_cosignature(
        s, "facility_file", row.id, digest, body.role, len(stored_cosigns) + 1, cosig
    )
    link_request_resource(s, request, action="cosign_facility_file", resource_type="facility_file", resource_id=row.id)
    link_request_resource(s, request, action="cosign_facility_file", resource_type="deal", resource_id=deal_id)
    attestations = [*existing, cosig]
    distinct_roles = {
        a.get("signer_role") for a in attestations if a.get("signer_role")
    }
    quorum_status = "ATTESTED_FINAL" if len(distinct_roles) >= 2 else "PENDING_COSIGN"
    return {
        "id": row.id,
        "sha256": digest,
        "quorum_status": quorum_status,
        "attestations": attestations,
    }
