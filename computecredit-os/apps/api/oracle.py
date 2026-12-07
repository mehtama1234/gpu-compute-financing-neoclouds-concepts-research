from collections import defaultdict
import base64
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
import os
import re
from pathlib import Path
from typing import Literal
from uuid import uuid4
from fastapi import APIRouter, Depends, HTTPException, Request
from .schema import RequestModel
from pydantic import Field, PositiveFloat, StrictBool, model_validator
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from .db import (
    Asset,
    Deal,
    Print,
    RecoveryDisposition,
    RecoveryObservationReview,
    RentalMarketObservation,
    RentalMarketObservationReview,
    OraclePermissionRevocation,
    RecoverySaleObservation,
    db,
)
from .deals import find
from .radar import snapshot
from .db import Document, Policy
from packages.oracle.permission import (
    load_pinned_trust_bundle as load_oracle_permission_trust_bundle,
    verify_permission_attestation,
)
from packages.oracle.permission_revocation import (
    FORMAT as PERMISSION_REVOCATION_FORMAT,
    revocation_applies,
    verify_permission_revocation,
)
from .security.kms_escrow import custodian
from .security.audit import link_request_resource
from packages.oracle.recovery import (
    canonical,
    observation_packet,
    observation_packet_sha256,
    reconciliation_packet,
    reconciliation_sha256,
    recovery_review_statement_sha256,
)

Family = Literal["rental_dscr", "resale_ltv"]
router = APIRouter(prefix="/oracle")


class Trade(RequestModel):
    reference: str = Field(min_length=1)
    participant: str = Field(min_length=1)
    day: date
    price: Decimal = Field(gt=0, max_digits=16, decimal_places=6)
    volume: Decimal = Field(gt=0, max_digits=16, decimal_places=6)
    arm_length: bool
    family: Family
    sku: str


class Window(RequestModel):
    family: Family
    sku: str = Field(min_length=1, max_length=50)
    day: date
    trades: list[Trade] = Field(min_length=1, max_length=50000)
    synthetic: StrictBool


class OraclePermissionAttestation(RequestModel):
    key_id: str = Field(pattern=r"^[0-9a-f]{16}$")
    signer_reference: str = Field(min_length=1, max_length=128)
    signature: str = Field(pattern=r"^[0-9a-f]{128}$")


class RecoveryDataRights(RequestModel):
    grantor: str = Field(min_length=1, max_length=128)
    permission_reference: str = Field(min_length=1, max_length=500)
    permission_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    covers_evidence_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    allowed_uses: list[Literal["retain", "anonymize", "index", "credit_decision"]] = Field(
        min_length=1, max_length=4
    )
    effective_on: date
    expires_on: date
    attestation: OraclePermissionAttestation | None = None

    @model_validator(mode="after")
    def validate_permission_period(self):
        required_uses = {"retain", "anonymize", "index", "credit_decision"}
        if self.effective_on > self.expires_on or len(set(self.allowed_uses)) != len(
            self.allowed_uses
        ):
            raise ValueError("Invalid data-rights scope or permission period")
        if not required_uses.issubset(self.allowed_uses):
            raise ValueError(
                "Observed oracle permission must include retention, anonymization, index, and credit-decision use"
            )
        return self


class RecoveryPermissionRevocationInput(RequestModel):
    grantor: str = Field(min_length=1, max_length=128)
    permission_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    revocation_reference: str = Field(min_length=1, max_length=500)
    revoked_uses: list[Literal["retain", "anonymize", "index", "credit_decision"]] = Field(
        min_length=1, max_length=4
    )
    effective_on: date
    reported_signed_on: date
    attestation: OraclePermissionAttestation

    @model_validator(mode="after")
    def unique_revoked_uses(self):
        if len(set(self.revoked_uses)) != len(self.revoked_uses):
            raise ValueError("Revoked uses must be unique")
        return self


def verify_configured_permission_attestation(permission):
    path = os.environ.get("ORACLE_PERMISSION_TRUST_BUNDLE_PATH", "").strip()
    digest = os.environ.get("ORACLE_PERMISSION_TRUST_BUNDLE_SHA256", "").strip()
    if not path or not digest:
        raise HTTPException(
            503, "Oracle permission signature verification is unavailable"
        )
    try:
        trust_bundle, actual_digest = load_oracle_permission_trust_bundle(
            Path(path), digest
        )
    except (OSError, ValueError):
        raise HTTPException(
            503, "Oracle permission signature verification is unavailable"
        )
    try:
        return verify_permission_attestation(
            permission, trust_bundle, expected_bundle_sha256=actual_digest,
        ) | {
            "trust_bundle_bytes_b64": base64.b64encode(Path(path).read_bytes()).decode("ascii")
        }
    except ValueError as exc:
        raise HTTPException(422, "Oracle permission signature is invalid") from exc


def verify_configured_permission_revocation(revocation):
    path = os.environ.get("ORACLE_PERMISSION_TRUST_BUNDLE_PATH", "").strip()
    digest = os.environ.get("ORACLE_PERMISSION_TRUST_BUNDLE_SHA256", "").strip()
    if not path or not digest:
        raise HTTPException(503, "Oracle permission signature verification is unavailable")
    try:
        trust_bundle, actual_digest = load_oracle_permission_trust_bundle(Path(path), digest)
        return verify_permission_revocation(
            revocation, trust_bundle, expected_bundle_sha256=actual_digest
        ) | {
            "trust_bundle_bytes_b64": base64.b64encode(Path(path).read_bytes()).decode("ascii")
        }
    except (OSError, ValueError) as exc:
        raise HTTPException(422, "Oracle permission revocation signature is invalid") from exc


async def active_permission_revocations(
    session: AsyncSession, permission_sha256: str, *, grantor: str,
    uses: set[str], as_of: date
) -> list[OraclePermissionRevocation]:
    rows = list(await session.scalars(select(OraclePermissionRevocation).where(
        OraclePermissionRevocation.permission_sha256 == permission_sha256,
        OraclePermissionRevocation.effective_on <= as_of,
    )))
    return [row for row in rows if any(
        revocation_applies(
            row.data, grantor=grantor,
            permission_sha256=permission_sha256, use=use, as_of=as_of,
        ) for use in uses.intersection(row.revoked_uses)
    )]


@router.post("/permission-revocations", status_code=201)
async def record_permission_revocation(
    body: RecoveryPermissionRevocationInput,
    request: Request,
    s: AsyncSession = Depends(db),
):
    from .security.access import require_resource_grant

    revocation = {
        "format": PERMISSION_REVOCATION_FORMAT,
        **body.model_dump(mode="json"),
    }
    verification = verify_configured_permission_revocation(revocation)
    existing = await s.scalar(select(OraclePermissionRevocation).where(
        OraclePermissionRevocation.permission_sha256 == body.permission_sha256,
        OraclePermissionRevocation.revocation_reference == body.revocation_reference,
    ))
    if existing is not None:
        raise HTTPException(409, "Permission revocation reference already exists")
    require_resource_grant(
        request, "oracle_permission", body.permission_sha256, "revoke", hide_existence=True
    )
    row = OraclePermissionRevocation(
        grantor=body.grantor,
        permission_sha256=body.permission_sha256,
        revocation_reference=body.revocation_reference,
        effective_on=body.effective_on,
        reported_signed_on=body.reported_signed_on,
        revoked_uses=sorted(body.revoked_uses),
        data={**revocation, "attestation_verification": verification},
    )
    s.add(row)
    try:
        await s.flush()
    except IntegrityError as exc:
        raise HTTPException(409, "Permission revocation reference already exists") from exc
    link_request_resource(
        s,
        request,
        action="record_oracle_permission_revocation",
        resource_type="oracle_permission_revocation",
        resource_id=row.id,
    )
    return {
        "id": row.id,
        "format": PERMISSION_REVOCATION_FORMAT,
        "grantor": row.grantor,
        "permission_sha256": row.permission_sha256,
        "revocation_reference": row.revocation_reference,
        "revoked_uses": row.revoked_uses,
        "effective_on": row.effective_on.isoformat(),
        "reported_signed_on": row.reported_signed_on.isoformat(),
        "signature_status": "GRANTOR_KEY_SIGNATURE_VERIFIED; AUTHORITY_AND_LEGAL_EFFECT_NOT_ESTABLISHED",
        "trust_bundle_sha256": verification["trust_bundle_sha256"],
    }


