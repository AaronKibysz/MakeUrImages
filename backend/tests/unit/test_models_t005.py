"""Tests unitarios para los modelos ORM de T-005 (creation sessions, temp files, inputs, styles)."""

import os

os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///./test.db")
os.environ.setdefault("JWT_SECRET", "test-secret-key-at-least-32-characters-long")

from app.models import (
    CreationInput,
    CreationSession,
    SessionTempFile,
    Style,
)


def test_models_importables():
    assert CreationSession is not None
    assert SessionTempFile is not None
    assert CreationInput is not None
    assert Style is not None


def test_table_names():
    assert CreationSession.__tablename__ == "creation_sessions"
    assert SessionTempFile.__tablename__ == "session_temp_files"
    assert CreationInput.__tablename__ == "creation_inputs"
    assert Style.__tablename__ == "styles"


def test_creation_sessions_columns():
    cols = {c.name for c in CreationSession.__table__.columns}
    assert {"id", "workspace_id", "user_id", "status", "created_at", "closed_at",
            "temp_files_deleted_at", "expires_at"}.issubset(cols)


def test_session_temp_files_columns():
    cols = {c.name for c in SessionTempFile.__table__.columns}
    assert {"id", "session_id", "workspace_id", "file_key", "r2_key",
            "original_filename", "content_type", "size_bytes", "created_at",
            "deleted_at"}.issubset(cols)


def test_creation_inputs_columns():
    cols = {c.name for c in CreationInput.__table__.columns}
    assert {"id", "session_id", "workspace_id", "factual_info", "instructions",
            "additional_instructions", "style_id", "format", "custom_width",
            "custom_height", "target_networks", "variants_count", "created_at",
            "updated_at"}.issubset(cols)


def test_styles_columns():
    cols = {c.name for c in Style.__table__.columns}
    assert {"id", "name", "description", "thumbnail_url", "prompt_template",
            "is_active", "created_at", "updated_at"}.issubset(cols)


def test_relationships_declared():
    assert "temp_files" in CreationSession.__mapper__.relationships
    assert "inputs" in CreationSession.__mapper__.relationships
    assert "session" in SessionTempFile.__mapper__.relationships
    assert "session" in CreationInput.__mapper__.relationships
    assert "style" in CreationInput.__mapper__.relationships
    assert "creation_inputs" in Style.__mapper__.relationships