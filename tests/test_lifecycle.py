"""Happy paths: create -> approve / reject / cancel, plus audit & outbox side effects."""
from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditLog, OutboxEvent
from tests.conftest import WORKSPACE_A, auth_headers, create_request

BASE = f"/api/v1/workspaces/{WORKSPACE_A}/approval-requests"


def test_create_returns_full_resource(client: TestClient) -> None:
    body = create_request(client)
    assert body["id"].startswith("apr_")
    assert body["workspaceId"] == WORKSPACE_A
    assert body["status"] == "pending"
    assert body["sourceType"] == "publication"
    assert body["reviewerUserIds"] == ["usr_rev1", "usr_rev2"]
    assert body["createdAt"].endswith("Z")
    assert body["decidedAt"] is None


def test_create_then_approve(client: TestClient, db_session: Session) -> None:
    created = create_request(client)
    response = client.post(
        f"{BASE}/{created['id']}/approve",
        json={"comment": "LGTM"},
        headers=auth_headers(),
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "approved"
    assert body["decisionDetails"] == "LGTM"
    assert body["decidedByUserId"] == "usr_alice"
    assert body["decidedAt"] is not None

    actions = db_session.execute(
        select(AuditLog.action).where(AuditLog.request_id == created["id"])
    ).scalars().all()
    assert sorted(actions) == ["approved", "created"]

    event_types = db_session.execute(select(OutboxEvent.event_type)).scalars().all()
    assert sorted(event_types) == ["approval_request.approved", "approval_request.created"]
    published = db_session.execute(select(OutboxEvent.published_at)).scalars().all()
    assert published == [None, None]


def test_approve_comment_is_optional(client: TestClient) -> None:
    created = create_request(client)
    response = client.post(f"{BASE}/{created['id']}/approve", json={}, headers=auth_headers())
    assert response.status_code == 200
    assert response.json()["status"] == "approved"


def test_create_then_reject(client: TestClient, db_session: Session) -> None:
    created = create_request(client)
    response = client.post(
        f"{BASE}/{created['id']}/reject",
        json={"reason": "Wrong wording"},
        headers=auth_headers(),
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "rejected"
    assert response.json()["decisionDetails"] == "Wrong wording"

    audit = db_session.execute(
        select(AuditLog).where(AuditLog.action == "rejected")
    ).scalar_one()
    assert audit.details == "Wrong wording"
    assert audit.workspace_id == WORKSPACE_A


def test_create_then_cancel(client: TestClient) -> None:
    created = create_request(client)
    response = client.post(
        f"{BASE}/{created['id']}/cancel",
        json={"reason": "Author withdrew the draft"},
        headers=auth_headers(),
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "cancelled"


def test_get_one(client: TestClient) -> None:
    created = create_request(client)
    response = client.get(f"{BASE}/{created['id']}", headers=auth_headers())
    assert response.status_code == 200
    assert response.json()["id"] == created["id"]


def test_get_unknown_id_is_404(client: TestClient) -> None:
    response = client.get(f"{BASE}/apr_nope", headers=auth_headers())
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_list_with_status_filter_and_pagination(client: TestClient) -> None:
    first = create_request(client, title="one")
    create_request(client, title="two")
    create_request(client, title="three")
    client.post(f"{BASE}/{first['id']}/approve", json={}, headers=auth_headers())

    response = client.get(BASE, headers=auth_headers())
    assert response.status_code == 200
    assert response.json()["total"] == 3

    response = client.get(BASE, params={"status": "pending"}, headers=auth_headers())
    assert response.json()["total"] == 2
    assert all(item["status"] == "pending" for item in response.json()["items"])

    response = client.get(BASE, params={"limit": 1, "offset": 1}, headers=auth_headers())
    body = response.json()
    assert body["total"] == 3
    assert len(body["items"]) == 1
    assert body["limit"] == 1 and body["offset"] == 1
