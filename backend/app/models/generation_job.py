"""Modelo ORM para la tabla ``generation_jobs``."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, Enum as SAEnum, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import Uuid

from app.db.base import Base


class GenerationJob(Base):
    __tablename__ = "generation_jobs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    session_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid, ForeignKey("creation_sessions.id", ondelete="SET NULL"), nullable=True
    )
    input_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("creation_inputs.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(
        SAEnum("queued", "running", "succeeded", "failed", "cancelled", name="generation_job_status"),
        nullable=False,
        default="queued",
    )
    variants_requested: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    credits_estimated: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    credits_consumed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    model_used: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    style_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid, ForeignKey("styles.id", ondelete="SET NULL"), nullable=True
    )
    format: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    error_code: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    results: Mapped[list["GenerationResult"]] = relationship(
        "GenerationResult", back_populates="job", cascade="all, delete-orphan"
    )