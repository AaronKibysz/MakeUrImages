"""Tests unitarios para los modelos ORM de T-006 (jobs, results, saved, projects, intents, library)."""

import os

os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///./test.db")
os.environ.setdefault("JWT_SECRET", "test-secret-key-at-least-32-characters-long")

from app.models import (
    EditableProject,
    GenerationJob,
    GenerationResult,
    LibraryAsset,
    PublicationIntent,
    SavedResult,
)
from app.models.base import Base


def test_models_importables():
    assert GenerationJob is not None
    assert GenerationResult is not None
    assert SavedResult is not None
    assert EditableProject is not None
    assert PublicationIntent is not None
    assert LibraryAsset is not None


def test_table_names():
    assert GenerationJob.__tablename__ == "generation_jobs"
    assert GenerationResult.__tablename__ == "generation_results"
    assert SavedResult.__tablename__ == "saved_results"
    assert EditableProject.__tablename__ == "editable_projects"
    assert PublicationIntent.__tablename__ == "publication_intents"
    assert LibraryAsset.__tablename__ == "library_assets"


def test_generation_jobs_columns():
    cols = {c.name for c in GenerationJob.__table__.columns}
    assert {
        "id", "workspace_id", "user_id", "session_id", "input_id", "status",
        "variants_requested", "credits_estimated", "credits_consumed",
        "model_used", "style_id", "format", "error_code", "error_message",
        "created_at", "started_at", "finished_at",
    }.issubset(cols)


def test_generation_results_columns():
    cols = {c.name for c in GenerationResult.__table__.columns}
    assert {
        "id", "job_id", "workspace_id", "variant_index", "image_r2_key",
        "image_public_url", "edited_image_r2_key", "edit_params",
        "text_factual", "text_creative", "created_at",
    }.issubset(cols)


def test_saved_results_columns():
    cols = {c.name for c in SavedResult.__table__.columns}
    assert {"id", "workspace_id", "user_id", "result_id", "saved_at"}.issubset(cols)


def test_editable_projects_columns():
    cols = {c.name for c in EditableProject.__table__.columns}
    assert {"id", "workspace_id", "user_id", "result_id", "reusable_elements", "created_at"}.issubset(cols)


def test_publication_intents_columns():
    cols = {c.name for c in PublicationIntent.__table__.columns}
    assert {"id", "workspace_id", "user_id", "result_id", "network", "status", "created_at"}.issubset(cols)


def test_library_assets_columns():
    cols = {c.name for c in LibraryAsset.__table__.columns}
    assert {"id", "workspace_id", "user_id", "r2_key", "original_filename", "content_type", "size_bytes", "asset_type", "created_at"}.issubset(cols)


def test_relationships_declared():
    assert "results" in GenerationJob.__mapper__.relationships
    assert "job" in GenerationResult.__mapper__.relationships
    assert "result" in SavedResult.__mapper__.relationships
    assert "result" in EditableProject.__mapper__.relationships
    assert "result" in PublicationIntent.__mapper__.relationships


def test_metadata_contains_tables():
    tables = set(Base.metadata.tables.keys())
    assert {
        "generation_jobs", "generation_results", "saved_results",
        "editable_projects", "publication_intents", "library_assets",
    }.issubset(tables)