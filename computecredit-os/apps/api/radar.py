import asyncio
import os
from datetime import date, datetime, timedelta, timezone
from typing import Annotated
from fastapi import APIRouter, Depends, HTTPException, Request, WebSocket, WebSocketDisconnect
from sqlalchemy import select, extract, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from .db import (
    Deal,
    Invoice,
    Session,
    Telemetry,
    FacilityStatement,
    StatementDisposition,
    Case,
    db,
    utc,
)
from .recovery import BRANCHES
from .deals import find
from .security.kms_escrow import custodian
from .schema import RequestModel
from pydantic import Field
from pathlib import Path
from packages.telemetry.source_attestation import (
    load_pinned_trust_bundle as load_telemetry_source_trust_bundle,
    verify_source_attestation,
)

router = APIRouter(prefix="/radar")


class Reading(RequestModel):
    utilization: float = Field(ge=0, le=100)
    runway: float = Field(ge=0)
    dscr: float = Field(ge=0)
    ltv: float = Field(ge=0)
    limit: float = Field(gt=0)
    arrears: bool
    serial_drift: bool
    deferral: bool
    observed_at: datetime | None = None
    source_reference: str | None = Field(default=None, max_length=200)
    source_observation_id: str | None = Field(default=None, max_length=160)
    source_attestation: dict[str, str] | None = None


def _configured_telemetry_source_trust_bundle(required=False):
    path = os.getenv("TELEMETRY_SOURCE_TRUST_BUNDLE_PATH", "").strip()
    digest = os.getenv("TELEMETRY_SOURCE_TRUST_BUNDLE_SHA256", "").strip()
    if bool(path) != bool(digest):
        raise HTTPException(503, "Telemetry source trust configuration is unavailable")
    if not path:
        if required:
            raise HTTPException(503, "Telemetry source trust configuration is unavailable")
        return None, None
    try:
        return load_telemetry_source_trust_bundle(Path(path), digest)
    except (OSError, UnicodeDecodeError, ValueError):
        raise HTTPException(503, "Telemetry source trust configuration is unavailable")


@router.post("/{key}/telemetry", status_code=201)
async def record(
    key: str,
    body: Reading,
    request: Request,
    actor: str = Depends(custodian),
    s: AsyncSession = Depends(db),
):
    await find(s, Deal, key)
    received_at = utc()
    payload = body.model_dump(mode="json")
    observed_at = payload.pop("observed_at")
    source_reference = payload.pop("source_reference")
    source_observation_id = payload.pop("source_observation_id")
    source_attestation = payload.pop("source_attestation")
    source_claim = {
        **payload,
        "observed_at": observed_at,
        "source_reference": source_reference,
        "facility_reference": key,
        "source_observation_id": source_observation_id,
    }
    source_verification = {"status": "UNVERIFIED_DECLARATION"}
    production = os.getenv("COMPUTECREDIT_MODE") == "production"
    trust_bundle, trust_bundle_sha256 = _configured_telemetry_source_trust_bundle(
        required=production
    )
    if source_attestation is None and production:
        raise HTTPException(422, "Production telemetry requires a source signature")
    if production and not source_observation_id:
        raise HTTPException(422, "Production telemetry requires a source observation ID")
    if source_attestation is not None:
        if not source_observation_id:
            raise HTTPException(422, "Signed telemetry requires a source observation ID")
        if trust_bundle is None:
            source_verification = {"status": "UNVERIFIED_NO_TRUST_BUNDLE"}
        else:
            try:
                verified = verify_source_attestation(
                    source_claim,
                    source_attestation,
                    trust_bundle,
                    expected_bundle_sha256=trust_bundle_sha256,
                    allow_retired=False,
                )
            except ValueError as exc:
                raise HTTPException(422, "Telemetry source signature is invalid") from exc
            source_verification = {
                **verified,
                "status": "SOURCE_SIGNATURE_VERIFIED",
            }
    if source_observation_id and await s.scalar(
        select(Telemetry.id)
        .where(
            Telemetry.deal_id == key,
            Telemetry.source_observation_id == source_observation_id,
        )
        .limit(1)
    ):
        raise HTTPException(409, "Telemetry source observation was already recorded")
    row = Telemetry(
        deal_id=key,
        utilization=body.utilization,
        ts=received_at,
        source_observation_id=source_observation_id,
        data={
            **{k: v for k, v in payload.items() if k != "utilization"},
            "actor": actor,
            "observed_at": observed_at,
            "source_reference": source_reference,
            "source_observation_id": source_observation_id,
            "source_attestation": source_attestation,
            "source_verification": source_verification,
        },
    )
    s.add(row)
    try:
        await s.flush()
    except IntegrityError:
        await s.rollback()
        if source_observation_id and await s.scalar(
            select(Telemetry.id)
            .where(
                Telemetry.deal_id == key,
                Telemetry.source_observation_id == source_observation_id,
            )
            .limit(1)
        ):
            raise HTTPException(409, "Telemetry source observation was already recorded")
        raise
    from .security.audit import link_request_resource

    for resource_type, resource_id in (("deal", key), ("telemetry", row.id)):
        link_request_resource(
            s,
            request,
            action="record_telemetry",
            resource_type=resource_type,
            resource_id=resource_id,
        )
    return {"id": row.id, "ts": row.ts}


