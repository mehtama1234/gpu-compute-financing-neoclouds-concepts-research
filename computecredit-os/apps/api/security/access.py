"""Single-tenant workspace authentication for internet-facing deployments."""

import logging
import hashlib
import json
import os
import re
import tempfile
from uuid import uuid4
from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from starlette.responses import JSONResponse
from ..db import (
    AccessAuditAttempt,
    AccessAuditEvent,
    AccessIdempotencyReservation,
    WorkspaceAssertionRevocation,
    Session,
)
from .kms_escrow import (
    validate_custodian_auth_config,
    verified_workspace_identity_provenance,
)

_logger = logging.getLogger(__name__)

_ANALYST = frozenset({"analyst", "admin"})
_OFFICER = frozenset({"officer", "credit_officer", "admin"})
_CREDIT_OFFICER = frozenset({"credit_officer"})
_COSIGNER = frozenset({"credit_officer", "collateral_agent", "trustee"})
_SETTLEMENT = frozenset({"settlement", "admin"})
_WORKSPACE_READ = frozenset({"reader", "analyst", "officer", "settlement", "admin"})
_CREDIT_READ = _ANALYST | _OFFICER
_OFFICER_OR_SETTLEMENT = _OFFICER | _SETTLEMENT
_ABS_READ = _OFFICER_OR_SETTLEMENT | _COSIGNER
_FACILITY_FILE_READ = _CREDIT_READ | _COSIGNER
_ADMIN = frozenset({"admin"})
_WRITE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_AUDIT_RESPONSE_SPOOL_THRESHOLD = 1024 * 1024
_AUDIT_RESPONSE_MAX_BYTES = 64 * 1024 * 1024

# Every POST route must be assigned deliberately. New writes are denied until
# their role is added here and covered by the route-inventory test.
WRITE_ROLE_POLICIES = {
    "/api/v1/portfolio/abs-pools/{pool_id}/remittances/verify": _OFFICER,
    "/api/v1/portfolio/abs-pools/{pool_id}/remittances/collect": _SETTLEMENT,
    "/api/v1/portfolio/abs-pools/{pool_id}/remittances/cash-corrections": _SETTLEMENT,
    "/api/v1/portfolio/abs-pools/{pool_id}/remittances/cash-corrections/{correction_id}/review": _SETTLEMENT,
    "/api/v1/portfolio/abs-pools/{pool_id}/remittances/cash-corrections/{correction_id}/evidence": _SETTLEMENT,
    "/api/v1/portfolio/abs-pools/{pool_id}/remittances/cash-corrections/{correction_id}/authority-evidence": _SETTLEMENT,
    "/api/v1/portfolio/abs-pools/{pool_id}/remittances/cash-exception-ledger/{package_sha256}/follow-ups": _SETTLEMENT,
    "/api/v1/portfolio/abs-pools/{pool_id}/remittances/cash-exception-ledger/{package_sha256}/follow-ups/{exception_sha256}/evidence": _SETTLEMENT,
    "/api/v1/portfolio/abs-pools/{pool_id}/remittances/cash-exception-ledger/{package_sha256}/follow-ups/{exception_sha256}/evidence/{evidence_sha256}/review": _SETTLEMENT,
    "/api/v1/portfolio/abs-pools/{pool_id}/remittances/{period_index}/distribution-plan": _SETTLEMENT,
    "/api/v1/portfolio/abs-pools/{pool_id}/remittances/{period_index}/distribution-statements": _SETTLEMENT,
    "/api/v1/portfolio/abs-pools/{pool_id}/remittances/{period_index}/distribution-plan/{payment_reference}/verify-receipt": _SETTLEMENT,
    "/api/v1/portfolio/abs-pools/{pool_id}/remittances/investor-package/cosign": _COSIGNER,
    "/api/v1/deals": _ANALYST,
    "/api/v1/deals/{key}/ingest-documents": _ANALYST,
    "/api/v1/deals/{key}/simulate-structure": _ANALYST,
    "/api/v1/collateral/residual-bands": _ANALYST,
    "/api/v1/collateral/stress-test": _ANALYST,
    "/api/v1/collateral/size-rvi": _ANALYST,
    "/api/v1/deals/{deal_id}/collateral-remarks": _OFFICER,
    "/api/v1/deals/{deal_id}/collateral-remarks/{remark_reference}/verify-rvi-receipt": _SETTLEMENT,
    "/api/v1/deals/{deal_id}/covenants/simulate-breach": _ANALYST,
    "/api/v1/deals/{deal_id}/covenants/breaches/{breach_id}/cure": _OFFICER,
    "/api/v1/deals/{deal_id}/covenants/breaches/{breach_id}/escalate-default": _OFFICER,
    "/api/v1/deals/{deal_id}/draw-evidence": _ANALYST,
    "/api/v1/deals/{deal_id}/draws": _ANALYST,
    "/api/v1/radar/{deal_id}/evaluate-draw-gate": _ANALYST,
    "/api/v1/deals/{deal_id}/draws/{review_id}/hold-plan": _OFFICER,
    "/api/v1/deals/{deal_id}/draws/{review_id}/opening-release": _OFFICER,
    "/api/v1/deals/{deal_id}/draws/{review_id}/redecision": _OFFICER,
    "/api/v1/deals/{deal_id}/draws/{review_id}/independent-review": _OFFICER,
    "/api/v1/deals/{deal_id}/draws/{review_id}/replay-session": _OFFICER,
    "/api/v1/deals/{deal_id}/facility-opening": _OFFICER,
    "/api/v1/deals/{deal_id}/draws/{review_id}/authorization": _OFFICER,
    "/api/v1/deals/{deal_id}/draws/{review_id}/servicing": _OFFICER,
    "/api/v1/deals/{deal_id}/draws/{review_id}/disbursement-statements": _SETTLEMENT,
    "/api/v1/deals/{deal_id}/draws/{review_id}/disbursement-statements/{statement_id}/replay-review": _SETTLEMENT,
    "/api/v1/deals/{deal_id}/draws/{review_id}/funding-instructions": _SETTLEMENT,
    "/api/v1/deals/{deal_id}/servicing/{posting_reference}/verify-receipt": _SETTLEMENT,
    "/api/v1/deals/{deal_id}/servicing/{posting_reference}/receipt-review-events": _SETTLEMENT,
    "/api/v1/deals/{deal_id}/facility-files": _OFFICER,
    "/api/v1/deals/{deal_id}/facility-files/{file_id}/cosign": _COSIGNER,
    "/api/v1/deals/{deal_id}/assets": _ANALYST,
    "/api/v1/deals/{deal_id}/statements": _OFFICER,
    "/api/v1/deals/{deal_id}/statements/{statement_id}/disposition": _OFFICER,
    "/api/v1/radar/{key}/telemetry": _ANALYST,
    "/api/v1/radar/{key}/critical-path": _ANALYST,
    "/api/v1/radar/{key}/invoices": _ANALYST,
    "/api/v1/recovery/{key}/trigger": _OFFICER,
    "/api/v1/recovery/{key}/disposition": _OFFICER,
    "/api/v1/recovery/{key}/verify-proceeds-receipt": _OFFICER,
    "/api/v1/recovery/{key}/replay-review": _OFFICER,
    "/api/v1/recovery/tabletop-replay-reviews": _OFFICER,
    "/api/v1/recovery/lifecycle-custody-bundle-reviews": _OFFICER,
    "/api/v1/recovery/{key}/approve-escrow": _OFFICER,
    "/api/v1/recovery/{deal_id}/vault": _OFFICER,
    "/api/v1/recovery/{key}/release/{vault_id}": _OFFICER,
    "/api/v1/recovery/{key}/advance-step": _OFFICER,
    "/api/v1/oracle/recovery-observations/{observation_id}/review": _CREDIT_OFFICER,
    "/api/v1/oracle/recovery-observations": _ANALYST,
    "/api/v1/oracle/rental-observations/{observation_id}/review": _CREDIT_OFFICER,
    "/api/v1/oracle/rental-observations": _ANALYST,
    "/api/v1/oracle/rental-ticks": _SETTLEMENT,
    "/api/v1/oracle/permission-revocations": _CREDIT_OFFICER,
    "/api/v1/oracle/recovery-ticks": _SETTLEMENT,
    "/api/v1/oracle/ticks": _SETTLEMENT,
    "/api/v1/oracle/risk-transfer/quote": _ANALYST,
    "/api/v1/portfolio/abs-pools": _OFFICER,
    "/api/v1/portfolio/abs-pools/{pool_id}/verify": _OFFICER,
    "/api/v1/deals/{deal_id}/step-in/backup-operator": _OFFICER,
    "/api/v1/deals/{deal_id}/step-in/bind-policy": _OFFICER,
    "/api/v1/portfolio/stress-test": _ANALYST,
    "/api/v1/tabletop/rehearse": _ANALYST,
    "/api/v1/security/access-audit/worm-segment": _ADMIN,
}

