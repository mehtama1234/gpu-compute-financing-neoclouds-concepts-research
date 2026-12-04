"""Goal 1: Oracle-pinned collateral re-marks, mid-life LTV breach detection, and RVI shortfall claims."""

from hashlib import sha256
from typing import Annotated, Literal
from uuid import NAMESPACE_URL, uuid5

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field, PositiveInt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .db import (
    CollateralRemark,
    Deal,
    FacilityOpening,
    Print,
    db,
    utc,
)
from .deals import find
from .draws import canonical
from .facility import identity, lock_deal
from .schema import RequestModel
from .servicing import ledger

router = APIRouter(prefix="/deals/{deal_id}")
Cents = Annotated[int, Field(strict=True, ge=0, le=9_000_000_000_000_000)]


class RemarkRequest(RequestModel):
    reference: str = Field(min_length=1, max_length=160)
    oracle_family: Literal["resale_ltv", "rental_dscr"] = "resale_ltv"
    sku: str = Field(min_length=1, max_length=50)
    oracle_day: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    unit_count: PositiveInt
    ltv_limit_pct: float = Field(gt=0, le=100, default=85.0)
    # Optional trigger-date liquidation / RVI claim evaluation (integer USD cents)
    sale_proceeds_cents: Cents | None = None
    rvi_floor_cents: Cents = 0
    rvi_premium_cents: Cents = 0
    oem_warranty_active: bool = True
    has_index_lapse_exclusion: bool = False


def evaluate_remark(
    oracle_value_usd: float,
    oracle_manifest: str,
    unit_count: int,
    outstanding_cents: int,
    ltv_limit_pct: float,
    sale_proceeds_cents: int | None = None,
    rvi_floor_cents: int = 0,
    rvi_premium_cents: int = 0,
    oem_warranty_active: bool = True,
    has_index_lapse_exclusion: bool = False,
) -> dict:
    """Pure deterministic collateral re-mark & RVI shortfall kernel (replayable in verify.py)."""
    collateral_value_cents = int(round(oracle_value_usd * unit_count * 100))
    if collateral_value_cents <= 0:
        raise ValueError("Collateral value must be positive")
    economic_ltv_pct = round(100.0 * outstanding_cents / collateral_value_cents, 2)
    covenant_breached = economic_ltv_pct > ltv_limit_pct
    allowed_debt_cents = int(round(collateral_value_cents * ltv_limit_pct / 100.0))
    cure_shortfall_cents = max(0, outstanding_cents - allowed_debt_cents)

    rvi_claim = None
    if sale_proceeds_cents is not None:
        # EDP physical insurance and vendor capacity backstops pay $0 on market resale declines.
        edp_payout_cents = 0
        vendor_backstop_payout_cents = 0
        ineligible_reasons = []
        if not oem_warranty_active:
            ineligible_reasons.append("OEM warranty inactive")
        if has_index_lapse_exclusion:
            ineligible_reasons.append("Policy contains market-index lapse exclusion")
        eligible = len(ineligible_reasons) == 0 and rvi_floor_cents > 0
        rvi_payout_cents = (
            max(0, rvi_floor_cents - sale_proceeds_cents) if eligible else 0
        )
        unprotected_loss_cents = max(0, outstanding_cents - sale_proceeds_cents)
        net_recovery_cents = max(
            0, sale_proceeds_cents + rvi_payout_cents - rvi_premium_cents
        )
        rvi_protected_loss_cents = max(0, outstanding_cents - net_recovery_cents)
        rvi_claim = dict(
            sale_proceeds_cents=sale_proceeds_cents,
            rvi_floor_cents=rvi_floor_cents,
            rvi_premium_cents=rvi_premium_cents,
            payment_status="CALCULATED_NOT_RECEIVED",
            oem_warranty_active=oem_warranty_active,
            has_index_lapse_exclusion=has_index_lapse_exclusion,
            eligible=eligible,
            ineligible_reasons=ineligible_reasons,
            edp_property_payout_cents=edp_payout_cents,
            vendor_backstop_resale_payout_cents=vendor_backstop_payout_cents,
            rvi_payout_cents=rvi_payout_cents,
            unprotected_lender_loss_cents=unprotected_loss_cents,
            rvi_protected_lender_loss_cents=rvi_protected_loss_cents,
        )

    return dict(
        oracle_value_usd=oracle_value_usd,
        oracle_manifest=oracle_manifest,
        unit_count=unit_count,
        collateral_value_cents=collateral_value_cents,
        outstanding_cents=outstanding_cents,
        ltv_limit_pct=ltv_limit_pct,
        economic_ltv_pct=economic_ltv_pct,
        covenant_breached=covenant_breached,
        cure_shortfall_cents=cure_shortfall_cents,
        rvi_claim=rvi_claim,
    )


