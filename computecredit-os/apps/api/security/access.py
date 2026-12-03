"""Single-tenant workspace authentication for internet-facing deployments."""

import hashlib
import json
import os
from hmac import compare_digest
from starlette.responses import JSONResponse
from .kms_escrow import validate_custodian_auth_config

_ANALYST = frozenset({"analyst", "admin"})
_OFFICER = frozenset({"officer", "admin"})
_SETTLEMENT = frozenset({"settlement", "admin"})

# Every POST route must be assigned deliberately. New writes are denied until
# their role is added here and covered by the route-inventory test.
WRITE_ROLE_POLICIES = {
    "/api/v1/portfolio/abs-pools/{pool_id}/remittances": _OFFICER,
    "/api/v1/portfolio/abs-pools/{pool_id}/remittances/verify": _OFFICER,
    "/api/v1/portfolio/abs-pools/{pool_id}/remittances/collect": _SETTLEMENT,
    "/api/v1/portfolio/abs-pools/{pool_id}/remittances/investor-package/cosign": _OFFICER,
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
    "/api/v1/deals/{deal_id}/facility-opening": _OFFICER,
    "/api/v1/deals/{deal_id}/draws/{review_id}/authorization": _OFFICER,
    "/api/v1/deals/{deal_id}/draws/{review_id}/servicing": _OFFICER,
    "/api/v1/deals/{deal_id}/facility-files": _OFFICER,
    "/api/v1/deals/{deal_id}/facility-files/{file_id}/cosign": _OFFICER,
    "/api/v1/deals/{deal_id}/assets": _ANALYST,
    "/api/v1/deals/{deal_id}/statements": _OFFICER,
    "/api/v1/deals/{deal_id}/statements/{statement_id}/disposition": _OFFICER,
    "/api/v1/radar/{key}/telemetry": _ANALYST,
    "/api/v1/radar/{key}/critical-path": _ANALYST,
    "/api/v1/radar/{key}/invoices": _ANALYST,
    "/api/v1/recovery/{key}/trigger": _OFFICER,
    "/api/v1/recovery/{key}/disposition": _OFFICER,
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


class WorkspaceAccess:
    def __init__(self, app):
        self.app = app
        self.production = os.getenv("COMPUTECREDIT_MODE") == "production"
        self.members = json.loads(os.getenv("WORKSPACE_TOKEN_HASHES") or "{}")
        if self.production:
            valid_roles = {"reader", "analyst", "officer", "settlement", "admin"}
            valid_members = isinstance(self.members, dict) and self.members and all(
                isinstance(digest, str)
                and len(digest) == 64
                and all(char in "0123456789abcdef" for char in digest)
                and isinstance(member, dict)
                and set(member) == {"role", "subject"}
                and member.get("role") in valid_roles
                and isinstance(member.get("subject"), str)
                and 0 < len(member["subject"]) <= 200
                and member["subject"] == member["subject"].strip()
                and all(char.isprintable() for char in member["subject"])
                for digest, member in self.members.items()
            )
            if not valid_members:
                raise RuntimeError(
                    "Configure WORKSPACE_TOKEN_HASHES as SHA-256 digests mapped to "
                    "{role, subject} records with valid roles and stable subjects"
                )
        validate_custodian_auth_config()

    async def __call__(self, scope, receive, send):
        if (
            not self.production
            or scope["type"] not in {"http", "websocket"}
            or scope.get("method") == "OPTIONS"
            or scope["path"] in {"/health", "/api/v1/health"}
        ):
            return await self.app(scope, receive, send)
        headers = dict(scope["headers"])
        token = headers.get(b"x-workspace-token", b"")
        is_socket = scope["type"] == "websocket"
        if is_socket:
            tokens = scope.get("subprotocols", [])
            token = next(
                (p[7:].encode() for p in tokens if p.startswith("credit.")), b""
            )
        digest = hashlib.sha256(token).hexdigest()
        member = next(
            (v for k, v in self.members.items() if token and compare_digest(k, digest)),
            None,
        )
        role = member["role"] if member else None
        status = 401 if member is None else 200
        if role and scope.get("method") == "POST":
            allowed = roles_for_write(scope["path"])
            if allowed is None or role not in allowed:
                status = 403
        if status != 200:
            if is_socket:
                return await send({"type": "websocket.close", "code": 1008})
            return await JSONResponse(
                {
                    "detail": "Workspace access required"
                    if status == 401
                    else "Role cannot perform this operation"
                },
                status_code=status,
            )(scope, receive, send)
        state = scope.setdefault("state", {})
        state["actor"] = member["subject"]
        state["role"] = role
        state["workspace_id"] = os.getenv("COMPUTECREDIT_WORKSPACE_ID", "")
        return await self.app(scope, receive, send)
