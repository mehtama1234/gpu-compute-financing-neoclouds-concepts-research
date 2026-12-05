"""Single-tenant workspace authentication for internet-facing deployments."""

import logging
import os
from uuid import uuid4
from fastapi import HTTPException
from starlette.responses import JSONResponse
from ..db import AccessAuditAttempt, AccessAuditEvent, Session
from .kms_escrow import (
    validate_custodian_auth_config,
    verified_workspace_identity_context,
)

_logger = logging.getLogger(__name__)

_ANALYST = frozenset({"analyst", "admin"})
_OFFICER = frozenset({"officer", "credit_officer", "admin"})
_COSIGNER = frozenset({"credit_officer", "collateral_agent", "trustee"})
_SETTLEMENT = frozenset({"settlement", "admin"})
_WORKSPACE_READ = frozenset({"reader", "analyst", "officer", "settlement", "admin"})
_CREDIT_READ = _ANALYST | _OFFICER
_OFFICER_OR_SETTLEMENT = _OFFICER | _SETTLEMENT
_ABS_READ = _OFFICER_OR_SETTLEMENT | _COSIGNER
_FACILITY_FILE_READ = _CREDIT_READ | _COSIGNER
_ADMIN = frozenset({"admin"})
_WRITE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})

# Every POST route must be assigned deliberately. New writes are denied until
# their role is added here and covered by the route-inventory test.
WRITE_ROLE_POLICIES = {
    "/api/v1/portfolio/abs-pools/{pool_id}/remittances/verify": _OFFICER,
    "/api/v1/portfolio/abs-pools/{pool_id}/remittances/collect": _SETTLEMENT,
    "/api/v1/portfolio/abs-pools/{pool_id}/remittances/investor-package/cosign": _COSIGNER,
    "/api/v1/deals": _ANALYST,
    "/api/v1/deals/{key}/ingest-documents": _ANALYST,
    "/api/v1/deals/{key}/simulate-structure": _ANALYST,
    "/api/v1/collateral/residual-bands": _ANALYST,
    "/api/v1/collateral/stress-test": _ANALYST,
    "/api/v1/collateral/size-rvi": _ANALYST,
    "/api/v1/deals/{deal_id}/collateral-remarks": _OFFICER,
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
    "/api/v1/recovery/{key}/approve-escrow": _OFFICER,
    "/api/v1/recovery/{deal_id}/vault": _OFFICER,
    "/api/v1/recovery/{key}/release/{vault_id}": _OFFICER,
    "/api/v1/recovery/{key}/advance-step": _OFFICER,
    "/api/v1/oracle/recovery-observations/{observation_id}/review": _OFFICER,
    "/api/v1/oracle/recovery-observations": _ANALYST,
    "/api/v1/oracle/recovery-ticks": _SETTLEMENT,
    "/api/v1/oracle/ticks": _SETTLEMENT,
    "/api/v1/oracle/risk-transfer/quote": _ANALYST,
    "/api/v1/portfolio/abs-pools": _OFFICER,
    "/api/v1/portfolio/abs-pools/{pool_id}/verify": _OFFICER,
    "/api/v1/deals/{deal_id}/step-in/backup-operator": _OFFICER,
    "/api/v1/deals/{deal_id}/step-in/bind-policy": _OFFICER,
    "/api/v1/portfolio/stress-test": _ANALYST,
}

