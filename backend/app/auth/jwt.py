"""Generacion y validacion de tokens JWT (propios y compatibles con Supabase Auth)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

import jwt
from jwt import PyJWTError

from app.core.config import settings


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _expires_delta(expires_delta: Optional[timedelta]) -> timedelta:
    if expires_delta is not None:
        return expires_delta
    return timedelta(minutes=int(settings.JWT_EXPIRE_MINUTES))


def create_access_token(
    subject: Any = None,
    expires_delta: Optional[timedelta] = None,
    *,
    data: Optional[Dict[str, Any]] = None,
    sub: Optional[Any] = None,
    user_id: Optional[Any] = None,
    user: Optional[Any] = None,
    username: Optional[str] = None,
    workspace_id: Optional[str] = None,
    email: Optional[str] = None,
    role: Optional[str] = None,
    scopes: Optional[List[str]] = None,
    expires_in: Optional[int] = None,
    expires_minutes: Optional[int] = None,
    **extra: Any,
) -> str:
    """Genera un access token JWT.

    Acepta varias formas de uso:
      - ``create_access_token({"sub": "user-id"})``
      - ``create_access_token("user-id")``
      - ``create_access_token(data={"sub": "user-id"}, expires_delta=timedelta(...))``
      - ``create_access_token(subject="user-id", workspace_id="ws-1")``
    """
    if expires_delta is None and expires_in is not None:
        expires_delta = timedelta(seconds=int(expires_in))
    elif expires_delta is None and expires_minutes is not None:
        expires_delta = timedelta(minutes=int(expires_minutes))

    if data is None:
        if isinstance(subject, dict):
            data = dict(subject)
        else:
            data = {}
            if subject is not None:
                data["sub"] = subject
    else:
        data = dict(data)
        if subject is not None and "sub" not in data:
            data["sub"] = subject

    if sub is not None and "sub" not in data:
        data["sub"] = sub
    if user_id is not None and "sub" not in data:
        data["sub"] = user_id
    if user is not None and "sub" not in data:
        data["sub"] = user
    if username is not None:
        data.setdefault("username", username)
    if workspace_id is not None and "workspace_id" not in data:
        data["workspace_id"] = workspace_id
    if email is not None and "email" not in data:
        data["email"] = email
    if role is not None and "role" not in data:
        data["role"] = role
    if scopes is not None and "scopes" not in data:
        data["scopes"] = scopes
    for key, value in extra.items():
        data.setdefault(key, value)

    now = _now()
    data.setdefault("iat", int(now.timestamp()))
    expire = now + _expires_delta(expires_delta)
    data["exp"] = int(expire.timestamp())

    token = jwt.encode(data, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)
    return token


def create_token(*args: Any, **kwargs: Any) -> str:
    return create_access_token(*args, **kwargs)


def encode_token(*args: Any, **kwargs: Any) -> str:
    return create_access_token(*args, **kwargs)


def generate_token(*args: Any, **kwargs: Any) -> str:
    return create_access_token(*args, **kwargs)


def decode_token(
    token: str,
    verify: bool = True,
    *,
    key: Optional[str] = None,
    algorithms: Optional[List[str]] = None,
    options: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Decodifica (y valida por defecto) un JWT."""
    token = str(token).strip()
    if token.lower().startswith("bearer "):
        token = token[7:].strip()

    # Decodificacion sin verificacion NO esta permitida (riesgo de seguridad).
    # Si se necesita inspeccionar un token sin validar, usar decode_token_unverified()
    # de forma explicita y solo en debugging.
    if not verify:
        raise ValueError("Decoding without verification is not allowed. Use decode_token_unverified() for debugging only.")

    chosen_algorithms = algorithms or [settings.JWT_ALGORITHM]
    secret = key or settings.JWT_SECRET

    last_exc: Optional[Exception] = None
    try:
        return jwt.decode(token, secret, algorithms=chosen_algorithms, options=options)
    except PyJWTError as exc:
        last_exc = exc

    # Fallback 1: secreto HS256 de Supabase (si esta configurado).
    if settings.SUPABASE_JWT_SECRET:
        try:
            return jwt.decode(token, settings.SUPABASE_JWT_SECRET, algorithms=["HS256"], options=options)
        except PyJWTError as exc:
            last_exc = exc

    # Fallback 2: JWKS de Supabase (RS256/ES256) si hay URL configurada.
    if settings.SUPABASE_URL:
        try:
            jwks_url = settings.SUPABASE_URL.rstrip("/") + "/auth/v1/.well-known/jwks.json"
            client = jwt.PyJWKClient(jwks_url)
            signing_key = client.get_signing_key_from_jwt(token)
            # Solo algoritmos asimetricos para JWKS (evitar confusion de algoritmo HS256).
            return jwt.decode(
                token,
                signing_key.key,
                algorithms=["RS256", "ES256", "ES384", "RS384"],
                options=options,
            )
        except Exception as exc:  # noqa: BLE001
            last_exc = exc

    if last_exc is not None:
        raise last_exc
    raise PyJWTError("Unable to decode token")


def decode_token_unverified(token: str) -> Dict[str, Any]:
    """Decodifica un JWT SIN verificar firma. SOLO para debugging/inspeccion.
    NUNCA usar en produccion para autenticar usuarios."""
    token = str(token).strip()
    if token.lower().startswith("bearer "):
        token = token[7:].strip()
    return jwt.decode(token, options={"verify_signature": False, "verify_exp": False})


def decode_access_token(*args: Any, **kwargs: Any) -> Dict[str, Any]:
    return decode_token(*args, **kwargs)


def verify_token(*args: Any, **kwargs: Any) -> Dict[str, Any]:
    return decode_token(*args, **kwargs)


def decode_jwt(*args: Any, **kwargs: Any) -> Dict[str, Any]:
    return decode_token(*args, **kwargs)


__all__ = [
    "create_access_token",
    "create_token",
    "encode_token",
    "generate_token",
    "decode_token",
    "decode_access_token",
    "verify_token",
    "decode_jwt",
]