@router.post("/collateral-remarks", status_code=201)
async def create_remark(
    deal_id: str,
    body: RemarkRequest,
    request: Request,
    s: AsyncSession = Depends(db),
):
    from .security.access import require_resource_grant

    require_resource_grant(
        request,
        "oracle_index",
        f"resale_ltv/{body.sku}",
        "read",
        hide_existence=True,
    )
    await lock_deal(s, deal_id)
    if body.oracle_family != "resale_ltv":
        raise HTTPException(
            422,
            "Collateral re-marks require a locked resale_ltv oracle print; rental_dscr cannot mark collateral LTV.",
        )
    deal = await find(s, Deal, deal_id)
    tick = await s.scalar(
        select(Print).where(
            Print.family == "resale_ltv",
            Print.sku == body.sku,
            Print.day == body.oracle_day,
        )
    )
    if not tick or not tick.data.get("locked"):
        raise HTTPException(
            422,
            "Locked resale_ltv oracle print not found for this SKU and settlement day.",
        )

    existing = await s.scalar(
        select(CollateralRemark).where(
            CollateralRemark.deal_id == deal_id,
            CollateralRemark.reference == body.reference,
        )
    )
    opening = await s.get(FacilityOpening, deal_id)
    if opening:
        _, _, balance, _ = await ledger(s, deal_id, opening.data)
        outstanding_cents = balance["total_outstanding_cents"] + balance["total_reserved_cents"]
    else:
        outstanding_cents = int(round(deal.data.get("principal", 0) * 100))

    calc = evaluate_remark(
        oracle_value_usd=float(tick.data["value"]),
        oracle_manifest=tick.data["manifest"],
        unit_count=body.unit_count,
        outstanding_cents=outstanding_cents,
        ltv_limit_pct=body.ltv_limit_pct,
        sale_proceeds_cents=body.sale_proceeds_cents,
        rvi_floor_cents=body.rvi_floor_cents,
        rvi_premium_cents=body.rvi_premium_cents,
        oem_warranty_active=body.oem_warranty_active,
        has_index_lapse_exclusion=body.has_index_lapse_exclusion,
    )
    core = dict(
        deal_id=deal_id,
        reference=body.reference,
        oracle_family="resale_ltv",
        sku=body.sku,
        oracle_day=body.oracle_day,
        **calc,
    )
    digest = sha256(canonical(core)).hexdigest()
    if existing:
        if existing.data.get("remark_sha256") == digest:
            from .security.audit import link_request_resource

            link_request_resource(
                s,
                request,
                action="record_collateral_remark",
                resource_type="deal",
                resource_id=deal_id,
            )
            link_request_resource(
                s,
                request,
                action="read_oracle_print",
                resource_type="oracle_index",
                resource_id=f"resale_ltv/{body.sku}",
            )
            link_request_resource(
                s,
                request,
                action="record_collateral_remark",
                resource_type="collateral_remark",
                resource_id=existing.id,
            )
            return {"id": existing.id, **existing.data}
        raise HTTPException(409, "Use a distinct reference for a new collateral re-mark")

    payload = dict(
        **core,
        remark_sha256=digest,
        recorded_by=identity(request),
        recorded_at=utc().isoformat(),
    )
    key = str(uuid5(NAMESPACE_URL, f"collateral_remark/{deal_id}/{body.reference}"))
    row = CollateralRemark(id=key, deal_id=deal_id, reference=body.reference, data=payload)
    s.add(row)
    await s.flush()
    from .security.audit import link_request_resource

    link_request_resource(
        s,
        request,
        action="record_collateral_remark",
        resource_type="deal",
        resource_id=deal_id,
    )
    link_request_resource(
        s,
        request,
        action="read_oracle_print",
        resource_type="oracle_index",
        resource_id=f"resale_ltv/{body.sku}",
    )
    link_request_resource(
        s,
        request,
        action="record_collateral_remark",
        resource_type="collateral_remark",
        resource_id=row.id,
    )
    return {"id": row.id, **payload}


@router.get("/collateral-remarks")
async def list_remarks(deal_id: str, s: AsyncSession = Depends(db)):
    await find(s, Deal, deal_id)
    rows = await s.scalars(
        select(CollateralRemark)
        .where(CollateralRemark.deal_id == deal_id)
        .order_by(CollateralRemark.id)
    )
    return [{"id": r.id, **r.data} for r in rows]
