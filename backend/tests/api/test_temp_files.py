"""Tests de API para archivos temporales de una sesion (T-014).

Usan la BD de prueba (PostgreSQL) y un StorageService falso inyectado por
dependency override.
"""

import os
import uuid
from datetime import datetime, timezone

os.environ.setdefault(
    "DATABASE_URL", "postgresql+asyncpg://makeurimages:makeurimages@localhost:5433/makeurimages"
)
os.environ.setdefault("JWT_SECRET", "test-secret-for-tests-0123456789abcdef")

import sys

# Mismo resguardo que test_sessions.py frente a test_protected_endpoints.py.
if "app.auth" in sys.modules and not hasattr(sys.modules["app.auth"], "__path__"):
    del sys.modules["app.auth"]

import pytest
from botocore.exceptions import ClientError
from sqlalchemy import text

from app.api.temp_files import get_storage_service
from app.auth.jwt import create_access_token
from app.core.config import settings
from app.db.session import async_session, set_current_workspace
from app.main import app
from tests.api.test_sessions import (  # noqa: F401
    _client,
    _create_session,
    _ws_headers,
    tenant,
)

MAX_BYTES = settings.TEMP_FILE_MAX_BYTES
MAX_FILES = settings.TEMP_FILES_MAX_PER_SESSION


class FakeStorageService:
    """StorageService en memoria para tests de API."""

    def __init__(self):
        self.objects: dict[str, int] = {}
        self.content_types: dict[str, str] = {}
        self.missing_content_length: set[str] = set()
        self.uploads: list[dict] = []
        self.downloads: list[dict] = []
        self.delete_calls: list[str] = []
        self.delete_raises_not_found = False

    def presign_upload(self, key, content_type=None, expires_in=900, **extra):
        self.uploads.append(
            {"key": key, "content_type": content_type, "expires_in": expires_in}
        )
        return f"https://upload.example/{key}?expires={expires_in}"

    def presign_download(self, key, content_type=None, filename=None, expires_in=3600, **extra):
        self.downloads.append({"key": key, "expires_in": expires_in})
        return f"https://download.example/{key}?expires={expires_in}"

    def head_object(self, key):
        if key not in self.objects:
            return None
        head = {}
        if key not in self.missing_content_length:
            head["ContentLength"] = self.objects[key]
        if key in self.content_types:
            head["ContentType"] = self.content_types[key]
        return head

    def exists(self, key):
        return self.head_object(key) is not None

    def object_size(self, key):
        head = self.head_object(key)
        return head.get("ContentLength") if head is not None else None

    def delete(self, key):
        self.delete_calls.append(key)
        if key not in self.objects:
            if self.delete_raises_not_found:
                raise ClientError(
                    {
                        "Error": {"Code": "NoSuchKey"},
                        "ResponseMetadata": {"HTTPStatusCode": 404},
                    },
                    "DeleteObject",
                )
            return {}
        self.objects.pop(key)
        return {}


@pytest.fixture
def storage():
    fake = FakeStorageService()
    app.dependency_overrides[get_storage_service] = lambda: fake
    try:
        yield fake
    finally:
        app.dependency_overrides.pop(get_storage_service, None)


def _presign_body(**overrides):
    body = {"filename": "logo.png", "content_type": "image/png", "size_bytes": 1024}
    body.update(overrides)
    return body


def _confirm_body(r2_key, **overrides):
    body = {
        "r2_key": r2_key,
        "original_filename": "logo.png",
        "content_type": "image/png",
        "size_bytes": 1024,
    }
    body.update(overrides)
    return body


async def _insert_temp_file(
    ws_id: uuid.UUID,
    session_id: uuid.UUID,
    *,
    r2_key: str | None = None,
    deleted_at: datetime | None = None,
    size_bytes: int = 10,
) -> tuple[uuid.UUID, str]:
    file_id = uuid.uuid4()
    key = r2_key or f"tmp/{session_id}/{uuid.uuid4()}.png"
    async with async_session() as session:
        await set_current_workspace(session, ws_id)
        await session.execute(
            text(
                "INSERT INTO session_temp_files "
                "(id, session_id, workspace_id, file_key, r2_key, file_name, "
                "original_filename, content_type, size_bytes, deleted_at) "
                "VALUES (:id, :session_id, :ws_id, :key, :key, 'f.png', 'f.png', "
                "'image/png', :size, :deleted_at)"
            ),
            {
                "id": file_id,
                "session_id": session_id,
                "ws_id": ws_id,
                "key": key,
                "size": size_bytes,
                "deleted_at": deleted_at,
            },
        )
        await session.commit()
    return file_id, key


