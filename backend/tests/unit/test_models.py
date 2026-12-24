"""Tests unitarios para los modelos ORM de T-004 (workspaces/users/workspace_members)."""

import os

os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///./test.db")
os.environ.setdefault("JWT_SECRET", "test-secret-key-at-least-32-characters-long")

from app.models import User, Workspace, WorkspaceMember
from app.models.base import Base


def test_models_importables():
    """Los tres modelos se importan sin error."""
    assert Workspace is not None
    assert User is not None
    assert WorkspaceMember is not None


def test_table_names():
    assert Workspace.__tablename__ == "workspaces"
    assert User.__tablename__ == "users"
    assert WorkspaceMember.__tablename__ == "workspace_members"


def test_workspaces_columns():
    cols = {c.name for c in Workspace.__table__.columns}
    assert {"id", "name", "slug", "created_at", "updated_at"}.issubset(cols)


def test_users_columns():
    cols = {c.name for c in User.__table__.columns}
    assert {"id", "email", "display_name", "created_at", "updated_at"}.issubset(cols)


def test_workspace_members_columns():
    cols = {c.name for c in WorkspaceMember.__table__.columns}
    assert {"id", "workspace_id", "user_id", "role", "permissions", "created_at"}.issubset(cols)


def test_relationships_declared():
    assert "members" in Workspace.__mapper__.relationships
    assert "memberships" in User.__mapper__.relationships
    assert "workspace" in WorkspaceMember.__mapper__.relationships
    assert "user" in WorkspaceMember.__mapper__.relationships


def test_metadata_contains_tables():
    tables = set(Base.metadata.tables.keys())
    assert {"workspaces", "users", "workspace_members"}.issubset(tables)
