"""Auth stub: 401 without headers, 403 without the required action."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tests.conftest import WORKSPACE_A, auth_headers, create_payload, create_request

BASE = f"/api/v1/workspaces/{WORKSPACE_A}/approval-requests"


def test_no_headers_is_401(client: TestClient) -> None:
    response = client.get(BASE)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"


def test_empty_actions_is_401(client: TestClient) -> None:
    headers = auth_headers(actions="")
    response = client.get(BASE, headers=headers)
    assert response.status_code == 401


@pytest.mark.parametrize(
    ("method", "path_suffix", "body", "granted"),
    [
        ("GET", "", None, "approval:create"),                      # read needs approval:read
        ("POST", "", "create", "approval:read"),                   # create needs approval:create
        ("POST", "/{rid}/approve", {}, "approval:read,approval:create,approval:cancel"),
        ("POST", "/{rid}/reject", {"reason": "r"}, "approval:read,approval:create"),
        ("POST", "/{rid}/cancel", {"reason": "r"}, "approval:read,approval:decide"),
    ],
)
def test_missing_action_is_403(
    client: TestClient, method: str, path_suffix: str, body: object, granted: str
) -> None:
    rid = create_request(client)["id"] if "{rid}" in path_suffix else ""
    path = BASE + path_suffix.replace("{rid}", rid)
    headers = auth_headers(actions=granted)
    if body == "create":
        response = client.post(
            path, json=create_payload(), headers={**headers, "Idempotency-Key": "k1"}
        )
    elif method == "GET":
        response = client.get(path, headers=headers)
    else:
        response = client.post(path, json=body, headers=headers)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden"
