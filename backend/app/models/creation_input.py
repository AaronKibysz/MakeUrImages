"""Modelo ORM para la tabla ``creation_inputs``."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Optional

from sqlalchemy import DateTime, Enum as SAEnum, ForeignKey, Integer, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import JSON, Uuid

from app.db.base import Base


class CreationInput(Base):
    __tablename__ = "creation_inputs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    session_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("creation_sessions.id", ondelete="CASCADE"), nullable=False
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    factual_info: Mapped[Optional[Any]] = mapped_column(JSON, nullable=True)
    instructions: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    additional_instructions: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    style_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid, ForeignKey("styles.id", ondelete="SET NULL"), nullable=True
    )
    format: Mapped[Optional[str]] = mapped_column(
        SAEnum("1:1", "4:5", "9:16", "16:9", "custom", name="creation_input_format"),
        nullable=True,
    )
    custom_width: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    custom_height: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    target_networks: Mapped[Optional[Any]] = mapped_column(JSON, nullable=True)
    variants_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    session: Mapped["CreationSession"] = relationship("CreationSession", back_populates="inputs")
    style: Mapped[Optional["Style"]] = relationship("Style", back_populates="creation_inputs")
