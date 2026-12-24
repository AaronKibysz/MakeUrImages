"""Autorizacion por rol en el workspace (permisos: generate, approve, history).

Hipotesis (D-015, D-010): los permisos basicos son fijos y se derivan del rol
de membresia en ``workspace_members``:
  - owner: generate, approve, history
  - admin:  generate, approve, history
  - user:   generate, history (sin approve)

La membresia se consulta en BD por (workspace_id, user_id). Si no hay membresia,
se deniega el acceso (403).
"""

from __future__ import annotations

import uuid
from typing import Any, Optional, Set

# FastAPI / HTTP
try:
    from fastapi import Depends, HTTPException, Request, status
except Exception:  # pragma: no cover
    Depends = None  # type: ignore[assignment]
    HTTPException = Exception  # type: ignore[assignment]
    Request = Any  # type: ignore[assignment]
    status = None  # type: ignore[assignment]

# Auth
try:
    from app.auth.dependencies import get_current_user
except Exception:  # pragma: no cover
    get_current_user = None  # type: ignore[assignment]

try:
    from app.auth.schemas import CurrentUser
except Exception:  # pragma: no cover
    CurrentUser = None  # type: ignore[assignment]

# DB
try:
    from app.db.session import get_db
except Exception:  # pragma: no cover
    get_db = None  # type: ignore[assignment]


# Mapeo de roles a permisos (hipotesis).
ROLE_PERMISSIONS: dict[str, Set[str]] = {
    "owner": {"generate", "approve", "history"},
    "admin": {"generate", "approve", "history"},
    "user": {"generate", "history"},
}

PERMISSIONS: Set[str] = {"generate", "approve", "history"}


def role_has_permission(role: Optional[str], permission: str) -> bool:
    """Devuelve True si ``role`` tiene ``permission`` (hipotesis)."""
    if role is None:
        return False
    return permission in ROLE_PERMISSIONS.get(str(role), set())


def _to_uuid(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, uuid.UUID):
        return value
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError, AttributeError):
        return value


def _resolve_workspace_id(
    request: Any = None,
    user: Any = None,
    explicit: Any = None,
) -> Optional[Any]:
    """Resuelve el workspace_id desde argumento, request o usuario."""
    if explicit is not None:
        return explicit

    if request is not None:
        try:
            path_params = getattr(request, "path_params", {}) or {}
        except Exception:
            path_params = {}
        for key in ("workspace_id", "ws_id", "workspace", "ws", "org_id"):
            val = path_params.get(key) if isinstance(path_params, dict) else None
            if val is not None:
                return val
        try:
            qp = request.query_params
            for key in ("workspace_id", "ws_id", "workspace"):
                val = qp.get(key) if hasattr(qp, "get") else None
                if val is not None:
                    return val
        except Exception:
            pass
        # Algunos frameworks guardan en request.state
        try:
            val = getattr(request.state, "workspace_id", None)
            if val is not None:
                return val
        except Exception:
            pass

    if user is not None:
        # Atributo directo
        for attr in ("workspace_id", "ws_id", "workspace"):
            try:
                val = getattr(user, attr, None)
            except Exception:
                val = None
            if val is not None:
                return val
        # Acceso tipo dict
        if hasattr(user, "get"):
            try:
                val = user.get("workspace_id")
                if val is not None:
                    return val
            except Exception:
                pass
        if hasattr(user, "__getitem__"):
            try:
                val = user["workspace_id"]
                if val is not None:
                    return val
            except Exception:
                pass
    return None


def _user_id(user: Any) -> Any:
    if user is None:
        return None
    for attr in ("sub", "user_id", "id", "uid"):
        try:
            val = getattr(user, attr, None)
        except Exception:
            val = None
        if val is not None:
            return val
    if hasattr(user, "get"):
        for key in ("sub", "user_id", "id", "uid"):
            try:
                val = user.get(key)
                if val is not None:
                    return val
            except Exception:
                pass
    if hasattr(user, "__getitem__"):
        for key in ("sub", "user_id", "id", "uid"):
            try:
                val = user[key]
                if val is not None:
                    return val
            except Exception:
                pass
    return user


async def get_workspace_member(db: Any, workspace_id: Any, user_id: Any) -> Any:
    """Consulta la membresia en BD. Devuelve el objeto o None.

    Se puede monkeypatch en tests.
    """
    if db is None or workspace_id is None or user_id is None:
        return None

    # Soporte para db con metodo execute async o sync.
    try:
        from app.models.workspace_member import WorkspaceMember
    except Exception:
        WorkspaceMember = None  # type: ignore[assignment]

    if WorkspaceMember is None:
        # Intentar query generica por nombre de tabla no disponible; devolver None.
        return None

    try:
        from sqlalchemy import select

        ws_uuid = _to_uuid(workspace_id)
        user_uuid = _to_uuid(user_id)
        stmt = select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == ws_uuid,
            WorkspaceMember.user_id == user_uuid,
        )
        result = db.execute(stmt)
        if hasattr(result, "__await__"):
            result = await result
        if hasattr(result, "scalar_one_or_none"):
            return result.scalar_one_or_none()
        if hasattr(result, "scalars"):
            return result.scalars().first()
        return None
    except Exception as exc:
        import logging

        logging.getLogger(__name__).warning("get_workspace_member failed: %s", exc)
        return None


