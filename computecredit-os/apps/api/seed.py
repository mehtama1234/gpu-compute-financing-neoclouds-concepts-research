"""Idempotent demo portfolio with labeled model scenarios and cited benchmarks."""

import asyncio
from datetime import timedelta
from uuid import NAMESPACE_URL, uuid5
from .db import (
    Deal,
    Case,
    Telemetry,
    Invoice,
    Asset,
    Session,
    Document,
    Policy,
    Offtake,
    Colo,
    Print,
    utc,
)
from .oracle import Window, settle
from packages.clause_rules.engine import audit
from .draw_demo import seed_draw


def key(name):
    return str(uuid5(NAMESPACE_URL, "computecredit/demo/" + name))


async def seed():
    now = utc()
    async with Session.begin() as s:
        for i, (name, source, benchmark, util) in enumerate(
            [
                (
                    "Meridian · IG offtake",
                    "Houlihan Lokey Q1 2026",
                    "SOFR + 225 bps",
                    85,
                ),
                (
                    "Aster · RVI bridge",
                    "GPU Residual Value Report 2026",
                    "Dell resale premium 18%",
                    69.79,
                ),
                (
                    "Cinder · stressed deployment",
                    "ModulEdge",
                    "55% utilization stress",
                    55,
                ),
            ]
        ):
            id = key(name)
            if await s.get(Deal, id):
                continue
            stressed = i == 2
            data = dict(
                source="research/papers-and-findings/PAPERS-AND-FILINGS-LEDGER.md",
                source_sha256_lf="0e703a14bc11c6e5822773098601980c11ee07371eb7c989ef0e8aa465acdf9e",
                entry=source,
                benchmark=benchmark,
                demo=True,
                principal=100_000_000 if i == 0 else 80_000_000,
                rate=0.065 if i == 0 else 0.095,
                annual_revenue=48_000_000,
                tenor_months=9 if i == 1 else 36,
                start=str(now.date()),
                days=[90 if stressed else 45, 30, 25, 20],
                standby=14000,
                cutoff=str(now.date() + timedelta(days=150)),
                case_id=key(name + "case"),
            )
            s.add(Deal(id=id, name=name, data=data))
            await s.flush()
            s.add(
                Case(
                    id=data["case_id"], deal_id=id, trigger="borrower_default", data={}
                )
            )
            s.add(
                Asset(
                    deal_id=id,
                    serial="DEMO-H100-" + str(i + 1),
                    data={
                        "sku": "H100",
                        "ucc_serial": "DEMO-H100-" + str(i + 1),
                        "demo": True,
                    },
                )
            )
            s.add(
                Policy(
                    deal_id=id,
                    data={"product": "RVI" if i == 1 else "EDP", "scenario": True},
                )
            )
            for kind, body, model in [
                (
                    "offtake",
                    "Fixed monthly fee under the order form. Payment without offset.",
                    Offtake,
                ),
                (
                    "colocation",
                    "Provider retains surplus proceeds. Liability limited to three months of fees."
                    if i
                    else "Landlord waives competing liens. Lender may access equipment.",
                    Colo,
                ),
            ]:
                from hashlib import sha256

                digest = sha256(body.encode()).hexdigest()
                result = dict(
                    kind=kind, text=body, digest=digest, findings=audit(kind, body)
                )
                s.add(Document(deal_id=id, kind=kind, digest=digest, data=result))
                s.add(model(deal_id=id, data=result))
            for j in range(3):
                month_index = now.year * 12 + now.month - 1 - (2 - j)
                s.add(
                    Invoice(
                        deal_id=id,
                        days_to_pay=30 + (10 * j if stressed else 0),
                        ts=now.replace(
                            year=month_index // 12, month=month_index % 12 + 1, day=1
                        ),
                        data={"simulated": True},
                    )
                )
                s.add(
                    Telemetry(
                        deal_id=id,
                        ts=now - timedelta(minutes=2 - j),
                        utilization=util,
                        data=dict(
                            simulated=True,
                            runway=9 if stressed else 18,
                            deferral=stressed,
                            dscr=0.58 if stressed else 1.29,
                            ltv=93.5 if stressed else 70,
                            limit=80,
                            arrears=stressed,
                            serial_drift=False,
                        ),
                    )
                )
        aster_id = key("Aster · RVI bridge")
        await seed_draw(s, aster_id)
        from .facility import seed_opening
        await seed_opening(s, aster_id)
        for family, price in [("rental_dscr", 3), ("resale_ltv", 10000)]:
            for offset in range(7, 0, -1):
                day = now.date() - timedelta(days=offset)
                id = key(f"{family}/{day}")
                if await s.get(Print, id):
                    continue
                trades = [
                    dict(
                        reference=f"demo-{family}-{day}-{j}",
                        participant=f"demo-{j}",
                        family=family,
                        sku="H100",
                        day=day - timedelta(days=j % 3),
                        price=round(
                            price
                            * (
                                1
                                + (
                                    offset * 0.015
                                    if family == "resale_ltv"
                                    else -offset * 0.005
                                )
                            ),
                            2,
                        ),
                        volume=12,
                        arm_length=True,
                    )
                    for j in range(10)
                ]
                window = Window(
                    family=family, sku="H100", day=day, trades=trades, synthetic=True
                )
                s.add(
                    Print(
                        id=id,
                        family=family,
                        sku="H100",
                        day=str(day),
                        data={**settle(window), "simulated": True},
                    )
                )


if __name__ == "__main__":
    asyncio.run(seed())
