"""Tests unitarios para la conexion async a BD (T-003)."""
from __future__ import annotations

import os

os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///./test.db")
os.environ.setdefault("JWT_SECRET", "test-secret-key-at-least-32-characters-long")

import pytest
from sqlalchemy import text

from app.db import async_session, engine
from app.db.session import get_db, set_current_workspace


@pytest.mark.asyncio
async def test_engine_importable():
    """El engine se puede importar y no es None."""
    assert engine is not None


@pytest.mark.asyncio
async def test_async_session_importable():
    """La fabrica de sesiones se puede importar y no es None."""
    assert async_session is not None


@pytest.mark.asyncio
async def test_select_one():
    """Se puede ejecutar SELECT 1 con una sesion async."""
    async with async_session() as session:
        result = await session.execute(text("SELECT 1"))
        row = result.scalar()
        assert row == 1


@pytest.mark.asyncio
async def test_set_current_workspace():
    """set_current_workspace establece el config de RLS (solo PostgreSQL)."""
    db_url = os.environ.get("DATABASE_URL", "")
    if "sqlite" in db_url:
        pytest.skip("set_config es especifico de PostgreSQL.")
    async with async_session() as session:
        import uuid as _uuid

        ws_id = str(_uuid.uuid4())
        await set_current_workspace(session, ws_id)
        result = await session.execute(
            text("SELECT current_setting('app.current_workspace_id', true)")
        )
        value = result.scalar()
        assert value == ws_id


@pytest.mark.asyncio
async def test_get_db_dependency():
    """La dependencia get_db entrega una sesion usable."""
    gen = get_db()
    session = await gen.__anext__()
    assert session is not None
    try:
        result = await session.execute(text("SELECT 1"))
        assert result.scalar() == 1
    finally:
        await gen.aclose()