async def _fetch_temp_file_row(ws_id: uuid.UUID, file_id: uuid.UUID):
    async with async_session() as session:
        await set_current_workspace(session, ws_id)
        row = (
            await session.execute(
                text(
                    "SELECT session_id, workspace_id, file_key, r2_key, file_name, "
                    "original_filename, content_type, size_bytes, deleted_at "
                    "FROM session_temp_files WHERE id = :id"
                ),
                {"id": file_id},
            )
        ).one_or_none()
        await session.commit()
    return row


async def _count_rows(ws_id: uuid.UUID, session_id: uuid.UUID) -> int:
    async with async_session() as session:
        await set_current_workspace(session, ws_id)
        count = (
            await session.execute(
                text("SELECT count(*) FROM session_temp_files WHERE session_id = :sid"),
                {"sid": session_id},
            )
        ).scalar_one()
        await session.commit()
    return int(count)


async def _close_session(client, session_id, user_id, ws_id) -> None:
    resp = await client.post(
        f"/creation-sessions/{session_id}/close",
        json={},
        headers=_ws_headers(user_id, ws_id),
    )
    assert resp.status_code == 200, resp.text


# --------------------------------------------------------------------------- #
# Presign
# --------------------------------------------------------------------------- #
async def test_presign_without_token_returns_401(tenant, storage):
    async with _client() as client:
        session_id = await _create_session(client, tenant["ws"], tenant["member"])
        resp = await client.post(
            f"/creation-sessions/{session_id}/temp-files/presign",
            json=_presign_body(),
        )
    assert resp.status_code == 401


async def test_presign_other_users_session_returns_404(tenant, storage):
    async with _client() as client:
        session_id = await _create_session(client, tenant["ws"], tenant["member"])
        other_resp = await client.post(
            f"/creation-sessions/{session_id}/temp-files/presign",
            json=_presign_body(),
            headers=_ws_headers(tenant["owner"], tenant["ws"]),
        )
        missing_resp = await client.post(
            f"/creation-sessions/{uuid.uuid4()}/temp-files/presign",
            json=_presign_body(),
            headers=_ws_headers(tenant["member"], tenant["ws"]),
        )
    assert other_resp.status_code == 404
    assert missing_resp.status_code == 404


async def test_presign_valid_returns_upload_url_key_and_expiry(tenant, storage):
    async with _client() as client:
        session_id = await _create_session(client, tenant["ws"], tenant["member"])
        resp = await client.post(
            f"/creation-sessions/{session_id}/temp-files/presign",
            json=_presign_body(filename="logo.png", content_type="image/png", size_bytes=1024),
            headers=_ws_headers(tenant["member"], tenant["ws"]),
        )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["expires_in"] == 900
    assert body["r2_key"].startswith(f"tmp/{session_id}/")
    assert body["r2_key"].endswith(".png")
    assert body["upload_url"] == f"https://upload.example/{body['r2_key']}?expires=900"
    assert storage.uploads[0]["content_type"] == "image/png"
    assert storage.uploads[0]["expires_in"] == 900
    assert await _count_rows(tenant["ws"], uuid.UUID(session_id)) == 0


async def test_presign_size_exceeds_limit_returns_413(tenant, storage):
    async with _client() as client:
        session_id = await _create_session(client, tenant["ws"], tenant["member"])
        resp = await client.post(
            f"/creation-sessions/{session_id}/temp-files/presign",
            json=_presign_body(size_bytes=MAX_BYTES + 1),
            headers=_ws_headers(tenant["member"], tenant["ws"]),
        )
    assert resp.status_code == 413


async def test_presign_non_image_content_type_returns_400(tenant, storage):
    async with _client() as client:
        session_id = await _create_session(client, tenant["ws"], tenant["member"])
        resp = await client.post(
            f"/creation-sessions/{session_id}/temp-files/presign",
            json=_presign_body(content_type="application/pdf"),
            headers=_ws_headers(tenant["member"], tenant["ws"]),
        )
    assert resp.status_code == 400