# Aliases para compatibilidad con tests/monkeypatch.
fetch_membership = get_workspace_member
get_membership = get_workspace_member
load_membership = get_workspace_member


def _member_permissions(member: Any) -> Set[str]:
    perms = getattr(member, "permissions", None) if member is not None else None
    result: Set[str] = set()
    if isinstance(perms, (list, tuple, set)):
        result |= {str(p) for p in perms}
    elif isinstance(perms, dict):
        result |= {str(k) for k, v in perms.items() if v}
    elif isinstance(perms, str):
        result |= {p for p in perms.split() if p}
    return result


async def check_permission(
    user: Any,
    permission: str,
    *,
    workspace_id: Any = None,
    db: Any = None,
    request: Any = None,
    raise_on_fail: bool = True,
) -> bool:
    """Verifica permiso. Lanza HTTPException 403 si no tiene."""
    ws_id = _resolve_workspace_id(request, user, workspace_id)
    uid = _user_id(user)

    # Membresia en BD (si hay db).
    member = None
    if db is not None and ws_id is not None and uid is not None:
        member = await get_workspace_member(db, ws_id, uid)

    # Si hay db y ws, la membresia es obligatoria (autoridad).
    if db is not None and ws_id is not None and member is None:
        if raise_on_fail:
            _raise_403(permission)
        return False

    # Sin db pero con ws resuelto: no se puede validar membresia -> fail-closed.
    if db is None and ws_id is not None:
        if raise_on_fail:
            _raise_403(permission)
        return False

    role = None
    extra_perms: Set[str] = set()
    if member is not None:
        role = getattr(member, "role", None)
        extra_perms |= _member_permissions(member)
    else:
        role = getattr(user, "role", None) if user is not None else None
        # token-level
        for attr in ("permissions", "scopes"):
            val = getattr(user, attr, None) if user is not None else None
            if isinstance(val, str):
                val = val.split()
            if isinstance(val, (list, tuple, set)):
                extra_perms |= {str(x) for x in val}

    allowed = role_has_permission(role, permission) or (permission in extra_perms)
    # role_has_permission ya cubre role; union explicita.
    allowed = allowed or (permission in (ROLE_PERMISSIONS.get(str(role), set()) if role is not None else set()))
    if permission in extra_perms:
        allowed = True

    if not allowed:
        if raise_on_fail:
            _raise_403(permission)
        return False
    return True


def _raise_403(permission: str) -> None:
    if HTTPException is not None and status is not None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Permission denied: {permission}",
        )
    raise PermissionError(f"Permission denied: {permission}")


class _PermissionDependency:
    """Dependencia FastAPI (y callable flexible) para un permiso."""

    def __init__(self, permission: str):
        self.permission = permission

    def _normalize(self, request, user, db, workspace_id, current_user, session, db_session):
        # Ignorar objetos Depends sin resolver (llamadas directas).
        if _is_depends(user):
            user = None
        if _is_depends(db):
            db = None
        if _is_depends(current_user):
            current_user = None
        if _is_depends(session):
            session = None
        if _is_depends(db_session):
            db_session = None

        if user is None:
            user = current_user
        if db is None:
            db = session if session is not None else db_session

        # Si el primer posicional no es un Request, tratarlo como usuario.
        if request is not None and not _is_request(request) and user is None:
            user = request
            request = None

        return request, user, db, workspace_id

    async def __call__(
        self,
        request: Request = None,
        user: Any = Depends(get_current_user) if get_current_user is not None else None,
        db: Any = Depends(get_db) if get_db is not None else None,
        workspace_id: Any = None,
        current_user: Any = None,
        session: Any = None,
        db_session: Any = None,
        credentials: Any = None,
    ) -> Any:
        request, user, db, workspace_id = self._normalize(
            request, user, db, workspace_id, current_user, session, db_session
        )

        # Soporte para credenciales directas.
        if user is None and credentials is not None and get_current_user is not None:
            try:
                res = get_current_user(credentials)
                if hasattr(res, "__await__"):
                    user = await res
                else:
                    user = res
            except Exception:
                user = None

        await check_permission(user, self.permission, request=request, db=db, workspace_id=workspace_id)
        return user

    def __repr__(self) -> str:  # pragma: no cover
        return f"require_{self.permission}"


def _is_request(obj: Any) -> bool:
    return obj is not None and (
        hasattr(obj, "path_params")
        or hasattr(obj, "query_params")
        or hasattr(obj, "method")
    )


def _is_depends(obj: Any) -> bool:
    return obj is not None and type(obj).__name__ == "Depends"


def require_permission(permission: str) -> _PermissionDependency:
    """Factory de dependencia FastAPI.

    Uso:
        @app.get("/x")
        async def x(user=Depends(require_permission("generate"))): ...
    """
    return _PermissionDependency(permission)


# Dependencias listas para usar.
require_generate = require_permission("generate")
require_approve = require_permission("approve")
require_history = require_permission("history")


__all__ = [
    "ROLE_PERMISSIONS",
    "PERMISSIONS",
    "role_has_permission",
    "get_workspace_member",
    "fetch_membership",
    "get_membership",
    "load_membership",
    "check_permission",
    "require_permission",
    "require_generate",
    "require_approve",
    "require_history",
]
