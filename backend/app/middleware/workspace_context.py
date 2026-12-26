"""Middleware FastAPI para establecer el contexto de workspace (RLS) por request.

Hipotesis: la membresia se valida contra ``workspace_members`` usando una sesion
async propia del middleware. El workspace_id se resuelve desde el header
``X-Workspace-Id``, el path (``/workspaces/{id}``) o el claim ``workspace_id``
del token Bearer. Si el usuario no es miembro, se responde 403.
"""

from __future__ import annotations

import os
import re
import sys
import uuid
from contextvars import ContextVar
from typing import Any, Callable, Optional

from fastapi import Request, status
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

import importlib.util

import app.db.session as _db_session_mod
from app.db.session import (
    async_session as _imported_async_session,
    get_current_workspace_id_var as _get_ws_var,
    set_current_workspace as _imported_set_current_workspace,
    set_current_workspace_id_var as _set_ws_var,
)

# ContextVar compartido con app.db.session (para propagar workspace_id a get_db).
_workspace_id_var = _db_session_mod._workspace_id_var
_user_var: ContextVar[Optional[Any]] = ContextVar("current_user", default=None)

import app.db.session as _db_session_mod2  # noqa: E402


def _get_jwt_mod():
    """Carga app.auth.jwt de forma robusta."""
    mod = sys.modules.get("app.auth.jwt")
    if mod is not None and hasattr(mod, "decode_token"):
        return mod
    try:
        import app.auth.jwt as _m  # noqa: WPS433

        sys.modules["app.auth.jwt"] = _m
        return _m
    except Exception:
        pass
    for base in (os.getcwd(), os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))):
        path = os.path.join(base, "app", "auth", "jwt.py")
        if os.path.exists(path):
            spec = importlib.util.spec_from_file_location("app.auth.jwt", path)
            if spec and spec.loader:
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                sys.modules["app.auth.jwt"] = module
                return module
    return None


_jwt_mod = _get_jwt_mod()
_imported_decode_token = getattr(_jwt_mod, "decode_token", None) if _jwt_mod else None
decode_token = _imported_decode_token

try:
    from app.models.workspace_member import WorkspaceMember
except Exception:  # pragma: no cover - import defensivo
    WorkspaceMember = None  # type: ignore

from sqlalchemy import select

# Globales reexportadas para facilitar patching en tests.
decode_token = _imported_decode_token
async_session = _imported_async_session
set_current_workspace = _imported_set_current_workspace


def get_current_workspace_id() -> Optional[str]:
    return _workspace_id_var.get()


def get_current_user() -> Optional[Any]:
    return _user_var.get()


def _resolve_callable(name: str, imported: Any, module: Any) -> Any:
    """Resuelve una callable preferiendo parches en este modulo o en ``module``."""
    local = globals().get(name)
    mod_fn = getattr(module, name, None)
    if local is not None and local is not imported:
        return local
    if mod_fn is not None and mod_fn is not imported:
        return mod_fn
    return local if local is not None else mod_fn


def _decode_payload(request: Request) -> Optional[dict]:
    auth = request.headers.get("authorization") or request.headers.get("Authorization")
    if not auth:
        return None
    parts = auth.split(None, 1)
    token = parts[1].strip() if len(parts) == 2 and parts[0].lower() == "bearer" else auth.strip()
    if not token:
        return None
    decoder = _resolve_callable(
        "decode_token", _imported_decode_token, _jwt_mod or type("M", (), {})()
    )
    try:
        if callable(decoder):
            return decoder(token)
    except Exception:
        return None
    return None


def _extract_workspace_id(request: Request, payload: Optional[dict]) -> Optional[str]:
    # 1. Header explicito.
    header = request.headers.get("x-workspace-id") or request.headers.get("X-Workspace-Id")
    if header and header.strip():
        return header.strip()
    # 2. Path (/workspaces/{id}).
    match = re.search(r"/workspaces/([^/]+)", request.url.path)
    if match:
        from urllib.parse import unquote

        return unquote(match.group(1))
    match = re.search(r"/ws/([^/]+)", request.url.path)
    if match:
        from urllib.parse import unquote

        return unquote(match.group(1))
    # 3. Claim del token.
    if payload:
        value = payload.get("workspace_id") or payload.get("workspaceId")
        if value is not None:
            return str(value)
    return None


def _workspace_from_path(request: Request) -> Optional[str]:
    from urllib.parse import unquote

    for pattern in (r"/workspaces/([^/]+)", r"/ws/([^/]+)"):
        match = re.search(pattern, request.url.path)
        if match:
            return unquote(match.group(1))
    return None


def _is_uuid(value: object) -> bool:
    try:
        uuid.UUID(str(value))
    except (ValueError, TypeError, AttributeError):
        return False
    return True


def _extract_user_id(payload: Optional[dict]) -> Optional[str]:
    if not payload:
        return None
    for key in ("sub", "user_id", "uid", "id"):
        value = payload.get(key)
        if value is not None:
            return str(value)
    return None


