from datetime import date
from statistics import quantiles
from fastapi import APIRouter, HTTPException
from .schema import RequestModel
from pydantic import Field, PositiveFloat, model_validator

router = APIRouter(prefix="/collateral")


class Comparable(RequestModel):
    sku: str
    oem_tier: str
    rack_kw: PositiveFloat
    technology_months: int = Field(ge=0)
    cleared_usd: PositiveFloat
    source: str = Field(min_length=1)


class Collateral(RequestModel):
    sku: str
    first_shipment: date
    as_of: date
    oem_tier: str
    rack_kw: PositiveFloat
    principal: PositiveFloat
    quarters: int = Field(default=20, ge=1, le=80)
    comps: list[Comparable] = Field(max_length=100000)

    @model_validator(mode="after")
    def chronology(self):
        if self.first_shipment > self.as_of:
            raise ValueError("Valuation precedes first shipment")
        return self


def cooling(kw):
    return "air" if kw <= 40 else "liquid" if kw < 120 else "dense liquid"


@router.post("/residual-bands")
def bands(b: Collateral):
    age = (
        (b.as_of.year - b.first_shipment.year) * 12
        + b.as_of.month
        - b.first_shipment.month
        - (b.as_of.day < b.first_shipment.day)
    )
    eligible = [
        c
        for c in b.comps
        if c.sku == b.sku
        and c.oem_tier == b.oem_tier
        and cooling(c.rack_kw) == cooling(b.rack_kw)
    ]
    rows = []
    for q in range(b.quarters + 1):
        bucket = [
            c.cleared_usd
            for c in eligible
            if abs(c.technology_months - age - 3 * q) <= 1
        ]
        debt = b.principal * (1 - q / b.quarters)
        row = dict(
            quarter=q,
            balance=round(debt, 2),
            samples=len(bucket),
            conservative=None,
            moderate=None,
            dangerous=None,
            ltv=None,
        )
        if len(bucket) >= 3:
            low, mid, high = quantiles(bucket, n=4, method="inclusive")
            row.update(
                conservative=low,
                moderate=mid,
                dangerous=high,
                ltv=round(100 * debt / low, 2),
            )
        rows.append(row)
    return dict(
        technology_months=age,
        rows=rows,
        first_underwater_quarter=next(
            (r["quarter"] for r in rows if (r["ltv"] or 0) > 100), None
        ),
    )


class Stress(RequestModel):
    collateral_usd: PositiveFloat
    haircuts_pct: list[float] = Field(min_length=5, max_length=5)


@router.post("/stress-test")
def stress(b: Stress):
    if any(x < 0 or x > 100 for x in b.haircuts_pct):
        raise HTTPException(422, "Haircuts must be 0–100%")
    names = [
        "NVIDIA margin cut",
        "5% enterprise utilization",
        "Bullwhip unwind",
        "Hyperscaler refresh",
        "Liquid cooling catch-up",
    ]
    return sorted(
        [
            dict(shock=k, haircut=h, value=b.collateral_usd * (1 - h / 100))
            for k, h in zip(names, b.haircuts_pct)
        ],
        key=lambda x: -x["haircut"],
    )


class Floor(RequestModel):
    balloon: float = Field(ge=0)
    conservative: float = Field(ge=0)
    deductible: float = Field(ge=0, default=0)


@router.post("/size-rvi")
def floor(b: Floor):
    return dict(
        floor=b.balloon + b.deductible, shortfall=max(0, b.balloon - b.conservative)
    )
