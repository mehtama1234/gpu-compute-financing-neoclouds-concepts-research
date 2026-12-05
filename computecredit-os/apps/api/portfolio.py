"""Goal 2: Global UCC-1 serial uniqueness, cross-facility exposure graph, and host/offtaker contagion alerts."""

from collections import defaultdict
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from .db import Asset, Case, Colo, Deal, Offtake, Telemetry, db
from .deals import find
from .schema import RequestModel
from .security.audit import link_request_resource

router = APIRouter()


class AssetRegistration(RequestModel):
    serial: str = Field(min_length=2, max_length=120)
    sku: str = Field(min_length=1, max_length=50)
    oem: str = Field(min_length=1, max_length=80)
    rack: str = Field(min_length=1, max_length=80)
    colocation_host: str = Field(min_length=1, max_length=120)
    offtaker: str = Field(min_length=1, max_length=120)
    ucc1_filing: str = Field(min_length=1, max_length=120)


@router.post("/deals/{deal_id}/assets", status_code=201)
async def register_asset(
    deal_id: str,
    body: AssetRegistration,
    request: Request,
    s: AsyncSession = Depends(db),
):
    await find(s, Deal, deal_id)
    existing = await s.scalar(select(Asset).where(Asset.serial == body.serial))
    if existing:
        if existing.deal_id == deal_id:
            link_request_resource(s, request, action="add_assets", resource_type="asset", resource_id=existing.id)
            link_request_resource(s, request, action="add_assets", resource_type="deal", resource_id=deal_id)
            return {"id": existing.id, "deal_id": existing.deal_id, "serial": existing.serial, **existing.data}
        from .security.access import require_resource_grant

        try:
            require_resource_grant(
                request,
                "deal",
                existing.deal_id,
                "read_deal",
                hide_existence=True,
            )
        except HTTPException as exc:
            if exc.status_code != 404:
                raise
            raise HTTPException(
                409, "Double-pledge blocked: this serial is already encumbered."
            ) from exc
        raise HTTPException(
            409,
            f"Double-pledge blocked: serial {body.serial} is already encumbered under facility {existing.deal_id}.",
        )
    row = Asset(
        deal_id=deal_id,
        serial=body.serial,
        data=body.model_dump(exclude={"serial"}),
    )
    s.add(row)
    try:
        await s.flush()
    except IntegrityError as exc:
        raise HTTPException(
            409, f"Double-pledge blocked: serial {body.serial} already registered."
        ) from exc
    link_request_resource(s, request, action="add_assets", resource_type="asset", resource_id=row.id)
    link_request_resource(s, request, action="add_assets", resource_type="deal", resource_id=deal_id)
    return {"id": row.id, "deal_id": deal_id, "serial": row.serial, **row.data}


async def build_exposure_graph(
    s: AsyncSession, deal_ids: set[str] | None = None
) -> dict:
    """Build a graph over all facilities, or a caller-authorized facility subset."""

    def scoped(statement, model):
        if deal_ids is None:
            return statement
        key_column = Deal.id if model is Deal else model.deal_id
        return statement.where(key_column.in_(deal_ids))

    deals = {
        d.id: d
        for d in await s.scalars(
            scoped(select(Deal).order_by(Deal.id), Deal)
        )
    }
    assets = list(
        await s.scalars(scoped(select(Asset).order_by(Asset.serial), Asset))
    )
    colos = list(await s.scalars(scoped(select(Colo).order_by(Colo.id), Colo)))
    offtakes = list(
        await s.scalars(scoped(select(Offtake).order_by(Offtake.id), Offtake))
    )
    cases = list(await s.scalars(scoped(select(Case).order_by(Case.id), Case)))

    # Latest telemetry per deal to detect host utility arrears
    arrears_deals = set()
    for deal_id in deals:
        t = await s.scalar(
            select(Telemetry)
            .where(Telemetry.deal_id == deal_id)
            .order_by(Telemetry.ts.desc())
            .limit(1)
        )
        if t and t.data.get("arrears"):
            arrears_deals.add(deal_id)

    active_case_deals = {c.deal_id: c.trigger for c in cases}

    host_deals: dict[str, set[str]] = defaultdict(set)
    offtaker_deals: dict[str, set[str]] = defaultdict(set)
    sku_deals: dict[str, set[str]] = defaultdict(set)

    for a in assets:
        if a.data.get("colocation_host"):
            host_deals[a.data["colocation_host"]].add(a.deal_id)
        if a.data.get("offtaker"):
            offtaker_deals[a.data["offtaker"]].add(a.deal_id)
        if a.data.get("sku"):
            sku_deals[a.data["sku"]].add(a.deal_id)
    for c in colos:
        if c.data.get("provider"):
            host_deals[c.data["provider"]].add(c.deal_id)
    for o in offtakes:
        if o.data.get("offtaker"):
            offtaker_deals[o.data["offtaker"]].add(o.deal_id)

    contagion_alerts = []
    for host, members in sorted(host_deals.items()):
        if len(members) < 2:
            continue
        stressed = sorted(
            d for d in members if d in arrears_deals or active_case_deals.get(d) == "borrower_default"
        )
        if stressed:
            exposed = sorted(members - set(stressed))
            contagion_alerts.append(
                dict(
                    vector="shared_colocation_host",
                    entity=host,
                    source_deals=stressed,
                    exposed_deals=exposed,
                    severity="BLOCKER",
                    reason=f"Shared colocation host '{host}' has utility arrears or borrower default on {len(stressed)} facility(ies), exposing {len(exposed)} peer facility(ies).",
                )
            )

    for buyer, members in sorted(offtaker_deals.items()):
        if len(members) < 2:
            continue
        stressed = sorted(
            d for d in members if active_case_deals.get(d) == "offtaker_default"
        )
        if stressed:
            exposed = sorted(members - set(stressed))
            contagion_alerts.append(
                dict(
                    vector="shared_offtaker",
                    entity=buyer,
                    source_deals=stressed,
                    exposed_deals=exposed,
                    severity="BLOCKER",
                    reason=f"Shared offtaker '{buyer}' has an active offtaker_default case on {len(stressed)} facility(ies), exposing {len(exposed)} peer facility(ies).",
                )
            )

    return dict(
        total_facilities=len(deals),
        total_registered_serials=len(assets),
        shared_colocation_hosts=[
            dict(host=h, deal_ids=sorted(m), facility_count=len(m))
            for h, m in sorted(host_deals.items())
            if len(m) > 1
        ],
        shared_offtakers=[
            dict(offtaker=o, deal_ids=sorted(m), facility_count=len(m))
            for o, m in sorted(offtaker_deals.items())
            if len(m) > 1
        ],
        sku_concentration=[
            dict(sku=k, deal_ids=sorted(m), facility_count=len(m))
            for k, m in sorted(sku_deals.items())
        ],
        contagion_alerts=contagion_alerts,
    )


