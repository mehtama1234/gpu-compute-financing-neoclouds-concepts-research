"""72-Hour Step-In Readiness Gate, Backup Operator SLA & Wrong-Way-Risk Insurance Binding Desk."""

from hashlib import sha256
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .db import Asset, Deal, Document, Policy, Vault, db, utc
from .deals import find
from .draws import canonical
from .schema import RequestModel
from .security.attestation import sign_digest

router = APIRouter(prefix="/deals/{deal_id}/step-in")
Cents = Annotated[int, Field(strict=True, ge=0, le=9_000_000_000_000_000)]
PositiveCents = Annotated[int, Field(strict=True, gt=0, le=9_000_000_000_000_000)]

APPROVED_INSURER_RATINGS = {"AAA", "AA+", "AA", "AA-", "A+", "A", "A-"}


class BackupOperatorRequest(RequestModel):
    operator_name: str = Field(min_length=2, max_length=160)
    takeover_window_hours: int = Field(strict=True, ge=1, le=720)
    sla_days: int = Field(strict=True, ge=1, le=365)
    monthly_standby_fee_cents: Cents
    bis_nist_cleared: bool
    evidence_reference: str = Field(min_length=1, max_length=500)


class BindPolicyRequest(RequestModel):
    product: Literal["RVI", "CDP", "EDP"]
    insurer_name: str = Field(min_length=2, max_length=160)
    insurer_rating: str = Field(min_length=1, max_length=16)
    vendor_affiliated: bool = False
    attachment_cents: Cents = 0
    limit_cents: PositiveCents
    insured_value_cents: PositiveCents
    annual_premium_bps: int = Field(strict=True, ge=1, le=5000)
    tria_included: bool = True
    policy_reference: str = Field(min_length=1, max_length=160)


@router.post("/backup-operator", status_code=201)
async def register_backup_operator(
    deal_id: str,
    body: BackupOperatorRequest,
    request: Request,
    s: AsyncSession = Depends(db),
):
    deal = await find(s, Deal, deal_id)
    if body.takeover_window_hours > 72:
        raise HTTPException(
            422,
            "Step-in takeover window exceeds 72-hour colocation energization limit",
        )
    if body.sla_days < 30:
        raise HTTPException(
            422,
            "Backup operator SLA must cover at least 30 days of continuous operation",
        )
    if not body.bis_nist_cleared:
        raise HTTPException(
            422,
            "Backup operator must hold BIS/NIST export-control and sanitization clearance",
        )

    record = {
        "operator_name": body.operator_name,
        "takeover_window_hours": body.takeover_window_hours,
        "sla_days": body.sla_days,
        "monthly_standby_fee_cents": body.monthly_standby_fee_cents,
        "bis_nist_cleared": body.bis_nist_cleared,
        "evidence_reference": body.evidence_reference,
        "registered_at": utc().isoformat(),
    }
    deal.data = {**deal.data, "backup_operator_sla": record}
    await s.flush()
    from .security.audit import link_request_resource

    link_request_resource(
        s,
        request,
        action="configure_backup_operator",
        resource_type="deal",
        resource_id=deal.id,
    )
    return {"deal_id": deal.id, "backup_operator_sla": record}


@router.post("/bind-policy", status_code=201)
async def bind_risk_transfer_policy(
    deal_id: str,
    body: BindPolicyRequest,
    request: Request,
    s: AsyncSession = Depends(db),
):
    await find(s, Deal, deal_id)

    # Wrong-way risk gate: vendor-affiliated insurers cannot underwrite RVI or CDP
    if body.vendor_affiliated and body.product in ("RVI", "CDP"):
        raise HTTPException(
            422,
            f"Wrong-way risk: vendor-affiliated insurer cannot underwrite {body.product}",
        )

    if body.insurer_rating.upper() not in APPROVED_INSURER_RATINGS:
        raise HTTPException(
            422,
            f"Insurer rating '{body.insurer_rating}' is below institutional A- minimum",
        )

    if body.product == "EDP":
        min_edp_limit = int(round(0.80 * body.insured_value_cents))
        if body.limit_cents < min_edp_limit:
            raise HTTPException(
                422,
                f"EDP limit ({body.limit_cents}) is below 80% coinsurance minimum ({min_edp_limit})",
            )
        if not body.tria_included:
            raise HTTPException(
                422,
                "All-Risk EDP requires TRIA terrorism coverage endorsement",
            )

    annual_premium_cents = int(
        round(body.limit_cents * (body.annual_premium_bps / 10_000.0))
    )
    certificate = {
        "policy_id": str(uuid4()),
        "deal_id": deal_id,
        "product": body.product,
        "policy_reference": body.policy_reference,
        "insurer_name": body.insurer_name,
        "insurer_rating": body.insurer_rating.upper(),
        "vendor_affiliated": body.vendor_affiliated,
        "attachment_cents": body.attachment_cents,
        "limit_cents": body.limit_cents,
        "insured_value_cents": body.insured_value_cents,
        "annual_premium_bps": body.annual_premium_bps,
        "annual_premium_cents": annual_premium_cents,
        "tria_included": body.tria_included,
        "bound_at": utc().isoformat(),
        "status": "BOUND",
    }
    digest = sha256(canonical(certificate)).hexdigest()
    attestation = await sign_digest(digest, role="collateral_agent")
    stored = {
        **certificate,
        "sha256": digest,
        "attestation": attestation,
    }
    row = Policy(id=certificate["policy_id"], deal_id=deal_id, data=stored)
    s.add(row)
    await s.flush()
    from .security.audit import link_request_resource

    link_request_resource(
        s,
        request,
        action="bind_step_in_policy",
        resource_type="deal",
        resource_id=deal_id,
    )
    link_request_resource(
        s,
        request,
        action="bind_step_in_policy",
        resource_type="risk_transfer_policy",
        resource_id=row.id,
    )
    return stored


