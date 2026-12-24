"""Modelo ORM para la tabla ``publication_intents``."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum as SAEnum, ForeignKey, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import Uuid

from app.db.base import Base


class PublicationIntent(Base):
    __tablename__ = "publication_intents"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    result_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("generation_results.id", ondelete="CASCADE"), nullable=False
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    network: Mapped[str] = mapped_column(
        SAEnum("instagram", "whatsapp", name="publication_network"), nullable=False
    )
    status: Mapped[str] = mapped_column(
        SAEnum("pending_review", "approved", "rejected", "cancelled", name="publication_intent_status"),
        nullable=False,
        default="pending_review",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    result: Mapped["GenerationResult"] = relationship("GenerationResult")