async def test_presign_zero_size_returns_400(tenant, storage):
    async with _client() as client:
        session_id = await _create_session(client, tenant["ws"], tenant["member"])
        resp = await client.post(
            f"/creation-sessions/{session_id}/temp-files/presign",
            json=_presign_body(size_bytes=0),
            headers=_ws_headers(tenant["member"], tenant["ws"]),
        )
    assert resp.status_code == 400


async def test_presign_with_max_active_files_returns_413(tenant, storage):
    async with _client() as client:
        session_id = await _create_session(client, tenant["ws"], tenant["member"])
        for _ in range(MAX_FILES):
            await _insert_temp_file(tenant["ws"], uuid.UUID(session_id))
        resp = await client.post(
            f"/creation-sessions/{session_id}/temp-files/presign",
            json=_presign_body(),
            headers=_ws_headers(tenant["member"], tenant["ws"]),
        )
    assert resp.status_code == 413


async def test_presign_ignores_deleted_files_for_limit(tenant, storage):
    async with _client() as client:
        session_id = await _create_session(client, tenant["ws"], tenant["member"])
        deleted_at = datetime.now(timezone.utc)
        for _ in range(MAX_FILES):
            await _insert_temp_file(
                tenant["ws"], uuid.UUID(session_id), deleted_at=deleted_at
            )
        resp = await client.post(
            f"/creation-sessions/{session_id}/temp-files/presign",
            json=_presign_body(),
            headers=_ws_headers(tenant["member"], tenant["ws"]),
        )
    assert resp.status_code == 200, resp.text


async def test_presign_without_workspace_context_returns_404(tenant, storage):
    async with _client() as client:
        session_id = await _create_session(client, tenant["ws"], tenant["member"])
        resp = await client.post(
            f"/creation-sessions/{session_id}/temp-files/presign",
            json=_presign_body(),
            headers={
                "Authorization": f"Bearer {create_access_token(sub=str(tenant['member']))}"
            },
        )
    assert resp.status_code == 404


# --------------------------------------------------------------------------- #
# Confirm
# --------------------------------------------------------------------------- #
async def test_confirm_missing_object_returns_400(tenant, storage):
    async with _client() as client:
        session_id = await _create_session(client, tenant["ws"], tenant["member"])
        r2_key = f"tmp/{session_id}/{uuid.uuid4()}.png"
        resp = await client.post(
            f"/creation-sessions/{session_id}/temp-files",
            json=_confirm_body(r2_key),
            headers=_ws_headers(tenant["member"], tenant["ws"]),
        )
    assert resp.status_code == 400
    assert await _count_rows(tenant["ws"], uuid.UUID(session_id)) == 0


async def test_confirm_r2_key_from_other_session_returns_400(tenant, storage):
    async with _client() as client:
        session_id = await _create_session(client, tenant["ws"], tenant["member"])
        r2_key = f"tmp/{uuid.uuid4()}/{uuid.uuid4()}.png"
        storage.objects[r2_key] = 1024
        resp = await client.post(
            f"/creation-sessions/{session_id}/temp-files",
            json=_confirm_body(r2_key),
            headers=_ws_headers(tenant["member"], tenant["ws"]),
        )
    assert resp.status_code == 400
    assert await _count_rows(tenant["ws"], uuid.UUID(session_id)) == 0


async def test_confirm_valid_creates_row_with_workspace_id(tenant, storage):
    async with _client() as client:
        session_id = await _create_session(client, tenant["ws"], tenant["member"])
        r2_key = f"tmp/{session_id}/{uuid.uuid4()}.png"
        storage.objects[r2_key] = 2048
        resp = await client.post(
            f"/creation-sessions/{session_id}/temp-files",
            json=_confirm_body(r2_key, original_filename="foto.png", size_bytes=2048),
            headers=_ws_headers(tenant["member"], tenant["ws"]),
        )
    assert resp.status_code == 201, resp.text
    file_id = uuid.UUID(resp.json()["file_id"])
    row = await _fetch_temp_file_row(tenant["ws"], file_id)
    assert row is not None
    assert row.session_id == uuid.UUID(session_id)
    assert row.workspace_id == tenant["ws"]
    assert row.file_key == r2_key
    assert row.r2_key == r2_key
    assert row.original_filename == "foto.png"
    assert row.content_type == "image/png"
    assert row.size_bytes == 2048
    assert row.deleted_at is None