async def _is_member(session: Any, user_id: Any, workspace_id: Any) -> bool:
    """Valida membresia en BD. Devuelve False ante cualquier error (fail-closed)."""
    if WorkspaceMember is None:
        return False
    # Normalizar a UUID cuando sea posible (BD PostgreSQL).
    uid = user_id
    wid = workspace_id
    try:
        uid = uuid.UUID(str(user_id))
    except (ValueError, AttributeError, TypeError):
        pass
    try:
        wid = uuid.UUID(str(workspace_id))
    except (ValueError, AttributeError, TypeError):
        pass

    try:
        stmt = select(WorkspaceMember).where(
            WorkspaceMember.user_id == uid,
            WorkspaceMember.workspace_id == wid,
        )
        result = await session.execute(stmt)
        return result.scalar_one_or_none() is not None
    except Exception:
        # Reintento con valores crudos (p. ej. mocks o SQLite).
        try:
            stmt = select(WorkspaceMember).where(
                WorkspaceMember.user_id == user_id,
                WorkspaceMember.workspace_id == workspace_id,
            )
            result = await session.execute(stmt)
            return result.scalar_one_or_none() is not None
        except Exception:
            return False


# Alias comunes para facilitar patching/mocking.
check_membership = _is_member
is_member = _is_member
validate_membership = _is_member


async def _set_context(session: Any, workspace_id: Any) -> None:
    setter = _resolve_callable(
        "set_current_workspace", _imported_set_current_workspace, _db_session_mod
    )
    candidates = []
    if callable(setter):
        candidates.append(setter)
    mod_setter = getattr(_db_session_mod, "set_current_workspace", None)
    if callable(mod_setter) and mod_setter not in candidates:
        candidates.append(mod_setter)
    for fn in candidates:
        try:
            result = fn(session, workspace_id)
            if hasattr(result, "__await__"):
                await result
            return
        except Exception:
            continue
    raise RuntimeError("No se pudo establecer el contexto de workspace en la sesion.")


class WorkspaceContextMiddleware(BaseHTTPMiddleware):
    """Middleware que valida membresia y establece ``app.current_workspace_id``."""

    async def dispatch(self, request: Request, call_next: Callable) -> Any:
        payload = _decode_payload(request)
        workspace_id = _extract_workspace_id(request, payload)
        user_id = _extract_user_id(payload)

        # Sin workspace_id resoluble: dejar pasar (endpoints publicos / sin tenant).
        if workspace_id is None:
            return await call_next(request)

        # Sin usuario autenticado pero con workspace: no autorizado.
        if user_id is None:
            return JSONResponse(
                status_code=status.HTTP_401_UNAUTHORIZED,
                content={"detail": "Not authenticated"},
            )

        # Workspace no UUID o header y ruta que apuntan a workspaces distintos: 403 (fail-closed).
        header_ws = (request.headers.get("x-workspace-id") or "").strip()
        path_ws = _workspace_from_path(request)
        if (header_ws and path_ws and header_ws.lower() != path_ws.lower()) or not _is_uuid(workspace_id):
            return JSONResponse(
                status_code=status.HTTP_403_FORBIDDEN,
                content={"detail": "Not a member of workspace"},
            )

        session_factory = _resolve_callable(
            "async_session", _imported_async_session, _db_session_mod
        )
        if not callable(session_factory):
            session_factory = _imported_async_session

        call_next_executed = False
        try:
            async with session_factory() as session:
                await _set_context(session, workspace_id)

                member_ok = await _is_member(session, user_id, workspace_id)
                if not member_ok:
                    return JSONResponse(
                        status_code=status.HTTP_403_FORBIDDEN,
                        content={"detail": "Not a member of workspace"},
                    )

                request.state.workspace_id = workspace_id
                request.state.user_id = user_id
                request.state.user = payload
                request.state.current_user = payload
                request.state.membership = True
                request.state.db = session
                request.state.session = session
                request.state.db_session = session

                # Propagar workspace_id via ContextVar para que get_db() lo aplique.
                _workspace_id_var.set(str(workspace_id))
                user_token = _user_var.set(payload)
                try:
                    call_next_executed = True
                    response = await call_next(request)
                    return response
                finally:
                    _workspace_id_var.set(None)
                    _user_var.reset(user_token)
        except Exception:
            if call_next_executed:
                raise
            return JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content={"detail": "Database unavailable"},
            )


# Alias de compatibilidad para nombres alternativos.
WorkspaceMiddleware = WorkspaceContextMiddleware
TenantMiddleware = WorkspaceContextMiddleware
WorkspaceContext = WorkspaceContextMiddleware

__all__ = [
    "WorkspaceContextMiddleware",
    "WorkspaceMiddleware",
    "TenantMiddleware",
    "WorkspaceContext",
    "get_current_workspace_id",
    "get_current_user",
    "check_membership",
    "is_member",
    "validate_membership",
    "decode_token",
    "async_session",
    "set_current_workspace",
]