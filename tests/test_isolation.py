"""Workspace isolation: workspace A can never read or affect workspace B data."""
from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import WORKSPACE_A, WORKSPACE_B, USER_B, auth_headers, create_request


def test_other_workspace_request_is_404(client: TestClient) -> None:
    created = create_request(client, workspace_id=WORKSPACE_A)
    # B (with valid B auth) looks up A's request id inside its own workspace
    response = client.get(
        f"/api/v1/workspaces/{WORKSPACE_B}/approval-requests/{created['id']}",
        headers=auth_headers(workspace_id=WORKSPACE_B, user_id=USER_B),
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


def test_other_workspace_cannot_decide(client: TestClient) -> None:
    created = create_request(client, workspace_id=WORKSPACE_A)
    response = client.post(
        f"/api/v1/workspaces/{WORKSPACE_B}/approval-requests/{created['id']}/approve",
        json={},
        headers=auth_headers(workspace_id=WORKSPACE_B, user_id=USER_B),
    )
    assert response.status_code == 404

    # The request in A is untouched
    check = client.get(
        f"/api/v1/workspaces/{WORKSPACE_A}/approval-requests/{created['id']}",
        headers=auth_headers(),
    )
    assert check.json()["status"] == "pending"


def test_auth_workspace_must_match_path_workspace(client: TestClient) -> None:
    # Auth is for A but the path points at B -> 403 before any data access
    response = client.get(
        f"/api/v1/workspaces/{WORKSPACE_B}/approval-requests",
        headers=auth_headers(workspace_id=WORKSPACE_A),
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "workspace_mismatch"


def test_list_is_scoped_to_workspace(client: TestClient) -> None:
    create_request(client, workspace_id=WORKSPACE_A, title="A item")
    create_request(client, workspace_id=WORKSPACE_B, user_id=USER_B, title="B item")

    response = client.get(
        f"/api/v1/workspaces/{WORKSPACE_A}/approval-requests",
        headers=auth_headers(),
    )
    body = response.json()
    assert body["total"] == 1
    assert body["items"][0]["title"] == "A item"
    assert body["items"][0]["workspaceId"] == WORKSPACE_A


def test_idempotency_keys_are_scoped_per_workspace(client: TestClient) -> None:
    # The same Idempotency-Key value in different workspaces must not collide.
    a = create_request(client, workspace_id=WORKSPACE_A, idempotency_key="shared-key")
    b = create_request(
        client, workspace_id=WORKSPACE_B, user_id=USER_B, idempotency_key="shared-key"
    )
    assert a["id"] != b["id"]
    assert b["workspaceId"] == WORKSPACE_B
