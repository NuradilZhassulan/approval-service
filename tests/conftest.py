"""Test fixtures: app + temporary SQLite database per test."""
from __future__ import annotations

import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.db import get_db
from app.main import app
from app.models import Base

WORKSPACE_A = "ws_a"
WORKSPACE_B = "ws_b"
USER_A = "usr_alice"
USER_B = "usr_bob"
ALL_ACTIONS = "approval:read,approval:create,approval:decide,approval:cancel"


@pytest.fixture()
def session_factory(tmp_path: Path) -> Iterator[sessionmaker[Session]]:
    engine = create_engine(
        f"sqlite:///{tmp_path / 'test.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    yield factory
    engine.dispose()


@pytest.fixture()
def db_session(session_factory: sessionmaker[Session]) -> Iterator[Session]:
    session = session_factory()
    yield session
    session.close()


@pytest.fixture()
def client(session_factory: sessionmaker[Session]) -> Iterator[TestClient]:
    def override_get_db() -> Iterator[Session]:
        session = session_factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def auth_headers(
    workspace_id: str = WORKSPACE_A,
    user_id: str = USER_A,
    actions: str = ALL_ACTIONS,
) -> dict[str, str]:
    return {
        "X-Workspace-Id": workspace_id,
        "X-User-Id": user_id,
        "X-Actions": actions,
    }


def create_payload(**overrides: object) -> dict:
    payload: dict = {
        "sourceType": "publication",
        "sourceId": "pub_123",
        "title": "Post for review",
        "description": "Please review this post",
        "reviewerUserIds": ["usr_rev1", "usr_rev2"],
    }
    payload.update(overrides)
    return payload


def create_request(
    client: TestClient,
    workspace_id: str = WORKSPACE_A,
    user_id: str = USER_A,
    idempotency_key: str | None = None,
    **overrides: object,
) -> dict:
    response = client.post(
        f"/api/v1/workspaces/{workspace_id}/approval-requests",
        json=create_payload(**overrides),
        headers={
            **auth_headers(workspace_id=workspace_id, user_id=user_id),
            "Idempotency-Key": idempotency_key or f"key-{uuid.uuid4().hex}",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()
