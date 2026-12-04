"""Match statement lines against the facility postings recorded in a UTC date range."""

import csv
import hashlib
import io
import re
from datetime import date
from typing import Literal
from uuid import NAMESPACE_URL, uuid5
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field, StringConstraints, model_validator
from typing import Annotated
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from .db import (
    db,
    Deal,
    Asset,
    Case,
    Event,
    FacilityStatement,
    StatementDisposition,
    ServicingEvent,
    utc,
)
from .deals import find
from .facility import lock_deal, identity, servicing_state, append_posting
from .servicing import Posting
from .recovery import Trigger, trigger
from .schema import RequestModel
from .security.audit import link_request_resource

router = APIRouter(prefix="/deals/{deal_id}")
HEADERS = ["reference", "rack", "action", "amount_cents"]


class Statement(RequestModel):
    reference: str = Field(min_length=1, max_length=160)
    period_start: date
    period_end: date
    csv_text: Annotated[
        str, StringConstraints(strip_whitespace=False, min_length=1, max_length=500000)
    ]

    @model_validator(mode="after")
    def dates(self):
        if self.period_end < self.period_start or self.period_end > utc().date():
            raise ValueError("Choose a completed or current UTC statement period")
        return self


def parse_statement(raw):
    result = {}
    try:
        reader = csv.reader(io.StringIO(raw.lstrip("\ufeff"), newline=""), strict=True)
        if next(reader, None) != HEADERS:
            raise ValueError("Expected header: " + ",".join(HEADERS))
        for values in reader:
            if not values:
                continue
            if len(values) != 4:
                raise ValueError("Expected four columns per line")
            ref, rack, action, amount = [v.strip() for v in values]
            if (
                not ref
                or len(ref) > 160
                or not rack
                or len(rack) > 100
                or ref in result
            ):
                raise ValueError("Invalid or duplicate reference or rack")
            if (
                action not in {"book", "release", "repay"}
                or not re.fullmatch(r"[0-9]{1,16}", amount)
                or not 0 < int(amount) <= 9_000_000_000_000_000
            ):
                raise ValueError(
                    "Expected book, release or repay and positive integer USD cents"
                )
            result[ref] = dict(
                reference=ref,
                rack=rack,
                action=action,
                amount_cents=int(amount),
                csv_line=reader.line_num,
            )
            if len(result) > 5000:
                raise ValueError("Maximum 5000 statement lines")
    except (ValueError, csv.Error) as exc:
        raise HTTPException(422, str(exc)) from exc
    return result


def statement_postings(events, start, end, through):
    """Compare lender references at the import sequence, including subsequent adjustments to the original receipt."""
    scoped = {}
    for event in sorted(events, key=lambda e: e["sequence"]):
        if event["sequence"] > through:
            break
        correction = event.get("correction")
        if correction:
            ref = correction["original_reference"]
            if ref in scoped:
                previous = scoped[ref]
                scoped[ref] = {
                    **previous,
                    "amount_cents": previous["amount_cents"] + event["amount_cents"],
                    "adjustments": [
                        *previous.get("adjustments", []),
                        event["reference"],
                    ],
                }
        elif start <= event["recorded_at"][:10] <= end:
            scoped[event["reference"]] = event
    return scoped


def reconcile(external, internal):
    rows = []
    for ref in sorted(external.keys() | internal.keys()):
        a, b = external.get(ref), internal.get(ref)
        if not a or not b:
            status = "missing_statement" if b else "missing_ledger"
        elif (a["rack"], a["action"]) != (b["rack"], b["action"]):
            status = "classification_mismatch"
        elif a["amount_cents"] != b["amount_cents"]:
            status = "amount_mismatch"
        else:
            status = "matched"
        left = a["amount_cents"] if a else 0
        right = b["amount_cents"] if b else 0
        exposure = (
            max(left, right)
            if status == "classification_mismatch"
            else abs(left - right)
        )
        rows.append(
            dict(
                reference=ref,
                status=status,
                affected_cents=exposure,
                statement=a,
                ledger=b,
            )
        )
    if sum(x["affected_cents"] for x in rows) > 9_000_000_000_000_000:
        raise HTTPException(422, "Statement exposure exceeds supported precision")
    return rows


