"""Input validation: 422 with unified error body."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tests.conftest import WORKSPACE_A, auth_headers, create_payload, create_request

BASE = f"/api/v1/workspaces/{WORKSPACE_A}/approval-requests"


def test_reject_without_reason_is_422(client: TestClient) -> None:
    created = create_request(client)
    response = client.post(f"{BASE}/{created['id']}/reject", json={}, headers=auth_headers())
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_cancel_without_reason_is_422(client: TestClient) -> None:
    created = create_request(client)
    response = client.post(f"{BASE}/{created['id']}/cancel", json={}, headers=auth_headers())
    assert response.status_code == 422


@pytest.mark.parametrize(
    "overrides",
    [
        {"sourceType": "movie"},          # invalid enum
        {"title": ""},                    # empty title
        {"title": "   "},                 # blank title
        {"reviewerUserIds": []},          # empty reviewers
        {"reviewerUserIds": ["", "x"]},   # blank reviewer id
        {"reviewerUserIds": [123]},       # non-string reviewer id
    ],
)
def test_invalid_create_payload_is_422(client: TestClient, overrides: dict) -> None:
    response = client.post(
        BASE,
        json=create_payload(**overrides),
        headers={**auth_headers(), "Idempotency-Key": "k-validation"},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
