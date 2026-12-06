"""Versioned whole-rack eligibility policy. All amounts are integer USD cents."""

from datetime import date
from typing import Annotated, Literal

from pydantic import AwareDatetime, Field, StrictBool, StringConstraints, model_validator
from apps.api.schema import RequestModel

LEGACY_POLICY = "rack-draw/1"
POLICY = "rack-draw/2"
Identifier = Annotated[str, Field(min_length=1, max_length=100)]
Cents = Annotated[int, Field(strict=True, gt=0, le=10**14)]
Kind = Literal[
    "signed_order",
    "signed_extension",
    "extension_email",
    "borrower_schedule_free",
    "shipment",
    "site_schedule",
    "acceptance",
]
Milestone = Literal["shipment", "acceptance"]


class EvidenceInput(RequestModel):
    rack: Identifier
    order: Identifier
    kind: Kind
    title: Identifier
    issuer: Identifier
    issued_on: date
    available_on: date
    # Cutoff, revised cutoff, forecast RFS, or actual shipment/acceptance date.
    fact_date: date
    milestone: Milestone | None = None
    text: Annotated[
        str, StringConstraints(strip_whitespace=False, min_length=1, max_length=60000)
    ]
    synthetic: StrictBool = False
    excerpt: Annotated[
        str, StringConstraints(strip_whitespace=False, min_length=1, max_length=4000)
    ]

    @model_validator(mode="after")
    def validate_evidence(self):
        if not self.excerpt.strip() or self.text.count(self.excerpt) != 1:
            raise ValueError(
                "The excerpt must occur exactly once in the submitted source text"
            )
        if self.available_on < self.issued_on:
            raise ValueError("Evidence cannot be available before it was issued")
        if self.kind in ("shipment", "acceptance") and self.fact_date > self.issued_on:
            raise ValueError("An actual milestone cannot postdate its confirmation")
        if (self.kind == "signed_order") != (self.milestone is not None):
            raise ValueError("Specify the draw milestone on the signed order only")
        return self


class RackLine(RequestModel):
    rack: Identifier
    order: Identifier
    requested_cents: Cents
    # Optional for compatibility with historical API clients. New operator
    # workflows require it and the value is sealed into the packet.
    rationale: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=4000),
    ] | None = Field(default=None, exclude=True)


class DrawRequest(RequestModel):
    reference: Identifier
    as_of: date
    deadline_at: AwareDatetime | None = None
    racks: list[RackLine] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def unique_racks(self):
        if len({r.rack.casefold() for r in self.racks}) != len(self.racks):
            raise ValueError("Each physical rack may appear once in a draw")
        if sum(r.requested_cents for r in self.racks) > 9_000_000_000_000_000:
            raise ValueError("Draw exceeds supported USD precision")
        return self


def claim(doc):
    return dict(
        id=doc["id"],
        label=doc.get("title", doc["kind"]),
        claim=doc["fact_date"] + (" · " + doc["milestone"] if doc["milestone"] else ""),
        excerpt=doc.get("excerpt", ""),
        issuer=doc.get("issuer", ""),
        issued_on=doc["issued_on"],
    )