async def statements(s, deal_id):
    docs = list(
        await s.scalars(
            select(FacilityStatement).where(FacilityStatement.deal_id == deal_id)
        )
    )
    actions = await s.scalars(
        select(StatementDisposition).where(StatementDisposition.deal_id == deal_id)
    )
    dispositions = {(a.statement_id, a.data["line_reference"]): a.data for a in actions}
    return sorted(
        [
            {
                **d.data,
                "id": d.id,
                "lines": [
                    {**r, "disposition": dispositions.get((d.id, r["reference"]))}
                    for r in d.data["lines"]
                ],
            }
            for d in docs
        ],
        key=lambda d: d["imported_at"],
        reverse=True,
    )


@router.get("/statements")
async def list_statements(deal_id: str, s: AsyncSession = Depends(db)):
    await find(s, Deal, deal_id)
    return await statements(s, deal_id)


@router.post("/statements", status_code=201)
async def ingest(
    deal_id: str, body: Statement, request: Request, s: AsyncSession = Depends(db)
):
    await lock_deal(s, deal_id)
    values = body.model_dump(mode="json")
    existing = await s.scalar(
        select(FacilityStatement).where(
            FacilityStatement.deal_id == deal_id,
            FacilityStatement.reference == body.reference,
        )
    )
    if existing:
        if all(existing.data[k] == v for k, v in values.items()):
            link_request_resource(
                s,
                request,
                action="import_statement",
                resource_type="facility_statement",
                resource_id=existing.id,
            )
            link_request_resource(
                s,
                request,
                action="import_statement",
                resource_type="deal",
                resource_id=deal_id,
            )
            return {"id": existing.id}
        raise HTTPException(409, "Use a distinct reference for a revised statement")
    ext = parse_statement(body.csv_text)
    postings = await s.scalars(
        select(ServicingEvent).where(ServicingEvent.deal_id == deal_id)
    )
    postings = list(postings)
    through = max((p.data["sequence"] for p in postings), default=0)
    in_scope = statement_postings(
        [p.data for p in postings],
        values["period_start"],
        values["period_end"],
        through,
    )
    rows = reconcile(ext, in_scope)
    doc = FacilityStatement(
        exception_count=sum(r["status"] != "matched" for r in rows),
        deal_id=deal_id,
        reference=body.reference,
        data=dict(
            **values,
            source_sha256=hashlib.sha256(body.csv_text.encode()).hexdigest(),
            source_status="UPLOADED_UNVERIFIED",
            imported_at=utc().isoformat(),
            imported_by=identity(request),
            through_sequence=through,
            lines=rows,
        ),
    )
    s.add(doc)
    await s.flush()
    link_request_resource(
        s,
        request,
        action="import_statement",
        resource_type="facility_statement",
        resource_id=doc.id,
    )
    link_request_resource(
        s,
        request,
        action="import_statement",
        resource_type="deal",
        resource_id=deal_id,
    )
    return {"id": doc.id}


class Disposition(RequestModel):
    line_reference: str = Field(min_length=1, max_length=160)
    outcome: Literal["explained", "escalated", "corrected"]
    evidence: str = Field(min_length=1, max_length=1000)
    confirmation_text: str | None = Field(default=None, min_length=1, max_length=4000)
    rationale: str = Field(min_length=1, max_length=2000)
    trigger: (
        Literal["hardware_damage", "borrower_default", "offtaker_default"] | None
    ) = None

    @model_validator(mode="after")
    def confirm_trigger(self):
        if (self.outcome == "corrected") != (self.confirmation_text is not None):
            raise ValueError(
                "Supply the cash confirmation text for a repayment correction"
            )
        if (self.outcome == "escalated") != (self.trigger is not None):
            raise ValueError("Confirm the recovery trigger only when escalating")
        return self


