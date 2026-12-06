"""Match statement lines against the facility postings recorded in a UTC date range."""

import csv
import hashlib
import io
import os
import re
from datetime import date
from pathlib import Path
from typing import Annotated, Literal
from uuid import NAMESPACE_URL, uuid5
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import (
    AwareDatetime,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
    field_validator,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from .db import (
    db,
    Deal,
    Asset,
    Case,
    Event,
    FacilityStatement,
    StatementDisposition,
    ServicingEvent,
    utc,
)
from .deals import find
from .facility import lock_deal, identity, servicing_state, append_posting
from .servicing import Posting
from .recovery import Trigger, trigger
from .schema import RequestModel
from .security.audit import link_request_resource
from packages.servicing.authorization import (
    load_pinned_trust_bundle,
    verify_attestation as verify_servicing_authorization,
)

router = APIRouter(prefix="/deals/{deal_id}")
HEADERS = ["reference", "rack", "action", "amount_cents"]
SHA256_PATTERN = r"^[0-9a-f]{64}$"


class ConversionModel(RequestModel):
    model_config = ConfigDict(
        extra="forbid", allow_inf_nan=False, str_strip_whitespace=False
    )


class ReceiptClaim(ConversionModel):
    evidence_reference: str = Field(min_length=1, max_length=500)
    artifact_sha256: str = Field(pattern=SHA256_PATTERN)
    source: str = Field(min_length=1, max_length=160)
    related_transaction_reference: str = Field(min_length=1, max_length=160)
    source_payment_reference: str = Field(min_length=1, max_length=160)
    amount_cents: int = Field(strict=True, gt=0, le=9_000_000_000_000_000)
    currency: Literal["USD"]
    settled_at: AwareDatetime


class ServicingAuthorizationClaims(ConversionModel):
    authorization_reference: str = Field(min_length=1, max_length=500)
    grantor_reference: str = Field(min_length=1, max_length=160)
    recipient_reference: str = Field(min_length=1, max_length=160)
    facility_reference: str = Field(min_length=1, max_length=128)
    source_system: str = Field(min_length=1, max_length=160)
    effective_on: date
    valid_until: date
    permitted_uses: list[Literal["servicing_reconciliation", "evidence_retention"]] = Field(
        min_length=2, max_length=2
    )

    @field_validator("permitted_uses")
    @classmethod
    def exact_permission_set(cls, value):
        if set(value) != {"servicing_reconciliation", "evidence_retention"}:
            raise ValueError("Authorization claims require servicing reconciliation and evidence retention")
        return value

    @model_validator(mode="after")
    def period_and_parties(self):
        if self.effective_on > self.valid_until:
            raise ValueError("Authorization effective date follows its expiry")
        if self.grantor_reference == self.recipient_reference:
            raise ValueError("Authorization grantor and recipient references must differ")
        return self


class ServicingAuthorizationAttestation(ConversionModel):
    key_id: str = Field(pattern=r"^[0-9a-f]{16}$")
    signer_reference: str = Field(min_length=1, max_length=160)
    signature: str = Field(pattern=r"^[0-9a-f]{128}$")


class ConvertedRecord(ConversionModel):
    source_record_reference: str = Field(min_length=1, max_length=500)
    source_record_sha256: str = Field(pattern=SHA256_PATTERN)
    transaction_reference: str = Field(min_length=1, max_length=160)
    rack_reference: str = Field(min_length=1, max_length=100)
    action: Literal["book", "release", "repay"]
    amount_cents: int = Field(strict=True, gt=0, le=9_000_000_000_000_000)
    currency: Literal["USD"]
    effective_at: AwareDatetime
    received_at: AwareDatetime
    source_status: str = Field(min_length=1, max_length=100)
    receipt_status: Literal["NOT_PROVIDED", "REPORTED_UNVERIFIED"]
    receipt_evidence: ReceiptClaim | None

    @model_validator(mode="after")
    def receipt_consistent(self):
        if self.receipt_evidence is None:
            if self.receipt_status != "NOT_PROVIDED":
                raise ValueError("Receipt status must match the absent receipt evidence")
        elif (
            self.receipt_status != "REPORTED_UNVERIFIED"
            or self.action != "repay"
            or self.receipt_evidence.related_transaction_reference
            != self.transaction_reference
            or self.receipt_evidence.amount_cents != self.amount_cents
            or self.receipt_evidence.currency != self.currency
        ):
            raise ValueError("Receipt evidence must match its unverified repayment")
        return self


class ExcludedRecord(ConversionModel):
    transaction_reference: str = Field(min_length=1, max_length=160)
    source_status: str = Field(min_length=1, max_length=100)
    source_record_reference: str | None = Field(default=None, min_length=1, max_length=500)
    source_record_sha256: str | None = Field(default=None, pattern=SHA256_PATTERN)
    rack_reference: str | None = Field(default=None, min_length=1, max_length=100)
    action: Literal["book", "release", "repay"] | None = None
    amount_cents: int | None = Field(default=None, strict=True, gt=0, le=9_000_000_000_000_000)
    currency: Literal["USD"] | None = None
    effective_at: AwareDatetime | None = None
    received_at: AwareDatetime | None = None
    receipt_status: Literal["NOT_PROVIDED", "REPORTED_UNVERIFIED"] = "NOT_PROVIDED"
    receipt_evidence: ReceiptClaim | None = None

    @model_validator(mode="after")
    def source_mapping_is_complete_or_legacy(self):
        fields = (
            self.source_record_reference,
            self.source_record_sha256,
            self.rack_reference,
            self.action,
            self.amount_cents,
            self.currency,
            self.effective_at,
            self.received_at,
        )
        if any(value is None for value in fields) and any(value is not None for value in fields):
            raise ValueError("Excluded source row mapping must be complete")
        if self.receipt_evidence is None:
            if self.receipt_status != "NOT_PROVIDED":
                raise ValueError("Excluded receipt status must match absent receipt evidence")
        elif (
            self.receipt_status != "REPORTED_UNVERIFIED"
            or self.action != "repay"
            or self.receipt_evidence.related_transaction_reference
            != self.transaction_reference
            or self.receipt_evidence.amount_cents != self.amount_cents
            or self.receipt_evidence.currency != self.currency
        ):
            raise ValueError("Excluded receipt evidence must match its unverified repayment")
        return self


class ConversionManifest(ConversionModel):
    format: Literal[
        "computecredit-servicing-conversion/1",
        "computecredit-servicing-conversion/2",
        "computecredit-servicing-conversion/3",
        "computecredit-servicing-conversion/4",
    ]
    evidence_classification: Literal["SYNTHETIC_SCENARIO", "PARTNER_AUTHORIZED"]
    scenario_label: str | None
    authorization_reference: str | None
    authorization_sha256: str | None = Field(default=None, pattern=SHA256_PATTERN)
    authorization_claims: ServicingAuthorizationClaims | None = None
    authorization_attestation: ServicingAuthorizationAttestation | None = None
    facility_reference: str = Field(min_length=1, max_length=128)
    source_system: str = Field(min_length=1, max_length=160)
    source_snapshot_sha256: str = Field(pattern=SHA256_PATTERN)
    snapshot_at: AwareDatetime
    statement_reference: str = Field(min_length=1, max_length=160)
    period_start: date
    period_end: date
    included_source_statuses: list[str] = Field(min_length=1)
    included_records: list[ConvertedRecord] = Field(max_length=5000)
    excluded_records: list[ExcludedRecord] = Field(max_length=5000)
    statement_csv_sha256: str = Field(pattern=SHA256_PATTERN)
    limitations: list[str] = Field(min_length=1)

    @model_validator(mode="after")
    def declarations_and_period(self):
        if self.period_end < self.period_start:
            raise ValueError("Manifest period end precedes its start")
        if self.evidence_classification == "SYNTHETIC_SCENARIO":
            if (
                self.format != "computecredit-servicing-conversion/1"
                or not self.scenario_label
                or self.authorization_reference is not None
                or self.authorization_sha256 is not None
                or self.authorization_claims is not None
                or self.authorization_attestation is not None
            ):
                raise ValueError("Synthetic manifests require format /1 and only a scenario label")
        elif (
            self.format not in {
                "computecredit-servicing-conversion/2",
                "computecredit-servicing-conversion/3",
                "computecredit-servicing-conversion/4",
            }
            or not self.authorization_reference
            or self.authorization_sha256 is None
            or self.scenario_label is not None
        ):
            raise ValueError("Partner manifests require a partner format, authorization reference, and artifact digest")
        elif self.format == "computecredit-servicing-conversion/2":
            if self.authorization_claims is not None or self.authorization_attestation is not None:
                raise ValueError("Legacy partner manifests cannot declare scoped authorization claims")
        elif self.format == "computecredit-servicing-conversion/3":
            if self.authorization_claims is None or self.authorization_attestation is not None:
                raise ValueError("Legacy scoped partner manifests require declared claims only")
        elif self.authorization_claims is None or self.authorization_attestation is None:
            raise ValueError("New partner manifests require format /4 authorization scope and signature")
        if self.authorization_claims is not None:
            claims = self.authorization_claims
            if (
                claims.authorization_reference != self.authorization_reference
                or claims.facility_reference != self.facility_reference
                or claims.source_system != self.source_system
                or not claims.effective_on <= self.snapshot_at.date() <= claims.valid_until
            ):
                raise ValueError("Authorization claims do not match the facility, source, reference, and snapshot date")
        statuses = self.included_source_statuses
        if (
            not statuses
            or any(not status.strip() for status in statuses)
            or len(statuses) != len(set(statuses))
        ):
            raise ValueError("Included source statuses must be unique and non-empty")
        if any(record.source_status not in statuses for record in self.included_records):
            raise ValueError("Included record status is absent from the status allowlist")
        if any(record.source_status in statuses for record in self.excluded_records):
            raise ValueError("Excluded record status appears in the status allowlist")
        if any(
            (
                record.received_at is not None
                and record.received_at > self.snapshot_at
            )
            or (
                record.receipt_evidence is not None
                and record.receipt_evidence.settled_at > self.snapshot_at
            )
            for record in [*self.included_records, *self.excluded_records]
        ):
            raise ValueError("Manifest records postdate the declared source snapshot")
        return self


class Statement(RequestModel):
    reference: str = Field(min_length=1, max_length=160)
    period_start: date
    period_end: date
    csv_text: Annotated[
        str, StringConstraints(strip_whitespace=False, min_length=1, max_length=500000)
    ]
    conversion_manifest: ConversionManifest | None = None

    @model_validator(mode="after")
    def dates(self):
        if self.period_end < self.period_start or self.period_end > utc().date():
            raise ValueError("Choose a completed or current UTC statement period")
        return self


def parse_statement(raw):
    result = {}
    try:
        reader = csv.reader(io.StringIO(raw.lstrip("\ufeff"), newline=""), strict=True)
        if next(reader, None) != HEADERS:
            raise ValueError("Expected header: " + ",".join(HEADERS))
        for values in reader:
            if not values:
                continue
            if len(values) != 4:
                raise ValueError("Expected four columns per line")
            ref, rack, action, amount = [v.strip() for v in values]
            if (
                not ref
                or len(ref) > 160
                or not rack
                or len(rack) > 100
                or ref in result
            ):
                raise ValueError("Invalid or duplicate reference or rack")
            if (
                action not in {"book", "release", "repay"}
                or not re.fullmatch(r"[0-9]{1,16}", amount)
                or not 0 < int(amount) <= 9_000_000_000_000_000
            ):
                raise ValueError(
                    "Expected book, release or repay and positive integer USD cents"
                )
            result[ref] = dict(
                reference=ref,
                rack=rack,
                action=action,
                amount_cents=int(amount),
                csv_line=reader.line_num,
            )
            if len(result) > 5000:
                raise ValueError("Maximum 5000 statement lines")
    except (ValueError, csv.Error) as exc:
        raise HTTPException(422, str(exc)) from exc
    return result


def bind_conversion_manifest(
    manifest,
    *,
    facility_reference,
    statement_reference,
    period_start,
    period_end,
    csv_text,
    external,
):
    if manifest is None:
        return None
    if (
        manifest.facility_reference != facility_reference
        or manifest.statement_reference != statement_reference
        or manifest.period_start != period_start
        or manifest.period_end != period_end
        or manifest.statement_csv_sha256
        != hashlib.sha256(csv_text.encode()).hexdigest()
    ):
        raise ValueError(
            "Conversion manifest does not match this facility, statement, period, and CSV bytes"
        )
    included = {row.transaction_reference: row for row in manifest.included_records}
    excluded_ids = [row.transaction_reference for row in manifest.excluded_records]
    if (
        len(included) != len(manifest.included_records)
        or len(excluded_ids) != len(set(excluded_ids))
        or set(included).intersection(excluded_ids)
        or set(included) != set(external)
    ):
        raise ValueError("Conversion manifest rows do not match the imported statement")
    for reference, source in included.items():
        line = external[reference]
        if (
            source.rack_reference != line["rack"]
            or source.action != line["action"]
            or source.amount_cents != line["amount_cents"]
        ):
            raise ValueError(f"Conversion manifest line does not match CSV reference {reference}")
    return manifest.model_dump(mode="json", exclude_unset=True)


def statement_postings(events, start, end, through):
    """Compare lender references at the import sequence, including subsequent adjustments to the original receipt."""
    scoped = {}
    for event in sorted(events, key=lambda e: e["sequence"]):
        if event["sequence"] > through:
            break
        correction = event.get("correction")
        if correction:
            ref = correction["original_reference"]
            if ref in scoped:
                previous = scoped[ref]
                scoped[ref] = {
                    **previous,
                    "amount_cents": previous["amount_cents"] + event["amount_cents"],
                    "adjustments": [
                        *previous.get("adjustments", []),
                        event["reference"],
                    ],
                }
        elif start <= event["recorded_at"][:10] <= end:
            scoped[event["reference"]] = event
    return scoped


def reconcile(external, internal):
    rows = []
    for ref in sorted(external.keys() | internal.keys()):
        a, b = external.get(ref), internal.get(ref)
        if not a or not b:
            status = "missing_statement" if b else "missing_ledger"
        elif (a["rack"], a["action"]) != (b["rack"], b["action"]):
            status = "classification_mismatch"
        elif a["amount_cents"] != b["amount_cents"]:
            status = "amount_mismatch"
        else:
            status = "matched"
        left = a["amount_cents"] if a else 0
        right = b["amount_cents"] if b else 0
        exposure = (
            max(left, right)
            if status == "classification_mismatch"
            else abs(left - right)
        )
        rows.append(
            dict(
                reference=ref,
                status=status,
                affected_cents=exposure,
                statement=a,
                ledger=b,
            )
        )
    if sum(x["affected_cents"] for x in rows) > 9_000_000_000_000_000:
        raise HTTPException(422, "Statement exposure exceeds supported precision")
    return rows


async def statements(s, deal_id):
    docs = list(
        await s.scalars(
            select(FacilityStatement).where(FacilityStatement.deal_id == deal_id)
        )
    )
    actions = await s.scalars(
        select(StatementDisposition).where(StatementDisposition.deal_id == deal_id)
    )
    dispositions = {(a.statement_id, a.data["line_reference"]): a.data for a in actions}
    return sorted(
        [
            {
                **d.data,
                "id": d.id,
                "lines": [
                    {**r, "disposition": dispositions.get((d.id, r["reference"]))}
                    for r in d.data["lines"]
                ],
            }
            for d in docs
        ],
        key=lambda d: d["imported_at"],
        reverse=True,
    )


@router.get("/statements")
async def list_statements(deal_id: str, s: AsyncSession = Depends(db)):
    await find(s, Deal, deal_id)
    return await statements(s, deal_id)


@router.post("/statements", status_code=201)
async def ingest(
    deal_id: str, body: Statement, request: Request, s: AsyncSession = Depends(db)
):
    await lock_deal(s, deal_id)
    values = body.model_dump(mode="json")
    existing = await s.scalar(
        select(FacilityStatement).where(
            FacilityStatement.deal_id == deal_id,
            FacilityStatement.reference == body.reference,
        )
    )
    if existing:
        if all(existing.data.get(k) == v for k, v in values.items()):
            link_request_resource(
                s,
                request,
                action="import_statement",
                resource_type="facility_statement",
                resource_id=existing.id,
            )
            link_request_resource(
                s,
                request,
                action="import_statement",
                resource_type="deal",
                resource_id=deal_id,
            )
            return {"id": existing.id}
        raise HTTPException(409, "Use a distinct reference for a revised statement")
    ext = parse_statement(body.csv_text)
    if (
        body.conversion_manifest is not None
        and body.conversion_manifest.evidence_classification == "PARTNER_AUTHORIZED"
        and body.conversion_manifest.format != "computecredit-servicing-conversion/4"
    ):
        raise HTTPException(422, "New partner statement imports require a signed conversion manifest /4")
    try:
        conversion_manifest = bind_conversion_manifest(
            body.conversion_manifest,
            facility_reference=deal_id,
            statement_reference=body.reference,
            period_start=body.period_start,
            period_end=body.period_end,
            csv_text=body.csv_text,
            external=ext,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    authorization_verification = None
    if (
        body.conversion_manifest is not None
        and body.conversion_manifest.evidence_classification == "PARTNER_AUTHORIZED"
    ):
        bundle_path = os.environ.get(
            "SERVICING_AUTHORIZATION_TRUST_BUNDLE_PATH", ""
        ).strip()
        bundle_pin = os.environ.get(
            "SERVICING_AUTHORIZATION_TRUST_BUNDLE_SHA256", ""
        ).strip()
        if not bundle_path or not bundle_pin:
            raise HTTPException(
                503, "Partner servicing authorization verification is unavailable"
            )
        try:
            trust_bundle = load_pinned_trust_bundle(Path(bundle_path), bundle_pin)
        except (OSError, ValueError):
            raise HTTPException(
                503, "Partner servicing authorization verification is unavailable"
            )
        try:
            authorization_verification = verify_servicing_authorization(
                conversion_manifest,
                trust_bundle,
                expected_bundle_sha256=bundle_pin,
            )
        except ValueError:
            raise HTTPException(
                422, "Partner servicing authorization signature is invalid"
            )
    postings = await s.scalars(
        select(ServicingEvent).where(ServicingEvent.deal_id == deal_id)
    )
    postings = list(postings)
    through = max((p.data["sequence"] for p in postings), default=0)
    in_scope = statement_postings(
        [p.data for p in postings],
        values["period_start"],
        values["period_end"],
        through,
    )
    rows = reconcile(ext, in_scope)
    doc = FacilityStatement(
        exception_count=sum(r["status"] != "matched" for r in rows),
        deal_id=deal_id,
        reference=body.reference,
        data={
            **values,
            "source_sha256": hashlib.sha256(body.csv_text.encode()).hexdigest(),
            "source_status": (
                "CONVERSION_MANIFEST_BOUND_UNVERIFIED"
                if conversion_manifest is not None
                else "UPLOADED_UNVERIFIED"
            ),
            "conversion_manifest_status": (
                "AUTHORIZATION_SIGNATURE_VERIFIED; SOURCE_AUTHORITY_AND_SETTLEMENT_UNVERIFIED"
                if authorization_verification is not None
                else (
                    "CSV_DIGEST_AND_ROWS_MATCHED_UNVERIFIED"
                    if conversion_manifest is not None
                    else "NOT_PROVIDED"
                )
            ),
            "conversion_manifest": conversion_manifest,
            "conversion_manifest_verification": authorization_verification,
            "imported_at": utc().isoformat(),
            "imported_by": identity(request),
            "through_sequence": through,
            "lines": rows,
        },
    )
    s.add(doc)
    await s.flush()
    link_request_resource(
        s,
        request,
        action="import_statement",
        resource_type="facility_statement",
        resource_id=doc.id,
    )
    link_request_resource(
        s,
        request,
        action="import_statement",
        resource_type="deal",
        resource_id=deal_id,
    )
    return {"id": doc.id}


class Disposition(RequestModel):
    line_reference: str = Field(min_length=1, max_length=160)
    outcome: Literal["explained", "escalated", "corrected"]
    evidence: str = Field(min_length=1, max_length=1000)
    confirmation_text: str | None = Field(default=None, min_length=1, max_length=4000)
    rationale: str = Field(min_length=1, max_length=2000)
    trigger: (
        Literal["hardware_damage", "borrower_default", "offtaker_default"] | None
    ) = None

    @model_validator(mode="after")
    def confirm_trigger(self):
        if (self.outcome == "corrected") != (self.confirmation_text is not None):
            raise ValueError(
                "Supply the cash confirmation text for a repayment correction"
            )
        if (self.outcome == "escalated") != (self.trigger is not None):
            raise ValueError("Confirm the recovery trigger only when escalating")
        return self


@router.post("/statements/{statement_id}/disposition")
async def dispose(
    deal_id: str,
    statement_id: str,
    body: Disposition,
    request: Request,
    s: AsyncSession = Depends(db),
):
    await lock_deal(s, deal_id)
    statement = await s.get(FacilityStatement, statement_id)
    if not statement or statement.deal_id != deal_id:
        raise HTTPException(404, "Statement not found")
    line = next(
        (r for r in statement.data["lines"] if r["reference"] == body.line_reference),
        None,
    )
    if not line or line["status"] == "matched":
        raise HTTPException(422, "Select a statement exception")
    key = str(uuid5(NAMESPACE_URL, statement_id + "/" + body.line_reference))
    existing = await s.get(StatementDisposition, key)
    actor = identity(request)
    command = body.model_dump(
        exclude={"confirmation_text"} if body.confirmation_text is None else set()
    )
    if existing:
        if (
            all(existing.data[k] == v for k, v in command.items())
            and existing.data["officer"] == actor
        ):
            link_request_resource(
                s,
                request,
                action=f"disposition_{body.outcome}",
                resource_type="statement_disposition",
                resource_id=existing.id,
            )
            link_request_resource(
                s,
                request,
                action=f"disposition_{body.outcome}",
                resource_type="facility_statement",
                resource_id=statement_id,
            )
            link_request_resource(
                s,
                request,
                action=f"disposition_{body.outcome}",
                resource_type="deal",
                resource_id=deal_id,
            )
            if existing.data.get("case_id"):
                link_request_resource(
                    s,
                    request,
                    action="escalate_recovery",
                    resource_type="recovery_case",
                    resource_id=existing.data["case_id"],
                )
            return existing.data
        raise HTTPException(409, "This exception already has a disposition")
    data = dict(
        **command,
        officer=actor,
        evidence_status="OFFICER_REPORTED_UNVERIFIED",
        recorded_at=utc().isoformat(),
        affected_cents=line["affected_cents"],
        case_id=None,
    )
    if body.outcome == "corrected":
        original = line["ledger"]
        external = line["statement"]
        if (
            line["status"] != "amount_mismatch"
            or original["action"] != "repay"
            or external["amount_cents"] <= original["amount_cents"]
        ):
            raise HTTPException(
                422,
                "Select an understated repayment with a matching rack and cash reference",
            )
        state = await servicing_state(s, deal_id, original["review_id"])
        adjusted = statement_postings(
            state["history"],
            statement.data["period_start"],
            statement.data["period_end"],
            state["last_sequence"],
        )
        if adjusted.get(body.line_reference) != original:
            raise HTTPException(
                409, "This repayment has changed. Import a fresh statement comparison."
            )
        link = dict(
            statement_id=statement_id,
            source_sha256=statement.data["source_sha256"],
            original_reference=body.line_reference,
            original_sequence=original["sequence"],
            csv_line=external["csv_line"],
            evidence=body.evidence,
            confirmation_sha256=hashlib.sha256(
                body.confirmation_text.encode()
            ).hexdigest(),
        )
        posting = Posting(
            action="repay",
            rack=original["rack"],
            amount_cents=line["affected_cents"],
            reference="reconciliation-" + key,
            version=state["version"],
        )
        receipt = await append_posting(
            s, deal_id, original["review_id"], posting, actor, state, correction=link
        )
        link_request_resource(
            s,
            request,
            action="reconciliation_repay",
            resource_type="servicing_posting",
            resource_id=f"{deal_id}:{receipt['reference']}",
        )
        data.update(
            ledger_posting_status=receipt.get("receipt_status", "POSTED_UNVERIFIED"),
            receipt_reference=receipt["reference"],
            receipt_sequence=receipt["sequence"],
            available_before_cents=receipt["facility_before"]["available_cents"],
            available_after_cents=receipt["facility_after"]["available_cents"],
        )
    if body.trigger:
        from .security.access import require_resource_grant

        require_resource_grant(
            request,
            "deal",
            deal_id,
            "open_recovery",
        )
        opened = await trigger(
            deal_id, Trigger(trigger=body.trigger), request=request, s=s
        )
        data["case_id"] = opened["case_id"]
        case = await s.get(Case, data["case_id"])
        assets = await s.scalars(
            select(Asset).where(Asset.deal_id == deal_id).order_by(Asset.serial)
        )
        case.data = {
            **case.data,
            "statement_exception": dict(
                statement_id=statement_id,
                reference=body.line_reference,
                source_sha256=statement.data["source_sha256"],
                **{
                    k: data[k]
                    for k in (
                        "officer",
                        "evidence",
                        "evidence_status",
                        "rationale",
                        "affected_cents",
                    )
                },
            ),
            "collateral_at_escalation": [
                dict(serial=a.serial, **a.data) for a in assets
            ],
        }
        s.add(
            Event(
                case_id=case.id,
                data=dict(
                    action="statement escalation", **case.data["statement_exception"]
                ),
            )
        )
    s.add(
        StatementDisposition(
            id=key,
            case_id=data["case_id"],
            deal_id=deal_id,
            statement_id=statement_id,
            data=data,
        )
    )
    link_request_resource(
        s,
        request,
        action=f"disposition_{body.outcome}",
        resource_type="statement_disposition",
        resource_id=key,
    )
    link_request_resource(
        s,
        request,
        action=f"disposition_{body.outcome}",
        resource_type="facility_statement",
        resource_id=statement_id,
    )
    link_request_resource(
        s,
        request,
        action=f"disposition_{body.outcome}",
        resource_type="deal",
        resource_id=deal_id,
    )
    if data["case_id"]:
        link_request_resource(
            s,
            request,
            action="escalate_recovery",
            resource_type="recovery_case",
            resource_id=data["case_id"],
        )
    return data