@router.get("/permission-history/{permission_sha256}")
async def permission_history(
    permission_sha256: str,
    request: Request,
    s: AsyncSession = Depends(db),
):
    if not re.fullmatch(r"[0-9a-f]{64}", permission_sha256):
        raise HTTPException(404, "Permission history not found")
    from .security.access import require_resource_grant

    require_resource_grant(
        request, "oracle_permission", permission_sha256, "read_history",
        hide_existence=True,
    )
    recovery_observations = list(await s.scalars(select(RecoverySaleObservation).where(
        RecoverySaleObservation.permission_sha256 == permission_sha256,
    )))
    linked_recovery = []
    for observation in recovery_observations:
        permission = (observation.data.get("input") or {}).get("permission_evidence")
        if not isinstance(permission, dict) or permission.get("permission_sha256") != permission_sha256:
            raise HTTPException(409, "Indexed permission digest differs from its stored claim")
        linked_recovery.append((observation, permission))

    rental_observations = list(await s.scalars(select(RentalMarketObservation).where(
        RentalMarketObservation.permission_sha256 == permission_sha256,
    )))
    linked_rental = []
    for observation in rental_observations:
        permission = (observation.data.get("input") or {}).get("permission_evidence")
        if not isinstance(permission, dict) or permission.get("permission_sha256") != permission_sha256:
            raise HTTPException(409, "Indexed permission digest differs from its stored claim")
        linked_rental.append((observation, permission))

    if not linked_recovery and not linked_rental:
        raise HTTPException(404, "Permission history not found")

    today = datetime.now(timezone.utc).date()
    permission_grantors = {
        permission.get("grantor")
        for _, permission in [*linked_recovery, *linked_rental]
    }
    reviews_by_observation = defaultdict(list)
    case_by_disposition = {}
    if linked_recovery:
        reviews = list(await s.scalars(select(RecoveryObservationReview).where(
            RecoveryObservationReview.observation_id.in_([row.id for row, _ in linked_recovery]),
        )))
        for review in reviews:
            reviews_by_observation[review.observation_id].append(review)
        dispositions = list(await s.scalars(select(RecoveryDisposition).where(
            RecoveryDisposition.id.in_({row.disposition_id for row, _ in linked_recovery}),
        )))
        case_by_disposition = {row.id: row.case_id for row in dispositions}

    rental_reviews_by_observation = defaultdict(list)
    if linked_rental:
        rental_reviews = list(await s.scalars(select(RentalMarketObservationReview).where(
            RentalMarketObservationReview.observation_id.in_([row.id for row, _ in linked_rental]),
        )))
        for review in rental_reviews:
            rental_reviews_by_observation[review.observation_id].append(review)

    revocations = list(await s.scalars(select(OraclePermissionRevocation).where(
        OraclePermissionRevocation.permission_sha256 == permission_sha256,
    )))
    withdrawal_claims = []
    for row in sorted(revocations, key=lambda item: (item.effective_on, item.revocation_reference)):
        applicable_uses = sorted(
            use for use in row.revoked_uses
            if use in {"retain", "anonymize", "index", "credit_decision"}
            and any(revocation_applies(
                row.data,
                grantor=grantor,
                permission_sha256=permission_sha256,
                use=use,
                as_of=today,
            ) for grantor in permission_grantors if isinstance(grantor, str))
        )
        withdrawal_claims.append({
            "claim": row.data,
            "recorded_grantor": row.grantor,
            "reported_effective_on": row.effective_on.isoformat(),
            "current_state": (
                "GRANTOR_MISMATCHED_WITH_PERMISSION"
                if row.grantor not in permission_grantors
                else "FUTURE_SIGNED_WITHDRAWAL_CLAIM"
                if row.effective_on > today
                else "EFFECTIVE_SIGNED_WITHDRAWAL_CLAIM"
            ),
            "effective_uses_as_of_evaluation": applicable_uses,
            "authority_and_legal_effect": "NOT_ESTABLISHED_BY_SIGNATURE",
        })

    def _claim_state(observation_data: dict, permission: dict) -> tuple[str, bool]:
        expires_on = date.fromisoformat(permission["expires_on"])
        effective_on = date.fromisoformat(permission["effective_on"])
        verified = isinstance(observation_data.get("permission_attestation_verification"), dict)
        effective_withdrawal = any(
            item["current_state"] == "EFFECTIVE_SIGNED_WITHDRAWAL_CLAIM"
            and any(use in item["effective_uses_as_of_evaluation"] for use in permission.get("allowed_uses", []))
            for item in withdrawal_claims
        )
        if not verified:
            state = "PERMISSION_SIGNATURE_NOT_VERIFIED"
        elif effective_on > today:
            state = "FUTURE_PERMISSION_CLAIM"
        elif expires_on < today:
            state = "EXPIRED_PERMISSION_CLAIM"
        else:
            state = "ACTIVE_PERMISSION_CLAIM_NO_EFFECTIVE_WITHDRAWAL"
        return state, effective_withdrawal

    claims = []
    recovery_observation_ids = set()
    for observation, permission in sorted(linked_recovery, key=lambda pair: pair[0].id):
        recovery_observation_ids.add(observation.id)
        state, effective_withdrawal = _claim_state(observation.data, permission)
        obs_reviews = reviews_by_observation[observation.id]
        claims.append({
            "observation_family": "resale_ltv",
            "observation_id": observation.id,
            "recovery_case_id": case_by_disposition.get(observation.disposition_id),
            "sale_day": observation.sale_day.isoformat(),
            "synthetic": observation.synthetic,
            "permission_claim": permission,
            "attestation_verification_at_intake": observation.data.get("permission_attestation_verification"),
            "permission_state_as_of_evaluation": state,
            "effective_withdrawal_claim_present": effective_withdrawal,
            "review_state": (
                "REJECTED" if any(item.decision == "reject" for item in obs_reviews)
                else "ACCEPTED" if len(obs_reviews) == 2 and all(
                    item.decision == "accept" for item in obs_reviews
                )
                else "PENDING_REVIEW"
            ) if not observation.synthetic else "SYNTHETIC_SCENARIO",
        })

    rental_observation_ids = set()
    for observation, permission in sorted(linked_rental, key=lambda pair: pair[0].id):
        rental_observation_ids.add(observation.id)
        state, effective_withdrawal = _claim_state(observation.data, permission)
        obs_reviews = rental_reviews_by_observation[observation.id]
        claims.append({
            "observation_family": "rental_dscr",
            "observation_id": observation.id,
            "recovery_case_id": None,
            "sale_day": None,
            "observed_on": observation.observed_on.isoformat(),
            "source_reference": observation.source_reference,
            "synthetic": False,
            "permission_claim": permission,
            "attestation_verification_at_intake": observation.data.get("permission_attestation_verification"),
            "permission_state_as_of_evaluation": state,
            "effective_withdrawal_claim_present": effective_withdrawal,
            "review_state": (
                "REJECTED" if any(item.decision == "reject" for item in obs_reviews)
                else "ACCEPTED" if len(obs_reviews) == 2
                and len({item.reviewer for item in obs_reviews}) == 2
                and all(item.decision == "accept" for item in obs_reviews)
                else "PENDING_REVIEW"
            ),
        })

    sealed_prints = []
    if linked_recovery:
        linked_resale_skus = {observation.sku for observation, _ in linked_recovery}
        for row in await s.scalars(select(Print).where(
            Print.family == "resale_ltv",
            Print.sku.in_(linked_resale_skus),
        )):
            if recovery_observation_ids.intersection(row.data.get("source_observation_ids", [])):
                sealed_prints.append({
                    "family": row.family,
                    "sku": row.sku,
                    "day": row.day,
                    "tick_sha256": sha256(canonical({"day": row.day, **row.data})).hexdigest(),
                    "historical_bytes_rewritten": False,
                })
    if linked_rental:
        linked_rental_skus = {observation.sku for observation, _ in linked_rental}
        for row in await s.scalars(select(Print).where(
            Print.family == "rental_dscr",
            Print.sku.in_(linked_rental_skus),
        )):
            if rental_observation_ids.intersection(row.data.get("source_observation_ids", [])):
                sealed_prints.append({
                    "family": row.family,
                    "sku": row.sku,
                    "day": row.day,
                    "tick_sha256": sha256(canonical({"day": row.day, **row.data})).hexdigest(),
                    "historical_bytes_rewritten": False,
                })
    link_request_resource(
        s, request, action="read_oracle_permission_history",
        resource_type="oracle_permission", resource_id=permission_sha256,
    )
    return {
        "format": "computecredit-oracle-permission-history/1",
        "permission_sha256": permission_sha256,
        "evaluation_date": today.isoformat(),
        "permission_claim_count": len(claims),
        "claims": claims,
        "withdrawal_claims": withdrawal_claims,
        "sealed_prints": sorted(sealed_prints, key=lambda item: (item["family"], item["sku"], item["day"])),
        "institutional_acceptance": False,
        "scope": "STORED_SIGNED_CLAIMS_AND_SEALED_PRINT_LINKS_ONLY; KEY_CONTROL_DOES_NOT_ESTABLISH_AUTHORITY_OR_LEGAL_EFFECT",
    }


