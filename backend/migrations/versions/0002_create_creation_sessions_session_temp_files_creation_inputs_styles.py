"""create creation_sessions, session_temp_files, creation_inputs, styles

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-27

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0002"
down_revision: Union[str, None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # styles (catalogo global, sin tenant).
    op.create_table(
        "styles",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("thumbnail_url", sa.String(length=1024), nullable=True),
        sa.Column("prompt_template", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )

    # creation_sessions (tenant-scoped).
    op.create_table(
        "creation_sessions",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("workspace_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column(
            "status",
            sa.Enum("open", "closed", "abandoned", name="creation_session_status"),
            nullable=False,
            server_default="open",
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("temp_files_deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["workspace_id"], ["workspaces.id"], ondelete="CASCADE",
            name="fk_creation_sessions_workspace_id",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], ondelete="CASCADE",
            name="fk_creation_sessions_user_id",
        ),
    )
    op.create_index("ix_creation_sessions_workspace_id", "creation_sessions", ["workspace_id"])
    op.create_index("ix_creation_sessions_user_id", "creation_sessions", ["user_id"])

    # session_temp_files (tenant-scoped).
    op.create_table(
        "session_temp_files",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("session_id", sa.UUID(), nullable=False),
        sa.Column("workspace_id", sa.UUID(), nullable=False),
        sa.Column("file_key", sa.String(length=1024), nullable=False),
        sa.Column("r2_key", sa.String(length=1024), nullable=True),
        sa.Column("file_name", sa.String(length=512), nullable=True),
        sa.Column("original_filename", sa.String(length=512), nullable=True),
        sa.Column("content_type", sa.String(length=255), nullable=True),
        sa.Column("size_bytes", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["session_id"], ["creation_sessions.id"], ondelete="CASCADE",
            name="fk_session_temp_files_session_id",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"], ["workspaces.id"], ondelete="CASCADE",
            name="fk_session_temp_files_workspace_id",
        ),
    )
    op.create_index("ix_session_temp_files_session_id", "session_temp_files", ["session_id"])
    op.create_index("ix_session_temp_files_workspace_id", "session_temp_files", ["workspace_id"])

    # creation_inputs (tenant-scoped).
    op.create_table(
        "creation_inputs",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("session_id", sa.UUID(), nullable=False),
        sa.Column("workspace_id", sa.UUID(), nullable=False),
        sa.Column("factual_info", sa.JSON(), nullable=True),
        sa.Column("instructions", sa.Text(), nullable=True),
        sa.Column("additional_instructions", sa.Text(), nullable=True),
        sa.Column("style_id", sa.UUID(), nullable=True),
        sa.Column(
            "format",
            sa.Enum("1:1", "4:5", "9:16", "16:9", "custom", name="creation_input_format"),
            nullable=True,
        ),
        sa.Column("custom_width", sa.Integer(), nullable=True),
        sa.Column("custom_height", sa.Integer(), nullable=True),
        sa.Column("target_networks", sa.JSON(), nullable=True),
        sa.Column("variants_count", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["session_id"], ["creation_sessions.id"], ondelete="CASCADE",
            name="fk_creation_inputs_session_id",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"], ["workspaces.id"], ondelete="CASCADE",
            name="fk_creation_inputs_workspace_id",
        ),
        sa.ForeignKeyConstraint(
            ["style_id"], ["styles.id"], ondelete="SET NULL",
            name="fk_creation_inputs_style_id",
        ),
    )
    op.create_index("ix_creation_inputs_session_id", "creation_inputs", ["session_id"])
    op.create_index("ix_creation_inputs_workspace_id", "creation_inputs", ["workspace_id"])


def downgrade() -> None:
    op.drop_index("ix_creation_inputs_workspace_id", table_name="creation_inputs")
    op.drop_index("ix_creation_inputs_session_id", table_name="creation_inputs")
    op.drop_table("creation_inputs")

    op.drop_index("ix_session_temp_files_workspace_id", table_name="session_temp_files")
    op.drop_index("ix_session_temp_files_session_id", table_name="session_temp_files")
    op.drop_table("session_temp_files")

    op.drop_index("ix_creation_sessions_user_id", table_name="creation_sessions")
    op.drop_index("ix_creation_sessions_workspace_id", table_name="creation_sessions")
    op.drop_table("creation_sessions")

    op.drop_table("styles")

    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        sa.Enum(name="creation_input_format").drop(bind, checkfirst=True)
        sa.Enum(name="creation_session_status").drop(bind, checkfirst=True)