@router.post("/statements/{statement_id}/disposition")
async def dispose(
    deal_id: str,
    statement_id: str,
    body: Disposition,
    request: Request,
    s: AsyncSession = Depends(db),
):
    await lock_deal(s, deal_id)
    statement = await s.get(FacilityStatement, statement_id)
    if not statement or statement.deal_id != deal_id:
        raise HTTPException(404, "Statement not found")
    line = next(
        (r for r in statement.data["lines"] if r["reference"] == body.line_reference),
        None,
    )
    if not line or line["status"] == "matched":
        raise HTTPException(422, "Select a statement exception")
    key = str(uuid5(NAMESPACE_URL, statement_id + "/" + body.line_reference))
    existing = await s.get(StatementDisposition, key)
    actor = identity(request)
    command = body.model_dump(
        exclude={"confirmation_text"} if body.confirmation_text is None else set()
    )
    if existing:
        if (
            all(existing.data[k] == v for k, v in command.items())
            and existing.data["officer"] == actor
        ):
            link_request_resource(
                s,
                request,
                action=f"disposition_{body.outcome}",
                resource_type="statement_disposition",
                resource_id=existing.id,
            )
            link_request_resource(
                s,
                request,
                action=f"disposition_{body.outcome}",
                resource_type="facility_statement",
                resource_id=statement_id,
            )
            link_request_resource(
                s,
                request,
                action=f"disposition_{body.outcome}",
                resource_type="deal",
                resource_id=deal_id,
            )
            if existing.data.get("case_id"):
                link_request_resource(
                    s,
                    request,
                    action="escalate_recovery",
                    resource_type="recovery_case",
                    resource_id=existing.data["case_id"],
                )
            return existing.data
        raise HTTPException(409, "This exception already has a disposition")
    data = dict(
        **command,
        officer=actor,
        evidence_status="OFFICER_REPORTED_UNVERIFIED",
        recorded_at=utc().isoformat(),
        affected_cents=line["affected_cents"],
        case_id=None,
    )
    if body.outcome == "corrected":
        original = line["ledger"]
        external = line["statement"]
        if (
            line["status"] != "amount_mismatch"
            or original["action"] != "repay"
            or external["amount_cents"] <= original["amount_cents"]
        ):
            raise HTTPException(
                422,
                "Select an understated repayment with a matching rack and cash reference",
            )
        state = await servicing_state(s, deal_id, original["review_id"])
        adjusted = statement_postings(
            state["history"],
            statement.data["period_start"],
            statement.data["period_end"],
            state["last_sequence"],
        )
        if adjusted.get(body.line_reference) != original:
            raise HTTPException(
                409, "This repayment has changed. Import a fresh statement comparison."
            )
        link = dict(
            statement_id=statement_id,
            source_sha256=statement.data["source_sha256"],
            original_reference=body.line_reference,
            original_sequence=original["sequence"],
            csv_line=external["csv_line"],
            evidence=body.evidence,
            confirmation_sha256=hashlib.sha256(
                body.confirmation_text.encode()
            ).hexdigest(),
        )
        posting = Posting(
            action="repay",
            rack=original["rack"],
            amount_cents=line["affected_cents"],
            reference="reconciliation-" + key,
            version=state["version"],
        )
        receipt = await append_posting(
            s, deal_id, original["review_id"], posting, actor, state, correction=link
        )
        link_request_resource(
            s,
            request,
            action="reconciliation_repay",
            resource_type="servicing_posting",
            resource_id=f"{deal_id}:{receipt['reference']}",
        )
        data.update(
            ledger_posting_status=receipt.get("receipt_status", "POSTED_UNVERIFIED"),
            receipt_reference=receipt["reference"],
            receipt_sequence=receipt["sequence"],
            available_before_cents=receipt["facility_before"]["available_cents"],
            available_after_cents=receipt["facility_after"]["available_cents"],
        )
    if body.trigger:
        opened = await trigger(
            deal_id, Trigger(trigger=body.trigger), request=request, s=s
        )
        data["case_id"] = opened["case_id"]
        case = await s.get(Case, data["case_id"])
        assets = await s.scalars(
            select(Asset).where(Asset.deal_id == deal_id).order_by(Asset.serial)
        )
        case.data = {
            **case.data,
            "statement_exception": dict(
                statement_id=statement_id,
                reference=body.line_reference,
                source_sha256=statement.data["source_sha256"],
                **{
                    k: data[k]
                    for k in (
                        "officer",
                        "evidence",
                        "evidence_status",
                        "rationale",
                        "affected_cents",
                    )
                },
            ),
            "collateral_at_escalation": [
                dict(serial=a.serial, **a.data) for a in assets
            ],
        }
        s.add(
            Event(
                case_id=case.id,
                data=dict(
                    action="statement escalation", **case.data["statement_exception"]
                ),
            )
        )
    s.add(
        StatementDisposition(
            id=key,
            case_id=data["case_id"],
            deal_id=deal_id,
            statement_id=statement_id,
            data=data,
        )
    )
    link_request_resource(
        s,
        request,
        action=f"disposition_{body.outcome}",
        resource_type="statement_disposition",
        resource_id=key,
    )
    link_request_resource(
        s,
        request,
        action=f"disposition_{body.outcome}",
        resource_type="facility_statement",
        resource_id=statement_id,
    )
    link_request_resource(
        s,
        request,
        action=f"disposition_{body.outcome}",
        resource_type="deal",
        resource_id=deal_id,
    )
    if data["case_id"]:
        link_request_resource(
            s,
            request,
            action="escalate_recovery",
            resource_type="recovery_case",
            resource_id=data["case_id"],
        )
    return data