def permission_covers_sale_and_publication(
    permission: RecoveryDataRights, sale_day: date, publication_day: date
) -> bool:
    """Check declared dates only; this does not authenticate the grantor or rights."""
    return (
        permission.effective_on <= sale_day <= permission.expires_on
        and permission.effective_on <= publication_day <= permission.expires_on
    )


def permission_covers_sale_evidence(
    permission: RecoveryDataRights, evidence_sha256: str
) -> bool:
    """Match a declared permission claim to the exact sale evidence digest."""
    return permission.covers_evidence_sha256 == evidence_sha256


def permission_covers_evidence(permission: RecoveryDataRights, evidence_sha256: str) -> bool:
    """Match a generic oracle permission claim to an exact source digest."""
    return permission.covers_evidence_sha256 == evidence_sha256


def permission_covers_observation_and_publication(
    permission: RecoveryDataRights, observed_on: date, publication_day: date
) -> bool:
    """Check declared date coverage for a source observation and its print."""
    return (
        permission.effective_on <= observed_on <= permission.expires_on
        and permission.effective_on <= publication_day <= permission.expires_on
    )


class RecoveryObservationInput(RequestModel):
    disposition_id: str
    sku: str = Field(min_length=1, max_length=50)
    sale_day: date
    serials: list[str] = Field(min_length=1, max_length=10000)
    participant: str = Field(min_length=16, max_length=128)
    unit_proceeds_cents: int = Field(strict=True, gt=0, le=9_000_000_000_000_000)
    unit_gross_proceeds_cents: int | None = Field(
        default=None, strict=True, gt=0, le=9_000_000_000_000_000
    )
    unit_costs_cents: int | None = Field(
        default=None, strict=True, ge=0, le=9_000_000_000_000_000
    )
    buyer_independent: bool
    share_permission: bool
    evidence_reference: str = Field(min_length=1, max_length=500)
    evidence_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    permission_evidence: RecoveryDataRights | None = None
    synthetic: StrictBool = True

    @model_validator(mode="after")
    def validate_net_sale_proceeds(self):
        if (self.unit_gross_proceeds_cents is None) != (self.unit_costs_cents is None):
            raise ValueError("Gross proceeds and costs must be supplied together")
        if self.unit_gross_proceeds_cents is not None and (
            self.unit_gross_proceeds_cents - self.unit_costs_cents
            != self.unit_proceeds_cents
        ):
            raise ValueError("Net proceeds must equal gross proceeds less costs")
        if self.permission_evidence is not None and not permission_covers_sale_evidence(
            self.permission_evidence, self.evidence_sha256
        ):
            raise ValueError(
                "Data permission claim must reference this sale-evidence digest"
            )
        return self


class RecoveryWindowInput(RequestModel):
    sku: str = Field(min_length=1, max_length=50)
    day: date
    observation_ids: list[str] = Field(min_length=10, max_length=50000)


class RecoveryObservationReviewInput(RequestModel):
    decision: Literal["accept", "reject"]
    evidence_reference: str = Field(min_length=1, max_length=500)


class RentalObservationInput(RequestModel):
    sku: str = Field(min_length=1, max_length=50)
    source_reference: str = Field(min_length=1, max_length=500)
    observed_on: date
    participant: str = Field(min_length=16, max_length=128)
    price: Decimal = Field(gt=0, max_digits=16, decimal_places=6)
    volume: Decimal = Field(gt=0, max_digits=16, decimal_places=6)
    arm_length: StrictBool
    share_permission: StrictBool
    evidence_reference: str = Field(min_length=1, max_length=500)
    evidence_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    permission_evidence: RecoveryDataRights

    @model_validator(mode="after")
    def validate_finite_values_and_references(self):
        if not self.price.is_finite() or not self.volume.is_finite():
            raise ValueError("Rental price and volume must be finite decimals")
        references = (self.sku, self.source_reference, self.participant, self.evidence_reference)
        if any(value != value.strip() or any(ord(char) < 32 or ord(char) == 127 for char in value)
               for value in references):
            raise ValueError("Rental observation references must be trimmed and contain no control characters")
        return self


class RentalObservationReviewInput(RequestModel):
    decision: Literal["accept", "reject"]
    evidence_reference: str = Field(min_length=1, max_length=500)


class RentalWindowInput(RequestModel):
    sku: str = Field(min_length=1, max_length=50)
    day: date
    observation_ids: list[str] = Field(min_length=10, max_length=50000)


def rental_observation_packet(observation):
    return {
        "id": observation.id,
        "sku": observation.sku,
        "source_reference": observation.source_reference,
        "observed_on": observation.observed_on.isoformat(),
        "participant": observation.participant,
        "price": str(observation.price),
        "volume": str(observation.volume),
        "permission_sha256": observation.permission_sha256,
        "data": observation.data,
    }


def rental_observation_sha256(observation):
    return sha256(canonical(rental_observation_packet(observation))).hexdigest()


def rental_review_sha256(**fields):
    packet = {"format": "computecredit-rental-observation-review/1", **fields}
    return sha256(canonical(packet)).hexdigest()


@router.post("/rental-observations", status_code=201)
async def record_rental_observation(
    body: RentalObservationInput, request: Request, s: AsyncSession = Depends(db)
):
    from .security.access import require_resource_grant

    require_resource_grant(
        request, "oracle_index", f"rental_dscr/{body.sku}", "record_observation",
        hide_existence=True,
    )
    if body.observed_on >= datetime.now(timezone.utc).date():
        raise HTTPException(422, "Rental observation date must be in the past")
    if not body.arm_length or not body.share_permission:
        raise HTTPException(422, "Arm's-length eligibility and sharing permission are required")
    permission = body.permission_evidence
    if not permission_covers_evidence(permission, body.evidence_sha256):
        raise HTTPException(422, "Data permission must reference the exact evidence digest")
    today = datetime.now(timezone.utc).date()
    if not permission_covers_observation_and_publication(permission, body.observed_on, today):
        raise HTTPException(422, "Rental permission must cover observation and intake dates")
    verification = verify_configured_permission_attestation(permission)
    if await active_permission_revocations(
        s, permission.permission_sha256, grantor=permission.grantor,
        uses={"retain", "anonymize", "index", "credit_decision"}, as_of=today,
    ):
        raise HTTPException(409, "Permission has a signed withdrawal effective for oracle use")
    existing = await s.scalar(select(RentalMarketObservation).where(
        RentalMarketObservation.sku == body.sku,
        RentalMarketObservation.source_reference == body.source_reference,
    ))
    normalized = body.model_dump(mode="json")
    if existing is not None:
        if existing.data.get("input") == normalized:
            link_request_resource(s, request, action="record_rental_observation",
                                  resource_type="rental_observation", resource_id=existing.id)
            return {"id": existing.id, "status": "recorded", "observation_sha256": rental_observation_sha256(existing)}
        raise HTTPException(409, "Rental source reference is already bound to another observation")
    row = RentalMarketObservation(
        permission_sha256=permission.permission_sha256,
        sku=body.sku, participant=body.participant,
        source_reference=body.source_reference, observed_on=body.observed_on,
        price=body.price, volume=body.volume,
        data={
            "input": normalized,
            "evidence_reference": body.evidence_reference,
            "evidence_sha256": body.evidence_sha256,
            "permission_status": "REPORTED_PERMISSION_CLAIM",
            "permission_attestation_verification": verification,
            "validation_status": "PENDING_INDEPENDENT_REVIEW",
            "recorded_by": getattr(request.state, "actor", None),
            "recorded_at": datetime.now(timezone.utc).isoformat(),
        },
    )
    s.add(row)
    try:
        await s.flush()
    except IntegrityError as exc:
        raise HTTPException(409, "Rental source reference is already bound") from exc
    link_request_resource(s, request, action="record_rental_observation",
                          resource_type="rental_observation", resource_id=row.id)
    link_request_resource(s, request, action="record_rental_observation",
                          resource_type="oracle_index", resource_id=f"rental_dscr/{body.sku}")
    return {"id": row.id, "status": "recorded", "observation_sha256": rental_observation_sha256(row)}


@router.get("/rental-observations/{observation_id}")
async def get_rental_observation(
    observation_id: str, request: Request, reviewer: str = Depends(custodian),
    s: AsyncSession = Depends(db),
):
    from .security.access import require_resource_grant
    require_resource_grant(request, "rental_observation", observation_id, "read", hide_existence=True)
    row = await s.get(RentalMarketObservation, observation_id)
    if row is None:
        raise HTTPException(404, "Rental observation not found")
    reviews = list(await s.scalars(select(RentalMarketObservationReview).where(
        RentalMarketObservationReview.observation_id == row.id
    )))
    return {
        **rental_observation_packet(row),
        "evidence_reference": row.data.get("evidence_reference"),
        "evidence_sha256": row.data.get("evidence_sha256"),
        "permission_evidence": row.data.get("input", {}).get("permission_evidence"),
        "permission_attestation_verification": row.data.get("permission_attestation_verification"),
        "observation_sha256": rental_observation_sha256(row),
        "review_status": "REJECTED" if any(item.decision == "reject" for item in reviews)
            else "ACCEPTED" if len(reviews) == 2 and all(item.decision == "accept" for item in reviews)
            else "PENDING_REVIEW",
        "reviews": [{"id": item.id, "reviewer": item.reviewer, "decision": item.decision,
                     "observation_sha256": item.data.get("observation_sha256"),
                     "evidence_reference": item.data.get("evidence_reference"), "ts": item.ts}
                    for item in reviews],
    }


