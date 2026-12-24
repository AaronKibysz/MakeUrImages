"""create generation_jobs, generation_results, saved_results, editable_projects, publication_intents, library_assets

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-27

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0003"
down_revision: Union[str, None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # --- generation_jobs ---
    op.create_table(
        "generation_jobs",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("workspace_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("session_id", sa.UUID(), nullable=True),
        sa.Column("input_id", sa.UUID(), nullable=False),
        sa.Column(
            "status",
            sa.Enum("queued", "running", "succeeded", "failed", "cancelled", name="generation_job_status"),
            nullable=False,
            server_default="queued",
        ),
        sa.Column("variants_requested", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("credits_estimated", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("credits_consumed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("model_used", sa.String(length=128), nullable=True),
        sa.Column("style_id", sa.UUID(), nullable=True),
        sa.Column("format", sa.String(length=32), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["session_id"], ["creation_sessions.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["input_id"], ["creation_inputs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["style_id"], ["styles.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_generation_jobs_workspace_id", "generation_jobs", ["workspace_id"])
    op.create_index("ix_generation_jobs_user_id", "generation_jobs", ["user_id"])
    op.create_index("ix_generation_jobs_status", "generation_jobs", ["status"])

    # --- generation_results ---
    op.create_table(
        "generation_results",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("job_id", sa.UUID(), nullable=False),
        sa.Column("workspace_id", sa.UUID(), nullable=False),
        sa.Column("variant_index", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("image_r2_key", sa.String(length=1024), nullable=True),
        sa.Column("image_public_url", sa.String(length=2048), nullable=True),
        sa.Column("edited_image_r2_key", sa.String(length=1024), nullable=True),
        sa.Column("edit_params", sa.JSON(), nullable=True),
        sa.Column("text_factual", sa.JSON(), nullable=True),
        sa.Column("text_creative", sa.JSON(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["job_id"], ["generation_jobs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_generation_results_job_id", "generation_results", ["job_id"])
    op.create_index("ix_generation_results_workspace_id", "generation_results", ["workspace_id"])

    # --- saved_results ---
    op.create_table(
        "saved_results",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("workspace_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("result_id", sa.UUID(), nullable=False),
        sa.Column(
            "saved_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["result_id"], ["generation_results.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("workspace_id", "result_id", name="uq_saved_results_workspace_result"),
    )
    op.create_index("ix_saved_results_workspace_id", "saved_results", ["workspace_id"])
    op.create_index("ix_saved_results_user_id", "saved_results", ["user_id"])

    # --- editable_projects ---
    op.create_table(
        "editable_projects",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("workspace_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("result_id", sa.UUID(), nullable=False),
        sa.Column("reusable_elements", sa.JSON(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["result_id"], ["generation_results.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_editable_projects_workspace_id", "editable_projects", ["workspace_id"])
    op.create_index("ix_editable_projects_user_id", "editable_projects", ["user_id"])

    # --- publication_intents ---
    op.create_table(
        "publication_intents",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("result_id", sa.UUID(), nullable=False),
        sa.Column("workspace_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column(
            "network",
            sa.Enum("instagram", "whatsapp", name="publication_network"),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.Enum("pending_review", "approved", "rejected", "cancelled", name="publication_intent_status"),
            nullable=False,
            server_default="pending_review",
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["result_id"], ["generation_results.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_publication_intents_workspace_id", "publication_intents", ["workspace_id"])
    op.create_index("ix_publication_intents_result_id", "publication_intents", ["result_id"])

    # --- library_assets ---
    op.create_table(
        "library_assets",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("workspace_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("r2_key", sa.String(length=1024), nullable=False),
        sa.Column("original_filename", sa.String(length=512), nullable=True),
        sa.Column("content_type", sa.String(length=255), nullable=True),
        sa.Column("size_bytes", sa.Integer(), nullable=True),
        sa.Column(
            "asset_type",
            sa.Enum("logo", "image", "resource", name="library_asset_type"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_library_assets_workspace_id", "library_assets", ["workspace_id"])
    op.create_index("ix_library_assets_user_id", "library_assets", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_library_assets_user_id", table_name="library_assets")
    op.drop_index("ix_library_assets_workspace_id", table_name="library_assets")
    op.drop_table("library_assets")
    op.drop_index("ix_publication_intents_result_id", table_name="publication_intents")
    op.drop_index("ix_publication_intents_workspace_id", table_name="publication_intents")
    op.drop_table("publication_intents")
    op.drop_index("ix_editable_projects_user_id", table_name="editable_projects")
    op.drop_index("ix_editable_projects_workspace_id", table_name="editable_projects")
    op.drop_table("editable_projects")
    op.drop_index("ix_saved_results_user_id", table_name="saved_results")
    op.drop_index("ix_saved_results_workspace_id", table_name="saved_results")
    op.drop_table("saved_results")
    op.drop_index("ix_generation_results_workspace_id", table_name="generation_results")
    op.drop_index("ix_generation_results_job_id", table_name="generation_results")
    op.drop_table("generation_results")
    op.drop_index("ix_generation_jobs_status", table_name="generation_jobs")
    op.drop_index("ix_generation_jobs_user_id", table_name="generation_jobs")
    op.drop_index("ix_generation_jobs_workspace_id", table_name="generation_jobs")
    op.drop_table("generation_jobs")
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        sa.Enum(name="library_asset_type").drop(bind, checkfirst=True)
        sa.Enum(name="publication_intent_status").drop(bind, checkfirst=True)
        sa.Enum(name="publication_network").drop(bind, checkfirst=True)
        sa.Enum(name="generation_job_status").drop(bind, checkfirst=True)