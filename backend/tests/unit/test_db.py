"""Tests unitarios/integracion para la conexion async a BD (T-003)."""

import os

os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///./test.db")
os.environ.setdefault("JWT_SECRET", "test-secret-key-at-least-32-characters-long")

import pytest
from sqlalchemy import text

from app.db.session import engine, async_session, get_db


def test_engine_and_session_factory_exist():
    assert engine is not None
    assert async_session is not None


@pytest.mark.asyncio
async def test_select_one_passes():
    async with async_session() as session:
        result = await session.execute(text("SELECT 1"))
        value = result.scalar_one()
        assert value == 1


@pytest.mark.asyncio
async def test_get_db_yields_session():
    gen = get_db()
    session = await gen.__anext__()
    try:
        result = await session.execute(text("SELECT 1"))
        assert result.scalar_one() == 1
    finally:
        await gen.aclose()