@router.post("/rental-observations/{observation_id}/review", status_code=201)
async def review_rental_observation(
    observation_id: str, body: RentalObservationReviewInput, request: Request,
    reviewer: str = Depends(custodian), s: AsyncSession = Depends(db),
):
    from .security.access import require_resource_grant
    from .security.attestation import production_cosigner_subject_hash, sign_digest

    require_resource_grant(request, "rental_observation", observation_id, "review", hide_existence=True)
    if s.get_bind().dialect.name == "sqlite":
        await s.execute(text("BEGIN IMMEDIATE"))
        row = await s.get(RentalMarketObservation, observation_id)
    elif s.get_bind().dialect.name == "postgresql":
        row = await s.scalar(select(RentalMarketObservation).where(
            RentalMarketObservation.id == observation_id
        ).with_for_update())
    else:
        row = await s.get(RentalMarketObservation, observation_id)
    if row is None:
        raise HTTPException(404, "Rental observation not found")
    reviews = list(await s.scalars(select(RentalMarketObservationReview).where(
        RentalMarketObservationReview.observation_id == row.id
    )))
    if any(item.decision == "reject" for item in reviews):
        raise HTTPException(409, "Rental review is closed after a rejection")
    if len(reviews) >= 2:
        raise HTTPException(409, "Rental observation already has two reviews")
    if row.data.get("recorded_by") == reviewer:
        raise HTTPException(409, "Observation submitters cannot review their own observation")
    review_id = str(uuid4())
    digest = rental_observation_sha256(row)
    fields = {"review_id": review_id, "observation_id": row.id, "reviewer": reviewer,
              "decision": body.decision, "evidence_reference": body.evidence_reference,
              "observation_sha256": digest}
    statement_digest = rental_review_sha256(**fields)
    subject_hash = production_cosigner_subject_hash(request, "credit_officer", [], original_actor=row.data.get("recorded_by"))
    if subject_hash is None:
        subject_hash = sha256(reviewer.encode()).hexdigest()
    if subject_hash != sha256(reviewer.encode()).hexdigest():
        raise HTTPException(403, "Review signer does not match authenticated reviewer")
    attestation = await sign_digest(statement_digest, role="credit_officer", signer_subject_hash=subject_hash)
    review = RentalMarketObservationReview(
        id=review_id, observation_id=row.id, reviewer=reviewer, decision=body.decision,
        data={**fields, "statement_sha256": statement_digest, "attestation": attestation},
    )
    s.add(review)
    try:
        await s.flush()
    except IntegrityError as exc:
        raise HTTPException(409, "Reviewer has already reviewed this observation") from exc
    link_request_resource(s, request, action="review_rental_observation",
                          resource_type="rental_observation_review", resource_id=review.id)
    link_request_resource(s, request, action="review_rental_observation",
                          resource_type="rental_observation", resource_id=row.id)
    return {"observation_id": row.id, "review_id": review.id,
            "status": "REJECTED" if body.decision == "reject" else "ACCEPTED" if len(reviews) == 1 else "PENDING_SECOND_REVIEW",
            "observation_sha256": digest, "review_statement_sha256": statement_digest,
            "review_attestation": attestation}


@router.post("/rental-ticks", status_code=201)
async def settle_rental_observations(
    body: RentalWindowInput, request: Request, s: AsyncSession = Depends(db),
):
    from .security.access import require_resource_grant
    if body.day >= datetime.now(timezone.utc).date() or len(set(body.observation_ids)) != len(body.observation_ids):
        raise HTTPException(422, "Rental settlement day must be closed and observation IDs unique")
    require_resource_grant(request, "oracle_index", f"rental_dscr/{body.sku}", "publish_observed_print", hide_existence=True)
    for observation_id in body.observation_ids:
        require_resource_grant(request, "rental_observation", observation_id, "settle", hide_existence=True)
    observations = list(await s.scalars(select(RentalMarketObservation).where(
        RentalMarketObservation.id.in_(body.observation_ids)
    )))
    if len(observations) != len(body.observation_ids):
        raise HTTPException(404, "Resource not found")
    observations.sort(key=lambda item: item.id)
    today = datetime.now(timezone.utc).date()
    reviews = list(await s.scalars(select(RentalMarketObservationReview).where(
        RentalMarketObservationReview.observation_id.in_(body.observation_ids)
    )))
    reviews_by_id = defaultdict(list)
    for review in reviews:
        reviews_by_id[review.observation_id].append(review)
    trades = []
    public_reviews = []
    trust_digests = set()
    for row in observations:
        if row.sku != body.sku or not body.day - timedelta(days=2) <= row.observed_on <= body.day:
            raise HTTPException(422, "Rental observation SKU or date is outside the settlement window")
        matching_reviews = sorted(reviews_by_id[row.id], key=lambda item: (item.reviewer, item.id))
        if len(matching_reviews) != 2 or len({item.reviewer for item in matching_reviews}) != 2 or any(item.decision != "accept" for item in matching_reviews):
            raise HTTPException(409, "Every observed rental source requires two distinct accepted reviews")
        if any(not item.data.get("statement_sha256") or not isinstance(item.data.get("attestation"), dict) for item in matching_reviews):
            raise HTTPException(409, "Every rental review requires a signed attestation")
        permission = row.data.get("input", {}).get("permission_evidence")
        if not isinstance(permission, dict):
            raise HTTPException(409, "Observed rental source lacks structured data-rights evidence")
        verification = verify_configured_permission_attestation(permission)
        saved = row.data.get("permission_attestation_verification")
        if not isinstance(saved, dict) or any(saved.get(field) != verification.get(field) for field in ("key_id", "statement_sha256")):
            raise HTTPException(409, "Stored rental permission verification differs from its signed claim")
        if await active_permission_revocations(s, permission["permission_sha256"], grantor=permission["grantor"], uses={"retain", "anonymize", "index", "credit_decision"}, as_of=today):
            raise HTTPException(409, "Rental permission has a signed withdrawal effective for oracle use")
        effective_on = date.fromisoformat(permission["effective_on"])
        expires_on = date.fromisoformat(permission["expires_on"])
        if not (effective_on <= row.observed_on <= expires_on and effective_on <= body.day <= expires_on and effective_on <= today <= expires_on):
            raise HTTPException(422, "Rental permission is not active for observation and publication")
        trust_digests.add(verification["trust_bundle_sha256"])
        trades.append(Trade(reference=row.id, participant=row.participant, day=row.observed_on,
                            price=Decimal(row.price), volume=Decimal(row.volume), arm_length=True,
                            family="rental_dscr", sku=row.sku))
        for item in matching_reviews:
            public_reviews.append({"observation_id": row.id, "review_id": item.id,
                                   "reviewer": item.reviewer, "decision": item.decision,
                                   "evidence_reference": item.data["evidence_reference"],
                                   "observation_sha256": item.data["observation_sha256"],
                                   "statement_sha256": item.data["statement_sha256"],
                                   "attestation": item.data["attestation"]})
    window = Window(family="rental_dscr", sku=body.sku, day=body.day, trades=trades, synthetic=False)
    result = settle(window)
    public_reviews.sort(key=lambda item: (item["observation_id"], item["reviewer"], item["review_id"]))
    result.update({"source_observation_ids": sorted(body.observation_ids),
                   "permission_status": "REVIEWED_PERMISSION_CLAIM",
                   "credit_decision_use_status": "DECLARED_FOR_ALL_SOURCES",
                   "anonymize_use_status": "DECLARED_FOR_ALL_SOURCES",
                   "permission_attestation_status": "VERIFIED_FOR_ALL_SOURCES",
                   "permission_trust_bundle_sha256": sorted(trust_digests),
                   "source_reviews": public_reviews,
                   "source_reconciliation_sha256": sha256(canonical({
                       "observations": [rental_observation_packet(row) for row in sorted(observations, key=lambda item: item.id)],
                       "reviews": public_reviews,
                   })).hexdigest()})
    print_row = Print(family="rental_dscr", sku=body.sku, day=body.day.isoformat(), data=result)
    s.add(print_row)
    try:
        await s.flush()
    except IntegrityError as exc:
        raise HTTPException(409, "First rental print for this day is already locked") from exc
    link_request_resource(s, request, action="publish_observed_rental_print", resource_type="oracle_print", resource_id=print_row.id)
    link_request_resource(s, request, action="publish_observed_rental_print", resource_type="oracle_index", resource_id=f"rental_dscr/{body.sku}")
    return result