def evaluate_rack(line, docs, as_of, policy):
    conflicts = []

    def dispute(subject, rule, governing, other):
        if policy == POLICY and other:
            conflicts.append(
                dict(
                    subject=subject,
                    rule=rule,
                    governing=[claim(d) for d in governing],
                    competing=[claim(d) for d in other],
                )
            )

    checks = []

    def check(name, passed, explanation, refs=()):
        checks.append(
            {
                "name": name,
                "passed": passed,
                "reason": explanation,
                "evidence_ids": [d["id"] for d in refs],
            }
        )

    def latest(kind):
        matches = [d for d in docs if d["kind"] == kind]
        if not matches:
            return None
        latest_issue = max(d["issued_on"] for d in matches)
        active = [d for d in matches if d["issued_on"] == latest_issue]
        if len({(d["fact_date"], d["milestone"]) for d in active}) > 1:
            dispute(kind, "same_issue_unresolved", [], active)
            check(
                "Conflicting evidence",
                False,
                f"Resolve inconsistent {kind.replace('_', ' ')} records issued on {latest_issue}.",
                active,
            )
            return None
        winner = active[-1]
        older = [
            d
            for d in matches
            if d["issued_on"] < latest_issue
            and (d["fact_date"], d["milestone"])
            != (winner["fact_date"], winner["milestone"])
        ]
        dispute(kind, "latest_issue_governs", [winner], older)
        return winner

    terms = latest("signed_order")
    shipment = latest("shipment")
    acceptance = latest("acceptance")
    forecast = None if acceptance else latest("site_schedule")
    extension = latest("signed_extension")
    correspondence = [doc for doc in docs if doc["kind"] == "extension_email"]
    check(
        "Governing order",
        bool(terms),
        f"Executed order requires {terms['milestone']}."
        if terms
        else "Obtain the executed order and confirm its draw milestone.",
        [terms] if terms else [],
    )
    check(
        "Shipment",
        bool(shipment),
        f"Shipment confirmed on {shipment['fact_date']}."
        if shipment
        else "Obtain the rack-specific shipping receipt.",
        [shipment] if shipment else [],
    )
    if terms:
        cutoff = terms["fact_date"]
        sources = [terms]
        if extension and extension["issued_on"] >= terms["issued_on"]:
            cutoff = extension["fact_date"]
            sources.append(extension)
        if extension or not any(d["kind"] == "signed_extension" for d in docs):
            dispute(
                "delivery_cutoff",
                "executed_cutoff_governs",
                [sources[-1]],
                [d for d in correspondence if d["fact_date"] != cutoff],
            )
        if len(sources) > 1 and terms["fact_date"] != cutoff:
            dispute(
                "delivery_cutoff", "executed_amendment_governs", [sources[-1]], [terms]
            )
        if terms["milestone"] == "acceptance":
            check(
                "Customer acceptance",
                bool(acceptance),
                f"Accepted on {acceptance['fact_date']}."
                if acceptance
                else "Obtain the customer's acceptance certificate.",
                [acceptance] if acceptance else [],
            )
        if acceptance and shipment and acceptance["fact_date"] < shipment["fact_date"]:
            check(
                "Milestone sequence",
                False,
                "Reconcile acceptance dated before shipment.",
                [acceptance, shipment],
            )
        delivery = acceptance or forecast
        if delivery:
            when = delivery["fact_date"]
            basis = "Actual acceptance" if acceptance else "Forecast ready-for-service"
            ok = when <= cutoff
            message = f"{basis} {when} {'meets' if ok else 'exceeds'} the signed cutoff {cutoff}."
            if not ok:
                message += " Obtain an executed amendment covering this rack or resolve the delivery date."
            check("Delivery cutoff", ok, message, [*sources, delivery])
            if not acceptance and when < as_of:
                check(
                    "Unconfirmed past milestone",
                    False,
                    "The forecast date has passed. Obtain current site evidence or actual customer acceptance.",
                    [delivery],
                )
        else:
            check(
                "Delivery cutoff",
                False,
                "Obtain a site schedule or customer acceptance record.",
                sources,
            )
    if acceptance:
        dispute(
            "milestone_date",
            "actual_acceptance_governs",
            [acceptance],
            [
                d
                for d in docs
                if d["kind"] == "site_schedule"
                and d["fact_date"] != acceptance["fact_date"]
            ],
        )
    if correspondence:
        check(
            "Correspondence",
            True,
            "The email is context only. The executed cutoff governs.",
            correspondence,
        )
    return {
        **line.model_dump(),
        "call": "FUND" if all(c["passed"] for c in checks) else "HOLD",
        "checks": checks,
        **(
            {
                "conflicts": conflicts,
                "borrower_claims": [
                    dict(claim(d), claim="Rack reported free of encumbrances")
                    for d in docs
                    if d["kind"] == "borrower_schedule_free"
                ],
            }
            if policy == POLICY
            else {}
        ),
    }


def evaluate(request, documents, policy=POLICY):
    if policy not in (POLICY, LEGACY_POLICY):
        raise ValueError("Unknown rack eligibility policy")
    eligible = sorted(
        (d for d in documents if d["available_on"] <= request.as_of.isoformat()),
        key=lambda d: (d["issued_on"], d["id"]),
    )
    scoped = {(line.rack, line.order) for line in request.racks}
    eligible = [d for d in eligible if (d["rack"], d["order"]) in scoped]
    rows = [
        evaluate_rack(
            line,
            [d for d in eligible if (d["rack"], d["order"]) == (line.rack, line.order)],
            request.as_of.isoformat(),
            policy,
        )
        for line in request.racks
    ]
    fund = sum(r["requested_cents"] for r in rows if r["call"] == "FUND")
    total = sum(r["requested_cents"] for r in rows)
    return {
        "policy": policy,
        "reference": request.reference,
        "as_of": str(request.as_of),
        "racks": rows,
        "requested_cents": total,
        "fund_cents": fund,
        "hold_cents": total - fund,
        "evidence": eligible,
    }