async def test_confirm_size_exceeds_limit_returns_400(tenant, storage):
    async with _client() as client:
        session_id = await _create_session(client, tenant["ws"], tenant["member"])
        declared_key = f"tmp/{session_id}/{uuid.uuid4()}.png"
        storage.objects[declared_key] = 1024
        declared_resp = await client.post(
            f"/creation-sessions/{session_id}/temp-files",
            json=_confirm_body(declared_key, size_bytes=MAX_BYTES + 1),
            headers=_ws_headers(tenant["member"], tenant["ws"]),
        )
        actual_key = f"tmp/{session_id}/{uuid.uuid4()}.png"
        storage.objects[actual_key] = MAX_BYTES + 1
        actual_resp = await client.post(
            f"/creation-sessions/{session_id}/temp-files",
            json=_confirm_body(actual_key, size_bytes=1024),
            headers=_ws_headers(tenant["member"], tenant["ws"]),
        )
    assert declared_resp.status_code == 400
    assert actual_resp.status_code == 400
    assert await _count_rows(tenant["ws"], uuid.UUID(session_id)) == 0


async def test_confirm_duplicate_active_key_returns_409(tenant, storage):
    async with _client() as client:
        session_id = await _create_session(client, tenant["ws"], tenant["member"])
        r2_key = f"tmp/{session_id}/{uuid.uuid4()}.png"
        storage.objects[r2_key] = 1024
        headers = _ws_headers(tenant["member"], tenant["ws"])
        first = await client.post(
            f"/creation-sessions/{session_id}/temp-files",
            json=_confirm_body(r2_key),
            headers=headers,
        )
        second = await client.post(
            f"/creation-sessions/{session_id}/temp-files",
            json=_confirm_body(r2_key),
            headers=headers,
        )
    assert first.status_code == 201
    assert second.status_code == 409
    assert await _count_rows(tenant["ws"], uuid.UUID(session_id)) == 1


async def test_confirm_non_image_content_type_returns_400(tenant, storage):
    async with _client() as client:
        session_id = await _create_session(client, tenant["ws"], tenant["member"])
        r2_key = f"tmp/{session_id}/{uuid.uuid4()}.png"
        storage.objects[r2_key] = 1024
        resp = await client.post(
            f"/creation-sessions/{session_id}/temp-files",
            json=_confirm_body(r2_key, content_type="application/pdf"),
            headers=_ws_headers(tenant["member"], tenant["ws"]),
        )
    assert resp.status_code == 400


# --------------------------------------------------------------------------- #
# List
# --------------------------------------------------------------------------- #
async def test_list_returns_only_active_files_with_urls(tenant, storage):
    async with _client() as client:
        session_id = await _create_session(client, tenant["ws"], tenant["member"])
        active_id, active_key = await _insert_temp_file(
            tenant["ws"], uuid.UUID(session_id), size_bytes=100
        )
        await _insert_temp_file(
            tenant["ws"],
            uuid.UUID(session_id),
            deleted_at=datetime.now(timezone.utc),
        )
        resp = await client.get(
            f"/creation-sessions/{session_id}/temp-files",
            headers=_ws_headers(tenant["member"], tenant["ws"]),
        )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert len(body) == 1
    assert body[0]["file_id"] == str(active_id)
    assert body[0]["r2_key"] == active_key
    assert body[0]["url"] == f"https://download.example/{active_key}?expires=3600"
    assert storage.downloads[-1] == {"key": active_key, "expires_in": 3600}


async def test_list_closed_session_is_allowed(tenant, storage):
    async with _client() as client:
        session_id = await _create_session(client, tenant["ws"], tenant["member"])
        file_id, _ = await _insert_temp_file(tenant["ws"], uuid.UUID(session_id))
        await _close_session(client, session_id, tenant["member"], tenant["ws"])
        resp = await client.get(
            f"/creation-sessions/{session_id}/temp-files",
            headers=_ws_headers(tenant["member"], tenant["ws"]),
        )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert [item["file_id"] for item in body] == [str(file_id)]


async def test_list_other_users_session_returns_404(tenant, storage):
    async with _client() as client:
        session_id = await _create_session(client, tenant["ws"], tenant["member"])
        resp = await client.get(
            f"/creation-sessions/{session_id}/temp-files",
            headers=_ws_headers(tenant["owner"], tenant["ws"]),
        )
    assert resp.status_code == 404


