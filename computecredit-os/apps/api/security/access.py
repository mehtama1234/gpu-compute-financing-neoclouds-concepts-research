"""Single-tenant workspace authentication for internet-facing deployments."""

import hashlib
import json
import os
from hmac import compare_digest
from starlette.responses import JSONResponse
from .kms_escrow import validate_custodian_auth_config


class WorkspaceAccess:
    def __init__(self, app):
        self.app = app
        self.production = os.getenv("COMPUTECREDIT_MODE") == "production"
        self.members = json.loads(os.getenv("WORKSPACE_TOKEN_HASHES") or "{}")
        if self.production and (
            not self.members
            or not all(
                len(k) == 64 and v in {"reader", "analyst", "officer", "settlement", "admin"}
                for k, v in self.members.items()
            )
        ):
            raise RuntimeError(
                "Configure WORKSPACE_TOKEN_HASHES with SHA-256 token hashes and valid roles"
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
        role = next(
            (v for k, v in self.members.items() if token and compare_digest(k, digest)),
            None,
        )
        status = 401 if role is None else 200
        if role and scope.get("method") == "POST":
            allowed = (
                {"settlement", "admin"}
                if scope["path"].endswith("/oracle/ticks")
                else {"analyst", "admin"}
            )
            if scope["path"].rstrip("/").endswith(("/facility-opening", "/authorization", "/servicing", "/statements", "/disposition", "/facility-files", "/hold-plan", "/opening-release", "/redecision")):
                allowed = {"officer", "admin"}
            if role not in allowed:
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
        scope.setdefault("state", {})["actor"] = "workspace-" + hashlib.sha256(("actor:"+digest).encode()).hexdigest()[:16]
        return await self.app(scope, receive, send)