@router.get("/recovery-observations/{observation_id}")
async def recovery_observation_review_packet(
    observation_id: str,
    reviewer: str = Depends(custodian),
    s: AsyncSession = Depends(db),
):
    observation = await s.get(RecoverySaleObservation, observation_id)
    if observation is None:
        raise HTTPException(404, "Recovery observation not found")
    disposition = await s.get(RecoveryDisposition, observation.disposition_id)
    reviews = list(
        await s.scalars(
            select(RecoveryObservationReview).where(
                RecoveryObservationReview.observation_id == observation_id
            )
        )
    )
    status = (
        "SYNTHETIC_SCENARIO"
        if observation.synthetic
        else "REJECTED"
        if any(review.decision == "reject" for review in reviews)
        else "ACCEPTED"
        if len(reviews) == 2 and all(review.decision == "accept" for review in reviews)
        else "PENDING_REVIEW"
    )
    return {
        "id": observation.id,
        "disposition_reference": disposition.reference,
        "sku": observation.sku,
        "sale_day": observation.sale_day,
        "serials": observation.data["serials"],
        "quantity": observation.quantity,
        "proceeds_cents": observation.proceeds_cents,
        "participant": observation.participant,
        "recorded_by": observation.data.get("recorded_by"),
        "buyer_independent": observation.data["buyer_independent"],
        "share_permission": observation.data["share_permission"],
        "permission_evidence": observation.data["input"].get("permission_evidence"),
        "permission_status": observation.data.get("permission_status"),
        "evidence_reference": observation.data["input"]["evidence_reference"],
        "evidence_sha256": observation.data["evidence_sha256"],
        "synthetic": observation.synthetic,
        "review_status": status,
        "observation_sha256": observation_packet_sha256(observation),
        "reviews": [
            {
                "id": row.id,
                "reviewer": row.reviewer,
                "decision": row.decision,
                "observation_sha256": row.data["observation_sha256"],
                "evidence_reference": row.data["evidence_reference"],
                "ts": row.ts,
            }
            for row in reviews
        ],
    }


@router.post("/recovery-observations/{observation_id}/review", status_code=201)
async def review_recovery_observation(
    observation_id: str,
    body: RecoveryObservationReviewInput,
    request: Request,
    reviewer: str = Depends(custodian),
    s: AsyncSession = Depends(db),
):
    dialect = s.get_bind().dialect.name
    if dialect == "sqlite":
        await s.execute(text("BEGIN IMMEDIATE"))
        observation = await s.get(RecoverySaleObservation, observation_id)
    elif dialect == "postgresql":
        observation = await s.scalar(
            select(RecoverySaleObservation)
            .where(RecoverySaleObservation.id == observation_id)
            .with_for_update()
        )
    else:
        observation = await s.get(RecoverySaleObservation, observation_id)
    if observation is None:
        raise HTTPException(404, "Recovery observation not found")
    if observation.synthetic:
        raise HTTPException(409, "Synthetic observations do not enter evidence review")
    recorded_by = observation.data.get("recorded_by")
    if recorded_by and recorded_by == reviewer:
        raise HTTPException(409, "Observation submitters cannot review their own observation")
    reviews = list(
        await s.scalars(
            select(RecoveryObservationReview).where(
                RecoveryObservationReview.observation_id == observation_id
            )
        )
    )
    if any(review.decision == "reject" for review in reviews):
        raise HTTPException(409, "Observation review is closed after a rejection")
    if len(reviews) >= 2:
        raise HTTPException(409, "Observation already has two independent reviews")
    from .security.attestation import (
        production_cosigner_subject_hash,
        sign_digest,
    )

    review_id = str(uuid4())
    observation_hash = observation_packet_sha256(observation)
    review_fields = {
        "review_id": review_id,
        "observation_id": observation_id,
        "reviewer": reviewer,
        "decision": body.decision,
        "evidence_reference": body.evidence_reference,
        "observation_sha256": observation_hash,
    }
    statement_digest = recovery_review_statement_sha256(**review_fields)
    subject_hash = production_cosigner_subject_hash(
        request, "credit_officer", [], original_actor=recorded_by
    )
    if subject_hash is None:
        subject_hash = sha256(reviewer.encode("utf-8")).hexdigest()
    if subject_hash != sha256(reviewer.encode("utf-8")).hexdigest():
        raise HTTPException(403, "Review signer does not match the authenticated reviewer")
    review_attestation = await sign_digest(
        statement_digest,
        role="credit_officer",
        signer_subject_hash=subject_hash,
    )
    row = RecoveryObservationReview(
        id=review_id,
        observation_id=observation_id,
        reviewer=reviewer,
        decision=body.decision,
        data={
            "evidence_reference": body.evidence_reference,
            "reviewer": reviewer,
            "decision": body.decision,
            "observation_sha256": observation_hash,
            "statement_sha256": statement_digest,
            "attestation": review_attestation,
        },
    )
    s.add(row)
    try:
        await s.flush()
    except IntegrityError as exc:
        raise HTTPException(409, "Reviewer has already reviewed this observation") from exc
    link_request_resource(
        s,
        request,
        action="review_recovery_observation",
        resource_type="recovery_observation_review",
        resource_id=row.id,
    )
    link_request_resource(
        s,
        request,
        action="review_recovery_observation",
        resource_type="recovery_observation",
        resource_id=observation.id,
    )
    reviews.append(row)
    status = (
        "REJECTED"
        if any(review.decision == "reject" for review in reviews)
        else "ACCEPTED"
        if len(reviews) == 2
        else "PENDING_SECOND_REVIEW"
    )
    return {
        "observation_id": observation_id,
        "status": status,
        "reviews": len(reviews),
        "observation_sha256": row.data["observation_sha256"],
        "review_id": row.id,
        "review_statement_sha256": statement_digest,
        "review_attestation": review_attestation,
    }


