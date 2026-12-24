"""Modelo ORM para la tabla ``generation_results``."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Optional

from sqlalchemy import DateTime, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import JSON, Uuid

from app.db.base import Base


class GenerationResult(Base):
    __tablename__ = "generation_results"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    job_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("generation_jobs.id", ondelete="CASCADE"), nullable=False
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    variant_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    image_r2_key: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    image_public_url: Mapped[Optional[str]] = mapped_column(String(2048), nullable=True)
    edited_image_r2_key: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    edit_params: Mapped[Optional[Any]] = mapped_column(JSON, nullable=True)
    text_factual: Mapped[Optional[Any]] = mapped_column(JSON, nullable=True)
    text_creative: Mapped[Optional[Any]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    job: Mapped["GenerationJob"] = relationship("GenerationJob", back_populates="results")
    saved_results: Mapped[list["SavedResult"]] = relationship(
        "SavedResult", back_populates="result", cascade="all, delete-orphan"
    )