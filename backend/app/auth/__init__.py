"""Modulo de autenticacion JWT."""

from app.auth.dependencies import get_current_active_user, get_current_user
from app.auth.jwt import (
    create_access_token,
    create_token,
    decode_access_token,
    decode_jwt,
    decode_token,
    encode_token,
    generate_token,
    verify_token,
)
from app.auth.schemas import AuthenticatedUser, CurrentUser, Token, TokenData, User
from app.auth.permissions import (
    ROLE_PERMISSIONS,
    PERMISSIONS,
    role_has_permission,
    get_workspace_member,
    fetch_membership,
    get_membership,
    load_membership,
    check_permission,
    require_permission,
    require_generate,
    require_approve,
    require_history,
)

__all__ = [
    "create_access_token",
    "create_token",
    "encode_token",
    "generate_token",
    "decode_token",
    "decode_access_token",
    "verify_token",
    "decode_jwt",
    "get_current_user",
    "get_current_active_user",
    "Token",
    "TokenData",
    "CurrentUser",
    "User",
    "AuthenticatedUser",
    "ROLE_PERMISSIONS",
    "PERMISSIONS",
    "role_has_permission",
    "get_workspace_member",
    "fetch_membership",
    "get_membership",
    "load_membership",
    "check_permission",
    "require_permission",
    "require_generate",
    "require_approve",
    "require_history",
]