@router.post("/recovery-observations", status_code=201)
async def record_recovery_observation(
    body: RecoveryObservationInput,
    request: Request,
    s: AsyncSession = Depends(db),
):
    from .security.access import require_resource_grant

    case_id = await s.scalar(
        select(RecoveryDisposition.case_id).where(
            RecoveryDisposition.id == body.disposition_id
        )
    )
    if case_id is None:
        raise HTTPException(404, "Resource not found")
    require_resource_grant(
        request,
        "recovery_case",
        case_id,
        "record_observation",
        hide_existence=True,
    )

    dialect = s.get_bind().dialect.name
    if dialect == "sqlite":
        await s.execute(text("BEGIN IMMEDIATE"))
        disposition = await s.get(RecoveryDisposition, body.disposition_id)
    elif dialect == "postgresql":
        disposition = await s.scalar(
            select(RecoveryDisposition)
            .where(RecoveryDisposition.id == body.disposition_id)
            .with_for_update()
        )
    else:
        disposition = await s.get(RecoveryDisposition, body.disposition_id)
    if disposition is None:
        raise HTTPException(404, "Resource not found")
    if disposition.case_id != case_id:
        raise HTTPException(409, "Recovery disposition parent changed during authorization")
    disposition_synthetic = disposition.data.get("synthetic")
    if not isinstance(disposition_synthetic, bool):
        raise HTTPException(
            409,
            "Recovery disposition has no evidence classification; it cannot enter the oracle",
        )
    if body.synthetic is not disposition_synthetic:
        raise HTTPException(422, "Observation classification must match its recovery disposition")
    if not body.buyer_independent or not body.share_permission:
        raise HTTPException(422, "Independent buyer evidence and sharing permission are required")
    permission = body.permission_evidence
    permission_attestation_verification = None
    if not body.synthetic:
        if permission is None or not {"retain", "anonymize", "index", "credit_decision"}.issubset(
            permission.allowed_uses
        ):
            raise HTTPException(
                422,
                "Observed sales require permission claims for retention, anonymization, index, and credit-decision use",
            )
        permission_attestation_verification = verify_configured_permission_attestation(
            permission
        )
        today = datetime.now(timezone.utc).date()
        if not permission_covers_sale_and_publication(
            permission, body.sale_day, today
        ):
            raise HTTPException(
                422,
                "Observed-sale permission must cover the sale date and current evidence intake",
            )
        if await active_permission_revocations(
            s, permission.permission_sha256,
            grantor=permission.grantor,
            uses={"retain", "anonymize", "index", "credit_decision"}, as_of=today,
        ):
            raise HTTPException(409, "Permission has a signed withdrawal effective for oracle use")
    if permission is not None and not permission_covers_sale_evidence(
        permission, body.evidence_sha256
    ):
        raise HTTPException(
            422,
            "Data permission claim must reference this sale-evidence digest",
        )
    if not body.synthetic and body.unit_gross_proceeds_cents is None:
        raise HTTPException(
            422,
            "Observed sales require gross proceeds and transaction costs",
        )
    if body.sale_day > datetime.now(timezone.utc).date():
        raise HTTPException(422, "Sale date cannot be in the future")
    if len(set(body.serials)) != len(body.serials):
        raise HTTPException(422, "Sale serials must be unique")
    sold_serials = set(disposition.data["command"]["serials"])
    if not set(body.serials).issubset(sold_serials):
        raise HTTPException(422, "Observation serials must belong to the recovery disposition")
    assets = list(await s.scalars(select(Asset).where(Asset.deal_id == disposition.deal_id)))
    assets_by_serial = {asset.serial: asset for asset in assets}
    if any(
        serial not in assets_by_serial
        or assets_by_serial[serial].data.get("sku") != body.sku
        for serial in body.serials
    ):
        raise HTTPException(422, "Every sold serial must match the observation SKU")
    proceeds = body.unit_proceeds_cents * len(body.serials)
    if proceeds > 9_000_000_000_000_000:
        raise HTTPException(422, "Observation proceeds exceed supported precision")
    existing_rows = list(
        await s.scalars(select(RecoverySaleObservation).where(
            RecoverySaleObservation.disposition_id == body.disposition_id,
        ))
    )
    existing_sku = next((row for row in existing_rows if row.sku == body.sku), None)
    if existing_sku:
        if existing_sku.data.get("input") == body.model_dump(mode="json"):
            link_request_resource(
                s,
                request,
                action="record_recovery_observation",
                resource_type="recovery_observation",
                resource_id=existing_sku.id,
            )
            link_request_resource(
                s,
                request,
                action="record_recovery_observation",
                resource_type="recovery_case",
                resource_id=disposition.case_id,
            )
            return {"id": existing_sku.id, "status": "recorded", "synthetic": existing_sku.synthetic}
        raise HTTPException(409, "A sale observation for this disposition and SKU is already fixed")
    existing_serials = {
        serial for row in existing_rows for serial in row.data.get("serials", [])
    }
    if existing_serials.intersection(body.serials):
        raise HTTPException(422, "A serial cannot be included in multiple sale observations")
    combined_serials = existing_serials.union(body.serials)
    combined_proceeds = proceeds + sum(row.proceeds_cents for row in existing_rows)
    disposition_proceeds = disposition.data["command"]["proceeds_cents"]
    if combined_proceeds > disposition_proceeds:
        raise HTTPException(422, "Observed proceeds exceed recovery disposition proceeds")
    if combined_serials == sold_serials and combined_proceeds != disposition_proceeds:
        raise HTTPException(422, "Sale proceeds must reconcile to the recovery disposition")
    if combined_proceeds == disposition_proceeds and combined_serials != sold_serials:
        raise HTTPException(422, "All disposition serials must be allocated to sale observations")
    observation = RecoverySaleObservation(
        deal_id=disposition.deal_id,
        disposition_id=body.disposition_id,
        permission_sha256=(permission.permission_sha256 if permission is not None else None),
        sku=body.sku,
        participant=body.participant,
        sale_day=body.sale_day,
        quantity=len(body.serials),
        proceeds_cents=proceeds,
        synthetic=body.synthetic,
        data={
            "input": body.model_dump(mode="json"),
            "serials": sorted(body.serials),
            "evidence_sha256": body.evidence_sha256,
            "buyer_independent": body.buyer_independent,
            "share_permission": body.share_permission,
            "permission_status": (
                "NOT_APPLICABLE_SYNTHETIC"
                if body.synthetic
                else "REPORTED_PERMISSION_CLAIM"
                if permission is not None
                else "UNVERIFIED_LEGACY_PERMISSION"
            ),
            "permission_attestation_verification": permission_attestation_verification,
            "evidence_reference": body.evidence_reference,
            "validation_status": "SYNTHETIC_SCENARIO" if body.synthetic else "PENDING_INDEPENDENT_REVIEW",
            "recorded_by": getattr(request.state, "actor", None),
            "recorded_at": datetime.now(timezone.utc).isoformat(),
        },
    )
    s.add(observation)
    await s.flush()
    link_request_resource(
        s,
        request,
        action="record_recovery_observation",
        resource_type="recovery_observation",
        resource_id=observation.id,
    )
    link_request_resource(
        s,
        request,
        action="record_recovery_observation",
        resource_type="recovery_case",
        resource_id=disposition.case_id,
    )
    return {"id": observation.id, "status": "recorded", "synthetic": observation.synthetic}


