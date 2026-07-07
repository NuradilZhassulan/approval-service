"""Final state immutability: any transition attempt from a final state -> 409."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tests.conftest import WORKSPACE_A, auth_headers, create_request

BASE = f"/api/v1/workspaces/{WORKSPACE_A}/approval-requests"


def test_approve_then_reject_is_409(client: TestClient) -> None:
    created = create_request(client)
    approved = client.post(f"{BASE}/{created['id']}/approve", json={}, headers=auth_headers())
    assert approved.status_code == 200

    conflict = client.post(
        f"{BASE}/{created['id']}/reject",
        json={"reason": "changed my mind"},
        headers=auth_headers(),
    )
    assert conflict.status_code == 409
    error = conflict.json()["error"]
    assert error["code"] == "invalid_state"
    assert "approved" in error["message"]


@pytest.mark.parametrize(
    ("first_action", "first_body"),
    [
        ("approve", {}),
        ("reject", {"reason": "r"}),
        ("cancel", {"reason": "r"}),
    ],
)
def test_no_transition_from_any_final_state(
    client: TestClient, first_action: str, first_body: dict
) -> None:
    created = create_request(client)
    first = client.post(
        f"{BASE}/{created['id']}/{first_action}", json=first_body, headers=auth_headers()
    )
    assert first.status_code == 200

    # Repeating the SAME decision is also 409 (documented choice, see DESIGN.md)
    for action, body in (("approve", {}), ("reject", {"reason": "x"}), ("cancel", {"reason": "x"})):
        response = client.post(
            f"{BASE}/{created['id']}/{action}", json=body, headers=auth_headers()
        )
        assert response.status_code == 409, f"{action} after {first_action}"
        assert response.json()["error"]["code"] == "invalid_state"

    # Status is unchanged
    final = client.get(f"{BASE}/{created['id']}", headers=auth_headers())
    expected = {"approve": "approved", "reject": "rejected", "cancel": "cancelled"}[first_action]
    assert final.json()["status"] == expected
