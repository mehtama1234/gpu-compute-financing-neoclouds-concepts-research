from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from .schema import RequestModel
from pydantic import Field, PositiveFloat
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from .db import Deal, Print, db
from .deals import find
from .radar import snapshot
from .db import Document, Asset, Policy

Family = Literal["rental_dscr", "resale_ltv"]
router = APIRouter(prefix="/oracle")


class Trade(RequestModel):
    reference: str = Field(min_length=1)
    participant: str = Field(min_length=1)
    day: date
    price: Decimal = Field(gt=0, max_digits=16, decimal_places=6)
    volume: Decimal = Field(gt=0, max_digits=16, decimal_places=6)
    arm_length: bool
    family: Family
    sku: str


class Window(RequestModel):
    family: Family
    sku: str = Field(min_length=1, max_length=50)
    day: date
    trades: list[Trade] = Field(min_length=1, max_length=50000)


def settle(b):
    groups = defaultdict(lambda: [Decimal(0), Decimal(0)])
    seen = set()
    for t in b.trades:
        if (
            t.reference in seen
            or not t.arm_length
            or (t.family, t.sku) != (b.family, b.sku)
            or not b.day - timedelta(days=2) <= t.day <= b.day
        ):
            raise HTTPException(422, "Duplicate or ineligible trade")
        seen.add(t.reference)
        groups[t.participant][0] += t.volume
        groups[t.participant][1] += t.volume * t.price
    total = sum(v for v, _ in groups.values())
    if len(groups) < 10 or total < 100 or len({t.day for t in b.trades}) < 2:
        raise HTTPException(
            422,
            "Insufficient multi-day liquidity (10 participants and 100 units required)",
        )
    # Redistribute excess weights proportionally until each final share is <=10%.
    remaining = dict(groups)
    budget = Decimal(1)
    weights = {}
    cap = Decimal("0.1")
    while remaining:
        volume = sum(v for v, _ in remaining.values())
        overweight = [p for p, (v, _) in remaining.items() if budget * v > cap * volume]
        if not overweight:
            weights.update({p: budget * v / volume for p, (v, _) in remaining.items()})
            break
        for p in overweight:
            weights[p] = cap
            budget -= cap
            del remaining[p]
    value = sum(weights[p] * paid / v for p, (v, paid) in groups.items())
    return dict(
        value=float(value),
        volume=float(total),
        participants=len(groups),
        window_days=3,
        max_share_pct=float(max(weights.values()) * 100),
        locked=True,
        manifest=sha256(b.model_dump_json().encode()).hexdigest(),
    )


@router.post("/ticks", status_code=201)
async def tick(b: Window, s: AsyncSession = Depends(db)):
    if b.day >= datetime.now(timezone.utc).date():
        raise HTTPException(422, "Settlement window must have closed")
    result = settle(b)
    s.add(Print(family=b.family, sku=b.sku, day=b.day.isoformat(), data=result))
    try:
        await s.flush()
    except IntegrityError as exc:
        raise HTTPException(409, "First print already locked") from exc
    return result


@router.get("/indices/{family}/{sku}")
async def indices(family: Family, sku: str, s: AsyncSession = Depends(db)):
    return [
        dict(day=p.day, **p.data)
        for p in await s.scalars(
            select(Print)
            .where(Print.family == family, Print.sku == sku)
            .order_by(Print.day)
        )
    ]


@router.get("/indices/{family}/{sku}/signed-bundle")
async def signed_index_bundle(family: Family, sku: str, s: AsyncSession = Depends(db)):
    from .draws import canonical
    from .security.attestation import sign_digest

    ticks = [
        dict(day=p.day, **p.data)
        for p in await s.scalars(
            select(Print)
            .where(Print.family == family, Print.sku == sku)
            .order_by(Print.day)
        )
    ]
    record = {
        "format": "computecredit-oracle-index/1",
        "family": family,
        "sku": sku,
        "tick_count": len(ticks),
        "ticks": ticks,
    }
    digest = sha256(canonical(record)).hexdigest()
    attestation = sign_digest(digest, role="trustee")
    return {
        "record": record,
        "sha256": digest,
        "attestation": attestation,
    }


class Quote(RequestModel):
    deal_id: str
    product: Literal["RVI", "Compute Default Protection", "All-Risk EDP"]
    limit: PositiveFloat
    tria: bool = False
    insured_value: PositiveFloat


@router.post("/risk-transfer/quote")
async def quote(b: Quote, s: AsyncSession = Depends(db)):
    d = await find(s, Deal, b.deal_id)
    issues = []
    if b.product == "All-Risk EDP":
        if b.limit < 0.8 * b.insured_value:
            issues.append("Below 80% coinsurance")
        if not b.tria:
            issues.append("TRIA review required")
    return dict(
        submission=b.model_dump(),
        deal=d.name,
        demo=bool(d.data.get("demo")),
        principal=d.data["principal"],
        documents=[
            {
                "sha256": doc.digest,
                "kind": doc.kind,
                "blockers": sum(f["status"] == "BLOCKER" for f in doc.data["findings"]),
            }
            for doc in await s.scalars(select(Document).where(Document.deal_id == d.id))
        ],
        collateral=[
            {"serial": a.serial, **a.data}
            for a in await s.scalars(select(Asset).where(Asset.deal_id == d.id))
        ],
        policies=[
            p.data
            for p in await s.scalars(select(Policy).where(Policy.deal_id == d.id))
        ],
        radar=await snapshot(d.id, s),
        issues=issues,
        status="review" if issues else "ready for underwriting",
    )
