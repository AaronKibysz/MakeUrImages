"""Tests de aislamiento RLS (T-007 / T-039): un tenant no lee datos de otro."""

import os
import uuid

import pytest
from sqlalchemy import text

from app.db.session import async_session, set_current_workspace

DB_URL = os.environ.get("DATABASE_URL", "")
IS_PG = "postgres" in DB_URL.lower()

pytestmark = pytest.mark.skipif(not IS_PG, reason="RLS solo disponible en PostgreSQL")


@pytest.mark.asyncio
async def test_workspaces_isolated_by_tenant():
    ws_a = uuid.uuid4()
    ws_b = uuid.uuid4()
    user_id = uuid.uuid4()

    async with async_session() as session:
        await session.execute(
            text("INSERT INTO users (id, email) VALUES (:id, :email)"),
            {"id": user_id, "email": f"u{user_id}@test.com"},
        )
        await session.commit()

    try:
        for ws in (ws_a, ws_b):
            async with async_session() as session:
                await set_current_workspace(session, ws)
                await session.execute(
                    text(
                        "INSERT INTO workspaces (id, name, slug, type, owner_user_id) "
                        "VALUES (:id, :name, :slug, 'personal', :owner)"
                    ),
                    {"id": ws, "name": str(ws), "slug": f"s-{ws}", "owner": user_id},
                )
                await session.commit()

        async with async_session() as session:
            await set_current_workspace(session, ws_a)
            rows = (await session.execute(text("SELECT id FROM workspaces WHERE id IN (:a, :b)"), {"a": ws_a, "b": ws_b})).fetchall()
            ids = {r[0] for r in rows}
            assert ws_a in ids
            assert ws_b not in ids

        async with async_session() as session:
            await set_current_workspace(session, ws_b)
            rows = (await session.execute(text("SELECT id FROM workspaces WHERE id IN (:a, :b)"), {"a": ws_a, "b": ws_b})).fetchall()
            ids = {r[0] for r in rows}
            assert ws_b in ids
            assert ws_a not in ids
    finally:
        for ws in (ws_a, ws_b):
            async with async_session() as session:
                await set_current_workspace(session, ws)
                await session.execute(text("DELETE FROM workspaces WHERE id = :id"), {"id": ws})
                await session.commit()
        async with async_session() as session:
            await session.execute(text("DELETE FROM users WHERE id = :id"), {"id": user_id})
            await session.commit()


@pytest.mark.asyncio
async def test_creation_sessions_isolated_by_tenant():
    ws_a = uuid.uuid4()
    ws_b = uuid.uuid4()
    user_id = uuid.uuid4()
    session_a = uuid.uuid4()
    session_b = uuid.uuid4()

    async with async_session() as session:
        await session.execute(
            text("INSERT INTO users (id, email) VALUES (:id, :email)"),
            {"id": user_id, "email": f"u{user_id}@test.com"},
        )
        await session.commit()

    try:
        for ws in (ws_a, ws_b):
            async with async_session() as session:
                await set_current_workspace(session, ws)
                await session.execute(
                    text(
                        "INSERT INTO workspaces (id, name, slug, type, owner_user_id) "
                        "VALUES (:id, :name, :slug, 'personal', :owner)"
                    ),
                    {"id": ws, "name": str(ws), "slug": f"s-{ws}", "owner": user_id},
                )
                await session.commit()

        async with async_session() as session:
            await set_current_workspace(session, ws_a)
            await session.execute(
                text(
                    "INSERT INTO creation_sessions (id, workspace_id, user_id, status) "
                    "VALUES (:id, :ws, :user, 'open')"
                ),
                {"id": session_a, "ws": ws_a, "user": user_id},
            )
            await session.commit()

        async with async_session() as session:
            await set_current_workspace(session, ws_b)
            await session.execute(
                text(
                    "INSERT INTO creation_sessions (id, workspace_id, user_id, status) "
                    "VALUES (:id, :ws, :user, 'open')"
                ),
                {"id": session_b, "ws": ws_b, "user": user_id},
            )
            await session.commit()

        async with async_session() as session:
            await set_current_workspace(session, ws_a)
            rows = (await session.execute(text("SELECT id FROM creation_sessions WHERE id IN (:a, :b)"), {"a": session_a, "b": session_b})).fetchall()
            ids = {r[0] for r in rows}
            assert session_a in ids
            assert session_b not in ids

        async with async_session() as session:
            await set_current_workspace(session, ws_b)
            rows = (await session.execute(text("SELECT id FROM creation_sessions WHERE id IN (:a, :b)"), {"a": session_a, "b": session_b})).fetchall()
            ids = {r[0] for r in rows}
            assert session_b in ids
            assert session_a not in ids
    finally:
        for ws, sid in ((ws_a, session_a), (ws_b, session_b)):
            async with async_session() as session:
                await set_current_workspace(session, ws)
                await session.execute(text("DELETE FROM creation_sessions WHERE id = :id"), {"id": sid})
                await session.commit()
        for ws in (ws_a, ws_b):
            async with async_session() as session:
                await set_current_workspace(session, ws)
                await session.execute(text("DELETE FROM workspaces WHERE id = :id"), {"id": ws})
                await session.commit()
        async with async_session() as session:
            await session.execute(text("DELETE FROM users WHERE id = :id"), {"id": user_id})
            await session.commit()
