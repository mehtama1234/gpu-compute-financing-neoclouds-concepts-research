"""Bind one production database to one institutional workspace."""

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ..db import Session, WorkspaceDatabaseBinding


async def bind_database_to_workspace(workspace_id: str) -> None:
    """Create the immutable binding once, then fail closed on workspace mismatch."""
    workspace_id = (workspace_id or "").strip()
    if not workspace_id or len(workspace_id) > 128:
        raise RuntimeError("A valid COMPUTECREDIT_WORKSPACE_ID is required")

    try:
        async with Session() as session:
            async with session.begin():
                binding = await session.get(WorkspaceDatabaseBinding, 1)
                if binding is None:
                    session.add(
                        WorkspaceDatabaseBinding(id=1, workspace_id=workspace_id)
                    )
                    await session.flush()
                    return
                if binding.workspace_id != workspace_id:
                    raise RuntimeError(
                        "Database is already bound to a different workspace"
                    )
    except IntegrityError:
        # Two replicas may initialize the same workspace simultaneously. The
        # singleton constraint decides the winner; verify the committed row.
        async with Session() as session:
            binding = await session.get(WorkspaceDatabaseBinding, 1)
            if binding is None or binding.workspace_id != workspace_id:
                raise RuntimeError(
                    "Database is already bound to a different workspace"
                ) from None
