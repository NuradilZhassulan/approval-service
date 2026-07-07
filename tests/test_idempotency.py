"""Idempotent create via required Idempotency-Key header."""
from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import WORKSPACE_A, auth_headers, create_payload

BASE = f"/api/v1/workspaces/{WORKSPACE_A}/approval-requests"


def _post(client: TestClient, key: str, **overrides: object):
    return client.post(
        BASE,
        json=create_payload(**overrides),
        headers={**auth_headers(), "Idempotency-Key": key},
    )


def test_same_key_same_payload_returns_same_response_without_duplicate(
    client: TestClient,
) -> None:
    first = _post(client, "idem-1")
    second = _post(client, "idem-1")

    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json() == second.json()

    listing = client.get(BASE, headers=auth_headers())
    assert listing.json()["total"] == 1


def test_same_key_different_payload_is_409(client: TestClient) -> None:
    first = _post(client, "idem-2")
    assert first.status_code == 201

    conflict = _post(client, "idem-2", title="A different title")
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "idempotency_conflict"

    listing = client.get(BASE, headers=auth_headers())
    assert listing.json()["total"] == 1


def test_missing_idempotency_key_is_422(client: TestClient) -> None:
    response = client.post(BASE, json=create_payload(), headers=auth_headers())
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