# Every API GET route is assigned deliberately. New reads fail closed until
# their role policy is added and covered by the route-inventory test.
READ_ROLE_POLICIES = {
    "/api/v1/security/idempotency-status": _WORKSPACE_READ,
    "/api/v1/security/access-audit": _ADMIN,
    "/api/v1/portfolio/abs-pools/{pool_id}/remittances": _ABS_READ,
    "/api/v1/portfolio/abs-pools/{pool_id}/remittances/cash-corrections": _ABS_READ,
    "/api/v1/portfolio/abs-pools/{pool_id}/remittances/cash-corrections/{correction_id}/evidence": _SETTLEMENT,
    "/api/v1/portfolio/abs-pools/{pool_id}/remittances/cash-corrections/{correction_id}/authority-evidence": _SETTLEMENT,
    "/api/v1/portfolio/abs-pools/{pool_id}/remittances/cash-exception-ledger/{package_sha256}/follow-ups": _SETTLEMENT,
    "/api/v1/portfolio/abs-pools/{pool_id}/remittances/cash-exception-ledger/{package_sha256}/follow-ups/{exception_sha256}/evidence/{evidence_sha256}": _SETTLEMENT,
    "/api/v1/portfolio/abs-pools/{pool_id}/remittances/investor-package": _SETTLEMENT,
    "/api/v1/portfolio/abs-pools/{pool_id}/remittances/{period_index}/distribution-plan": _ABS_READ,
    "/api/v1/portfolio/abs-pools/{pool_id}/remittances/{period_index}/distribution-statements": _ABS_READ,
    "/api/v1/attestations/public-keys": _WORKSPACE_READ,
    "/api/v1/deals": _WORKSPACE_READ,
    "/api/v1/deals/{key}": _WORKSPACE_READ,
    "/api/v1/deals/{key}/red-flags": _CREDIT_READ,
    "/api/v1/deals/{deal_id}/collateral-remarks": _CREDIT_READ,
    "/api/v1/deals/{deal_id}/covenants/breaches": _OFFICER,
    "/api/v1/deals/{deal_id}/draws": _WORKSPACE_READ,
    "/api/v1/deals/{deal_id}/draws/{review_id}": _WORKSPACE_READ,
    "/api/v1/deals/{deal_id}/draws/{review_id}/replay-packet": _OFFICER,
    "/api/v1/deals/{deal_id}/draws/{review_id}/independent-review": _OFFICER,
    "/api/v1/deals/{deal_id}/draws/{review_id}/replay-session": _OFFICER,
    "/api/v1/radar/{deal_id}/draw-gates": _CREDIT_READ,
    "/api/v1/deals/{deal_id}/draws/{review_id}/hold-plan": _OFFICER,
    "/api/v1/deals/{deal_id}/draws/{review_id}/hold-outcome": _OFFICER,
    "/api/v1/deals/{deal_id}/draws/{review_id}/authorization": _OFFICER,
    "/api/v1/deals/{deal_id}/draws/{review_id}/servicing": _OFFICER,
    "/api/v1/deals/{deal_id}/draws/{review_id}/disbursement-statements": _SETTLEMENT,
    "/api/v1/deals/{deal_id}/facility-files": _FACILITY_FILE_READ,
    "/api/v1/deals/{deal_id}/facility-files/{file_id}": _FACILITY_FILE_READ,
    "/api/v1/portfolio/exposure-graph": _OFFICER,
    "/api/v1/deals/{deal_id}/exposure": _CREDIT_READ,
    "/api/v1/deals/{deal_id}/statements": _OFFICER,
    "/api/v1/radar/{key}/critical-path": _CREDIT_READ,
    "/api/v1/radar/{key}/alerts": _CREDIT_READ,
    "/api/v1/recovery/{key}": _OFFICER,
    "/api/v1/oracle/recovery-observations/{observation_id}": _OFFICER,
    "/api/v1/oracle/rental-observations/{observation_id}": _OFFICER,
    "/api/v1/oracle/permission-history/{permission_sha256}": _CREDIT_READ,
    "/api/v1/oracle/indices/{family}/{sku}": _WORKSPACE_READ,
    "/api/v1/oracle/indices/{family}/{sku}/signed-bundle": _SETTLEMENT,
    "/api/v1/oracle/indices/resale_ltv/{sku}/recovery-witness/{day}": _SETTLEMENT,
    "/api/v1/oracle/indices/rental_dscr/{sku}/rental-witness/{day}": _SETTLEMENT,
    "/api/v1/portfolio/abs-pools": _ABS_READ,
    "/api/v1/portfolio/abs-pools/{pool_id}": _ABS_READ,
    "/api/v1/deals/{deal_id}/step-in/readiness": _OFFICER,
    "/api/v1/portfolio/stress-test/presets": _CREDIT_READ,
    "/api/v1/tabletop/presets": _CREDIT_READ,
}

WEBSOCKET_ROLE_POLICIES = {
    "/api/v1/radar/{key}/stream": _CREDIT_READ,
}

# Workspace-scoped capabilities authorize creation of objects that do not yet
# have an object ID to grant against. Keep this explicit beside route policy.
WORKSPACE_GRANT_REQUIREMENTS = {
    ("POST", "/api/v1/deals"): "create_deal",
}

