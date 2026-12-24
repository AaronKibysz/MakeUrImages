"""Dependencias FastAPI para autenticacion (Bearer JWT)."""

from __future__ import annotations

from typing import Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from jwt import PyJWTError

from app.auth.jwt import decode_token
from app.auth.schemas import CurrentUser

security = HTTPBearer(auto_error=False)


def _credentials_to_token(credentials: Optional[HTTPAuthorizationCredentials]) -> Optional[str]:
    if credentials is None:
        return None
    if not credentials.credentials:
        return None
    return credentials.credentials


async def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
) -> CurrentUser:
    """Extrae y valida el usuario del token Bearer.

    Rechaza con 401 si no hay token o es invalido/expirado.
    """
    token = _credentials_to_token(credentials)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        payload = decode_token(token)
    except (PyJWTError, ValueError) as exc:
        # Capturar errores de JWT (expirado, firma invalida, malformado).
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    sub = payload.get("sub") or payload.get("user_id") or payload.get("uid")
    if not sub:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token missing subject",
            headers={"WWW-Authenticate": "Bearer"},
        )

    scopes = payload.get("scopes") or payload.get("scope") or []
    if isinstance(scopes, str):
        scopes = scopes.split()
    permissions = payload.get("permissions") or []
    if isinstance(permissions, str):
        permissions = permissions.split()

    return CurrentUser(
        sub=str(sub),
        workspace_id=payload.get("workspace_id"),
        email=payload.get("email"),
        username=payload.get("username"),
        role=payload.get("role"),
        scopes=list(scopes),
        permissions=list(permissions),
        **{
            k: v
            for k, v in payload.items()
            if k
            not in {
                "sub",
                "user_id",
                "uid",
                "workspace_id",
                "email",
                "username",
                "role",
                "scopes",
                "scope",
                "permissions",
                "exp",
                "iat",
            }
        },
    )


# Alias comunes.
get_current_active_user = get_current_user
current_user = get_current_user