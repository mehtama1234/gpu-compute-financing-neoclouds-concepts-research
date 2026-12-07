"""Fictional document extracts used for the Aster draw walkthrough."""

from .draws import prepare, save_source
from packages.draw_policy.review import DrawRequest, EvidenceInput


async def seed_draw(session, deal_id):
    from sqlalchemy import select
    from .db import DrawEvidence, DrawReview

    prior_reviews = await session.scalars(
        select(DrawReview)
        .where(
            DrawReview.deal_id == deal_id,
            DrawReview.data["prepared_by"].as_string() == "demo fixture",
        )
    )
    for prior in prior_reviews:
        evidence_ids = prior.data.get("evidence_ids", [])
        if not evidence_ids:
            continue
        evidence_rows = list(
            await session.scalars(
                select(DrawEvidence).where(DrawEvidence.id.in_(evidence_ids))
            )
        )
        if len(evidence_rows) == len(evidence_ids) and all(
            item.data.get("synthetic") is True for item in evidence_rows
        ):
            return
    rows = []
    for rack, amount, due in [
        ("A-01", 125000000, "2026-11-22"),
        ("A-02", 75000000, "2026-12-09"),
    ]:
        order = "AST-17"
        rows.append({"rack": rack, "order": order, "requested_cents": amount})
        snippets = [
            (
                "signed_order",
                "Executed order AST-17",
                "Customer and SPV",
                "2026-11-01",
                "2026-11-30",
                f"{rack} is eligible at shipment, subject to ready-for-service by 2026-11-30.",
            ),
            (
                "shipment",
                "OEM dispatch receipt",
                "OEM logistics",
                "2026-11-18",
                "2026-11-18",
                f"{rack} shipped on 2026-11-18.",
            ),
            (
                "site_schedule",
                "Site delivery update",
                "Colocation operator",
                "2026-11-19",
                due,
                f"Ready-for-service for {rack} is forecast for {due}.",
            ),
        ]
        if rack == "A-02":
            snippets.append(
                (
                    "extension_email",
                    "Extension discussion",
                    "Customer procurement",
                    "2026-11-20",
                    "2026-12-15",
                    "We can discuss a December 15 extension for A-02. An amendment has yet to be signed.",
                )
            )
        for kind, title, issuer, issued, fact, quote in snippets:
            evidence = EvidenceInput(
                rack=rack,
                order=order,
                kind=kind,
                title=title,
                issuer=issuer,
                issued_on=issued,
                available_on=issued,
                fact_date=fact,
                milestone="shipment" if kind == "signed_order" else None,
                text=f"SIMULATED SOURCE • {title}\nOrder {order}\n{quote}",
                synthetic=True,
                excerpt=quote,
            )
            await save_source(session, deal_id, evidence, "demo fixture")
    return await prepare(
        session,
        deal_id,
        DrawRequest(reference="Aster / Draw 04", as_of="2026-11-20", racks=rows),
        "demo fixture",
    )
