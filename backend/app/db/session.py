"""Engine async y fabrica de sesiones para PostgreSQL/Supabase.

Hipotesis: la URL de conexion se toma de ``settings.DATABASE_URL``. El engine
soporta Supabase (PostgreSQL managed) y una BD local de prueba. El hook de RLS
(``app.current_workspace_id``) se establece por transaccion mediante
``set_current_workspace``; el middleware de T-008 lo invocara por request.
"""

from __future__ import annotations

from contextvars import ContextVar
from typing import Any, AsyncGenerator, Optional
import uuid

from sqlalchemy import text
from sqlalchemy.engine.url import make_url
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import settings


# ContextVar para propagar workspace_id del middleware a get_db.
_workspace_id_var: ContextVar[Optional[str]] = ContextVar(
    "current_workspace_id", default=None
)


def _build_connection() -> tuple[str, dict[str, Any]]:
    """Normaliza la URL y arma los connect_args para asyncpg."""
    url = make_url(settings.DATABASE_URL)

    # Normalizar driver a asyncpg.
    if url.drivername in ("postgresql", "postgres", "postgresql+psycopg2", "postgresql+psycopg"):
        url = url.set(drivername="postgresql+asyncpg")

    query = dict(url.query)
    sslmode = query.pop("sslmode", None)
    url = url.set(query=query)

    connect_args: dict[str, Any] = {}

    # SSL: Supabase requiere TLS. Se infiere del host o de sslmode en la URL.
    # asyncpg acepta modos string ('require', 'verify-ca', 'verify-full').
    ssl_mode: str | None = None
    if sslmode:
        ssl_mode = sslmode.lower()
    host = (url.host or "").lower()
    if ssl_mode is None and "supabase" in host:
        ssl_mode = "require"
    if ssl_mode and ssl_mode not in ("disable",):
        connect_args["ssl"] = ssl_mode if ssl_mode in ("require", "verify-ca", "verify-full", "prefer", "allow") else "require"

    # Caches de prepared statements: deshabilitados por defecto para compatibilidad
    # con poolers transaccionales (Supavisor/PgBouncer). Ajustable por entorno.
    # Solo se agregan si el valor es mayor a 0 (asyncpg rechaza 0 en algunos casos).
    if settings.DATABASE_PREPARED_STATEMENT_CACHE_SIZE and settings.DATABASE_PREPARED_STATEMENT_CACHE_SIZE > 0:
        connect_args["prepared_statement_cache_size"] = settings.DATABASE_PREPARED_STATEMENT_CACHE_SIZE
    if settings.DATABASE_STATEMENT_CACHE_SIZE and settings.DATABASE_STATEMENT_CACHE_SIZE > 0:
        connect_args["statement_cache_size"] = settings.DATABASE_STATEMENT_CACHE_SIZE

    return url.render_as_string(hide_password=False), connect_args


_engine_url, _connect_args = _build_connection()

engine: AsyncEngine = create_async_engine(
    _engine_url,
    echo=settings.DATABASE_ECHO,
    pool_size=settings.DATABASE_POOL_SIZE,
    max_overflow=settings.DATABASE_MAX_OVERFLOW,
    pool_recycle=settings.DATABASE_POOL_RECYCLE,
    pool_pre_ping=settings.DATABASE_POOL_PRE_PING,
    connect_args=_connect_args,
)

async_session: async_sessionmaker[AsyncSession] = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)

async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Dependencia FastAPI: entrega una sesion async y gestiona commit/rollback.

    Si el middleware establecio un workspace_id (via ContextVar), se aplica
    ``set_current_workspace`` a la nueva sesion para que las RLS policies filtren.
    Los errores de set_current_workspace se propagan (no se ignoran).
    """
    async with async_session() as session:
        ws_id = _workspace_id_var.get()
        if ws_id:
            await set_current_workspace(session, ws_id)
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


async def set_current_workspace(session: AsyncSession, workspace_id: object) -> None:
    """Hook de RLS: establece ``app.current_workspace_id`` en la transaccion actual.

    Valida que workspace_id sea un UUID valido antes de enviarlo a la BD.
    Lanza ValueError si no es convertible a UUID.
    """
    try:
        uuid.UUID(str(workspace_id))
    except (ValueError, AttributeError, TypeError) as exc:
        raise ValueError(f"workspace_id invalido para RLS: {workspace_id}") from exc
    await session.execute(
        text("SELECT set_config('app.current_workspace_id', :value, true)"),
        {"value": str(workspace_id)},
    )


def get_current_workspace_id_var() -> Optional[str]:
    """Lee el workspace_id del ContextVar (establecido por el middleware)."""
    return _workspace_id_var.get()


def set_current_workspace_id_var(value: Optional[str]) -> None:
    """Establece el workspace_id en el ContextVar (usado por el middleware)."""
    _workspace_id_var.set(value)