# Explicit classifications for root routes where the resource is supplied by
# the body, is a collection, or does not identify a persisted business object.
# Parameterized object routes are classified by _resource_grant_requirement.
ROOT_RESOURCE_SCOPE_POLICIES = {
    ("GET", "/api/v1/security/idempotency-status"): "WORKSPACE_SCOPED_SELF_STATUS",
    ("GET", "/api/v1/attestations/public-keys"): "WORKSPACE_ROLE_GLOBAL_PUBLIC_KEYS",
    ("GET", "/api/v1/security/access-audit"): "WORKSPACE_ADMIN_AUDIT_EXPORT",
    ("POST", "/api/v1/security/access-audit/worm-segment"): "WORKSPACE_ADMIN_AUDIT_EXPORT",
    ("POST", "/api/v1/recovery/tabletop-replay-reviews"): "WORKSPACE_SCOPED_REVIEW_AUDIT_LINK",
    ("POST", "/api/v1/recovery/lifecycle-custody-bundle-reviews"): "WORKSPACE_SCOPED_REVIEW_AUDIT_LINK",
    ("GET", "/api/v1/deals"): "FILTERED_DEAL_COLLECTION",
    ("POST", "/api/v1/deals"): "WORKSPACE_CAPABILITY_CREATE_DEAL",
    ("POST", "/api/v1/collateral/residual-bands"): "ROLE_SCOPED_GLOBAL_CALCULATION",
    ("POST", "/api/v1/collateral/stress-test"): "ROLE_SCOPED_GLOBAL_CALCULATION",
    ("POST", "/api/v1/collateral/size-rvi"): "ROLE_SCOPED_GLOBAL_CALCULATION",
    ("GET", "/api/v1/portfolio/exposure-graph"): "ALL_DEAL_EXPOSURE_GRANTS",
    ("POST", "/api/v1/oracle/recovery-observations"): "BODY_RECOVERY_CASE_GRANT",
    ("POST", "/api/v1/oracle/rental-observations"): "BODY_ORACLE_INDEX_GRANT",
    ("POST", "/api/v1/oracle/rental-ticks"): "BODY_OBSERVATION_AND_INDEX_GRANTS",
    ("POST", "/api/v1/oracle/permission-revocations"): "BODY_ORACLE_PERMISSION_REVOCATION_GRANT",
    ("POST", "/api/v1/oracle/recovery-ticks"): "BODY_OBSERVATION_AND_INDEX_GRANTS",
    ("POST", "/api/v1/oracle/ticks"): "BODY_ORACLE_INDEX_GRANT",
    ("POST", "/api/v1/oracle/risk-transfer/quote"): "BODY_DEAL_GRANT",
    ("GET", "/api/v1/portfolio/abs-pools"): "FILTERED_ABS_POOL_COLLECTION",
    ("POST", "/api/v1/portfolio/abs-pools"): "BODY_MEMBER_AND_PEER_DEAL_GRANTS",
    ("GET", "/api/v1/portfolio/stress-test/presets"): "ROLE_SCOPED_GLOBAL_REFERENCE_DATA",
    ("POST", "/api/v1/portfolio/stress-test"): "GRANT_FILTERED_PORTFOLIO_CALCULATION",
    ("GET", "/api/v1/tabletop/presets"): "ROLE_SCOPED_GLOBAL_REFERENCE_DATA",
    ("POST", "/api/v1/tabletop/rehearse"): "ROLE_SCOPED_GLOBAL_CALCULATION",
    ("GET", "/api/v1/health"): "PUBLIC_HEALTH_CHECK",
}

ROOT_RESOURCE_SCOPE_REQUIREMENTS = {
    ("GET", "/api/v1/deals"): [
        {"resource_type": "deal", "action": "read_deal", "resource_id_source": "stored deal id"}
    ],
    ("GET", "/api/v1/portfolio/exposure-graph"): [
        {"resource_type": "deal", "action": "read_exposure", "resource_id_source": "every included deal"}
    ],
    ("POST", "/api/v1/oracle/recovery-observations"): [
        {"resource_type": "recovery_case", "action": "record_observation", "resource_id_source": "parent case of disposition_id"}
    ],
    ("POST", "/api/v1/oracle/rental-observations"): [
        {"resource_type": "oracle_index", "action": "record_observation", "resource_id_source": "rental_dscr/{body.sku}"}
    ],
    ("POST", "/api/v1/oracle/rental-ticks"): [
        {"resource_type": "rental_observation", "action": "settle", "resource_id_source": "each observation_id"},
        {"resource_type": "oracle_index", "action": "publish_observed_print", "resource_id_source": "rental_dscr/{body.sku}"},
    ],
    ("POST", "/api/v1/oracle/permission-revocations"): [
        {"resource_type": "oracle_permission", "action": "revoke", "resource_id_source": "body.permission_sha256"}
    ],
    ("POST", "/api/v1/oracle/recovery-ticks"): [
        {"resource_type": "recovery_observation", "action": "settle", "resource_id_source": "each observation_id"},
        {"resource_type": "oracle_index", "action": "publish_recovery_print", "resource_id_source": "resale_ltv/{sku}"},
    ],
    ("POST", "/api/v1/oracle/ticks"): [
        {"resource_type": "oracle_index", "action": "publish_synthetic_print", "resource_id_source": "{family}/{sku}"}
    ],
    ("POST", "/api/v1/oracle/risk-transfer/quote"): [
        {"resource_type": "deal", "action": "read_risk_transfer_quote", "resource_id_source": "body.deal_id"}
    ],
    ("GET", "/api/v1/portfolio/abs-pools"): [
        {"resource_type": "abs_pool", "action": "read", "resource_id_source": "stored pool id"}
    ],
    ("POST", "/api/v1/portfolio/abs-pools"): [
        {"resource_type": "deal", "action": "include_in_abs_pool", "resource_id_source": "each body.deal_ids member"},
        {"resource_type": "deal", "action": "read_exposure", "resource_id_source": "each member and shared exposure peer"},
    ],
    ("POST", "/api/v1/portfolio/abs-pools/{pool_id}/remittances/collect"): [
        {"resource_type": "deal", "action": "read_exposure", "resource_id_source": "each pool member and shared exposure peer before cash-source reads"},
    ],
    ("POST", "/api/v1/portfolio/stress-test"): [
        {"resource_type": "deal", "action": "read_exposure", "resource_id_source": "granted deal ids; result inputs are filtered to these ids"},
        {"resource_type": "oracle_index", "action": "read", "resource_id_source": "rental_dscr/{sku} used by result"},
        {"resource_type": "abs_pool", "action": "read", "resource_id_source": "pool ids included in result"},
        {"resource_type": "deal", "action": "read_exposure", "resource_id_source": "every member of an included pool"},
    ],
}


def _matches_template(template, path):
    template_parts = template.strip("/").split("/")
    path_parts = path.strip("/").split("/")
    return len(template_parts) == len(path_parts) and all(
        part.startswith("{") and part.endswith("}") or part == actual
        for part, actual in zip(template_parts, path_parts)
    )


def roles_for_write(path):
    matches = [
        roles
        for template, roles in WRITE_ROLE_POLICIES.items()
        if _matches_template(template, path)
    ]
    return matches[0] if len(matches) == 1 else None


def roles_for_read(path):
    matches = [
        roles
        for template, roles in READ_ROLE_POLICIES.items()
        if _matches_template(template, path)
    ]
    return matches[0] if len(matches) == 1 else None


def roles_for_websocket(path):
    matches = [
        roles
        for template, roles in WEBSOCKET_ROLE_POLICIES.items()
        if _matches_template(template, path)
    ]
    return matches[0] if len(matches) == 1 else None


def workspace_grant_requirement(path, method):
    return WORKSPACE_GRANT_REQUIREMENTS.get((method, path))


def resource_scope_classification(path, method):
    if method == "HEAD":
        method = "GET"
    sample_path, _markers = _sample_parameterized_path(path)
    if _resource_grant_requirement(sample_path, method) is not None:
        return "EXACT_PATH_RESOURCE_GRANT"
    return ROOT_RESOURCE_SCOPE_POLICIES.get((method, path))


def _sample_parameterized_path(path):
    markers = {}

    def replace(match):
        name = match.group(1)
        marker = f"INVENTORYPARAM{name}TOKEN"
        markers[marker] = "{" + name + "}"
        return marker

    return re.sub(r"\{([^{}]+)\}", replace, path), markers