async def test_list_without_workspace_context_returns_404(tenant, storage):
    async with _client() as client:
        session_id = await _create_session(client, tenant["ws"], tenant["member"])
        resp = await client.get(
            f"/creation-sessions/{session_id}/temp-files",
            headers={
                "Authorization": f"Bearer {create_access_token(sub=str(tenant['member']))}"
            },
        )
    assert resp.status_code == 404


# --------------------------------------------------------------------------- #
# Delete
# --------------------------------------------------------------------------- #
async def test_delete_marks_deleted_at_and_calls_storage(tenant, storage):
    async with _client() as client:
        session_id = await _create_session(client, tenant["ws"], tenant["member"])
        file_id, key = await _insert_temp_file(tenant["ws"], uuid.UUID(session_id))
        storage.objects[key] = 10
        resp = await client.delete(
            f"/creation-sessions/{session_id}/temp-files/{file_id}",
            headers=_ws_headers(tenant["member"], tenant["ws"]),
        )
    assert resp.status_code == 204
    assert storage.delete_calls == [key]
    row = await _fetch_temp_file_row(tenant["ws"], file_id)
    assert row is not None
    assert row.deleted_at is not None


async def test_delete_twice_returns_404(tenant, storage):
    async with _client() as client:
        session_id = await _create_session(client, tenant["ws"], tenant["member"])
        file_id, key = await _insert_temp_file(tenant["ws"], uuid.UUID(session_id))
        storage.objects[key] = 10
        headers = _ws_headers(tenant["member"], tenant["ws"])
        first = await client.delete(
            f"/creation-sessions/{session_id}/temp-files/{file_id}", headers=headers
        )
        second = await client.delete(
            f"/creation-sessions/{session_id}/temp-files/{file_id}", headers=headers
        )
    assert first.status_code == 204
    assert second.status_code == 404
    assert storage.delete_calls == [key]


async def test_delete_file_from_other_users_session_returns_404(tenant, storage):
    async with _client() as client:
        session_id = await _create_session(client, tenant["ws"], tenant["member"])
        file_id, key = await _insert_temp_file(tenant["ws"], uuid.UUID(session_id))
        storage.objects[key] = 10
        resp = await client.delete(
            f"/creation-sessions/{session_id}/temp-files/{file_id}",
            headers=_ws_headers(tenant["owner"], tenant["ws"]),
        )
    assert resp.status_code == 404
    assert storage.delete_calls == []
    row = await _fetch_temp_file_row(tenant["ws"], file_id)
    assert row.deleted_at is None


async def test_delete_file_from_other_session_of_same_owner_returns_404(tenant, storage):
    async with _client() as client:
        first_session = await _create_session(client, tenant["ws"], tenant["member"])
        second_session = await _create_session(client, tenant["ws"], tenant["member"])
        file_id, key = await _insert_temp_file(tenant["ws"], uuid.UUID(first_session))
        storage.objects[key] = 10
        resp = await client.delete(
            f"/creation-sessions/{second_session}/temp-files/{file_id}",
            headers=_ws_headers(tenant["member"], tenant["ws"]),
        )
    assert resp.status_code == 404
    assert storage.delete_calls == []
    row = await _fetch_temp_file_row(tenant["ws"], file_id)
    assert row.deleted_at is None


async def test_delete_when_object_missing_in_r2_still_marks_deleted(tenant, storage):
    storage.delete_raises_not_found = True
    async with _client() as client:
        session_id = await _create_session(client, tenant["ws"], tenant["member"])
        file_id, key = await _insert_temp_file(tenant["ws"], uuid.UUID(session_id))
        resp = await client.delete(
            f"/creation-sessions/{session_id}/temp-files/{file_id}",
            headers=_ws_headers(tenant["member"], tenant["ws"]),
        )
    assert resp.status_code == 204
    assert storage.delete_calls == [key]
    row = await _fetch_temp_file_row(tenant["ws"], file_id)
    assert row is not None
    assert row.deleted_at is not None