@router.post("/recovery-ticks", status_code=201)
async def settle_recovery_observations(
    body: RecoveryWindowInput,
    request: Request,
    s: AsyncSession = Depends(db),
):
    if body.day >= datetime.now(timezone.utc).date():
        raise HTTPException(422, "Settlement window must have closed")
    if len(set(body.observation_ids)) != len(body.observation_ids):
        raise HTTPException(422, "Observation IDs must be unique")
    from .security.access import require_resource_grant

    for observation_id in body.observation_ids:
        require_resource_grant(
            request,
            "recovery_observation",
            observation_id,
            "settle",
            hide_existence=True,
        )
    require_resource_grant(
        request,
        "oracle_index",
        f"resale_ltv/{body.sku}",
        "publish_recovery_print",
        hide_existence=True,
    )
    observations = list(
        await s.scalars(
            select(RecoverySaleObservation).where(
                RecoverySaleObservation.id.in_(body.observation_ids)
            )
        )
    )
    if len(observations) != len(body.observation_ids):
        raise HTTPException(404, "Resource not found")
    synthetic_values = {o.synthetic for o in observations}
    if len(synthetic_values) != 1:
        raise HTTPException(422, "Synthetic and real observations cannot share a print")
    if not observations[0].synthetic:
        reviews = list(
            await s.scalars(
                select(RecoveryObservationReview).where(
                    RecoveryObservationReview.observation_id.in_(body.observation_ids)
                )
            )
        )
        reviews_by_observation = defaultdict(list)
        for review in reviews:
            reviews_by_observation[review.observation_id].append(review)
        for observation in observations:
            observation_reviews = reviews_by_observation[observation.id]
            if (
                len(observation_reviews) != 2
                or len({review.reviewer for review in observation_reviews}) != 2
                or any(review.decision != "accept" for review in observation_reviews)
            ):
                raise HTTPException(409, "Each real observation requires two distinct accepted reviews")
            if any(
                not isinstance(review.data, dict)
                or not isinstance(review.data.get("statement_sha256"), str)
                or not isinstance(review.data.get("attestation"), dict)
                for review in observation_reviews
            ):
                raise HTTPException(
                    409,
                    "Each real observation requires signed review attestations",
                )
    dispositions = {
        row.id: row
        for row in await s.scalars(
            select(RecoveryDisposition).where(
                RecoveryDisposition.id.in_({o.disposition_id for o in observations})
            )
        )
    }
    all_observations = list(
        await s.scalars(
            select(RecoverySaleObservation).where(
                RecoverySaleObservation.disposition_id.in_(dispositions)
            )
        )
    )
    by_disposition = defaultdict(list)
    for observation in all_observations:
        by_disposition[observation.disposition_id].append(observation)
    for disposition_id, linked in by_disposition.items():
        disposition = dispositions[disposition_id]
        serials = {
            serial for row in linked for serial in row.data.get("serials", [])
        }
        proceeds = sum(row.proceeds_cents for row in linked)
        if (
            serials != set(disposition.data["command"]["serials"])
            or proceeds != disposition.data["command"]["proceeds_cents"]
        ):
            raise HTTPException(422, "Every source disposition must fully reconcile before settlement")
    trades = []
    seen_participants = set()
    permission_attestation_verifications = []
    for observation in observations:
        if observation.sku != body.sku or not body.day - timedelta(days=2) <= observation.sale_day <= body.day:
            raise HTTPException(422, "Observation SKU or sale date is outside this settlement window")
        if not observation.data.get("buyer_independent") or not observation.data.get("share_permission"):
            raise HTTPException(422, "Observation is missing required eligibility evidence")
        permission = observation.data.get("input", {}).get("permission_evidence")
        if permission is None:
            if not observation.synthetic:
                raise HTTPException(409, "Observed sale lacks structured data-rights evidence")
        else:
            allowed_uses = permission.get("allowed_uses", [])
            if not observation.synthetic and not {
                "retain", "anonymize", "index", "credit_decision"
            }.issubset(allowed_uses):
                raise HTTPException(
                    422,
                    "Permission does not cover retention, anonymization, index, and credit-decision use",
                )
            if not observation.synthetic:
                verification = verify_configured_permission_attestation(permission)
                saved_verification = observation.data.get(
                    "permission_attestation_verification"
                )
                if not isinstance(saved_verification, dict) or any(
                    saved_verification.get(field) != verification[field]
                    for field in ("key_id", "statement_sha256")
                ):
                    raise HTTPException(
                        409,
                        "Stored oracle permission verification does not match the signed claim",
                    )
                if await active_permission_revocations(
                    s, permission["permission_sha256"],
                    grantor=permission["grantor"],
                    uses={"retain", "anonymize", "index", "credit_decision"},
                    as_of=datetime.now(timezone.utc).date(),
                ):
                    raise HTTPException(
                        409, "Permission has a signed withdrawal effective for oracle use"
                    )
                permission_attestation_verifications.append(verification)
            effective_on = date.fromisoformat(permission["effective_on"])
            expires_on = date.fromisoformat(permission["expires_on"])
            if (
                effective_on > body.day
                or expires_on < body.day
                or effective_on > datetime.now(timezone.utc).date()
                or expires_on < datetime.now(timezone.utc).date()
            ):
                raise HTTPException(422, "Data permission is not active for index publication")
        if observation.participant in seen_participants:
            raise HTTPException(422, "Only one observation per participant is allowed in a window")
        seen_participants.add(observation.participant)
        trades.append(
            Trade(
                reference=observation.id,
                participant=observation.participant,
                day=observation.sale_day,
                price=Decimal(observation.proceeds_cents) / Decimal(observation.quantity * 100),
                volume=Decimal(observation.quantity),
                arm_length=True,
                family="resale_ltv",
                sku=observation.sku,
            )
        )
    window = Window(
        family="resale_ltv",
        sku=body.sku,
        day=body.day,
        trades=trades,
        synthetic=observations[0].synthetic,
    )
    result = settle(window)
    result["synthetic"] = observations[0].synthetic
    result["source_observation_ids"] = sorted(body.observation_ids)
    result["permission_status"] = (
        "NOT_APPLICABLE_SYNTHETIC"
        if observations[0].synthetic
        else "REVIEWED_PERMISSION_CLAIM"
        if all(
            observation.data.get("input", {}).get("permission_evidence")
            and observation.data.get("permission_status") == "REPORTED_PERMISSION_CLAIM"
            for observation in observations
        )
        else "UNVERIFIED_LEGACY_PERMISSION"
    )
    result["credit_decision_use_status"] = (
        "NOT_APPLICABLE_SYNTHETIC"
        if observations[0].synthetic
        else "DECLARED_FOR_ALL_SOURCES"
        if all(
            observation.data.get("input", {}).get("permission_evidence")
            and "credit_decision"
            in observation.data["input"]["permission_evidence"].get(
                "allowed_uses", []
            )
            for observation in observations
        )
        else "NOT_ESTABLISHED_LEGACY_PERMISSION"
    )
    result["anonymize_use_status"] = (
        "NOT_APPLICABLE_SYNTHETIC"
        if observations[0].synthetic
        else "DECLARED_FOR_ALL_SOURCES"
        if all(
            observation.data.get("input", {}).get("permission_evidence")
            and "anonymize"
            in observation.data["input"]["permission_evidence"].get("allowed_uses", [])
            for observation in observations
        )
        else "NOT_ESTABLISHED_LEGACY_PERMISSION"
    )
    result["permission_attestation_status"] = (
        "NOT_APPLICABLE_SYNTHETIC"
        if observations[0].synthetic
        else "VERIFIED_FOR_ALL_SOURCES"
        if len(permission_attestation_verifications) == len(observations)
        else "NOT_ESTABLISHED_LEGACY_PERMISSION"
    )
    if permission_attestation_verifications:
        trust_digests = {
            item["trust_bundle_sha256"]
            for item in permission_attestation_verifications
        }
        if len(trust_digests) != 1:
            raise HTTPException(503, "Oracle permission trust bundle changed during settlement")
        result["permission_trust_bundle_sha256"] = next(iter(trust_digests))
    result["source_reviews"] = (
        []
        if observations[0].synthetic
        else sorted(
            [
                {
                    "observation_id": review.observation_id,
                    "review_id": review.id,
                    "reviewer": review.reviewer,
                    "decision": review.decision,
                    "observation_sha256": review.data["observation_sha256"],
                    "evidence_reference": review.data["evidence_reference"],
                    "statement_sha256": review.data["statement_sha256"],
                    "attestation": review.data["attestation"],
                }
                for review in reviews
            ],
            key=lambda item: (item["observation_id"], item["reviewer"]),
        )
    )
    if not observations[0].synthetic:
        reconciliation = reconciliation_packet(
            all_observations,
            [
                {"id": row.id, "reference": row.reference, "data": row.data}
                for row in dispositions.values()
            ],
        )
        result["source_reconciliation_sha256"] = reconciliation_sha256(reconciliation)
    print_row = Print(
        family="resale_ltv", sku=body.sku, day=body.day.isoformat(), data=result
    )
    s.add(print_row)
    try:
        await s.flush()
    except IntegrityError as exc:
        raise HTTPException(409, "First recovery print already locked") from exc
    link_request_resource(
        s,
        request,
        action="publish_recovery_print",
        resource_type="oracle_print",
        resource_id=print_row.id,
    )
    link_request_resource(
        s,
        request,
        action="publish_recovery_print",
        resource_type="oracle_index",
        resource_id=f"resale_ltv/{body.sku}",
    )
    linked_case_ids = set()
    for observation in observations:
        link_request_resource(
            s,
            request,
            action="publish_recovery_print",
            resource_type="recovery_observation",
            resource_id=observation.id,
        )
        case_id = dispositions[observation.disposition_id].case_id
        if case_id not in linked_case_ids:
            link_request_resource(
                s,
                request,
                action="publish_recovery_print",
                resource_type="recovery_case",
                resource_id=case_id,
            )
            linked_case_ids.add(case_id)
    return result


def settle(b):
    groups = defaultdict(lambda: [Decimal(0), Decimal(0)])
    seen = set()
    for t in b.trades:
        if (
            t.reference in seen
            or not t.arm_length
            or (t.family, t.sku) != (b.family, b.sku)
            or not b.day - timedelta(days=2) <= t.day <= b.day
        ):
            raise HTTPException(422, "Duplicate or ineligible trade")
        seen.add(t.reference)
        groups[t.participant][0] += t.volume
        groups[t.participant][1] += t.volume * t.price
    total = sum(v for v, _ in groups.values())
    if len(groups) < 10 or total < 100 or len({t.day for t in b.trades}) < 2:
        raise HTTPException(
            422,
            "Insufficient multi-day liquidity (10 participants and 100 units required)",
        )
    # Redistribute excess weights proportionally until each final share is <=10%.
    remaining = dict(groups)
    budget = Decimal(1)
    weights = {}
    cap = Decimal("0.1")
    while remaining:
        volume = sum(v for v, _ in remaining.values())
        overweight = [p for p, (v, _) in remaining.items() if budget * v > cap * volume]
        if not overweight:
            weights.update({p: budget * v / volume for p, (v, _) in remaining.items()})
            break
        for p in overweight:
            weights[p] = cap
            budget -= cap
            del remaining[p]
    value = sum(weights[p] * paid / v for p, (v, paid) in groups.items())
    return dict(
        value=float(value),
        volume=float(total),
        participants=len(groups),
        window_days=3,
        max_share_pct=float(max(weights.values()) * 100),
        locked=True,
        synthetic=b.synthetic,
        manifest=sha256(b.model_dump_json().encode()).hexdigest(),
    )


@router.post("/ticks", status_code=201)
async def tick(b: Window, request: Request, s: AsyncSession = Depends(db)):
    if not b.synthetic:
        raise HTTPException(
            422,
            "Observed trade windows require a permissioned, independently reviewed ingestion path; only synthetic windows are supported here",
        )
    if b.day >= datetime.now(timezone.utc).date():
        raise HTTPException(422, "Settlement window must have closed")
    from .security.access import require_resource_grant

    require_resource_grant(
        request,
        "oracle_index",
        f"{b.family}/{b.sku}",
        "publish_synthetic_print",
    )
    result = settle(b)
    print_row = Print(
        family=b.family, sku=b.sku, day=b.day.isoformat(), data=result
    )
    s.add(print_row)
    try:
        await s.flush()
    except IntegrityError as exc:
        raise HTTPException(409, "First print already locked") from exc
    link_request_resource(
        s,
        request,
        action="publish_synthetic_print",
        resource_type="oracle_print",
        resource_id=print_row.id,
    )
    link_request_resource(
        s,
        request,
        action="publish_synthetic_print",
        resource_type="oracle_index",
        resource_id=f"{b.family}/{b.sku}",
    )
    return result