def _resource_scope_kind(classification):
    if classification == "EXACT_PATH_RESOURCE_GRANT":
        return "PATH_RESOURCE_GRANT"
    if classification.startswith("BODY_"):
        return "BODY_RESOLVED_RESOURCE_GRANT"
    if classification.startswith("WORKSPACE_CAPABILITY_"):
        return "WORKSPACE_SCOPED_CAPABILITY"
    if classification.startswith("FILTERED_"):
        return "GRANT_FILTERED_COLLECTION"
    if classification == "GRANT_FILTERED_PORTFOLIO_CALCULATION":
        return "GRANT_FILTERED_AGGREGATE"
    if classification == "ALL_DEAL_EXPOSURE_GRANTS":
        return "ALL_INCLUDED_RESOURCES_REQUIRE_GRANT"
    if classification == "PUBLIC_HEALTH_CHECK":
        return "PUBLIC_GLOBAL_EXCEPTION"
    if classification.startswith(("ROLE_SCOPED_", "WORKSPACE_ROLE_", "WORKSPACE_ADMIN_")):
        return "ROLE_SCOPED_GLOBAL_OR_ADMIN_EXCEPTION"
    if classification.startswith("WORKSPACE_SCOPED_"):
        return "WORKSPACE_SCOPED_SELF_SERVICE"
    return "UNCLASSIFIED"


def _iter_websocket_paths(routes, prefix=""):
    for route in routes:
        if route.__class__.__name__ == "APIWebSocketRoute":
            yield prefix.rstrip("/") + route.path
            continue
        router = getattr(route, "original_router", None)
        include_context = getattr(route, "include_context", None)
        if router is not None and include_context is not None:
            yield from _iter_websocket_paths(
                router.routes, prefix + include_context.prefix
            )


def build_resource_scope_inventory(app):
    """Build a deterministic, generated inventory of API access scopes."""
    operations = []
    for path, path_operations in app.openapi()["paths"].items():
        if not path.startswith("/api/v1/"):
            continue
        methods = []
        if "get" in path_operations:
            methods.extend(("GET", "HEAD"))
        if "post" in path_operations:
            methods.append("POST")
        for method in methods:
            scope_path, markers = _sample_parameterized_path(path)
            requirement = _resource_grant_requirement(scope_path, method)
            classification = resource_scope_classification(path, method)
            if classification is None:
                classification = "UNCLASSIFIED"
            record = {
                "method": method,
                "path": path,
                "classification": classification,
                "scope_kind": _resource_scope_kind(classification),
            }
            allowed_roles = (
                roles_for_read(path)
                if method in {"GET", "HEAD"}
                else roles_for_write(path)
            )
            if allowed_roles is not None:
                record["roles"] = sorted(allowed_roles)
            if requirement is not None:
                resource_type, resource_id, action = requirement
                for marker, parameter in markers.items():
                    resource_id = resource_id.replace(marker, parameter)
                record.update(
                    resource_type=resource_type,
                    resource_id_template=resource_id,
                    action=action,
                )
            else:
                record["scope"] = ROOT_RESOURCE_SCOPE_POLICIES.get(
                    ("GET" if method == "HEAD" else method, path),
                    "UNCLASSIFIED",
                )
                scope_requirements = ROOT_RESOURCE_SCOPE_REQUIREMENTS.get(
                    ("GET" if method == "HEAD" else method, path)
                )
                if scope_requirements:
                    record["resource_requirements"] = scope_requirements
                workspace_action = workspace_grant_requirement(path, method)
                if workspace_action is not None:
                    record["workspace_action"] = workspace_action
            operations.append(record)

    websocket_paths = sorted(set(_iter_websocket_paths(app.routes)))
    for path in websocket_paths:
        scope_path, markers = _sample_parameterized_path(path)
        requirement = _resource_grant_requirement(scope_path, "WEBSOCKET")
        classification = resource_scope_classification(path, "WEBSOCKET")
        record = {
            "method": "WEBSOCKET",
            "path": path,
            "classification": classification or "UNCLASSIFIED",
            "scope_kind": _resource_scope_kind(classification or "UNCLASSIFIED"),
        }
        allowed_roles = roles_for_websocket(path)
        if allowed_roles is not None:
            record["roles"] = sorted(allowed_roles)
        if requirement is not None:
            resource_type, resource_id, action = requirement
            for marker, parameter in markers.items():
                resource_id = resource_id.replace(marker, parameter)
            record.update(
                resource_type=resource_type,
                resource_id_template=resource_id,
                action=action,
            )
        else:
            record["scope"] = "UNCLASSIFIED"
        operations.append(record)

    return sorted(operations, key=lambda item: (item["path"], item["method"]))


def _resource_template(path, scope):
    route = scope.get("route")
    if route is not None and isinstance(getattr(route, "path", None), str):
        return route.path[:256]
    exact = {
        template
        for policies in (
            WRITE_ROLE_POLICIES,
            READ_ROLE_POLICIES,
            WEBSOCKET_ROLE_POLICIES,
        )
        for template in policies
        if template == path
    }
    if len(exact) == 1:
        return next(iter(exact))[:256]
    templates = {
        template
        for policies in (
            WRITE_ROLE_POLICIES,
            READ_ROLE_POLICIES,
            WEBSOCKET_ROLE_POLICIES,
        )
        for template in policies
        if _matches_template(template, path)
    }
    return next(iter(templates))[:256] if len(templates) == 1 else "UNMATCHED"


