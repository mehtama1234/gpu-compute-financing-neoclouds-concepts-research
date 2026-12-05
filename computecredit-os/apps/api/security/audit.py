"""Link production access requests to business records transactionally."""

from ..db import AccessAuditResourceLink


def link_request_resource(
    session,
    request,
    *,
    action: str,
    resource_type: str,
    resource_id: str,
) -> None:
    """Append a request/resource link to the caller's business transaction.

    Development and test requests have no production access attempt and are
    intentionally not linked. Production writes fail if this link cannot be
    committed with the business record.
    """
    request_id = getattr(request.state, "request_id", None)
    if request_id is None:
        return
    workspace_id = getattr(request.state, "workspace_id", None)
    principal = getattr(request.state, "actor", None)
    if not workspace_id or not principal:
        raise RuntimeError("Authenticated request context is incomplete")
    if (
        not action
        or len(action) > 64
        or not resource_type
        or len(resource_type) > 64
        or not resource_id
        or len(resource_id) > 256
    ):
        raise ValueError("Invalid access audit resource link")
    session.add(
        AccessAuditResourceLink(
            request_id=request_id,
            workspace_id=workspace_id,
            principal=principal,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
        )
    )
