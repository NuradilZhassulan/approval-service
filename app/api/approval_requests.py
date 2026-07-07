"""Approval request endpoints."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Path, Query
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.core.auth import (
    ACTION_CANCEL,
    ACTION_CREATE,
    ACTION_DECIDE,
    ACTION_READ,
    AuthContext,
    require_action,
)
from app.db import get_db
from app.models import STATUS_APPROVED, STATUS_CANCELLED, STATUS_REJECTED
from app.schemas import (
    ApprovalRequestCreate,
    ApprovalRequestList,
    ApprovalRequestOut,
    ApprovalStatus,
    ApproveBody,
    CancelBody,
    RejectBody,
)
from app.services import approvals

router = APIRouter(
    prefix="/api/v1/workspaces/{workspace_id}/approval-requests",
    tags=["approval-requests"],
)

DbDep = Annotated[Session, Depends(get_db)]
WorkspaceId = Annotated[str, Path(min_length=1)]
RequestId = Annotated[str, Path(min_length=1)]


@router.post("", status_code=201, response_model=ApprovalRequestOut)
def create_approval_request(
    workspace_id: WorkspaceId,
    payload: ApprovalRequestCreate,
    db: DbDep,
    auth: Annotated[AuthContext, Depends(require_action(ACTION_CREATE))],
    idempotency_key: Annotated[
        str,
        Header(alias="Idempotency-Key", min_length=1, max_length=255,
               description="Required. Same key + same payload -> same response; "
                           "same key + different payload -> 409."),
    ],
) -> JSONResponse:
    result = approvals.create_request(db, workspace_id, auth, payload, idempotency_key)
    return JSONResponse(status_code=result.status_code, content=result.body)


@router.get("", response_model=ApprovalRequestList, response_model_by_alias=True)
def list_approval_requests(
    workspace_id: WorkspaceId,
    db: DbDep,
    auth: Annotated[AuthContext, Depends(require_action(ACTION_READ))],
    status: Annotated[ApprovalStatus | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ApprovalRequestList:
    items, total = approvals.list_requests(
        db, workspace_id, status.value if status else None, limit, offset
    )
    return ApprovalRequestList(
        items=[ApprovalRequestOut.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{request_id}", response_model=ApprovalRequestOut, response_model_by_alias=True)
def get_approval_request(
    workspace_id: WorkspaceId,
    request_id: RequestId,
    db: DbDep,
    auth: Annotated[AuthContext, Depends(require_action(ACTION_READ))],
) -> ApprovalRequestOut:
    return ApprovalRequestOut.model_validate(approvals.get_request(db, workspace_id, request_id))


@router.post("/{request_id}/approve", response_model=ApprovalRequestOut, response_model_by_alias=True)
def approve_request(
    workspace_id: WorkspaceId,
    request_id: RequestId,
    payload: ApproveBody,
    db: DbDep,
    auth: Annotated[AuthContext, Depends(require_action(ACTION_DECIDE))],
) -> ApprovalRequestOut:
    request = approvals.decide_request(
        db, workspace_id, request_id, auth, STATUS_APPROVED, payload.comment
    )
    return ApprovalRequestOut.model_validate(request)


@router.post("/{request_id}/reject", response_model=ApprovalRequestOut, response_model_by_alias=True)
def reject_request(
    workspace_id: WorkspaceId,
    request_id: RequestId,
    payload: RejectBody,
    db: DbDep,
    auth: Annotated[AuthContext, Depends(require_action(ACTION_DECIDE))],
) -> ApprovalRequestOut:
    request = approvals.decide_request(
        db, workspace_id, request_id, auth, STATUS_REJECTED, payload.reason
    )
    return ApprovalRequestOut.model_validate(request)


@router.post("/{request_id}/cancel", response_model=ApprovalRequestOut, response_model_by_alias=True)
def cancel_request(
    workspace_id: WorkspaceId,
    request_id: RequestId,
    payload: CancelBody,
    db: DbDep,
    auth: Annotated[AuthContext, Depends(require_action(ACTION_CANCEL))],
) -> ApprovalRequestOut:
    request = approvals.decide_request(
        db, workspace_id, request_id, auth, STATUS_CANCELLED, payload.reason
    )
    return ApprovalRequestOut.model_validate(request)
