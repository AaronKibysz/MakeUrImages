"""Tests unitarios para autorizacion por rol (T-010)."""
from __future__ import annotations

import os
import sys
import importlib.util

os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///./test.db")
os.environ.setdefault("JWT_SECRET", "test-secret-key-at-least-32-characters-long")

# Cargar modulos de forma robusta (evita app.auth.__init__ roto por test_jwt).
def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

# Asegurar que app.auth sea un paquete real.
import types
if "app.auth" not in sys.modules or not hasattr(sys.modules["app.auth"], "__path__"):
    sys.modules.setdefault("app", types.ModuleType("app"))
    sys.modules.setdefault("app.auth", types.ModuleType("app.auth"))
    # Cargar __init__ si existe
    try:
        spec = importlib.util.spec_from_file_location("app.auth", "app/auth/__init__.py")
        if spec and spec.loader:
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            sys.modules["app.auth"] = mod
    except Exception:
        pass

# Cargar permisos
perms_mod = _load("app.auth.permissions", "app/auth/permissions.py")
sys.modules["app.auth.permissions"] = perms_mod

ROLE_PERMISSIONS = perms_mod.ROLE_PERMISSIONS
check_permission = perms_mod.check_permission
get_workspace_member = perms_mod.get_workspace_member
role_has_permission = perms_mod.role_has_permission

import uuid
from unittest.mock import MagicMock

import pytest

from app.auth.permissions import (
    ROLE_PERMISSIONS as _RP,
    check_permission as _cp,
    get_workspace_member as _gwm,
    role_has_permission as _rhp,
)


class _SimpleUser:
    def __init__(self, role=None, workspace_id=None, sub=None):
        self.role = role
        self.workspace_id = workspace_id
        self.sub = sub


# --- role_has_permission ---

def test_role_has_permission_owner():
    assert _rhp("owner", "generate") is True
    assert _rhp("owner", "approve") is True
    assert _rhp("owner", "history") is True


def test_role_has_permission_admin():
    assert _rhp("admin", "generate") is True
    assert _rhp("admin", "approve") is True
    assert _rhp("admin", "history") is True


def test_role_has_permission_user():
    assert _rhp("user", "generate") is True
    assert _rhp("user", "approve") is False
    assert _rhp("user", "history") is True


def test_role_has_permission_unknown():
    assert _rhp("unknown", "generate") is False
    assert _rhp(None, "generate") is False


# --- check_permission with db=None ---

@pytest.mark.asyncio
async def test_check_permission_no_db_no_workspace():
    """Sin db y sin workspace resuelto: autoriza por rol del token."""
    user = _SimpleUser(role="admin", workspace_id=None, sub="user-1")
    result = await _cp(user, "generate", db=None, raise_on_fail=False)
    assert result is True


@pytest.mark.asyncio
async def test_check_permission_no_db_with_workspace_fail_closed():
    """Sin db pero con workspace resuelto: fail-closed (403)."""
    user = _SimpleUser(role="admin", workspace_id="ws-1", sub="user-1")
    result = await _cp(user, "generate", db=None, workspace_id="ws-1", raise_on_fail=False)
    assert result is False


# --- check_permission with mock db ---

@pytest.mark.asyncio
async def test_check_permission_with_member():
    """Con membresia en BD: autoriza segun rol."""
    member = MagicMock()
    member.role = "user"
    member.permissions = None

    db = MagicMock()

    async def _execute(stmt):
        result = MagicMock()
        result.scalar_one_or_none.return_value = member
        return result
    db.execute = _execute

    user = _SimpleUser(role="user", workspace_id="ws-1", sub="user-1")

    result = await _cp(user, "generate", db=db, workspace_id="ws-1", raise_on_fail=False)
    assert result is True


@pytest.mark.asyncio
async def test_check_permission_no_member():
    """Sin membresia en BD: deniega (403)."""
    db = MagicMock()

    async def _execute(stmt):
        result = MagicMock()
        result.scalar_one_or_none.return_value = None
        return result
    db.execute = _execute

    user = _SimpleUser(role="admin", workspace_id="ws-1", sub="user-1")

    result = await _cp(user, "approve", db=db, workspace_id="ws-1", raise_on_fail=False)
    assert result is False


@pytest.mark.asyncio
async def test_check_permission_user_cannot_approve():
    """Usuario con rol 'user' no puede aprobar."""
    member = MagicMock()
    member.role = "user"
    member.permissions = None

    db = MagicMock()

    async def _execute(stmt):
        result = MagicMock()
        result.scalar_one_or_none.return_value = member
        return result
    db.execute = _execute

    user = _SimpleUser(role="user", workspace_id="ws-1", sub="user-2")

    result = await _cp(user, "approve", db=db, workspace_id="ws-1", raise_on_fail=False)
    assert result is False


@pytest.mark.asyncio
async def test_check_permission_raises_403():
    """check_permission lanza HTTPException 403 cuando raise_on_fail=True."""
    db = MagicMock()

    async def _execute(stmt):
        result = MagicMock()
        result.scalar_one_or_none.return_value = None
        return result
    db.execute = _execute

    user = _SimpleUser(role="admin", workspace_id="ws-1", sub="user-1")

    with pytest.raises(Exception):
        await _cp(user, "generate", db=db, workspace_id="ws-1", raise_on_fail=True)