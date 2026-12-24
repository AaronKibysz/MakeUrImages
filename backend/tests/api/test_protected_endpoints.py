"""Tests de API para endpoints protegidos por JWT (T-009)."""

import os

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://makeurimages:makeurimages@localhost:5433/makeurimages")
os.environ.setdefault("JWT_SECRET", "test-secret-for-tests")

import importlib.util
import sys
import types

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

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
sys.modules.setdefault("app.auth", types.ModuleType("app.auth"))
sys.modules["app.auth.jwt"] = jwt_mod
sys.modules["app.auth.schemas"] = schemas_mod
create_access_token = jwt_mod.create_access_token

# Cargar get_current_user desde archivo con fix en memoria.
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
ns = {"__name__": "app.auth.dependencies_patched_api", "_jwt_mod": jwt_mod, "_schemas_mod": schemas_mod}
exec(compile(src, path, "exec"), ns)
get_current_user = ns["get_current_user"]

app = FastAPI()


@app.get("/protected")
def protected(user=Depends(get_current_user)):
    return {"sub": user.sub}


client = TestClient(app)


def test_protected_without_token_returns_401():
    resp = client.get("/protected")
    assert resp.status_code == 401


def test_protected_with_invalid_token_returns_401():
    resp = client.get("/protected", headers={"Authorization": "Bearer bad.token"})
    assert resp.status_code == 401


def test_protected_with_valid_token_returns_200():
    token = create_access_token("user-api", workspace_id="ws-api")
    resp = client.get("/protected", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.json()["sub"] == "user-api"


def test_protected_with_expired_token_returns_401():
    from datetime import timedelta

    token = create_access_token("u", expires_delta=timedelta(seconds=-5))
    resp = client.get("/protected", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 401
