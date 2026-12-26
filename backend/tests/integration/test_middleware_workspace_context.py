"""Tests de integracion para el middleware de contexto de workspace (T-008)."""

import os

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://makeurimages:makeurimages@localhost:5433/makeurimages")
os.environ.setdefault("JWT_SECRET", "test-secret-for-tests-0123456789abcdef")

from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

import app.middleware.workspace_context as mw

WS_1 = "11111111-1111-1111-1111-111111111111"
WS_H = "22222222-2222-2222-2222-222222222222"


def _make_app():
    app = FastAPI()
    app.add_middleware(mw.WorkspaceContextMiddleware)

    @app.get("/health")
    async def health():
        return {"status": "ok"}

    @app.get("/workspaces/{workspace_id}/items")
    async def items(request: Request):
        return {
            "workspace_id": getattr(request.state, "workspace_id", None),
            "user_id": getattr(request.state, "user_id", None),
        }

    @app.get("/items")
    async def items_header(request: Request):
        return {"workspace_id": getattr(request.state, "workspace_id", None)}

    return app


def _patch(monkeypatch, member_exists=True, db_raises=False, token_payload=None):
    if token_payload is None:
        token_payload = {"sub": "user-1", "workspace_id": WS_1}

    def decode_token(token):
        return dict(token_payload)

    monkeypatch.setattr(mw, "decode_token", decode_token, raising=False)

    class FakeSession:
        async def __aenter__(self):
            if db_raises:
                raise RuntimeError("db down")
            return self

        async def __aexit__(self, *a):
            return False

        async def execute(self, stmt):
            res = MagicMock()
            res.scalar_one_or_none.return_value = MagicMock() if member_exists else None
            return res

    def factory():
        if db_raises:
            raise RuntimeError("db down")
        return FakeSession()

    monkeypatch.setattr(mw, "async_session", factory, raising=False)

    async def set_current_workspace(session, workspace_id):
        return None

    monkeypatch.setattr(mw, "set_current_workspace", set_current_workspace, raising=False)


def test_no_workspace_passes_through():
    app = _make_app()
    client = TestClient(app)
    resp = client.get("/health")
    assert resp.status_code == 200


def test_missing_token_with_workspace_returns_401(monkeypatch):
    _patch(monkeypatch, token_payload=None)
    # decode returns None -> no user
    monkeypatch.setattr(mw, "decode_token", lambda t: None, raising=False)
    app = _make_app()
    client = TestClient(app)
    resp = client.get(f"/workspaces/{WS_1}/items")
    assert resp.status_code == 401


def test_non_member_returns_403(monkeypatch):
    _patch(monkeypatch, member_exists=False)
    app = _make_app()
    client = TestClient(app)
    resp = client.get(
        f"/workspaces/{WS_1}/items",
        headers={"Authorization": "Bearer faketoken"},
    )
    assert resp.status_code == 403


def test_member_sets_state(monkeypatch):
    _patch(monkeypatch, member_exists=True)
    app = _make_app()
    client = TestClient(app)
    resp = client.get(
        f"/workspaces/{WS_1}/items",
        headers={"Authorization": "Bearer faketoken"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["workspace_id"] == WS_1


def test_db_unavailable_returns_503(monkeypatch):
    _patch(monkeypatch, db_raises=True)
    app = _make_app()
    client = TestClient(app)
    resp = client.get(
        f"/workspaces/{WS_1}/items",
        headers={"Authorization": "Bearer faketoken"},
    )
    assert resp.status_code == 503


def test_header_workspace_id(monkeypatch):
    _patch(monkeypatch, member_exists=True)
    app = _make_app()
    client = TestClient(app)
    resp = client.get(
        "/items",
        headers={"Authorization": "Bearer faketoken", "X-Workspace-Id": WS_H},
    )
    assert resp.status_code == 200
    assert resp.json()["workspace_id"] == WS_H