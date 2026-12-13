"""Modular domain boundary registry for ComputeCredit OS API routers.

Groups the 20 FastAPI router modules into 7 explicit business-domain boundaries
so platform services can be audited, tested, or extracted cleanly into separate
deployment units without changing any /api/v1/* path contracts.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from . import (
    abs_trustee,
    collateral,
    collateral_lifecycle,
    covenant_breach,
    deals,
    draw_gate,
    draws,
    facility,
    facility_file,
    holds,
    oracle,
    portfolio,
    radar,
    reconciliation,
    recovery,
    securitization,
    step_in_readiness,
    stress_engine,
    tabletop,
)
from .security import attestation, audit_export


@dataclass(frozen=True)
class DomainSlice:
    name: str
    summary: str
    modules: tuple[Any, ...]


DOMAIN_SLICES: tuple[DomainSlice, ...] = (
    DomainSlice(
        name="origination",
        summary="Facility underwriting, deal records, and sealed evidence files",
        modules=(deals, facility, facility_file),
    ),
    DomainSlice(
        name="draw_control",
        summary="Rack-level draw gating, independent replay, and hold controls",
        modules=(draws, draw_gate, holds),
    ),
    DomainSlice(
        name="servicing",
        summary="Cash reconciliation, covenant monitoring, and early-warning radar",
        modules=(reconciliation, covenant_breach, radar),
    ),
    DomainSlice(
        name="collateral_and_recovery",
        summary="GPU collateral lifecycle, landlord step-in readiness, recovery, and tabletop rehearsal",
        modules=(collateral, collateral_lifecycle, recovery, step_in_readiness, tabletop),
    ),
    DomainSlice(
        name="capital_markets",
        summary="ABS pooling, modeled waterfalls, trustee payout plans, and stress tests",
        modules=(abs_trustee, portfolio, securitization, stress_engine),
    ),
    DomainSlice(
        name="oracle",
        summary="Permissioned resale and rental observations with witness replay",
        modules=(oracle,),
    ),
    DomainSlice(
        name="security_and_custody",
        summary="KMS attestation verification and WORM access-audit exports",
        modules=(attestation, audit_export),
    ),
)

API_ROUTER_MODULES: tuple[Any, ...] = tuple(
    module for slice_ in DOMAIN_SLICES for module in slice_.modules
)


def domain_inventory() -> list[dict[str, Any]]:
    return [
        {
            "domain": s.name,
            "summary": s.summary,
            "module_count": len(s.modules),
            "modules": [m.__name__.rsplit(".", 1)[-1] for m in s.modules],
        }
        for s in DOMAIN_SLICES
    ]