def _resource_grant_requirement(path, method):
    parts = path.strip("/").split("/")
    if (
        len(parts) == 4
        and parts[:3] == ["api", "v1", "deals"]
        and method in {"GET", "HEAD"}
    ):
        return "deal", parts[3], "read_deal"
    if len(parts) == 5 and parts[:3] == ["api", "v1", "deals"]:
        action_by_route_method = {
            ("red-flags", "GET"): "read_red_flags",
            ("red-flags", "HEAD"): "read_red_flags",
            ("ingest-documents", "POST"): "ingest_documents",
            ("simulate-structure", "POST"): "simulate_structure",
            ("collateral-remarks", "GET"): "read_collateral_remarks",
            ("collateral-remarks", "HEAD"): "read_collateral_remarks",
            ("collateral-remarks", "POST"): "record_collateral_remark",
            ("exposure", "GET"): "read_exposure",
            ("exposure", "HEAD"): "read_exposure",
            ("assets", "POST"): "add_assets",
        }
        action = action_by_route_method.get((parts[4], method))
        if action:
            return "deal", parts[3], action
    if (
        len(parts) == 5
        and parts[:3] == ["api", "v1", "oracle"]
        and parts[3] == "permission-history"
        and method in {"GET", "HEAD"}
    ):
        return "oracle_permission", parts[4], "read_history"
    if (
        len(parts) == 6
        and parts[:3] == ["api", "v1", "deals"]
        and parts[4:6] == ["step-in", "readiness"]
        and method in {"GET", "HEAD"}
    ):
        return "deal", parts[3], "read_step_in_readiness"
    if (
        len(parts) == 6
        and parts[:3] == ["api", "v1", "deals"]
        and parts[4:6] == ["step-in", "backup-operator"]
        and method == "POST"
    ):
        return "deal", parts[3], "configure_backup_operator"
    if (
        len(parts) == 6
        and parts[:3] == ["api", "v1", "deals"]
        and parts[4:6] == ["step-in", "bind-policy"]
        and method == "POST"
    ):
        return "deal", parts[3], "bind_step_in_policy"
    if parts[:3] == ["api", "v1", "radar"] and len(parts) == 5:
        action_by_route_method = {
            ("draw-gates", "GET"): "read_draw_gates",
            ("draw-gates", "HEAD"): "read_draw_gates",
            ("evaluate-draw-gate", "POST"): "evaluate_draw_gate",
            ("alerts", "GET"): "read_alerts",
            ("alerts", "HEAD"): "read_alerts",
            ("critical-path", "GET"): "read_critical_path",
            ("critical-path", "HEAD"): "read_critical_path",
            ("critical-path", "POST"): "configure_critical_path",
            ("invoices", "POST"): "record_invoice",
            ("telemetry", "POST"): "record_telemetry",
            ("stream", "WEBSOCKET"): "stream_radar",
        }
        action = action_by_route_method.get((parts[4], method))
        if action:
            return "deal", parts[3], action
    if (
        len(parts) == 6
        and parts[:4] == ["api", "v1", "portfolio", "abs-pools"]
        and parts[5] == "verify"
        and method == "POST"
    ):
        return "abs_pool", parts[4], "verify"
    if (
        len(parts) == 6
        and parts[:3] == ["api", "v1", "oracle"]
        and parts[3] == "indices"
        and method in {"GET", "HEAD"}
    ):
        return "oracle_index", f"{parts[4]}/{parts[5]}", "read"
    if (
        len(parts) == 7
        and parts[:3] == ["api", "v1", "oracle"]
        and parts[3] == "indices"
        and parts[6] == "signed-bundle"
        and method in {"GET", "HEAD"}
    ):
        return "oracle_index", f"{parts[4]}/{parts[5]}", "export"
    if (
        len(parts) == 8
        and parts[:3] == ["api", "v1", "oracle"]
        and parts[3:4] == ["indices"]
        and parts[4] == "resale_ltv"
        and parts[6] == "recovery-witness"
        and method in {"GET", "HEAD"}
    ):
        return "oracle_index", f"{parts[4]}/{parts[5]}", "read_recovery_witness"
    if (
        len(parts) == 8
        and parts[:3] == ["api", "v1", "oracle"]
        and parts[3] == "indices"
        and parts[4] == "rental_dscr"
        and parts[6] == "rental-witness"
        and method in {"GET", "HEAD"}
    ):
        return "oracle_index", f"{parts[4]}/{parts[5]}", "read_rental_witness"
    if (
        len(parts) == 5
        and parts[:3] == ["api", "v1", "oracle"]
        and parts[3] in {"recovery-observations", "rental-observations"}
        and method in {"GET", "HEAD"}
    ):
        return (
            "recovery_observation" if parts[3] == "recovery-observations" else "rental_observation",
            parts[4], "read",
        )
    if (
        len(parts) == 6
        and parts[:3] == ["api", "v1", "oracle"]
        and parts[3] in {"recovery-observations", "rental-observations"}
        and parts[5] == "review"
        and method == "POST"
    ):
        return (
            "recovery_observation" if parts[3] == "recovery-observations" else "rental_observation",
            parts[4], "review",
        )
    if (
        len(parts) == 6
        and parts[:3] == ["api", "v1", "deals"]
        and parts[4:6] == ["covenants", "breaches"]
        and method in {"GET", "HEAD"}
    ):
        return "deal", parts[3], "read_breaches"
    if (
        len(parts) == 6
        and parts[:3] == ["api", "v1", "deals"]
        and parts[4] == "covenants"
        and parts[5] == "simulate-breach"
        and method == "POST"
    ):
        return "deal", parts[3], "simulate_breach"
    if (
        len(parts) == 8
        and parts[:3] == ["api", "v1", "deals"]
        and parts[4:6] == ["covenants", "breaches"]
        and method == "POST"
    ):
        action = {
            "cure": "record_cure",
            "escalate-default": "escalate_default",
        }.get(parts[7])
        if action:
            return "deal", parts[3], action
    if parts[:3] == ["api", "v1", "recovery"]:
        if len(parts) == 4 and method in {"GET", "HEAD"}:
            return "recovery_case", parts[3], "read"
        if len(parts) == 5 and parts[4] == "trigger" and method == "POST":
            return "deal", parts[3], "open_recovery"
        if len(parts) == 5 and parts[4] == "vault" and method == "POST":
            return "deal", parts[3], "provision_vault"
        if len(parts) == 5 and parts[4] == "disposition" and method == "POST":
            return "recovery_case", parts[3], "record_disposition"
        if len(parts) == 5 and parts[4] == "verify-proceeds-receipt" and method == "POST":
            return "recovery_case", parts[3], "verify_proceeds_receipt"
        if len(parts) == 5 and parts[4] == "replay-review" and method == "POST":
            return "recovery_case", parts[3], "record_replay_review"
        if len(parts) == 5 and parts[4] == "approve-escrow" and method == "POST":
            return "recovery_case", parts[3], "approve_escrow"
        if len(parts) == 5 and parts[4] == "advance-step" and method == "POST":
            return "recovery_case", parts[3], "advance_step"
        if len(parts) == 6 and parts[4] == "release" and method == "POST":
            return "recovery_case", parts[3], "release_vault"
    if (
        len(parts) == 5
        and parts[:3] == ["api", "v1", "deals"]
        and parts[4] == "draws"
    ):
        if method in {"GET", "HEAD"}:
            return "deal", parts[3], "read_draws"
        if method == "POST":
            return "deal", parts[3], "create_draw"
    if (
        len(parts) == 6
        and parts[:3] == ["api", "v1", "deals"]
        and parts[4] == "draws"
        and method in {"GET", "HEAD"}
    ):
        return "deal", parts[3], "read_draws"
    if (
        len(parts) == 7
        and parts[:3] == ["api", "v1", "deals"]
        and parts[4] == "draws"
    ):
        if parts[5] and parts[6] == "replay-packet" and method in {"GET", "HEAD"}:
            return "deal", parts[3], "read_draws"
        if parts[5] and parts[6] == "independent-review" and method in {"GET", "HEAD"}:
            return "deal", parts[3], "read_draws"
        if parts[5] and parts[6] == "replay-session" and method in {"GET", "HEAD"}:
            return "deal", parts[3], "read_draws"
        if parts[5] and parts[6] == "replay-session" and method == "POST":
            return "deal", parts[3], "start_independent_draw_review"
        if parts[5] and parts[6] == "independent-review" and method == "POST":
            return "deal", parts[3], "record_independent_draw_review"
    if (
        len(parts) == 7
        and parts[:3] == ["api", "v1", "deals"]
        and parts[4] == "draws"
    ):
        action = {
            "hold-plan": "create_hold_plan",
            "opening-release": "release_opening",
            "redecision": "redecide_draw",
            "authorization": "authorize_draw",
            "servicing": "post_servicing",
            "disbursement-statements": "import_draw_disbursement_statement",
            "funding-instructions": "import_draw_funding_instruction",
        }.get(parts[6])
        if parts[6] == "disbursement-statements" and method == "POST":
            action = "import_draw_disbursement_statement"
        if parts[5] and action and method == "POST":
            return "deal", parts[3], action
        if (
            parts[5]
            and parts[6]
            in {"hold-plan", "hold-outcome", "authorization", "servicing", "disbursement-statements", "funding-instructions"}
            and method in {"GET", "HEAD"}
        ):
            return "deal", parts[3], "read_draws"
    if (
        len(parts) == 9
        and parts[:3] == ["api", "v1", "deals"]
        and parts[4] == "draws"
        and parts[6] == "disbursement-statements"
        and parts[8] == "replay-review"
        and parts[5]
        and parts[7]
        and method == "POST"
    ):
        return "deal", parts[3], "review_draw_disbursement_replay"
    if (
        len(parts) == 5
        and parts[:3] == ["api", "v1", "deals"]
        and parts[4] == "draw-evidence"
        and method == "POST"
    ):
        return "deal", parts[3], "attach_draw_evidence"
    if (
        len(parts) == 5
        and parts[:3] == ["api", "v1", "deals"]
        and parts[4] == "facility-opening"
        and method == "POST"
    ):
        return "deal", parts[3], "record_facility_opening"
    if (
        len(parts) == 7
        and parts[:3] == ["api", "v1", "deals"]
        and parts[4] == "servicing"
        and parts[6] == "verify-receipt"
        and method == "POST"
    ):
        return "deal", parts[3], "verify_servicing_receipt"
    if (
        len(parts) == 7
        and parts[:3] == ["api", "v1", "deals"]
        and parts[4] == "servicing"
        and parts[6] == "receipt-review-events"
        and method == "POST"
    ):
        return "deal", parts[3], "review_servicing_receipt_event"
    if (
        len(parts) == 7
        and parts[:3] == ["api", "v1", "deals"]
        and parts[4] == "collateral-remarks"
        and parts[6] == "verify-rvi-receipt"
        and method == "POST"
    ):
        return "deal", parts[3], "verify_rvi_receipt"
    if (
        len(parts) == 5
        and parts[:3] == ["api", "v1", "deals"]
        and parts[4] == "statements"
    ):
        if method in {"GET", "HEAD"}:
            return "deal", parts[3], "read_statements"
        if method == "POST":
            return "deal", parts[3], "import_statement"
    if (
        len(parts) == 7
        and parts[:3] == ["api", "v1", "deals"]
        and parts[4] == "statements"
        and parts[6] == "disposition"
        and method == "POST"
    ):
        return "deal", parts[3], "dispose_statement"
    if (
        len(parts) == 5
        and parts[:4] == ["api", "v1", "portfolio", "abs-pools"]
        and method in {"GET", "HEAD"}
    ):
        return "abs_pool", parts[4], "read"
    if (
        len(parts) == 6
        and parts[:4] == ["api", "v1", "portfolio", "abs-pools"]
        and parts[5] == "remittances"
        and method in {"GET", "HEAD"}
    ):
        return "abs_pool", parts[4], "read"
    if (
        len(parts) == 7
        and parts[:4] == ["api", "v1", "portfolio", "abs-pools"]
        and parts[5] == "remittances"
        and method == "POST"
        and parts[6] in {"verify", "collect"}
    ):
        return "abs_pool", parts[4], parts[6]
    if (
        len(parts) == 7
        and parts[:4] == ["api", "v1", "portfolio", "abs-pools"]
        and parts[5] == "remittances"
        and parts[6] == "cash-corrections"
    ):
        if method in {"GET", "HEAD"}:
            return "abs_pool", parts[4], "read"
        if method == "POST":
            return "abs_pool", parts[4], "create_cash_correction"
    if (
        len(parts) == 9
        and parts[:4] == ["api", "v1", "portfolio", "abs-pools"]
        and parts[5] == "remittances"
        and parts[6] == "cash-corrections"
        and parts[8] == "review"
        and method == "POST"
    ):
        return "abs_pool", parts[4], "review_cash_correction"
    if (
        len(parts) == 9
        and parts[:4] == ["api", "v1", "portfolio", "abs-pools"]
        and parts[5] == "remittances"
        and parts[6] == "cash-corrections"
        and parts[8] == "evidence"
    ):
        if method in {"GET", "HEAD"}:
            return "abs_pool", parts[4], "read"
        if method == "POST":
            return "abs_pool", parts[4], "create_cash_correction_evidence"
    if (
        len(parts) == 9
        and parts[:4] == ["api", "v1", "portfolio", "abs-pools"]
        and parts[5:7] == ["remittances", "cash-corrections"]
        and parts[8] == "authority-evidence"
    ):
        if method in {"GET", "HEAD"}:
            return "abs_pool", parts[4], "read"
        if method == "POST":
            return "abs_pool", parts[4], "create_cash_correction_authority_evidence"
    if (
        len(parts) == 9
        and parts[:4] == ["api", "v1", "portfolio", "abs-pools"]
        and parts[5:7] == ["remittances", "cash-exception-ledger"]
        and parts[8] == "follow-ups"
    ):
        if method in {"GET", "HEAD"}:
            return "abs_pool", parts[4], "read"
        if method == "POST":
            return "abs_pool", parts[4], "record_cash_exception_followup"
    if (
        len(parts) in {11, 12, 13}
        and parts[:7] == ["api", "v1", "portfolio", "abs-pools", parts[4], "remittances", "cash-exception-ledger"]
        and parts[8] == "follow-ups"
    ):
        action = None
        if len(parts) == 11 and parts[10] == "evidence" and method == "POST":
            action = "upload_cash_exception_evidence"
        elif len(parts) == 12 and parts[10] == "evidence" and method in {"GET", "HEAD"}:
            action = "read_cash_exception_evidence"
        elif len(parts) == 13 and parts[10] == "evidence" and parts[12] == "review" and method == "POST":
            action = "review_cash_exception_evidence"
        if action:
            return "abs_pool", parts[4], action
    if (
        len(parts) == 8
        and parts[:4] == ["api", "v1", "portfolio", "abs-pools"]
        and parts[5] == "remittances"
        and parts[7] == "distribution-plan"
    ):
        if method in {"GET", "HEAD"}:
            return "abs_pool", parts[4], "read"
        if method == "POST":
            return "abs_pool", parts[4], "record_distribution"
    if (
        len(parts) == 8
        and parts[:4] == ["api", "v1", "portfolio", "abs-pools"]
        and parts[5] == "remittances"
        and parts[7] == "distribution-statements"
    ):
        if method in {"GET", "HEAD"}:
            return "abs_pool", parts[4], "read"
        if method == "POST":
            return "abs_pool", parts[4], "record_distribution_statement"
    if (
        len(parts) == 10
        and parts[:4] == ["api", "v1", "portfolio", "abs-pools"]
        and parts[5] == "remittances"
        and parts[7] == "distribution-plan"
        and parts[9] == "verify-receipt"
        and method == "POST"
    ):
        return "abs_pool", parts[4], "verify_distribution_receipt"
    if (
        len(parts) == 5
        and parts[:3] == ["api", "v1", "deals"]
        and parts[4] == "facility-files"
        and method in {"GET", "HEAD"}
    ):
        return "deal", parts[3], "list_facility_files"
    if (
        len(parts) == 5
        and parts[:3] == ["api", "v1", "deals"]
        and parts[4] == "facility-files"
        and method == "POST"
    ):
        return "deal", parts[3], "seal_facility_file"
    if (
        len(parts) == 7
        and parts[:3] == ["api", "v1", "deals"]
        and parts[4] == "facility-files"
        and parts[6] == "cosign"
        and method == "POST"
    ):
        return "facility_file", parts[5], "cosign"
    if (
        len(parts) == 6
        and parts[:3] == ["api", "v1", "deals"]
        and parts[4] == "facility-files"
        and method in {"GET", "HEAD"}
    ):
        return "facility_file", parts[5], "read"
    if (
        len(parts) == 8
        and parts[:4] == ["api", "v1", "portfolio", "abs-pools"]
        and parts[5:7] == ["remittances", "investor-package"]
        and parts[7] == "cosign"
        and method == "POST"
    ):
        return "abs_pool", parts[4], "cosign"
    if (
        len(parts) == 7
        and parts[:4] == ["api", "v1", "portfolio", "abs-pools"]
        and parts[5:7] == ["remittances", "investor-package"]
        and method in {"GET", "HEAD"}
    ):
        return "abs_pool", parts[4], "export"
    return None


