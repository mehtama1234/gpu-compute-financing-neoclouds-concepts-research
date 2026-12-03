from datetime import date, timedelta

import pytest


def test_recovery_sale_observations_build_synthetic_resale_print(client):
    from apps.api.db import Asset, Case, Deal, RecoveryDisposition, Session

    settlement_day = date(2025, 1, 3)

    async def prepare_dispositions():
        async with Session() as session:
            dispositions = []
            for participant_index in range(10):
                deal = Deal(
                    name=f"Zeta Synthetic Sale {participant_index}",
                    data={"principal": 100_000, "annual_revenue": 1},
                )
                session.add(deal)
                await session.flush()
                case_id = f"synthetic-case-{participant_index}"
                session.add(
                    Case(
                        id=case_id,
                        deal_id=deal.id,
                        trigger="borrower_default",
                        data={"synthetic": True},
                    )
                )
                await session.flush()
                serials = {
                    sku: [f"SYN-{participant_index}-{sku}-{unit}" for unit in range(10)]
                    for sku in ("H100", "H200")
                }
                for sku, sku_serials in serials.items():
                    for serial in sku_serials:
                        session.add(Asset(deal_id=deal.id, serial=serial, data={"sku": sku}))
                disposition = RecoveryDisposition(
                    deal_id=deal.id,
                    case_id=case_id,
                    reference=f"synthetic-sale-{participant_index}",
                    data={
                        "command": {
                            "serials": serials["H100"] + serials["H200"],
                            "proceeds_cents": 20_000_000,
                        },
                        "synthetic": True,
                    },
                )
                session.add(disposition)
                await session.flush()
                dispositions.append((disposition.id, serials))
            await session.commit()
            return dispositions

    dispositions = client.portal.call(prepare_dispositions)
    observation_ids = {"H100": [], "H200": []}
    for participant_index, (disposition_id, sku_serials) in enumerate(dispositions):
        for sku, serials in sku_serials.items():
            response = client.post(
                "/api/v1/oracle/recovery-observations",
                json={
                    "disposition_id": disposition_id,
                    "sku": sku,
                    "sale_day": str(settlement_day - timedelta(days=participant_index % 2)),
                    "serials": serials,
                    "participant": f"participant-{participant_index:04d}",
                    "unit_proceeds_cents": 1_000_000,
                    "buyer_independent": True,
                    "share_permission": True,
                    "evidence_sha256": f"{participant_index:064x}",
                    "synthetic": True,
                },
            )
            assert response.status_code == 201, response.text
            observation_ids[sku].append(response.json()["id"])

    settled = client.post(
        "/api/v1/oracle/recovery-ticks",
        json={"sku": "H100", "day": str(settlement_day), "observation_ids": observation_ids["H100"]},
    )
    assert settled.status_code == 201, settled.text
    assert settled.json()["value"] == 10_000
    assert settled.json()["volume"] == 100
    assert settled.json()["max_share_pct"] == 10
    assert settled.json()["synthetic"] is True

    mixed = client.post(
        "/api/v1/oracle/recovery-ticks",
        json={"sku": "H100", "day": str(settlement_day), "observation_ids": observation_ids["H100"][:9]},
    )
    assert mixed.status_code == 422
    index = client.get("/api/v1/oracle/indices/resale_ltv/H100").json()
    recovery_print = next(tick for tick in index if tick["day"] == str(settlement_day))
    assert recovery_print["synthetic"] is True
    assert len(recovery_print["source_observation_ids"]) == 10
