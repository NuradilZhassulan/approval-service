"""Auth stub based on trusted headers (see README).

Headers:
    X-Workspace-Id  — workspace of the caller
    X-User-Id       — id of the caller
    X-Actions       — comma-separated granted actions

Rules:
    * missing/empty auth headers            -> 401 unauthorized
    * path workspace != auth workspace      -> 403 workspace_mismatch
    * required action not granted           -> 403 forbidden
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Header, Path

from app.core.errors import ApiError

ACTION_READ = "approval:read"
ACTION_CREATE = "approval:create"
ACTION_DECIDE = "approval:decide"
ACTION_CANCEL = "approval:cancel"

KNOWN_ACTIONS = {ACTION_READ, ACTION_CREATE, ACTION_DECIDE, ACTION_CANCEL}


@dataclass(frozen=True)
class AuthContext:
    workspace_id: str
    user_id: str
    actions: frozenset[str]


def get_auth_context(
    x_workspace_id: Annotated[str | None, Header(alias="X-Workspace-Id")] = None,
    x_user_id: Annotated[str | None, Header(alias="X-User-Id")] = None,
    x_actions: Annotated[str | None, Header(alias="X-Actions")] = None,
) -> AuthContext:
    if not x_workspace_id or not x_workspace_id.strip():
        raise ApiError(401, "unauthorized", "Missing or empty X-Workspace-Id header")
    if not x_user_id or not x_user_id.strip():
        raise ApiError(401, "unauthorized", "Missing or empty X-User-Id header")
    actions = frozenset(a.strip() for a in (x_actions or "").split(",") if a.strip())
    if not actions:
        raise ApiError(401, "unauthorized", "Missing or empty X-Actions header")
    return AuthContext(
        workspace_id=x_workspace_id.strip(),
        user_id=x_user_id.strip(),
        actions=actions,
    )


def require_action(action: str):
    """Dependency factory: workspace-scoped authorization for one action."""

    def dependency(
        workspace_id: Annotated[str, Path()],
        auth: Annotated[AuthContext, Depends(get_auth_context)],
    ) -> AuthContext:
        if auth.workspace_id != workspace_id:
            raise ApiError(
                403,
                "workspace_mismatch",
                "Authenticated workspace does not match the requested workspace",
            )
        if action not in auth.actions:
            raise ApiError(403, "forbidden", f"Action '{action}' is not granted")
        return auth

    return dependency