def resource_grant_allows(grants, resource_type, resource_id, action):
    return (resource_type, resource_id, action) in grants


def visible_resource_ids(request, resource_type, resource_ids, action):
    """Return scoped resources for collection reads in production workspaces."""
    ids = set(resource_ids)
    if os.getenv("COMPUTECREDIT_MODE") != "production":
        return ids
    grants = getattr(request.state, "resource_grants", frozenset())
    return {
        resource_id
        for resource_id in ids
        if resource_grant_allows(grants, resource_type, resource_id, action)
    }


def granted_resource_ids(request, resource_type, action):
    """Return exact IDs present in the caller's production grants."""
    if os.getenv("COMPUTECREDIT_MODE") != "production":
        return None
    grants = getattr(request.state, "resource_grants", frozenset())
    return {
        resource_id
        for grant_type, resource_id, grant_action in grants
        if grant_type == resource_type and grant_action == action
    }


def require_resource_grant(
    request, resource_type, resource_id, action, *, hide_existence=False
):
    """Enforce an exact grant after resolving resources from request bodies."""
    if os.getenv("COMPUTECREDIT_MODE") != "production":
        return
    grants = getattr(request.state, "resource_grants", frozenset())
    if not resource_grant_allows(grants, resource_type, resource_id, action):
        if hide_existence:
            raise HTTPException(404, "Resource not found")
        raise HTTPException(403, "A matching resource grant is required")


