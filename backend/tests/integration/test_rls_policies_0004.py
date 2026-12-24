"""Tests de integracion para las RLS policies de la migracion 0004 (T-007)."""

import os

import pytest
from sqlalchemy import text

from app.db.session import engine

DB_URL = os.environ.get("DATABASE_URL", "")
IS_PG = "postgres" in DB_URL.lower()

pytestmark = pytest.mark.skipif(not IS_PG, reason="RLS solo disponible en PostgreSQL")

TENANT_TABLES = [
    "workspaces",
    "workspace_members",
    "creation_sessions",
    "session_temp_files",
    "creation_inputs",
    "generation_jobs",
    "generation_results",
    "saved_results",
    "editable_projects",
    "publication_intents",
    "library_assets",
]


@pytest.mark.asyncio
async def test_rls_policies_created_for_all_tenant_tables():
    async with engine.connect() as conn:
        result = await conn.execute(
            text("SELECT tablename FROM pg_policies WHERE policyname = 'tenant_isolation'")
        )
        policy_tables = {row[0] for row in result}
        assert set(TENANT_TABLES).issubset(policy_tables), (
            f"Tablas sin policy: {set(TENANT_TABLES) - policy_tables}"
        )


@pytest.mark.asyncio
async def test_rls_enabled_and_forced_for_all_tenant_tables():
    async with engine.connect() as conn:
        result = await conn.execute(
            text(
                "SELECT relname, relrowsecurity, relforcerowsecurity "
                "FROM pg_class WHERE relname = ANY(:names)"
            ),
            {"names": TENANT_TABLES},
        )
        rows = {row[0]: (row[1], row[2]) for row in result}
        for table in TENANT_TABLES:
            assert table in rows, f"Tabla no encontrada: {table}"
            enabled, forced = rows[table]
            assert enabled is True, f"RLS no habilitado en {table}"
            assert forced is True, f"FORCE RLS no activo en {table}"