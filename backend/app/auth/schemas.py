"""Schemas (Pydantic v2) para autenticacion JWT."""

from __future__ import annotations

from datetime import datetime
from typing import Any, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class Token(BaseModel):
    """Respuesta de emision de token."""

    access_token: str
    token_type: str = "bearer"
    expires_in: Optional[int] = None


class TokenData(BaseModel):
    """Payload decodificado de un JWT (claims)."""

    model_config = ConfigDict(extra="allow")

    sub: Optional[str] = None
    user_id: Optional[str] = None
    workspace_id: Optional[str] = None
    email: Optional[str] = None
    username: Optional[str] = None
    role: Optional[str] = None
    scopes: List[str] = Field(default_factory=list)
    permissions: List[str] = Field(default_factory=list)
    exp: Optional[Any] = None
    iat: Optional[Any] = None


class CurrentUser(BaseModel):
    """Usuario autenticado extraido del token Bearer.

    Expone los claims de forma flexible: atributos (``user.id``,
    ``user.user_id``, ``user.sub``) y acceso tipo diccionario
    (``user["sub"]``) para integrarse con distintos consumidores.
    """

    model_config = ConfigDict(extra="allow")

    sub: str
    workspace_id: Optional[str] = None
    email: Optional[str] = None
    username: Optional[str] = None
    role: Optional[str] = None
    scopes: List[str] = Field(default_factory=list)
    permissions: List[str] = Field(default_factory=list)

    @property
    def id(self) -> str:  # noqa: A003
        return self.sub

    @property
    def user_id(self) -> str:
        return self.sub

    def __getitem__(self, key: str) -> Any:
        if key in ("id", "user_id"):
            return self.sub
        value = getattr(self, key, None)
        if value is not None:
            return value
        extra = self.__pydantic_extra__ or {}
        if key in extra:
            return extra[key]
        raise KeyError(key)

    def get(self, key: str, default: Any = None) -> Any:
        try:
            return self[key]
        except KeyError:
            return default

    def to_dict(self) -> dict:
        data = self.model_dump()
        data.setdefault("id", self.sub)
        data.setdefault("user_id", self.sub)
        return data


# Alias comunes.
User = CurrentUser
AuthenticatedUser = CurrentUser

# Rebuild models for forward-reference resolution (Pydantic v2 + from __future__ import annotations).
CurrentUser.model_rebuild()
TokenData.model_rebuild()