class WorkspaceAccess:
    def __init__(self, app):
        self.app = app
        self.production = os.getenv("COMPUTECREDIT_MODE") == "production"
        validate_custodian_auth_config()

    async def __call__(self, scope, receive, send):
        if (
            not self.production
            or scope["type"] not in {"http", "websocket"}
            or scope["path"]
            in {
                "/health",
                "/api/v1/health",
                "/health/ready",
                "/health/metrics",
                "/health/modules",
            }
        ):
            return await self.app(scope, receive, send)
        # Router mounts can rewrite scope['path'] before response middleware
        # resumes. Freeze the canonical route reference before dispatch so the
        # request attempt and its later outcome describe the same resource.
        resource_template = _resource_template(scope["path"], scope)
        headers = dict(scope["headers"])
        assertion = headers.get(b"x-workspace-assertion", b"").decode(
            "ascii", errors="ignore"
        )
        is_socket = scope["type"] == "websocket"
        if is_socket:
            tokens = scope.get("subprotocols", [])
            assertion = next(
                (p[7:] for p in tokens if p.startswith("credit.")), ""
            )
        actor = role = None
        resource_grants = frozenset()
        identity_policy_sha256 = identity_groups_sha256 = None
        oidc_signing_key_id = oidc_id_token_sha256 = None
        assertion_jti_sha256 = resource_grants_sha256 = None
        try:
            (
                actor,
                role,
                resource_grants,
                jti,
                identity_policy_sha256,
                identity_groups_sha256,
                oidc_signing_key_id,
                oidc_id_token_sha256,
            ) = verified_workspace_identity_provenance(assertion)
            assertion_jti_sha256 = hashlib.sha256(jti.encode("utf-8")).hexdigest()
            canonical_grants = json.dumps(
                [list(item) for item in sorted(resource_grants)],
                separators=(",", ":"),
            ).encode("utf-8")
            resource_grants_sha256 = hashlib.sha256(canonical_grants).hexdigest()
            async with Session() as session:
                revoked = await session.get(
                    WorkspaceAssertionRevocation, assertion_jti_sha256
                )
            status = (
                401
                if revoked is not None
                and revoked.workspace_id == os.getenv("COMPUTECREDIT_WORKSPACE_ID", "")
                else 200
            )
        except HTTPException as exc:
            actor, role, resource_grants = None, None, frozenset()
            identity_policy_sha256 = identity_groups_sha256 = None
            oidc_signing_key_id = oidc_id_token_sha256 = None
            assertion_jti_sha256 = resource_grants_sha256 = None
            status = exc.status_code
        except Exception:
            status = 503
        method = scope.get("method")
        if status == 200 and role and method in _WRITE_METHODS:
            # Route policy is deliberately method-specific. Only POST routes
            # currently have reviewed policies; a future PUT/PATCH/DELETE
            # must be denied until its own policy is added.
            allowed = roles_for_write(scope["path"]) if method == "POST" else None
            if allowed is None or role not in allowed:
                status = 403
        # FastAPI/Starlette routes generally accept HEAD wherever GET is
        # registered. Apply the same read policy so the bodyless variant
        # cannot bypass route-level authorization.
        if status == 200 and role and method in {"GET", "HEAD"}:
            allowed = roles_for_read(scope["path"])
            if scope["path"].startswith("/api/v1/") and (
                allowed is None or role not in allowed
            ):
                status = 403
        if (
            status == 200
            and role
            and scope["type"] == "http"
            and scope["path"].startswith("/api/v1/")
            and method not in _WRITE_METHODS | {"GET", "HEAD"}
        ):
            # Unknown verbs must not become authorized implicitly if a route
            # is added before its method-specific policy is reviewed.
            status = 403
        if status == 200 and role and is_socket and scope["path"].startswith("/api/v1/"):
            allowed = roles_for_websocket(scope["path"])
            if allowed is None or role not in allowed:
                status = 403
        resource_method = "WEBSOCKET" if is_socket else method
        workspace_action = workspace_grant_requirement(scope["path"], resource_method)
        workspace_id = os.getenv("COMPUTECREDIT_WORKSPACE_ID", "")
        if (
            status == 200
            and workspace_action is not None
            and not resource_grant_allows(
                resource_grants, "workspace", workspace_id, workspace_action
            )
        ):
            status = 403
        resource_requirement = _resource_grant_requirement(
            scope["path"], resource_method
        )
        if (
            status == 200
            and resource_requirement is not None
            and not resource_grant_allows(resource_grants, *resource_requirement)
        ):
            status = 403
        state = scope.setdefault("state", {})
        request_id = str(uuid4())
        state["request_id"] = request_id
        if actor is not None:
            state["actor"] = actor
            state["role"] = role
            state["workspace_id"] = workspace_id
            state["resource_grants"] = resource_grants
            state["identity_policy_sha256"] = identity_policy_sha256
            state["identity_groups_sha256"] = identity_groups_sha256
            state["resource_grants_sha256"] = resource_grants_sha256
            state["assertion_jti_sha256"] = assertion_jti_sha256
            state["oidc_signing_key_id"] = oidc_signing_key_id
            state["oidc_id_token_sha256"] = oidc_id_token_sha256

        response_status = None
        socket_close_code = None
        outcome_decision = None
        idempotency_conflict = None
        idempotency_invalid = False
        outcome_persist_attempted = False
        outcome_persist_failed = False
        response_messages = []
        response_bytes = 0
        response_too_large = False
        response_buffer = tempfile.SpooledTemporaryFile(
            max_size=_AUDIT_RESPONSE_SPOOL_THRESHOLD, mode="w+b"
        )

        async def persist_outcome() -> bool:
            nonlocal outcome_persist_attempted, outcome_persist_failed
            if outcome_persist_attempted:
                return not outcome_persist_failed
            outcome_persist_attempted = True
            try:
                async with Session.begin() as session:
                    session.add(
                        AccessAuditEvent(
                            request_id=request_id,
                            principal=actor,
                            role=role,
                            workspace_id=workspace_id or None,
                            identity_policy_sha256=identity_policy_sha256,
                            identity_groups_sha256=identity_groups_sha256,
                            resource_grants_sha256=resource_grants_sha256,
                            assertion_jti_sha256=assertion_jti_sha256,
                            oidc_signing_key_id=oidc_signing_key_id,
                            oidc_id_token_sha256=oidc_id_token_sha256,
                            method=(scope.get("method") or "WEBSOCKET")[:16],
                            resource=resource_template,
                            decision=outcome_decision,
                            response_status=response_status,
                            socket_close_code=socket_close_code,
                            policy_version="workspace-access/1",
                        )
                    )
                return True
            except Exception:
                outcome_persist_failed = True
                _logger.exception(
                    "workspace access audit persistence failed request_id=%s",
                    request_id,
                )
                return False

        async def audited_send(message):
            nonlocal response_status, socket_close_code, outcome_decision
            nonlocal response_bytes, response_too_large
            if message["type"] == "http.response.start":
                response_status = message["status"]
                if response_status in {401, 403, 404}:
                    outcome_decision = "DENY"
                message = dict(message)
                message["headers"] = [
                    *message.get("headers", []),
                    (b"x-request-id", request_id.encode("ascii")),
                ]
                response_messages.append(("message", message))
                return
            elif message["type"] == "websocket.close":
                socket_close_code = message.get("code", 1000)
                if not await persist_outcome():
                    socket_close_code = 1013
                    message = {**message, "code": socket_close_code}
            elif message["type"] == "http.response.body":
                body = message.get("body", b"")
                if response_bytes + len(body) > _AUDIT_RESPONSE_MAX_BYTES:
                    response_too_large = True
                    return
                offset = response_buffer.tell()
                response_buffer.write(body)
                response_bytes += len(body)
                response_messages.append(
                    ("body", offset, len(body), message.get("more_body", False))
                )
                return
            elif message["type"].startswith("http.response."):
                response_messages.append(("message", message))
                return
            await send(message)

        raw_idempotency_key = headers.get(b"idempotency-key")
        try:
            idempotency_key = (
                raw_idempotency_key.decode("ascii") if raw_idempotency_key else ""
            )
        except UnicodeDecodeError:
            idempotency_key = ""
        idempotency_key_digest = None
        idempotency_invalid = method == "POST" and status == 200 and (
            raw_idempotency_key is None or not idempotency_key
        )
        if method == "POST" and status == 200:
            if idempotency_invalid or not re.fullmatch(
                r"[A-Za-z0-9._:-]{16,128}", idempotency_key
            ):
                status = 400
                idempotency_invalid = True
            else:
                idempotency_key_digest = hashlib.sha256(
                    f"{workspace_id}\0{actor}\0{idempotency_key}".encode("utf-8")
                ).hexdigest()

        decision = "ALLOW" if status == 200 else "DENY"
        outcome_decision = decision
        audit_failed = False
        attempt_written = False

        def access_attempt(*, allowed):
            return AccessAuditAttempt(
                request_id=request_id,
                principal=actor,
                role=role,
                workspace_id=workspace_id or None,
                identity_policy_sha256=identity_policy_sha256,
                identity_groups_sha256=identity_groups_sha256,
                resource_grants_sha256=resource_grants_sha256,
                assertion_jti_sha256=assertion_jti_sha256,
                oidc_signing_key_id=oidc_signing_key_id,
                oidc_id_token_sha256=oidc_id_token_sha256,
                method=(scope.get("method") or "WEBSOCKET")[:16],
                resource=resource_template,
                decision="ALLOW" if allowed else "DENY",
                policy_version="workspace-access/1",
            )

        try:
            if idempotency_key_digest is not None:
                try:
                    async with Session.begin() as session:
                        previous = await session.get(
                            AccessIdempotencyReservation, idempotency_key_digest
                        )
                        if previous is None:
                            session.add(access_attempt(allowed=True))
                            session.add(
                                AccessIdempotencyReservation(
                                    key_digest=idempotency_key_digest,
                                    request_id=request_id,
                                    principal=actor,
                                    workspace_id=workspace_id,
                                    method=method,
                                    resource=resource_template,
                                )
                            )
                            attempt_written = True
                        else:
                            idempotency_conflict = (
                                previous.request_id,
                                previous.method,
                                previous.resource,
                            )
                            session.add(access_attempt(allowed=False))
                            attempt_written = True
                    if idempotency_conflict is not None:
                        status = 409
                        decision = outcome_decision = "DENY"
                except IntegrityError:
                    # Concurrent requests with the same key race on the unique
                    # digest. The winner owns the reservation; this request is
                    # recorded as denied and is never dispatched.
                    async with Session.begin() as session:
                        previous = await session.get(
                            AccessIdempotencyReservation, idempotency_key_digest
                        )
                        if previous is None:
                            raise
                        idempotency_conflict = (
                            previous.request_id,
                            previous.method,
                            previous.resource,
                        )
                        session.add(access_attempt(allowed=False))
                    attempt_written = True
                    status = 409
                    decision = outcome_decision = "DENY"
            if not attempt_written:
                async with Session.begin() as session:
                    session.add(access_attempt(allowed=status == 200))
                attempt_written = True
        except Exception:
            audit_failed = True
            _logger.exception(
                "workspace access attempt persistence failed request_id=%s",
                request_id,
            )
            # Do not dispatch a production API request when its durable access
            # decision could not be recorded. Health checks bypass this middleware.
            status = 503
        try:
            if status != 200:
                if is_socket:
                    await audited_send(
                        {
                            "type": "websocket.close",
                            "code": 1013 if audit_failed else 1008,
                        }
                    )
                else:
                    response = JSONResponse(
                        {
                            "detail": "Workspace access audit unavailable"
                            if audit_failed
                            else "Every production POST requires an Idempotency-Key containing 16 to 128 letters, digits, or . _ : - characters"
                            if idempotency_invalid
                            else "An earlier request used this idempotency key; inspect its outcome before submitting a new request"
                            if idempotency_conflict is not None
                            else "Workspace access unavailable"
                            if status == 503
                            else "Workspace access required"
                            if status == 401
                            else "Role cannot perform this operation",
                            **(
                                {"original_request_id": idempotency_conflict[0]}
                                if idempotency_conflict is not None
                                else {}
                            ),
                        },
                        status_code=status,
                        headers=(
                            {"X-Original-Request-ID": idempotency_conflict[0]}
                            if idempotency_conflict is not None
                            else None
                        ),
                    )
                    await response(scope, receive, audited_send)
            else:
                await self.app(scope, receive, audited_send)
            if not is_socket and response_status is not None:
                if response_too_large:
                    response_status = 503
                    body = (
                        b'{"detail":"Response exceeds the access-audit buffering limit; '
                        b'request result is indeterminate. Check operation state before retrying.",'
                        b'"request_id":"' + request_id.encode("ascii") + b'"}'
                    )
                    response_messages = []
                    response_buffer.seek(0)
                    if not await persist_outcome():
                        body = (
                            b'{"detail":"Access audit outcome could not be recorded; '
                            b'request result is indeterminate. Check operation state before retrying.",'
                            b'"request_id":"' + request_id.encode("ascii") + b'"}'
                        )
                elif not await persist_outcome():
                    response_status = 503
                    body = (
                        b'{"detail":"Access audit outcome could not be recorded; '
                        b'request result is indeterminate. Check operation state before retrying.",'
                        b'"request_id":"' + request_id.encode("ascii") + b'"}'
                    )
                    response_messages = []
                else:
                    body = None
                if body is not None:
                    await send(
                        {
                            "type": "http.response.start",
                            "status": 503,
                            "headers": [
                                (b"content-type", b"application/json"),
                                (b"content-length", str(len(body)).encode("ascii")),
                                (b"x-request-id", request_id.encode("ascii")),
                            ],
                        }
                    )
                    await send(
                        {"type": "http.response.body", "body": body, "more_body": False}
                    )
                else:
                    for item in response_messages:
                        if item[0] == "message":
                            await send(item[1])
                        else:
                            _, offset, length, more_body = item
                            response_buffer.seek(offset)
                            await send(
                                {
                                    "type": "http.response.body",
                                    "body": response_buffer.read(length),
                                    "more_body": more_body,
                                }
                            )
        finally:
            if not outcome_persist_attempted:
                await persist_outcome()
            response_buffer.close()
