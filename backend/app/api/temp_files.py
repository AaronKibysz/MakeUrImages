"""Endpoints de archivos temporales de una sesion de creacion (T-014).

Prefijo de objetos en R2: ``tmp/{session_id}/`` (CA-003 del plan).
Son operaciones de sesion sin workspace en la ruta: el workspace lo resuelve el
middleware (header ``X-Workspace-Id`` o claim del token) y el owner es el usuario
de la sesion.

El borrado real de temporales al cerrar la sesion llega con T-015.
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from functools import lru_cache
from typing import List, Optional

from botocore.exceptions import ClientError
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.sessions import (
    _current_user_uuid,
    _get_owned_session,
    _require_workspace_context,
)
from app.auth.dependencies import get_current_user
from app.auth.schemas import CurrentUser
from app.core.config import settings
from app.db.session import get_db
from app.models.creation_session import CreationSession
from app.models.session_temp_file import SessionTempFile
from app.services.storage import StorageService, is_not_found_error

router = APIRouter(tags=["temp-files"])

PRESIGN_UPLOAD_EXPIRES_IN = 900
PRESIGN_DOWNLOAD_EXPIRES_IN = 3600

MAX_FILENAME_LENGTH = 512
MAX_CONTENT_TYPE_LENGTH = 255
MAX_R2_KEY_LENGTH = 1024

# Whitelist de imagenes permitidas. SVG excluido a proposito (riesgo XSS).
_EXTENSION_BY_CONTENT_TYPE = {
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
}

_R2_KEY_UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"


@lru_cache(maxsize=1)
def _build_storage_service() -> StorageService:
    return StorageService()


def get_storage_service() -> StorageService:
    """Dependencia FastAPI; los tests la sobrescriben con un cliente falso."""
    return _build_storage_service()


class PresignRequest(BaseModel):
    filename: str
    content_type: str
    size_bytes: int


class PresignResponse(BaseModel):
    upload_url: str
    r2_key: str
    expires_in: int


class ConfirmRequest(BaseModel):
    r2_key: str
    original_filename: str
    content_type: str
    size_bytes: int


class ConfirmResponse(BaseModel):
    file_id: uuid.UUID


class TempFileRead(BaseModel):
    file_id: uuid.UUID
    r2_key: str
    url: str


def _require_open_session(session_obj: CreationSession) -> None:
    if session_obj.status != "open":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Creation session is not open"
        )
    expires_at = session_obj.expires_at
    if expires_at is not None:
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at <= datetime.now(timezone.utc):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="Creation session has expired"
            )


def _validate_text_length(value: str, max_length: int, field: str) -> str:
    if not value or not value.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=f"{field} is required"
        )
    if len(value) > max_length:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=f"{field} is too long"
        )
    return value


def _validate_image_content_type(content_type: str) -> str:
    """Valida el tipo contra la whitelist y devuelve el valor normalizado."""
    if not content_type or len(content_type) > MAX_CONTENT_TYPE_LENGTH:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="content_type must be an allowed image type",
        )
    normalized = content_type.strip().lower()
    if normalized not in _EXTENSION_BY_CONTENT_TYPE:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="content_type must be an allowed image type",
        )
    return normalized


def _canonical_content_type(content_type: str) -> str:
    normalized = content_type.strip().lower()
    return "image/jpeg" if normalized in ("image/jpeg", "image/jpg") else normalized


def _validate_size(size_bytes: int) -> None:
    if size_bytes <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="size_bytes must be greater than 0",
        )


def _is_valid_r2_key(r2_key: str, session_id: uuid.UUID) -> bool:
    """Clave con forma exacta ``tmp/{session_id}/{uuid4}.{ext}`` (sin traversal)."""
    if not r2_key or len(r2_key) > MAX_R2_KEY_LENGTH:
        return False
    pattern = (
        rf"tmp/{re.escape(str(session_id))}/{_R2_KEY_UUID}\.(jpg|jpeg|png|webp|gif)"
    )
    return re.fullmatch(pattern, r2_key) is not None


async def _count_active_temp_files(db: AsyncSession, session_id: uuid.UUID) -> int:
    result = await db.execute(
        select(func.count())
        .select_from(SessionTempFile)
        .where(
            SessionTempFile.session_id == session_id,
            SessionTempFile.deleted_at.is_(None),
        )
    )
    return int(result.scalar_one())


@router.post(
    "/creation-sessions/{session_id}/temp-files/presign",
    response_model=PresignResponse,
)
async def presign_temp_file(
    session_id: uuid.UUID,
    payload: PresignRequest,
    request: Request,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    storage: StorageService = Depends(get_storage_service),
) -> PresignResponse:
    _require_workspace_context(request)
    _validate_text_length(payload.filename, MAX_FILENAME_LENGTH, "filename")
    content_type = _validate_image_content_type(payload.content_type)
    _validate_size(payload.size_bytes)
    if payload.size_bytes > settings.TEMP_FILE_MAX_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="File exceeds maximum allowed size",
        )
    # Bloqueo de la fila de sesion: serializa con close y confirm de la misma sesion.
    session_obj = await _get_owned_session(
        db, session_id, _current_user_uuid(user), lock=True
    )
    _require_open_session(session_obj)
    if await _count_active_temp_files(db, session_obj.id) >= settings.TEMP_FILES_MAX_PER_SESSION:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="Too many temp files in session",
        )

    extension = _EXTENSION_BY_CONTENT_TYPE[content_type]
    r2_key = f"tmp/{session_obj.id}/{uuid.uuid4()}{extension}"
    upload_url = await run_in_threadpool(
        storage.presign_upload,
        r2_key,
        content_type=content_type,
        expires_in=PRESIGN_UPLOAD_EXPIRES_IN,
    )
    return PresignResponse(
        upload_url=upload_url, r2_key=r2_key, expires_in=PRESIGN_UPLOAD_EXPIRES_IN
    )


@router.post(
    "/creation-sessions/{session_id}/temp-files",
    response_model=ConfirmResponse,
    status_code=status.HTTP_201_CREATED,
)
async def confirm_temp_file(
    session_id: uuid.UUID,
    payload: ConfirmRequest,
    request: Request,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    storage: StorageService = Depends(get_storage_service),
) -> ConfirmResponse:
    _require_workspace_context(request)
    _validate_text_length(payload.r2_key, MAX_R2_KEY_LENGTH, "r2_key")
    _validate_text_length(
        payload.original_filename, MAX_FILENAME_LENGTH, "original_filename"
    )
    content_type = _validate_image_content_type(payload.content_type)
    _validate_size(payload.size_bytes)
    if payload.size_bytes > settings.TEMP_FILE_MAX_BYTES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File exceeds maximum allowed size",
        )

    # Bloqueo de la fila de sesion: evita duplicados concurrentes y carreras con close.
    session_obj = await _get_owned_session(
        db, session_id, _current_user_uuid(user), lock=True
    )
    _require_open_session(session_obj)
    if not _is_valid_r2_key(payload.r2_key, session_obj.id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="r2_key does not belong to this session",
        )

    existing = await db.execute(
        select(SessionTempFile.id).where(
            SessionTempFile.session_id == session_obj.id,
            SessionTempFile.r2_key == payload.r2_key,
            SessionTempFile.deleted_at.is_(None),
        )
    )
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Temp file already confirmed",
        )
    if await _count_active_temp_files(db, session_obj.id) >= settings.TEMP_FILES_MAX_PER_SESSION:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="Too many temp files in session",
        )

    head = await run_in_threadpool(storage.head_object, payload.r2_key)
    if head is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Temp file does not exist in storage",
        )
    actual_size = head.get("ContentLength")
    if actual_size is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Temp file size could not be determined",
        )
    actual_size = int(actual_size)
    if actual_size <= 0 or actual_size > settings.TEMP_FILE_MAX_BYTES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File exceeds maximum allowed size",
        )
    stored_content_type = head.get("ContentType")
    if stored_content_type:
        stored_content_type = _validate_image_content_type(str(stored_content_type))
        if _canonical_content_type(stored_content_type) != _canonical_content_type(
            content_type
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="content_type does not match the stored object",
            )

    temp_file = SessionTempFile(
        session_id=session_obj.id,
        workspace_id=session_obj.workspace_id,
        file_key=payload.r2_key,
        r2_key=payload.r2_key,
        file_name=payload.original_filename,
        original_filename=payload.original_filename,
        content_type=content_type,
        size_bytes=actual_size,
    )
    db.add(temp_file)
    await db.flush()
    file_id = temp_file.id
    await db.commit()
    return ConfirmResponse(file_id=file_id)


@router.get(
    "/creation-sessions/{session_id}/temp-files",
    response_model=List[TempFileRead],
)
async def list_temp_files(
    session_id: uuid.UUID,
    request: Request,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    storage: StorageService = Depends(get_storage_service),
) -> List[TempFileRead]:
    _require_workspace_context(request)
    session_obj = await _get_owned_session(db, session_id, _current_user_uuid(user))
    result = await db.execute(
        select(SessionTempFile)
        .where(
            SessionTempFile.session_id == session_obj.id,
            SessionTempFile.deleted_at.is_(None),
        )
        .order_by(SessionTempFile.created_at, SessionTempFile.id)
    )
    items: List[TempFileRead] = []
    for row in result.scalars().all():
        r2_key = row.r2_key or row.file_key
        url = await run_in_threadpool(
            storage.presign_download, r2_key, expires_in=PRESIGN_DOWNLOAD_EXPIRES_IN
        )
        items.append(TempFileRead(file_id=row.id, r2_key=r2_key, url=url))
    return items


@router.delete(
    "/creation-sessions/{session_id}/temp-files/{file_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_temp_file(
    session_id: uuid.UUID,
    file_id: uuid.UUID,
    request: Request,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    storage: StorageService = Depends(get_storage_service),
) -> None:
    _require_workspace_context(request)
    # Bloqueo de la fila de sesion: serializa con close y confirm.
    session_obj = await _get_owned_session(
        db, session_id, _current_user_uuid(user), lock=True
    )
    _require_open_session(session_obj)
    result = await db.execute(
        select(SessionTempFile).where(
            SessionTempFile.id == file_id,
            SessionTempFile.session_id == session_obj.id,
            SessionTempFile.deleted_at.is_(None),
        )
    )
    temp_file = result.scalar_one_or_none()
    if temp_file is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Temp file not found"
        )

    r2_key = temp_file.r2_key or temp_file.file_key
    if not _is_valid_r2_key(r2_key, session_obj.id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Stored temp file key is invalid",
        )
    try:
        await run_in_threadpool(storage.delete, r2_key)
    except ClientError as exc:
        # Si el objeto ya no esta en R2 la fila se marca igualmente como borrada.
        if not is_not_found_error(exc):
            raise
    temp_file.deleted_at = datetime.now(timezone.utc)
    await db.commit()
    return None