@router.get("/indices/{family}/{sku}")
async def indices(
    family: Family, sku: str, request: Request, s: AsyncSession = Depends(db)
):
    link_request_resource(
        s,
        request,
        action="read",
        resource_type="oracle_index",
        resource_id=f"{family}/{sku}",
    )
    return [
        dict(day=p.day, **p.data)
        for p in await s.scalars(
            select(Print)
            .where(Print.family == family, Print.sku == sku)
            .order_by(Print.day)
        )
    ]


@router.get("/indices/rental_dscr/{sku}/rental-witness/{day}")
async def rental_index_witness(
    sku: str,
    day: date,
    request: Request,
    reviewer: str = Depends(custodian),
    s: AsyncSession = Depends(db),
):
    row = await s.scalar(select(Print).where(
        Print.family == "rental_dscr", Print.sku == sku, Print.day == day.isoformat()
    ))
    if row is None or "source_observation_ids" not in row.data:
        raise HTTPException(404, "Observed rental print not found")
    link_request_resource(s, request, action="read_rental_witness",
                          resource_type="oracle_index", resource_id=f"rental_dscr/{sku}")
    source_ids = row.data["source_observation_ids"]
    observations = list(await s.scalars(select(RentalMarketObservation).where(
        RentalMarketObservation.id.in_(source_ids)
    )))
    reviews = list(await s.scalars(select(RentalMarketObservationReview).where(
        RentalMarketObservationReview.observation_id.in_(source_ids)
    )))
    if {item.id for item in observations} != set(source_ids):
        raise HTTPException(409, "Observed rental print has incomplete source observations")
    return {
        "format": "computecredit-rental-oracle-witness/1",
        "family": "rental_dscr", "sku": sku, "day": day.isoformat(),
        "tick": {"day": row.day, **row.data},
        "tick_sha256": sha256(canonical({"day": row.day, **row.data})).hexdigest(),
        "source_observation_ids": sorted(source_ids),
        "observations": [rental_observation_packet(item) for item in sorted(observations, key=lambda item: item.id)],
        "reviews": [
            {"id": item.id, "observation_id": item.observation_id,
             "reviewer": item.reviewer, "decision": item.decision,
             "data": item.data, "ts": item.ts.isoformat()}
            for item in sorted(reviews, key=lambda item: (item.observation_id, item.reviewer, item.id))
        ],
        "permission_withdrawals": [
            row.data for row in await s.scalars(select(OraclePermissionRevocation).where(
                OraclePermissionRevocation.permission_sha256.in_({
                    item.permission_sha256 for item in observations if item.permission_sha256
                })
            ))
        ],
        "scope": "PRIVATE_SOURCE_AND_REVIEW_DATA; SIGNED CLAIMS AND DIGESTS DO NOT ESTABLISH LEGAL AUTHORITY, SOURCE IDENTITY, CASH OR SERVICE DELIVERY, OR INSTITUTIONAL ACCEPTANCE",
    }


@router.get("/indices/{family}/{sku}/signed-bundle")
async def signed_index_bundle(
    family: Family, sku: str, request: Request, s: AsyncSession = Depends(db)
):
    from .security.attestation import sign_digest

    ticks = [
        dict(day=p.day, **p.data)
        for p in await s.scalars(
            select(Print)
            .where(Print.family == family, Print.sku == sku)
            .order_by(Print.day)
        )
    ]
    record = {
        "format": "computecredit-oracle-index/1",
        "family": family,
        "sku": sku,
        "tick_count": len(ticks),
        "ticks": ticks,
    }
    digest = sha256(canonical(record)).hexdigest()
    attestation = await sign_digest(digest, role="trustee")
    link_request_resource(
        s,
        request,
        action="export",
        resource_type="oracle_index",
        resource_id=f"{family}/{sku}",
    )
    link_request_resource(
        s,
        request,
        action="export",
        resource_type="oracle_bundle",
        resource_id=f"{family}/{sku}:{digest}",
    )
    return {
        "record": record,
        "sha256": digest,
        "attestation": attestation,
    }


@router.get("/indices/resale_ltv/{sku}/recovery-witness/{day}")
async def recovery_index_witness(
    sku: str,
    day: date,
    request: Request,
    reviewer: str = Depends(custodian),
    s: AsyncSession = Depends(db),
):
    row = await s.scalar(
        select(Print).where(
            Print.family == "resale_ltv",
            Print.sku == sku,
            Print.day == day.isoformat(),
        )
    )
    if row is None or "source_observation_ids" not in row.data:
        raise HTTPException(404, "Recovery oracle print not found")
    link_request_resource(
        s,
        request,
        action="read_recovery_witness",
        resource_type="oracle_index",
        resource_id=f"resale_ltv/{sku}",
    )
    if row.data.get("synthetic"):
        raise HTTPException(409, "Synthetic prints do not have a private evidence witness")

    source_ids = row.data["source_observation_ids"]
    observations = list(
        await s.scalars(
            select(RecoverySaleObservation).where(
                RecoverySaleObservation.disposition_id.in_(
                    select(RecoverySaleObservation.disposition_id).where(
                        RecoverySaleObservation.id.in_(source_ids)
                    )
                )
            )
        )
    )
    by_id = {observation.id: observation for observation in observations}
    if not set(source_ids).issubset(by_id):
        raise HTTPException(409, "Recovery source observations are incomplete")
    disposition_ids = {observation.disposition_id for observation in observations}
    dispositions = list(
        await s.scalars(
            select(RecoveryDisposition).where(RecoveryDisposition.id.in_(disposition_ids))
        )
    )
    reviews = list(
        await s.scalars(
            select(RecoveryObservationReview).where(
                RecoveryObservationReview.observation_id.in_(source_ids)
            )
        )
    )
    signed_review_flags = [
        isinstance(review.data, dict)
        and isinstance(review.data.get("statement_sha256"), str)
        and isinstance(review.data.get("attestation"), dict)
        for review in reviews
    ]
    if any(signed_review_flags) and not all(signed_review_flags):
        raise HTTPException(
            409,
            "Recovery witness cannot mix signed and legacy review records",
        )
    tick = {"day": row.day, **row.data}
    reconciliation = reconciliation_packet(
        observations,
        [
            {"id": disposition.id, "reference": disposition.reference, "data": disposition.data}
            for disposition in dispositions
        ],
    )
    if reconciliation_sha256(reconciliation) != row.data.get("source_reconciliation_sha256"):
        raise HTTPException(409, "Recovery reconciliation no longer matches the locked print")
    witness = {
        "format": (
            "computecredit-recovery-witness/2"
            if signed_review_flags and all(signed_review_flags)
            else "computecredit-recovery-witness/1"
        ),
        "family": "resale_ltv",
        "sku": sku,
        "day": row.day,
        "tick_sha256": sha256(canonical(tick)).hexdigest(),
        "reconciliation": reconciliation,
        "source_observation_ids": sorted(source_ids),
        "reviews": [
            {
                "id": review.id,
                "observation_id": review.observation_id,
                "reviewer": review.reviewer,
                "decision": review.decision,
                "data": review.data,
            }
            for review in sorted(reviews, key=lambda item: (item.observation_id, item.reviewer))
        ],
    }
    return witness


class Quote(RequestModel):
    deal_id: str
    product: Literal["RVI", "Compute Default Protection", "All-Risk EDP"]
    limit: PositiveFloat
    tria: bool = False
    insured_value: PositiveFloat


@router.post("/risk-transfer/quote")
async def quote(b: Quote, request: Request, s: AsyncSession = Depends(db)):
    from .security.access import require_resource_grant

    require_resource_grant(
        request,
        "deal",
        b.deal_id,
        "read_risk_transfer_quote",
        hide_existence=True,
    )
    try:
        d = await find(s, Deal, b.deal_id)
    except HTTPException as exc:
        if exc.status_code == 404:
            raise HTTPException(404, "Resource not found") from exc
        raise
    issues = []
    if b.product == "All-Risk EDP":
        if b.limit < 0.8 * b.insured_value:
            issues.append("Below 80% coinsurance")
        if not b.tria:
            issues.append("TRIA review required")
    return dict(
        submission=b.model_dump(),
        deal=d.name,
        demo=bool(d.data.get("demo")),
        principal=d.data["principal"],
        documents=[
            {
                "sha256": doc.digest,
                "kind": doc.kind,
                "blockers": sum(f["status"] == "BLOCKER" for f in doc.data["findings"]),
            }
            for doc in await s.scalars(select(Document).where(Document.deal_id == d.id))
        ],
        collateral=[
            {"serial": a.serial, **a.data}
            for a in await s.scalars(select(Asset).where(Asset.deal_id == d.id))
        ],
        policies=[
            p.data
            for p in await s.scalars(select(Policy).where(Policy.deal_id == d.id))
        ],
        radar=await snapshot(d.id, s),
        issues=issues,
        status="review" if issues else "ready for underwriting",
    )
