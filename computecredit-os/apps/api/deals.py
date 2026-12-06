from hashlib import sha256
from io import BytesIO
import json
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from .schema import RequestModel
from pydantic import Field, PositiveFloat
from pypdf import PdfReader
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from .db import Deal, Document, Bom, Offtake, Colo, db
from packages.clause_rules.engine import audit
from .security.audit import link_request_resource

router = APIRouter()


class DealInput(RequestModel):
    name: str = Field(min_length=1, max_length=160)
    principal: PositiveFloat
    annual_revenue: PositiveFloat
    tenor_months: int = Field(ge=1, le=240)
    rate: float = Field(ge=0, le=1)


async def find(session, model, key):
    row = await session.get(model, key)
    if row is None:
        raise HTTPException(404, "Record does not exist")
    return row


def view(row):
    return {"id": row.id, "name": row.name, **row.data}


@router.post("/deals", status_code=201)
async def create(
    body: DealInput,
    request: Request,
    s: AsyncSession = Depends(db, scope="function"),
):
    row = Deal(name=body.name, data=body.model_dump(exclude={"name"}))
    s.add(row)
    await s.flush()
    link_request_resource(s, request, action="create_deal", resource_type="deal", resource_id=row.id)
    return view(row)


@router.get("/deals")
async def deals(request: Request, s: AsyncSession = Depends(db)):
    from .security.access import granted_resource_ids, visible_resource_ids

    query = select(Deal).order_by(Deal.name)
    granted_ids = granted_resource_ids(request, "deal", "read_deal")
    if granted_ids is not None:
        query = query.where(Deal.id.in_(granted_ids))
    rows = list(await s.scalars(query))
    visible_ids = visible_resource_ids(
        request, "deal", (row.id for row in rows), "read_deal"
    )
    return [view(row) for row in rows if row.id in visible_ids]


@router.get("/deals/{key}")
async def detail(key: str, s: AsyncSession = Depends(db)):
    return view(await find(s, Deal, key))


@router.get("/deals/{key}/red-flags")
async def flags(key: str, s: AsyncSession = Depends(db)):
    await find(s, Deal, key)
    return [
        doc.data
        for doc in await s.scalars(select(Document).where(Document.deal_id == key))
    ]


class Line(RequestModel):
    item: str
    invoice: PositiveFloat
    fair: PositiveFloat
    warranty_transferable: bool


@router.post("/deals/{key}/ingest-documents")
async def ingest(
    key: str,
    request: Request,
    kind: Literal["colocation", "offtake", "bom"] = Form(...),
    file: UploadFile = File(...),
    s: AsyncSession = Depends(db),
):
    raw = await file.read(4_000_001)
    if len(raw) > 4_000_000:
        raise HTTPException(413, "Upload limit is 4 MB")
    digest = sha256(raw).hexdigest()
    # Serialize uploads per deal, including the initial duplicate check.
    if not await s.scalar(select(Deal.id).where(Deal.id == key).with_for_update()):
        raise HTTPException(404, "Record does not exist")
    existing = await s.scalar(
        select(Document).where(
            Document.deal_id == key, Document.kind == kind, Document.digest == digest
        )
    )
    if existing:
        link_request_resource(s, request, action="ingest_documents", resource_type="document", resource_id=existing.id)
        link_request_resource(s, request, action="ingest_documents", resource_type="deal", resource_id=key)
        return existing.data
    try:
        text = (
            "\n".join(p.extract_text() or "" for p in PdfReader(BytesIO(raw)).pages)
            if raw.startswith(b"%PDF")
            else raw.decode("utf-8-sig")
        )
        if not text.strip():
            raise ValueError("Empty document")
        if kind == "bom":
            from pydantic import TypeAdapter

            if text.lstrip().startswith("["):
                entries = json.loads(text)
            else:
                import csv
                from io import StringIO

                dialect = csv.Sniffer().sniff(text[:2048], delimiters=",\t|")
                entries = list(csv.DictReader(StringIO(text), dialect=dialect))
            lines = TypeAdapter(list[Line]).validate_python(entries)
            if not lines:
                raise ValueError("Empty BOM")
            findings = []
            for line in lines:
                markup = (line.invoice / line.fair - 1) * 100
                item = {
                    **line.model_dump(),
                    "markup_pct": round(markup, 3),
                    "title": line.item,
                    "redline": "Reconcile the OEM quote to fair value and obtain a transferable warranty."
                    if markup > 5.0000001 or not line.warranty_transferable
                    else "",
                    "status": "WARN"
                    if markup > 5.0000001 or not line.warranty_transferable
                    else "PASS",
                }
                findings.append(item)
                s.add(Bom(deal_id=key, data=item))
        else:
            findings = audit(kind, text)
            s.add(
                (Offtake if kind == "offtake" else Colo)(
                    deal_id=key, data={"digest": digest, "findings": findings}
                )
            )
    except Exception as exc:
        raise HTTPException(
            422, "Expected readable UTF-8 text, text PDF, or a BOM JSON array"
        ) from exc
    result = dict(kind=kind, digest=digest, text=text, findings=findings)
    document = Document(deal_id=key, kind=kind, digest=digest, data=result)
    s.add(document)
    await s.flush()
    link_request_resource(s, request, action="ingest_documents", resource_type="document", resource_id=document.id)
    link_request_resource(s, request, action="ingest_documents", resource_type="deal", resource_id=key)
    return result


class Terms(RequestModel):
    fmv_balloon: float = Field(default=0.25, ge=0, lt=1)
    rvi_floor: float = Field(default=0, ge=0)
    spot_retention: float = Field(default=0.45, ge=0, le=1)


@router.post("/deals/{key}/simulate-structure")
async def simulate(key: str, body: Terms, s: AsyncSession = Depends(db)):
    d = (await find(s, Deal, key)).data
    p, months, rate, rev = (
        d[k] for k in ("principal", "tenor_months", "rate", "annual_revenue")
    )
    rows = []
    for label, balloon, term, protected in [
        ("SPV loan", 0, months, False),
        ("FMV lease", body.fmv_balloon, months, False),
        ("9-month RVI loan", 0, 9, False),
        ("18-month RVI loan", 0, 18, False),
        ("UCC 2A-407 lease", body.fmv_balloon, months, True),
    ]:
        service = p * (1 - balloon) * 12 / term + p * (0.6 + 0.4 * balloon) * rate
        rows.append(
            dict(
                structure=label,
                annual_service=service,
                dscr=round(rev / service, 2),
                cancelled_dscr=round(
                    rev * (1 if protected else body.spot_retention) / service, 2
                ),
                residual_guarantee=min(body.rvi_floor, p) if "RVI" in label else 0,
            )
        )
    return rows
