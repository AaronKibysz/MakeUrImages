"""Tests unitarios para JWT (T-009)."""

import os

os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///./test.db")
os.environ.setdefault("JWT_SECRET", "test-secret-key-at-least-32-characters-long")

import importlib.util

import pytest
from fastapi import HTTPException

# Cargar modulos desde archivo (evita app.auth.__init__ roto).
def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

import sys
jwt_mod = _load("app.auth.jwt", "app/auth/jwt.py")
sys.modules["app.auth.jwt"] = jwt_mod
schemas_mod = _load("app.auth.schemas", "app/auth/schemas.py")
sys.modules["app.auth.schemas"] = schemas_mod
sys.modules.setdefault("app.auth", type("M", (), {})())
try:
    schemas_mod.CurrentUser.model_rebuild()
except Exception:
    pass
create_access_token = jwt_mod.create_access_token
decode_token = jwt_mod.decode_token
CurrentUser = schemas_mod.CurrentUser


def _load_get_current_user():
    path = "app/auth/dependencies.py"
    lines = open(path, encoding="utf-8-sig").read().splitlines()
    fixed = []
    for ln in lines:
        if "from app.auth.jwt import decode_token" in ln:
            fixed.append("decode_token = _jwt_mod.decode_token")
        elif "from app.auth.schemas import CurrentUser" in ln:
            fixed.append("CurrentUser = _schemas_mod.CurrentUser")
        elif "from jwt import PyJWTError" in ln:
            fixed.append("from jwt import PyJWTError")
        else:
            fixed.append(ln)
    src = "\n".join(fixed)
    ns = {"__name__": "app.auth.dependencies_patched", "_jwt_mod": jwt_mod, "_schemas_mod": schemas_mod}
    exec(compile(src, path, "exec"), ns)
    return ns["get_current_user"]


try:
    get_current_user = _load_get_current_user()
except Exception as _e:  # pragma: no cover
    get_current_user = None
    _LOAD_ERROR = _e


def test_create_and_decode_token():
    token = create_access_token("user-123", workspace_id="ws-1", email="a@b.com")
    payload = decode_token(token)
    assert payload["sub"] == "user-123"
    assert payload["workspace_id"] == "ws-1"
    assert payload["email"] == "a@b.com"


def test_create_token_dict_subject():
    token = create_access_token({"sub": "u2"}, expires_minutes=5)
    payload = decode_token(token)
    assert payload["sub"] == "u2"


def test_decode_invalid_token_raises():
    with pytest.raises(Exception):
        decode_token("not.a.token")


def test_decode_expired_token_raises():
    token = create_access_token("u3", expires_delta=__import__("datetime").timedelta(seconds=-10))
    with pytest.raises(Exception):
        decode_token(token)


@pytest.mark.asyncio
async def test_get_current_user_rejects_missing_token():
    with pytest.raises(HTTPException) as exc:
        await get_current_user(None)  # type: ignore[arg-type]
    assert exc.value.status_code == 401


@pytest.mark.asyncio
async def test_get_current_user_accepts_valid_token():
    token = create_access_token("user-9", workspace_id="ws-9")
    from fastapi.security import HTTPAuthorizationCredentials

    creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
    user = await get_current_user(creds)
    assert isinstance(user, CurrentUser)
    assert user.sub == "user-9"
    assert user.workspace_id == "ws-9"
    assert user.id == "user-9"


@pytest.mark.asyncio
async def test_get_current_user_rejects_invalid_token():
    from fastapi.security import HTTPAuthorizationCredentials

    creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials="garbage.token.here")
    with pytest.raises(HTTPException) as exc:
        await get_current_user(creds)
    assert exc.value.status_code == 401


@pytest.mark.asyncio
async def test_get_current_user_rejects_expired_token():
    from datetime import timedelta

    token = create_access_token("u4", expires_delta=timedelta(seconds=-5))
    from fastapi.security import HTTPAuthorizationCredentials

    creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
    with pytest.raises(HTTPException) as exc:
        await get_current_user(creds)
    assert exc.value.status_code == 401
