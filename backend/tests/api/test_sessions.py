"""Tests de API para la sesion de creacion (T-013): iniciar, obtener y cerrar.

Usan la BD de prueba (PostgreSQL) para que RLS y la membresia sean reales.
"""

import os
import uuid
from datetime import datetime, timedelta, timezone

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://makeurimages:makeurimages@localhost:5433/makeurimages")
os.environ.setdefault("JWT_SECRET", "test-secret-for-tests-0123456789abcdef")

import sys

# tests/api/test_protected_endpoints.py sustituye sys.modules["app.auth"] por un modulo
# ficticio sin __path__ al colectarse. Se restaura el paquete real antes de importar app.main.
if "app.auth" in sys.modules and not hasattr(sys.modules["app.auth"], "__path__"):
    del sys.modules["app.auth"]

import httpx
import pytest
from sqlalchemy import text

from app.auth.jwt import create_access_token
from app.core.config import settings
from app.db.session import async_session, set_current_workspace
from app.main import app

BASE_URL = "http://test"


@pytest.fixture
async def tenant():
    """Crea un workspace con owner y otro miembro; un tercero sin membresia.

    Limpia todo al terminar (los borrados cascadean a members y sesiones).
    """
    ws_id = uuid.uuid4()
    owner_id = uuid.uuid4()
    member_id = uuid.uuid4()
    outsider_id = uuid.uuid4()

    async with async_session() as session:
        for uid in (owner_id, member_id, outsider_id):
            await session.execute(
                text("INSERT INTO users (id, email) VALUES (:id, :email)"),
                {"id": uid, "email": f"u{uid}@test.com"},
            )
        await session.commit()

    async with async_session() as session:
        await set_current_workspace(session, ws_id)
        await session.execute(
            text(
                "INSERT INTO workspaces (id, name, slug, type, owner_user_id) "
                "VALUES (:id, :name, :slug, 'organization', :owner)"
            ),
            {"id": ws_id, "name": str(ws_id), "slug": f"s-{ws_id}", "owner": owner_id},
        )
        for uid, role in ((owner_id, "owner"), (member_id, "user")):
            await session.execute(
                text(
                    "INSERT INTO workspace_members (id, workspace_id, user_id, role) "
                    "VALUES (:id, :ws, :user, :role)"
                ),
                {"id": uuid.uuid4(), "ws": ws_id, "user": uid, "role": role},
            )
        await session.commit()

    try:
        yield {
            "ws": ws_id,
            "owner": owner_id,
            "member": member_id,
            "outsider": outsider_id,
        }
    finally:
        async with async_session() as session:
            await set_current_workspace(session, ws_id)
            await session.execute(text("DELETE FROM workspaces WHERE id = :id"), {"id": ws_id})
            await session.commit()
        async with async_session() as session:
            await session.execute(
                text("DELETE FROM users WHERE id IN (:a, :b, :c)"),
                {"a": owner_id, "b": member_id, "c": outsider_id},
            )
            await session.commit()


def _token(user_id: uuid.UUID, ws_id: uuid.UUID) -> str:
    return create_access_token(sub=str(user_id), workspace_id=str(ws_id))


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=BASE_URL)


