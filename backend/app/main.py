"""Punto de entrada de la aplicacion FastAPI."""

from fastapi import FastAPI

from app.core.config import settings
from app.middleware import WorkspaceContextMiddleware

app = FastAPI(title=settings.APP_NAME, debug=settings.DEBUG)

# Middleware de contexto de workspace (RLS multi-tenant) por request.
app.add_middleware(WorkspaceContextMiddleware)


@app.get("/health", tags=["health"])
async def health() -> dict:
    return {"status": "ok"}