"""Deterministic review rules. Offsets reference extracted Unicode text."""

import re

CATALOG = {
    "colocation": "Landlord waiver\tlandlord (?:waives|waiver)\tlandlord (?:retains|refuses)\tObtain a signed landlord lien waiver.\nCollateral access\tlender (?:may|shall have the right to) access\tdeny access\tGrant the lender access to identified equipment.\nSurplus proceeds\treturn.{0,30}surplus\t(?:keep|retain)\\w* (?:all |the )?(?:surplus|proceeds)\tReturn sale surplus after allowed expenses.\nLiability cap\tliability.{0,35}(?:12|twelve) months\t(?:three|3)[ -]months?.{0,25}(?:fees|liability)\tIncrease the cap and confirm excess coverage.\nPower ratchet\tdownward adjustment\tfive[ -]minute\tAllow downward adjustments to measured demand.\nLicense grant\tlicense to occupy\t\tIdentify the licensed footprint and term.\nProvider entry\tprior notice of entry\t\tRequire notice of non-emergency entry.\nRelocation\tconsent to relocat\trelocate without consent\tRequire consent and provider-funded migration.\nPower allocation\tcommitted (?:power|kilowatts)\t\tReserve minimum power by rack.\nEscalation\tannual escalation cap\tupward.only\tSet an annual escalation ceiling.\nMetering\tmetered consumption\t\tSpecify meter and dispute procedures.\nUtility pass-through\tdocumented utility costs\t\tRequire evidence of utility charges.\nRedundant feeds\tredundant feeds\t\tSpecify independent power feeds.\nCooling\tcooling capacity\t\tState supported rack heat load.\nTemperature\ttemperature range\t\tDefine thermal operating limits.\nUptime\tavailability commitment\t\tSpecify measurable uptime.\nService credits\tservice credit\t\tDefine outage credit calculation.\nClaim window\tcredit request within\t\tSet a reasonable credit claim window.\nScheduled maintenance\tmaintenance notice\t\tRequire advance maintenance notice.\nForce majeure\tforce majeure\t\tDefine exclusions and restoration obligations.\nInsurance\treplacement cost\t\tRequire replacement-cost cover.\nLoss payee\tlender.{0,20}loss payee\t\tName lender as loss payee.\nSubrogation\twaiver of subrogation\t\tSpecify insurance subrogation terms.\nConsequential loss\tconsequential damages\t\tAllocate business interruption exposure.\nEarly exit\ttermination charge\t\tCap early termination charges.\nRenewal\trenewal notice\t\tSet an explicit non-renewal window.\nLate payment\tlate payment notice\t\tRequire delinquency notice.\nSuspension\tnotice before suspension\t\tGive lenders notice before disconnection.\nCure\tlender.{0,24}cure\t\tGive the lender an independent cure period.\nRemoval\tequipment removal period\t\tAllow time to remove the fleet.\nLien priority\tsubordinat.{0,24}lien\t\tSubordinate provider liens to financed assets.\nStep-in\tbackup operator.{0,24}(?:may|authorized)\t\tAuthorize a named backup operator.".splitlines(),
    "offtake": "No offset\twithout (?:set.?off|offset)\tmay (?:set.?off|offset)\tRequire payment without offset.\nOrder form\torder form\t\tAttach the signed order form.\nCommitted revenue\ttake.or.pay\ton.demand only\tSet a minimum payment commitment.\nPricing\tfixed monthly fee\t\tFix the billed unit and price.\nPrepayment\tprepayment\trefundable on demand\tSpecify prepayment credit and refund conditions.\nLetter of credit\tletter of credit\t\tSpecify drawable credit support.\nInvoice timing\tnet [0-9]+\t\tSet a payment deadline.\nService level\tfuture service credits\thardware.specific\tCap remedies at future service credits.\nSLA termination\tcure before termination\tsix consecutive months\tRequire cure before material-adverse-change termination.\nDelivery cutoff\toutside delivery date\t\tSpecify cutoff date and cure rights.\nForce majeure\tdelayed but not excused\texempt from payment\tPreserve accrued payment obligations.\nAssignment\tassignment to.{0,20}lender\t\tPermit assignment to the secured lender.".splitlines(),
}


def audit(kind, text):
    findings = []
    for index, rule in enumerate(CATALOG[kind], 1):
        title, positive, adverse, redline = parse(rule)
        risk = re.search(adverse, text, re.I) if adverse else None
        hit = risk or re.search(positive, text, re.I)
        negated = False
        if hit and not risk:
            prefix = text[max(0, hit.start() - 32) : hit.start()]
            suffix = text[hit.end() : hit.end() + 42]
            negated = bool(
                re.search(
                    r"\b(no|without|excludes|denies)\s+(?:a\s+|the\s+)?$", prefix, re.I
                )
                or re.match(
                    r"\s+(?:is\s+|was\s+)?(?:missing|unsigned|denied|not\s+(?:signed|required|granted))\b",
                    suffix,
                    re.I,
                )
            )
        critical = title in {
            "No offset",
            "Landlord waiver",
            "Collateral access",
            "Surplus proceeds",
        }
        status = (
            "BLOCKER"
            if risk or (critical and (not hit or negated))
            else "PASS"
            if hit and not negated
            else "WARN"
        )
        findings.append(
            dict(
                id=f"{kind}-{index:02}",
                title=title,
                status=status,
                span=list(hit.span()) if hit else None,
                excerpt=hit.group() if hit else None,
                redline=redline if status != "PASS" else "",
            )
        )
    return findings


def parse(rule):
    # Field delimiter is a tab. Regex alternatives remain part of their field.
    return rule.split("\t")