@router.get("/readiness")
async def step_in_readiness(deal_id: str, s: AsyncSession = Depends(db)):
    deal = await find(s, Deal, deal_id)
    docs = list(await s.scalars(select(Document).where(Document.deal_id == deal_id)))
    vaults = list(await s.scalars(select(Vault).where(Vault.deal_id == deal_id)))
    assets = list(await s.scalars(select(Asset).where(Asset.deal_id == deal_id)))
    policies = list(await s.scalars(select(Policy).where(Policy.deal_id == deal_id)))

    # 1. Landlord Waiver / Colo MSA check
    colo_docs = [d for d in docs if d.kind in ("colo_msa", "colo", "landlord_waiver")]
    colo_blockers = sum(
        1
        for d in colo_docs
        for f in (d.data or {}).get("findings", [])
        if isinstance(f, dict) and f.get("status") == "BLOCKER"
    )
    landlord_ready = (len(colo_docs) > 0 and colo_blockers == 0) or bool(
        (deal.data or {}).get("landlord_waiver_verified")
    )

    # 2. Escrowed BMC/IPMI credentials
    escrow_ready = len(vaults) > 0

    # 3. UCC-1 serial perfection
    ucc_ready = len(assets) > 0

    # 4. 72-hour Backup Operator SLA
    sla = (deal.data or {}).get("backup_operator_sla")
    backup_ready = bool(
        isinstance(sla, dict)
        and sla.get("takeover_window_hours", 999) <= 72
        and sla.get("sla_days", 0) >= 30
        and sla.get("bis_nist_cleared") is True
    )

    # 5. Non-captive Risk Transfer coverage (RVI / CDP / EDP bound)
    bound_policies = [
        p.data
        for p in policies
        if isinstance(p.data, dict)
        and p.data.get("status") == "BOUND"
        and not p.data.get("vendor_affiliated", False)
    ]
    rvi_or_cdp_bound = any(
        p.get("product") in ("RVI", "CDP") for p in bound_policies
    )

    rails = [
        {
            "rail": "landlord_waiver",
            "label": "Colocation Landlord Waiver / MSA",
            "status": "READY" if landlord_ready else "MISSING",
            "detail": (
                f"{len(colo_docs)} colo document(s) cleared with 0 blockers"
                if landlord_ready
                else f"{len(colo_docs)} colo doc(s), {colo_blockers} blocker(s) unresolved"
            ),
        },
        {
            "rail": "escrowed_credentials",
            "label": "Escrowed BMC/IPMI Credential Vault",
            "status": "READY" if escrow_ready else "MISSING",
            "detail": (
                f"{len(vaults)} sealed credential record(s) in KMS vault"
                if escrow_ready
                else "No escrowed BMC/IPMI credentials sealed in vault"
            ),
        },
        {
            "rail": "ucc_serial_perfection",
            "label": "UCC-1 GPU Serial Registry",
            "status": "READY" if ucc_ready else "MISSING",
            "detail": (
                f"{len(assets)} GPU serial(s) perfected in registry"
                if ucc_ready
                else "No GPU serial numbers registered"
            ),
        },
        {
            "rail": "backup_operator_sla",
            "label": "72-Hour Backup Operator SLA (BIS/NIST)",
            "status": "READY" if backup_ready else "MISSING",
            "detail": (
                f"{sla['operator_name']} ({sla['takeover_window_hours']}h takeover / {sla['sla_days']}d SLA)"
                if backup_ready and isinstance(sla, dict)
                else "No BIS/NIST-cleared <=72h backup operator SLA registered"
            ),
        },
        {
            "rail": "risk_transfer_coverage",
            "label": "Non-Captive RVI / CDP Risk Transfer",
            "status": "READY" if rvi_or_cdp_bound else "MISSING",
            "detail": (
                f"{len(bound_policies)} bound non-captive policy(ies)"
                if rvi_or_cdp_bound
                else "No non-captive RVI or CDP policy bound"
            ),
        },
    ]

    ready_count = sum(1 for r in rails if r["status"] == "READY")
    readiness_score_pct = round((ready_count / len(rails)) * 100.0, 2)
    blocking_reasons = [
        f"{r['label']}: {r['detail']}" for r in rails if r["status"] != "READY"
    ]
    abs_eligible = ready_count == len(rails)

    return {
        "deal_id": deal.id,
        "deal_name": deal.name,
        "readiness_score_pct": readiness_score_pct,
        "ready_rails": ready_count,
        "total_rails": len(rails),
        "closing_gate": "PASS" if abs_eligible else "HOLD",
        "abs_eligible": abs_eligible,
        "blocking_reasons": blocking_reasons,
        "rails": rails,
        "bound_policies": bound_policies,
        "backup_operator_sla": sla,
    }
