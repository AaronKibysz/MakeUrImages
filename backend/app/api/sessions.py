"""Endpoints de sesion de creacion (T-013): iniciar, obtener y cerrar.

Decision (pendiente de confirmacion del usuario): GET y close no contienen
workspace en la ruta. El cliente debe enviar el header ``X-Workspace-Id``;
sin el, RLS oculta la sesion y el resultado es 404.

Por ahora close NO borra archivos en R2 y ``deleted_files`` es siempre 0.
El borrado llega con T-015.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_current_user
from app.auth.permissions import require_generate
from app.auth.schemas import CurrentUser
from app.core.config import settings
from app.db.session import get_db
from app.models.creation_session import CreationSession

router = APIRouter(tags=["creation-sessions"])


class CreationSessionCreated(BaseModel):
    session_id: uuid.UUID
    expires_at: datetime


class CreationSessionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    status: str
    created_at: datetime
    closed_at: Optional[datetime] = None
    expires_at: Optional[datetime] = None


class CreationSessionClosed(BaseModel):
    session_id: uuid.UUID
    status: Literal["closed"]
    closed_at: datetime
    deleted_files: int = 0


def _current_user_uuid(user: CurrentUser) -> uuid.UUID:
    try:
        return uuid.UUID(str(user.sub))
    except (ValueError, TypeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid subject in token",
        ) from exc


def _require_workspace_context(request: Request) -> None:
    """Sin workspace fijado por el middleware (header o claim), RLS no resuelve la sesion.

    Se responde 404 explicito en vez de dejar que RLS falle con un error de BD.
    """
    if getattr(request.state, "workspace_id", None) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Creation session not found")


async def _get_owned_session(
    db: AsyncSession, session_id: uuid.UUID, user_id: uuid.UUID, *, lock: bool = False
) -> CreationSession:
    """Devuelve la sesion solo si pertenece al usuario; si no, 404."""
    stmt = select(CreationSession).where(
        CreationSession.id == session_id,
        CreationSession.user_id == user_id,
    )
    if lock:
        stmt = stmt.with_for_update()
    result = await db.execute(stmt)
    session_obj = result.scalar_one_or_none()
    if session_obj is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Creation session not found")
    return session_obj


@router.post(
    "/workspaces/{workspace_id}/creation-sessions",
    status_code=status.HTTP_201_CREATED,
    response_model=CreationSessionCreated,
)
async def create_creation_session(
    workspace_id: uuid.UUID,
    user: CurrentUser = Depends(require_generate),
    db: AsyncSession = Depends(get_db),
) -> CreationSessionCreated:
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(hours=settings.CREATION_SESSION_TTL_HOURS)
    session_obj = CreationSession(
        workspace_id=workspace_id,
        user_id=_current_user_uuid(user),
        status="open",
        created_at=now,
        expires_at=expires_at,
    )
    db.add(session_obj)
    await db.flush()
    session_id = session_obj.id
    await db.commit()
    return CreationSessionCreated(session_id=session_id, expires_at=expires_at)


@router.get(
    "/creation-sessions/{session_id}",
    response_model=CreationSessionRead,
)
async def get_creation_session(
    session_id: uuid.UUID,
    request: Request,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CreationSession:
    _require_workspace_context(request)
    return await _get_owned_session(db, session_id, _current_user_uuid(user))


@router.post(
    "/creation-sessions/{session_id}/close",
    response_model=CreationSessionClosed,
)
async def close_creation_session(
    session_id: uuid.UUID,
    request: Request,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CreationSessionClosed:
    _require_workspace_context(request)
    # Bloqueo de fila: evita que dos cierres simultaneos pasen ambos la comprobacion de estado.
    session_obj = await _get_owned_session(db, session_id, _current_user_uuid(user), lock=True)
    if session_obj.status != "open":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Creation session is not open")

    closed_at = datetime.now(timezone.utc)
    session_obj.status = "closed"
    session_obj.closed_at = closed_at
    await db.commit()
    # T-015 añadira el borrado de archivos temporales en R2; hasta entonces no se borra nada.
    return CreationSessionClosed(
        session_id=session_obj.id,
        status="closed",
        closed_at=closed_at,
        deleted_files=0,
    )