# --------------------------------------------------------------------------- #
# Sesion cerrada / abandonada
# --------------------------------------------------------------------------- #
async def test_operations_on_closed_session_return_409(tenant, storage):
    async with _client() as client:
        session_id = await _create_session(client, tenant["ws"], tenant["member"])
        file_id, key = await _insert_temp_file(tenant["ws"], uuid.UUID(session_id))
        storage.objects[key] = 10
        await _close_session(client, session_id, tenant["member"], tenant["ws"])
        headers = _ws_headers(tenant["member"], tenant["ws"])

        presign_resp = await client.post(
            f"/creation-sessions/{session_id}/temp-files/presign",
            json=_presign_body(),
            headers=headers,
        )
        confirm_resp = await client.post(
            f"/creation-sessions/{session_id}/temp-files",
            json=_confirm_body(key),
            headers=headers,
        )
        delete_resp = await client.delete(
            f"/creation-sessions/{session_id}/temp-files/{file_id}",
            headers=headers,
        )
    assert presign_resp.status_code == 409
    assert confirm_resp.status_code == 409
    assert delete_resp.status_code == 409
    assert storage.delete_calls == []
    row = await _fetch_temp_file_row(tenant["ws"], file_id)
    assert row.deleted_at is None


async def test_operations_on_abandoned_session_return_409(tenant, storage):
    async with _client() as client:
        session_id = await _create_session(client, tenant["ws"], tenant["member"])
        async with async_session() as db:
            await set_current_workspace(db, tenant["ws"])
            await db.execute(
                text("UPDATE creation_sessions SET status = 'abandoned' WHERE id = :id"),
                {"id": uuid.UUID(session_id)},
            )
            await db.commit()
        resp = await client.post(
            f"/creation-sessions/{session_id}/temp-files/presign",
            json=_presign_body(),
            headers=_ws_headers(tenant["member"], tenant["ws"]),
        )
    assert resp.status_code == 409


# --------------------------------------------------------------------------- #
# Regresiones de revision (T-014)
# --------------------------------------------------------------------------- #
async def test_presign_svg_content_type_returns_400(tenant, storage):
    async with _client() as client:
        session_id = await _create_session(client, tenant["ws"], tenant["member"])
        resp = await client.post(
            f"/creation-sessions/{session_id}/temp-files/presign",
            json=_presign_body(content_type="image/svg+xml"),
            headers=_ws_headers(tenant["member"], tenant["ws"]),
        )
    assert resp.status_code == 400


async def test_confirm_traversal_r2_key_returns_400(tenant, storage):
    async with _client() as client:
        session_id = await _create_session(client, tenant["ws"], tenant["member"])
        bad_key = f"tmp/{session_id}/../{uuid.uuid4()}.png"
        storage.objects[bad_key] = 1024
        resp = await client.post(
            f"/creation-sessions/{session_id}/temp-files",
            json=_confirm_body(bad_key),
            headers=_ws_headers(tenant["member"], tenant["ws"]),
        )
    assert resp.status_code == 400
    assert await _count_rows(tenant["ws"], uuid.UUID(session_id)) == 0


async def test_confirm_limit_active_files_returns_413(tenant, storage):
    async with _client() as client:
        session_id = await _create_session(client, tenant["ws"], tenant["member"])
        for _ in range(MAX_FILES):
            await _insert_temp_file(tenant["ws"], uuid.UUID(session_id))
        key = f"tmp/{session_id}/{uuid.uuid4()}.png"
        storage.objects[key] = 1024
        resp = await client.post(
            f"/creation-sessions/{session_id}/temp-files",
            json=_confirm_body(key),
            headers=_ws_headers(tenant["member"], tenant["ws"]),
        )
    assert resp.status_code == 413
    assert await _count_rows(tenant["ws"], uuid.UUID(session_id)) == MAX_FILES


async def test_confirm_stores_actual_object_size(tenant, storage):
    async with _client() as client:
        session_id = await _create_session(client, tenant["ws"], tenant["member"])
        key = f"tmp/{session_id}/{uuid.uuid4()}.png"
        storage.objects[key] = 2048
        resp = await client.post(
            f"/creation-sessions/{session_id}/temp-files",
            json=_confirm_body(key, size_bytes=1024),
            headers=_ws_headers(tenant["member"], tenant["ws"]),
        )
    assert resp.status_code == 201, resp.text
    row = await _fetch_temp_file_row(tenant["ws"], uuid.UUID(resp.json()["file_id"]))
    assert row is not None
    assert row.size_bytes == 2048


