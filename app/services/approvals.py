"""Business logic for approval requests.

All mutations write, in ONE database transaction:
    * the approval_requests row change,
    * an audit_log entry,
    * an outbox_events entry (transactional outbox).
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.auth import AuthContext
from app.core.errors import ApiError
from app.models import (
    STATUS_APPROVED,
    STATUS_CANCELLED,
    STATUS_PENDING,
    STATUS_REJECTED,
    ApprovalRequest,
    AuditLog,
    IdempotencyKey,
    OutboxEvent,
    new_id,
    utcnow,
)
from app.schemas import ApprovalRequestCreate, ApprovalRequestOut

EVENT_PREFIX = "approval_request"

_ACTION_BY_STATUS = {
    STATUS_APPROVED: "approved",
    STATUS_REJECTED: "rejected",
    STATUS_CANCELLED: "cancelled",
}


@dataclass(frozen=True)
class CreateResult:
    body: dict
    status_code: int
    replayed: bool


def _payload_hash(payload: ApprovalRequestCreate) -> str:
    canonical = json.dumps(payload.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _serialize(request: ApprovalRequest) -> dict:
    return ApprovalRequestOut.model_validate(request).model_dump(mode="json", by_alias=True)


def _add_audit(db: Session, request: ApprovalRequest, actor_user_id: str, action: str, details: str | None) -> None:
    db.add(
        AuditLog(
            id=new_id("aud"),
            workspace_id=request.workspace_id,
            request_id=request.id,
            actor_user_id=actor_user_id,
            action=action,
            details=details,
        )
    )


def _add_outbox(db: Session, request: ApprovalRequest, action: str, actor_user_id: str) -> None:
    """Outbox payload contains only IDs/status — no PII, no free-form content."""
    db.add(
        OutboxEvent(
            id=new_id("evt"),
            event_type=f"{EVENT_PREFIX}.{action}",
            payload_json={
                "requestId": request.id,
                "workspaceId": request.workspace_id,
                "sourceType": request.source_type,
                "sourceId": request.source_id,
                "status": request.status,
                "actorUserId": actor_user_id,
                "occurredAt": utcnow().isoformat().replace("+00:00", "Z"),
            },
        )
    )


def _find_idempotency(db: Session, workspace_id: str, key: str) -> IdempotencyKey | None:
    return db.execute(
        select(IdempotencyKey).where(
            IdempotencyKey.workspace_id == workspace_id,
            IdempotencyKey.key == key,
        )
    ).scalar_one_or_none()


def _replay_or_conflict(record: IdempotencyKey, request_hash: str) -> CreateResult:
    if record.request_hash != request_hash:
        raise ApiError(
            409,
            "idempotency_conflict",
            "Idempotency-Key was already used with a different request payload",
        )
    return CreateResult(body=record.response_body, status_code=record.response_status, replayed=True)


def create_request(
    db: Session,
    workspace_id: str,
    auth: AuthContext,
    payload: ApprovalRequestCreate,
    idempotency_key: str,
) -> CreateResult:
    request_hash = _payload_hash(payload)

    existing = _find_idempotency(db, workspace_id, idempotency_key)
    if existing is not None:
        return _replay_or_conflict(existing, request_hash)

    request = ApprovalRequest(
        id=new_id("apr"),
        workspace_id=workspace_id,
        source_type=payload.source_type.value,
        source_id=payload.source_id,
        title=payload.title,
        description=payload.description,
        reviewer_user_ids=payload.reviewer_user_ids,
        status=STATUS_PENDING,
        created_by_user_id=auth.user_id,
    )
    db.add(request)
    db.flush()  # populate server-side defaults before serialization

    body = _serialize(request)
    _add_audit(db, request, auth.user_id, "created", None)
    _add_outbox(db, request, "created", auth.user_id)
    db.add(
        IdempotencyKey(
            id=new_id("idk"),
            workspace_id=workspace_id,
            key=idempotency_key,
            request_hash=request_hash,
            response_status=201,
            response_body=body,
        )
    )

    try:
        db.commit()
    except IntegrityError:
        # Concurrent request with the same key won the race: replay its snapshot.
        db.rollback()
        winner = _find_idempotency(db, workspace_id, idempotency_key)
        if winner is None:  # pragma: no cover - unexpected integrity failure
            raise
        return _replay_or_conflict(winner, request_hash)

    return CreateResult(body=body, status_code=201, replayed=False)


def get_request(db: Session, workspace_id: str, request_id: str) -> ApprovalRequest:
    request = db.execute(
        select(ApprovalRequest).where(
            ApprovalRequest.id == request_id,
            ApprovalRequest.workspace_id == workspace_id,
        )
    ).scalar_one_or_none()
    if request is None:
        raise ApiError(404, "not_found", "Approval request not found")
    return request


def list_requests(
    db: Session,
    workspace_id: str,
    status: str | None,
    limit: int,
    offset: int,
) -> tuple[list[ApprovalRequest], int]:
    conditions = [ApprovalRequest.workspace_id == workspace_id]
    if status is not None:
        conditions.append(ApprovalRequest.status == status)

    total = db.execute(select(func.count()).select_from(ApprovalRequest).where(*conditions)).scalar_one()
    items = (
        db.execute(
            select(ApprovalRequest)
            .where(*conditions)
            .order_by(ApprovalRequest.created_at.desc(), ApprovalRequest.id)
            .limit(limit)
            .offset(offset)
        )
        .scalars()
        .all()
    )
    return list(items), total


def decide_request(
    db: Session,
    workspace_id: str,
    request_id: str,
    auth: AuthContext,
    new_status: str,
    details: str | None,
) -> ApprovalRequest:
    """Transition pending -> {approved,rejected,cancelled}.

    The transition is guarded at the DB level with a conditional UPDATE
    (WHERE status = 'pending'); rowcount==0 means either "not found in this
    workspace" (404) or "already finalized" (409) — concurrent double-finalize
    is therefore impossible.
    """
    # 404 (wrong workspace / unknown id) takes priority over state checks.
    request = get_request(db, workspace_id, request_id)

    now = utcnow()
    result = db.execute(
        update(ApprovalRequest)
        .where(
            ApprovalRequest.id == request_id,
            ApprovalRequest.workspace_id == workspace_id,
            ApprovalRequest.status == STATUS_PENDING,
        )
        .values(
            status=new_status,
            decided_by_user_id=auth.user_id,
            decision_details=details,
            decided_at=now,
            updated_at=now,
        )
    )
    if result.rowcount == 0:
        db.rollback()
        current = get_request(db, workspace_id, request_id)
        raise ApiError(
            409,
            "invalid_state",
            f"Approval request is already in final state '{current.status}' "
            f"and cannot transition to '{new_status}'",
        )

    db.refresh(request)
    action = _ACTION_BY_STATUS[new_status]
    _add_audit(db, request, auth.user_id, action, details)
    _add_outbox(db, request, action, auth.user_id)
    db.commit()
    return request