async def _create_session(client: httpx.AsyncClient, ws_id: uuid.UUID, user_id: uuid.UUID) -> str:
    resp = await client.post(
        f"/workspaces/{ws_id}/creation-sessions",
        json={},
        headers={"Authorization": f"Bearer {_token(user_id, ws_id)}"},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["session_id"]


def _ws_headers(user_id: uuid.UUID, ws_id: uuid.UUID) -> dict:
    return {
        "Authorization": f"Bearer {_token(user_id, ws_id)}",
        "X-Workspace-Id": str(ws_id),
    }


async def test_post_without_token_returns_401(tenant):
    async with _client() as client:
        resp = await client.post(f"/workspaces/{tenant['ws']}/creation-sessions", json={})
    assert resp.status_code == 401


async def test_post_member_with_generate_returns_201(tenant):
    async with _client() as client:
        before = datetime.now(timezone.utc)
        resp = await client.post(
            f"/workspaces/{tenant['ws']}/creation-sessions",
            json={},
            headers={"Authorization": f"Bearer {_token(tenant['member'], tenant['ws'])}"},
        )
        after = datetime.now(timezone.utc)

    assert resp.status_code == 201, resp.text
    body = resp.json()
    session_id = uuid.UUID(body["session_id"])
    expires_at = datetime.fromisoformat(body["expires_at"].replace("Z", "+00:00"))

    ttl = timedelta(hours=settings.CREATION_SESSION_TTL_HOURS)
    assert before + ttl <= expires_at <= after + ttl

    async with async_session() as session:
        await set_current_workspace(session, tenant["ws"])
        row = (
            await session.execute(
                text("SELECT status, user_id FROM creation_sessions WHERE id = :id"),
                {"id": session_id},
            )
        ).one()
        await session.commit()
    assert row.status == "open"
    assert row.user_id == tenant["member"]


async def test_post_non_member_returns_403(tenant):
    async with _client() as client:
        resp = await client.post(
            f"/workspaces/{tenant['ws']}/creation-sessions",
            json={},
            headers={"Authorization": f"Bearer {_token(tenant['outsider'], tenant['ws'])}"},
        )
    assert resp.status_code == 403


async def test_get_own_session_returns_200(tenant):
    async with _client() as client:
        session_id = await _create_session(client, tenant["ws"], tenant["member"])
        resp = await client.get(
            f"/creation-sessions/{session_id}",
            headers=_ws_headers(tenant["member"], tenant["ws"]),
        )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["id"] == session_id
    assert body["status"] == "open"
    assert body["closed_at"] is None
    assert body["expires_at"] is not None


async def test_get_other_users_session_returns_404(tenant):
    async with _client() as client:
        session_id = await _create_session(client, tenant["ws"], tenant["member"])
        resp = await client.get(
            f"/creation-sessions/{session_id}",
            headers=_ws_headers(tenant["owner"], tenant["ws"]),
        )
    assert resp.status_code == 404


async def test_get_without_workspace_header_returns_404(tenant):
    # Decision documentada: sin X-Workspace-Id (y sin claim workspace_id en el token),
    # RLS oculta la sesion. Con el claim en el token el middleware fija el contexto.
    async with _client() as client:
        session_id = await _create_session(client, tenant["ws"], tenant["member"])
        resp = await client.get(
            f"/creation-sessions/{session_id}",
            headers={"Authorization": f"Bearer {create_access_token(sub=str(tenant['member']))}"},
        )
    assert resp.status_code == 404


async def test_close_own_session_returns_200_closed(tenant):
    async with _client() as client:
        session_id = await _create_session(client, tenant["ws"], tenant["member"])
        resp = await client.post(
            f"/creation-sessions/{session_id}/close",
            json={},
            headers=_ws_headers(tenant["member"], tenant["ws"]),
        )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["session_id"] == session_id
    assert body["status"] == "closed"
    assert body["closed_at"] is not None
    assert body["deleted_files"] == 0


async def test_close_twice_returns_409(tenant):
    async with _client() as client:
        session_id = await _create_session(client, tenant["ws"], tenant["member"])
        headers = _ws_headers(tenant["member"], tenant["ws"])
        first = await client.post(f"/creation-sessions/{session_id}/close", json={}, headers=headers)
        second = await client.post(f"/creation-sessions/{session_id}/close", json={}, headers=headers)
    assert first.status_code == 200
    assert second.status_code == 409


async def test_close_other_users_session_returns_404(tenant):
    async with _client() as client:
        session_id = await _create_session(client, tenant["ws"], tenant["member"])
        resp = await client.post(
            f"/creation-sessions/{session_id}/close",
            json={},
            headers=_ws_headers(tenant["owner"], tenant["ws"]),
        )
    assert resp.status_code == 404
