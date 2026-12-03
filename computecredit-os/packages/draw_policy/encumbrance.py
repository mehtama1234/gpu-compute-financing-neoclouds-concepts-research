"""Citations for active rack encumbrances as of a facility decision."""


def encumbrance_sources(deal_id, opening, active):
    claims = {}
    for rack in sorted(set(opening["encumbered_racks"])):
        claims.setdefault(rack.casefold(), []).append(
            dict(
                id="opening/" + deal_id,
                label="Opening servicing statement",
                claim="Rack listed as encumbered: " + rack,
                excerpt=opening["source"],
                issuer="",
                recorded_by=opening["recorded_by"],
                issued_on=opening["as_of"],
            )
        )
    for (review_id, rack), (reserved, booked) in sorted(active.items()):
        if reserved or booked:
            claims.setdefault(rack.casefold(), []).append(
                dict(
                    id="authorization/" + review_id + "/" + rack,
                    label="Active authorization and servicing ledger",
                    claim=f"{rack}: {reserved} cents reserved; {booked} cents outstanding",
                    excerpt=f"Recorded authorization {review_id}, rack {rack}",
                    issuer="",
                    issued_on="",
                )
            )
    return claims


def facility_attribution(line, governing, remaining):
    conflicts = []
    if governing and line["borrower_claims"]:
        conflicts.append(
            dict(
                subject="encumbrance_status",
                rule="ledger_governs_over_borrower",
                governing=governing,
                competing=line["borrower_claims"],
            )
        )
    blockers = []
    if line["call"] != "FUND":
        blockers.append("Eligibility hold")
    if governing:
        blockers.append("Active encumbrance")
    if line["requested_cents"] > remaining:
        blockers.append("Insufficient whole-rack capacity")
    return dict(conflicts=conflicts, blockers=blockers)