def schedule(d):
    start = date.fromisoformat(d["start"])
    end = start
    stages = []
    for name, days in zip(
        ("Substation", "Liquid cooling", "OEM delivery", "Burn-in"),
        d["days"],
        strict=True,
    ):
        stages.append(dict(name=name, start=str(end), days=days))
        end += timedelta(days=days)
    return dict(
        stages=stages,
        rfs=str(end),
        cutoff=d["cutoff"],
        late=end > date.fromisoformat(d["cutoff"]),
        daily_carry=round(d["principal"] * d["rate"] / 365 + d["standby"], 2),
    )


class PlanInput(RequestModel):
    start: date
    outside_delivery_cutoff_date: date
    days: list[Annotated[int, Field(ge=0, le=3650)]] = Field(min_length=4, max_length=4)
    standby_usd_per_day: float = Field(ge=0)


@router.post("/{key}/critical-path")
async def set_plan(
    key: str, b: PlanInput, request: Request, s: AsyncSession = Depends(db)
):
    deal = await find(s, Deal, key)
    if b.outside_delivery_cutoff_date < b.start:
        raise HTTPException(422, "Delivery cutoff precedes construction start")
    deal.data = {
        **deal.data,
        "start": str(b.start),
        "cutoff": str(b.outside_delivery_cutoff_date),
        "days": b.days,
        "standby": b.standby_usd_per_day,
    }
    from .security.audit import link_request_resource

    link_request_resource(
        s,
        request,
        action="configure_critical_path",
        resource_type="deal",
        resource_id=key,
    )
    return schedule(deal.data)


class PaidInvoice(RequestModel):
    reference: str = Field(min_length=1)
    invoiced_on: date
    paid_on: date
    paid_usd: float = Field(gt=0)


def _link_invoice_write(session, request, deal_id, invoice_id):
    from .security.audit import link_request_resource

    for resource_type, resource_id in (("deal", deal_id), ("invoice", invoice_id)):
        link_request_resource(
            session,
            request,
            action="record_invoice",
            resource_type=resource_type,
            resource_id=resource_id,
        )


@router.post("/{key}/invoices", status_code=201)
async def record_invoice(
    key: str, b: PaidInvoice, request: Request, s: AsyncSession = Depends(db)
):
    from uuid import uuid5, NAMESPACE_URL

    await find(s, Deal, key)
    if b.paid_on < b.invoiced_on:
        raise HTTPException(422, "Payment precedes invoice")
    reference = str(uuid5(NAMESPACE_URL, key + "/invoice/" + b.reference))
    data = b.model_dump(mode="json")
    prior = await s.get(Invoice, reference)
    if prior:
        if prior.data != data:
            raise HTTPException(409, "Invoice reference already recorded")
        _link_invoice_write(s, request, key, prior.id)
        return {"id": prior.id, "days_to_pay": prior.days_to_pay}
    row = Invoice(
        id=reference,
        deal_id=key,
        data=data,
        ts=datetime.combine(b.paid_on, datetime.min.time(), tzinfo=timezone.utc),
        days_to_pay=(b.paid_on - b.invoiced_on).days,
    )
    s.add(row)
    _link_invoice_write(s, request, key, row.id)
    return {"id": reference, "days_to_pay": row.days_to_pay}


@router.get("/{key}/critical-path")
async def path(key: str, s: AsyncSession = Depends(db)):
    deal = await find(s, Deal, key)
    if "days" not in deal.data:
        return {"stages": [], "status": "Awaiting schedule"}
    return schedule(deal.data)


