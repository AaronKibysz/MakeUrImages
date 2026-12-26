"""Punto de entrada de la aplicacion FastAPI."""

from fastapi import FastAPI

from app.api.sessions import router as sessions_router
from app.api.temp_files import router as temp_files_router
from app.core.config import settings
from app.middleware import WorkspaceContextMiddleware

app = FastAPI(title=settings.APP_NAME, debug=settings.DEBUG)

# Middleware de contexto de workspace (RLS multi-tenant) por request.
app.add_middleware(WorkspaceContextMiddleware)

app.include_router(sessions_router)
app.include_router(temp_files_router)


@app.get("/health", tags=["health"])
async def health() -> dict:
    return {"status": "ok"}