async def test_operations_on_expired_session_return_409(tenant, storage):
    async with _client() as client:
        session_id = await _create_session(client, tenant["ws"], tenant["member"])
        async with async_session() as db:
            await set_current_workspace(db, tenant["ws"])
            await db.execute(
                text(
                    "UPDATE creation_sessions "
                    "SET expires_at = now() - interval '1 hour' WHERE id = :id"
                ),
                {"id": uuid.UUID(session_id)},
            )
            await db.commit()
        resp = await client.post(
            f"/creation-sessions/{session_id}/temp-files/presign",
            json=_presign_body(),
            headers=_ws_headers(tenant["member"], tenant["ws"]),
        )
    assert resp.status_code == 409


async def test_overlong_fields_return_400(tenant, storage):
    async with _client() as client:
        session_id = await _create_session(client, tenant["ws"], tenant["member"])
        headers = _ws_headers(tenant["member"], tenant["ws"])
        long_presign = await client.post(
            f"/creation-sessions/{session_id}/temp-files/presign",
            json=_presign_body(filename="a" * 600),
            headers=headers,
        )
        key = f"tmp/{session_id}/{uuid.uuid4()}.png"
        storage.objects[key] = 1024
        long_confirm = await client.post(
            f"/creation-sessions/{session_id}/temp-files",
            json=_confirm_body(key, original_filename="a" * 600),
            headers=headers,
        )
        long_content_type = await client.post(
            f"/creation-sessions/{session_id}/temp-files",
            json=_confirm_body(key, content_type="image/" + "a" * 300),
            headers=headers,
        )
    assert long_presign.status_code == 400
    assert long_confirm.status_code == 400
    assert long_content_type.status_code == 400


async def test_confirm_content_type_mismatch_with_stored_object_returns_400(tenant, storage):
    async with _client() as client:
        session_id = await _create_session(client, tenant["ws"], tenant["member"])
        key = f"tmp/{session_id}/{uuid.uuid4()}.png"
        storage.objects[key] = 1024
        storage.content_types[key] = "image/gif"
        resp = await client.post(
            f"/creation-sessions/{session_id}/temp-files",
            json=_confirm_body(key, content_type="image/png"),
            headers=_ws_headers(tenant["member"], tenant["ws"]),
        )
    assert resp.status_code == 400
    assert await _count_rows(tenant["ws"], uuid.UUID(session_id)) == 0


async def test_confirm_allows_jpeg_alias_match(tenant, storage):
    async with _client() as client:
        session_id = await _create_session(client, tenant["ws"], tenant["member"])
        key = f"tmp/{session_id}/{uuid.uuid4()}.jpg"
        storage.objects[key] = 1024
        storage.content_types[key] = "image/jpeg"
        resp = await client.post(
            f"/creation-sessions/{session_id}/temp-files",
            json=_confirm_body(key, content_type="image/jpg"),
            headers=_ws_headers(tenant["member"], tenant["ws"]),
        )
    assert resp.status_code == 201, resp.text


async def test_confirm_missing_content_length_returns_400(tenant, storage):
    async with _client() as client:
        session_id = await _create_session(client, tenant["ws"], tenant["member"])
        key = f"tmp/{session_id}/{uuid.uuid4()}.png"
        storage.objects[key] = 1024
        storage.missing_content_length.add(key)
        resp = await client.post(
            f"/creation-sessions/{session_id}/temp-files",
            json=_confirm_body(key),
            headers=_ws_headers(tenant["member"], tenant["ws"]),
        )
    assert resp.status_code == 400
    assert await _count_rows(tenant["ws"], uuid.UUID(session_id)) == 0


async def test_delete_invalid_stored_key_does_not_call_storage(tenant, storage):
    async with _client() as client:
        session_id = await _create_session(client, tenant["ws"], tenant["member"])
        bad_key = f"tmp/{session_id}/evil.txt"
        file_id, _ = await _insert_temp_file(
            tenant["ws"], uuid.UUID(session_id), r2_key=bad_key
        )
        resp = await client.delete(
            f"/creation-sessions/{session_id}/temp-files/{file_id}",
            headers=_ws_headers(tenant["member"], tenant["ws"]),
        )
    assert resp.status_code == 400
    assert storage.delete_calls == []
    row = await _fetch_temp_file_row(tenant["ws"], file_id)
    assert row.deleted_at is None