async def snapshot(key, s):
    deal = await find(s, Deal, key)
    t = await s.scalar(
        select(Telemetry)
        .where(Telemetry.deal_id == key)
        .order_by(Telemetry.ts.desc())
        .limit(1)
    )
    month = extract("year", Invoice.ts) * 12 + extract("month", Invoice.ts)
    invoices = (
        await s.execute(
            select(month, func.avg(Invoice.days_to_pay))
            .where(Invoice.deal_id == key)
            .group_by(month)
            .order_by(month.desc())
            .limit(3)
        )
    ).all()
    a = t.data if t else {}
    from packages.draw_policy.telemetry_freshness import assess_telemetry_freshness

    try:
        max_age_seconds = int(
            os.getenv("COMPUTECREDIT_TELEMETRY_MAX_AGE_SECONDS", "86400")
        )
    except ValueError:
        max_age_seconds = None
    assessed_at = utc().isoformat()
    telemetry_freshness = assess_telemetry_freshness(
        a.get("observed_at"), assessed_at, max_age_seconds
    )
    source_verification = a.get("source_verification") or {
        "status": "UNVERIFIED_DECLARATION"
    }
    telemetry_observation = (
        {
            "claim": {
                "utilization": t.utilization,
                "runway": a.get("runway"),
                "dscr": a.get("dscr"),
                "ltv": a.get("ltv"),
                "limit": a.get("limit"),
                "arrears": a.get("arrears"),
                "serial_drift": a.get("serial_drift"),
                "deferral": a.get("deferral"),
                "observed_at": a.get("observed_at"),
                "source_reference": a.get("source_reference"),
                "source_observation_id": a.get("source_observation_id"),
                "facility_reference": key,
            },
            "attestation": a.get("source_attestation"),
            "verification": source_verification,
        }
        if t
        else None
    )
    imported, exceptions = (
        await s.execute(
            select(
                func.count(FacilityStatement.id),
                func.sum(FacilityStatement.exception_count),
            ).where(FacilityStatement.deal_id == key)
        )
    ).one()
    disposed = await s.scalar(
        select(func.count(StatementDisposition.id)).where(
            StatementDisposition.deal_id == key
        )
    )
    escalated = (
        await s.execute(
            select(Case.step, Case.trigger)
            .join(StatementDisposition, StatementDisposition.case_id == Case.id)
            .where(StatementDisposition.deal_id == key)
        )
    ).all()
    active_cases = sum(step < len(BRANCHES[trigger]) for step, trigger in escalated)
    conditions = [
        (
            "Telemetry freshness",
            True
            if telemetry_freshness["status"] == "FRESH"
            else False
            if telemetry_freshness["status"]
            in {"STALE", "FUTURE", "POLICY_INVALID"}
            else None,
        ),
        (
            "Days-to-pay drift",
            invoices[0][1] > invoices[1][1] > invoices[2][1]
            if len(invoices) == 3 and invoices[0][0] - invoices[2][0] == 2
            else None,
        ),
        ("Offtaker runway", a["runway"] < 12 if "runway" in a else None),
        ("Delivery deferral", a.get("deferral")),
        ("Debt service coverage", a["dscr"] <= 1 if "dscr" in a else None),
        (
            "Quarterly LTV",
            a["ltv"] > a["limit"] if "ltv" in a and "limit" in a else None,
        ),
        ("Utility arrears", a.get("arrears")),
        ("Competing filings or serial drift", a.get("serial_drift")),
        (
            "Servicing statement exceptions",
            bool((exceptions or 0) - disposed + active_cases) if imported else None,
        ),
    ]
    return dict(
        deal_id=deal.id,
        ts=t.ts.isoformat() if t else None,
        utilization=t.utilization if t else None,
        telemetry_freshness=telemetry_freshness,
        telemetry_observation=telemetry_observation,
        telemetry_source_reference=a.get("source_reference"),
        telemetry_source_observation_id=a.get("source_observation_id"),
        telemetry_source_status=(source_verification["status"] if t else "NOT_REPORTED"),
        breakeven=69.79,
        signals=[
            dict(name=n, status="UNKNOWN" if b is None else "BLOCKER" if b else "PASS")
            for n, b in conditions
        ],
    )


@router.get("/{key}/alerts")
async def alerts(key: str, s: AsyncSession = Depends(db)):
    return await snapshot(key, s)


@router.websocket("/{key}/stream")
async def stream(ws: WebSocket, key: str):
    protocol = (
        "computecredit" if "computecredit" in ws.scope.get("subprotocols", []) else None
    )
    await ws.accept(subprotocol=protocol)
    try:
        while True:
            async with Session() as s:
                if not await s.get(Deal, key):
                    await ws.close(code=1008)
                    return
                await ws.send_json(await snapshot(key, s))
            await asyncio.sleep(2)
    except WebSocketDisconnect:
        return
