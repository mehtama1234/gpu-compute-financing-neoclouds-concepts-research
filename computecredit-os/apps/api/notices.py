from datetime import timedelta


def disposition_notice(case_id, deal, serials, today):
    earliest = today + timedelta(days=10)
    return {
        "status": "Draft for secured-party and counsel review",
        "case_id": case_id,
        "proposed_notice_date": str(today),
        "earliest_proposed_disposition_date": str(earliest),
        "text": (
            f"Proposed notification of private disposition of collateral\n"
            f"To: {deal}\nFrom: [secured party and contact address]\n"
            f"Collateral: {', '.join(serials) or '[attach reconciled serial schedule]'}\n"
            f"The secured party proposes a private sale on or after {earliest}. "
            "You may request an accounting of the unpaid indebtedness. "
            "For the accounting, any applicable charge, and additional information, contact [secured party]."
        ),
        "review": [
            "Confirm governing jurisdiction and nonconsumer transaction",
            "Verify debtor, secondary obligors, secured party and recipients",
            "Confirm authority to dispose, stay relief, service method and actual sending date",
            "Recalculate earliest disposition after service; attach serial schedule",
        ],
        "authority": "UCC §§ 9-610 through 9-613",
    }