async def related_exposure_deal_ids(s: AsyncSession, deal_id: str) -> set[str]:
    """Resolve only facilities sharing the requested deal's host or offtaker."""
    asset_host = Asset.data["colocation_host"].as_string()
    colo_host = Colo.data["provider"].as_string()
    asset_offtaker = Asset.data["offtaker"].as_string()
    contract_offtaker = Offtake.data["offtaker"].as_string()

    hosts = {
        value
        for value in await s.scalars(
            select(asset_host).where(Asset.deal_id == deal_id)
        )
        if value
    }
    hosts.update(
        value
        for value in await s.scalars(
            select(colo_host).where(Colo.deal_id == deal_id)
        )
        if value
    )
    offtakers = {
        value
        for value in await s.scalars(
            select(asset_offtaker).where(Asset.deal_id == deal_id)
        )
        if value
    }
    offtakers.update(
        value
        for value in await s.scalars(
            select(contract_offtaker).where(Offtake.deal_id == deal_id)
        )
        if value
    )

    related = {deal_id}
    if hosts:
        related.update(
            await s.scalars(
                select(Asset.deal_id).where(asset_host.in_(hosts))
            )
        )
        related.update(
            await s.scalars(
                select(Colo.deal_id).where(colo_host.in_(hosts))
            )
        )
    if offtakers:
        related.update(
            await s.scalars(
                select(Asset.deal_id).where(asset_offtaker.in_(offtakers))
            )
        )
        related.update(
            await s.scalars(
                select(Offtake.deal_id).where(
                    contract_offtaker.in_(offtakers)
                )
            )
        )
    return related


@router.get("/portfolio/exposure-graph")
async def portfolio_exposure(request: Request, s: AsyncSession = Depends(db)):
    from .security.access import require_resource_grant

    deal_ids = list(await s.scalars(select(Deal.id).order_by(Deal.id)))
    for deal_id in deal_ids:
        require_resource_grant(
            request, "deal", deal_id, "read_exposure", hide_existence=True
        )
    return await build_exposure_graph(s)


@router.get("/deals/{deal_id}/exposure")
async def deal_exposure(
    deal_id: str, request: Request, s: AsyncSession = Depends(db)
):
    from .security.access import require_resource_grant

    require_resource_grant(
        request, "deal", deal_id, "read_exposure", hide_existence=True
    )
    try:
        await find(s, Deal, deal_id)
    except HTTPException as exc:
        if exc.status_code == 404:
            raise HTTPException(404, "Resource not found") from exc
        raise
    related_deals = await related_exposure_deal_ids(s, deal_id)
    for related_id in sorted(related_deals):
        require_resource_grant(
            request, "deal", related_id, "read_exposure", hide_existence=True
        )
    graph = await build_exposure_graph(s, deal_ids=related_deals)
    result = dict(
        deal_id=deal_id,
        shared_colocation_hosts=[
            x for x in graph["shared_colocation_hosts"] if deal_id in x["deal_ids"]
        ],
        shared_offtakers=[
            x for x in graph["shared_offtakers"] if deal_id in x["deal_ids"]
        ],
        contagion_alerts=[
            a
            for a in graph["contagion_alerts"]
            if deal_id in a["exposed_deals"] or deal_id in a["source_deals"]
        ],
    )
    related_deals = {deal_id}
    for category in ("shared_colocation_hosts", "shared_offtakers"):
        for row in result[category]:
            related_deals.update(row["deal_ids"])
    for alert in result["contagion_alerts"]:
        related_deals.update(alert["source_deals"])
        related_deals.update(alert["exposed_deals"])
    for related_id in sorted(related_deals):
        require_resource_grant(
            request, "deal", related_id, "read_exposure", hide_existence=True
        )
    return result