# Every API GET route is assigned deliberately. New reads fail closed until
# their role policy is added and covered by the route-inventory test.
READ_ROLE_POLICIES = {
    "/api/v1/security/access-audit": _ADMIN,
    "/api/v1/portfolio/abs-pools/{pool_id}/remittances": _ABS_READ,
    "/api/v1/portfolio/abs-pools/{pool_id}/remittances/investor-package": _SETTLEMENT,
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
    "/api/v1/deals/{deal_id}/facility-files": _FACILITY_FILE_READ,
    "/api/v1/deals/{deal_id}/facility-files/{file_id}": _FACILITY_FILE_READ,
    "/api/v1/portfolio/exposure-graph": _OFFICER,
    "/api/v1/deals/{deal_id}/exposure": _CREDIT_READ,
    "/api/v1/deals/{deal_id}/statements": _OFFICER,
    "/api/v1/radar/{key}/critical-path": _CREDIT_READ,
    "/api/v1/radar/{key}/alerts": _CREDIT_READ,
    "/api/v1/recovery/{key}": _OFFICER,
    "/api/v1/oracle/recovery-observations/{observation_id}": _OFFICER,
    "/api/v1/oracle/indices/{family}/{sku}": _WORKSPACE_READ,
    "/api/v1/oracle/indices/{family}/{sku}/signed-bundle": _SETTLEMENT,
    "/api/v1/oracle/indices/resale_ltv/{sku}/recovery-witness/{day}": _SETTLEMENT,
    "/api/v1/portfolio/abs-pools": _ABS_READ,
    "/api/v1/portfolio/abs-pools/{pool_id}": _ABS_READ,
    "/api/v1/deals/{deal_id}/step-in/readiness": _OFFICER,
    "/api/v1/portfolio/stress-test/presets": _CREDIT_READ,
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
    ("GET", "/api/v1/attestations/public-keys"): "WORKSPACE_ROLE_GLOBAL_PUBLIC_KEYS",
    ("GET", "/api/v1/security/access-audit"): "WORKSPACE_ADMIN_AUDIT_EXPORT",
    ("GET", "/api/v1/deals"): "FILTERED_DEAL_COLLECTION",
    ("POST", "/api/v1/deals"): "WORKSPACE_CAPABILITY_CREATE_DEAL",
    ("POST", "/api/v1/collateral/residual-bands"): "ROLE_SCOPED_GLOBAL_CALCULATION",
    ("POST", "/api/v1/collateral/stress-test"): "ROLE_SCOPED_GLOBAL_CALCULATION",
    ("POST", "/api/v1/collateral/size-rvi"): "ROLE_SCOPED_GLOBAL_CALCULATION",
    ("GET", "/api/v1/portfolio/exposure-graph"): "ALL_DEAL_EXPOSURE_GRANTS",
    ("POST", "/api/v1/oracle/recovery-observations"): "BODY_RECOVERY_CASE_GRANT",
    ("POST", "/api/v1/oracle/recovery-ticks"): "BODY_OBSERVATION_AND_INDEX_GRANTS",
    ("POST", "/api/v1/oracle/ticks"): "BODY_ORACLE_INDEX_GRANT",
    ("POST", "/api/v1/oracle/risk-transfer/quote"): "BODY_DEAL_GRANT",
    ("GET", "/api/v1/portfolio/abs-pools"): "FILTERED_ABS_POOL_COLLECTION",
    ("POST", "/api/v1/portfolio/abs-pools"): "BODY_MEMBER_AND_PEER_DEAL_GRANTS",
    ("GET", "/api/v1/portfolio/stress-test/presets"): "ROLE_SCOPED_GLOBAL_REFERENCE_DATA",
    ("POST", "/api/v1/portfolio/stress-test"): "ALL_PORTFOLIO_OBJECT_GRANTS",
    ("GET", "/api/v1/health"): "PUBLIC_HEALTH_CHECK",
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
    if _resource_grant_requirement(path, method) is not None:
        return "EXACT_PATH_RESOURCE_GRANT"
    return ROOT_RESOURCE_SCOPE_POLICIES.get((method, path))


def _resource_template(path, scope):
    route = scope.get("route")
    if route is not None and isinstance(getattr(route, "path", None), str):
        return route.path[:256]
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
        len(parts) == 5
        and parts[:3] == ["api", "v1", "oracle"]
        and parts[3] == "recovery-observations"
        and method in {"GET", "HEAD"}
    ):
        return "recovery_observation", parts[4], "read"
    if (
        len(parts) == 6
        and parts[:3] == ["api", "v1", "oracle"]
        and parts[3] == "recovery-observations"
        and parts[5] == "review"
        and method == "POST"
    ):
        return "recovery_observation", parts[4], "review"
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
        }.get(parts[6])
        if parts[5] and action and method == "POST":
            return "deal", parts[3], action
        if (
            parts[5]
            and parts[6]
            in {"hold-plan", "hold-outcome", "authorization", "servicing"}
            and method in {"GET", "HEAD"}
        ):
            return "deal", parts[3], "read_draws"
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
            or scope["path"] in {"/health", "/api/v1/health", "/health/ready"}
        ):
            return await self.app(scope, receive, send)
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
        try:
            actor, role, resource_grants = verified_workspace_identity_context(
                assertion
            )
            status = 200
        except HTTPException as exc:
            actor, role, resource_grants = None, None, frozenset()
            status = exc.status_code
        method = scope.get("method")
        if role and method in _WRITE_METHODS:
            # Route policy is deliberately method-specific. Only POST routes
            # currently have reviewed policies; a future PUT/PATCH/DELETE
            # must be denied until its own policy is added.
            allowed = roles_for_write(scope["path"]) if method == "POST" else None
            if allowed is None or role not in allowed:
                status = 403
        # FastAPI/Starlette routes generally accept HEAD wherever GET is
        # registered. Apply the same read policy so the bodyless variant
        # cannot bypass route-level authorization.
        if role and method in {"GET", "HEAD"}:
            allowed = roles_for_read(scope["path"])
            if scope["path"].startswith("/api/v1/") and (
                allowed is None or role not in allowed
            ):
                status = 403
        if (
            role
            and scope["type"] == "http"
            and scope["path"].startswith("/api/v1/")
            and method not in _WRITE_METHODS | {"GET", "HEAD"}
        ):
            # Unknown verbs must not become authorized implicitly if a route
            # is added before its method-specific policy is reviewed.
            status = 403
        if role and is_socket and scope["path"].startswith("/api/v1/"):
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
        if status == 200:
            state["actor"] = actor
            state["role"] = role
            state["workspace_id"] = workspace_id
            state["resource_grants"] = resource_grants

        response_status = None
        socket_close_code = None
        outcome_decision = None

        async def audited_send(message):
            nonlocal response_status, socket_close_code, outcome_decision
            if message["type"] == "http.response.start":
                response_status = message["status"]
                if response_status in {401, 403}:
                    outcome_decision = "DENY"
                message = dict(message)
                message["headers"] = [
                    *message.get("headers", []),
                    (b"x-request-id", request_id.encode("ascii")),
                ]
            elif message["type"] == "websocket.close":
                socket_close_code = message.get("code", 1000)
            await send(message)

        decision = "ALLOW" if status == 200 else "DENY"
        outcome_decision = decision
        audit_failed = False
        try:
            async with Session.begin() as session:
                session.add(
                    AccessAuditAttempt(
                        request_id=request_id,
                        principal=actor,
                        workspace_id=workspace_id or None,
                        method=(scope.get("method") or "WEBSOCKET")[:16],
                        resource=_resource_template(scope["path"], scope),
                        decision=decision,
                        policy_version="workspace-access/1",
                    )
                )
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
                    await JSONResponse(
                        {
                            "detail": "Workspace access required"
                            if status == 401
                            else "Role cannot perform this operation"
                        },
                        status_code=status,
                    )(scope, receive, audited_send)
            else:
                await self.app(scope, receive, audited_send)
        finally:
            try:
                async with Session.begin() as session:
                    session.add(
                        AccessAuditEvent(
                            request_id=request_id,
                            principal=actor,
                            workspace_id=workspace_id or None,
                            method=(scope.get("method") or "WEBSOCKET")[:16],
                            resource=_resource_template(scope["path"], scope),
                            decision=outcome_decision,
                            response_status=response_status,
                            socket_close_code=socket_close_code,
                            policy_version="workspace-access/1",
                        )
                    )
            except Exception:
                _logger.exception(
                    "workspace access audit persistence failed request_id=%s",
                    request_id,
                )
