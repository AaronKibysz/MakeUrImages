"""Pruebas de las guardas del middleware de workspace (T-008, corregido en T-013).

Usan la BD de prueba (PostgreSQL) con la misma configuracion que test_sessions.py.
"""

import uuid

from tests.api.test_sessions import _client, _token, tenant  # noqa: F401


async def test_non_uuid_workspace_header_returns_403(tenant):
    async with _client() as client:
        resp = await client.post(
            "/workspaces/abc/creation-sessions",
            json={},
            headers={
                "Authorization": f"Bearer {_token(tenant['owner'], tenant['ws'])}",
                "X-Workspace-Id": "abc",
            },
        )
    assert resp.status_code == 403


async def test_header_and_path_workspace_mismatch_returns_403(tenant):
    other_ws = uuid.uuid4()
    async with _client() as client:
        resp = await client.post(
            f"/workspaces/{tenant['ws']}/creation-sessions",
            json={},
            headers={
                "Authorization": f"Bearer {_token(tenant['owner'], tenant['ws'])}",
                "X-Workspace-Id": str(other_ws),
            },
        )
    assert resp.status_code == 403
