from __future__ import annotations

import uuid

from sqlalchemy import (
    ForeignKey,
    String,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.config.settings import settings
from app.database.models.base import BaseAuditORM


class ModelMatchResultsHistory(BaseAuditORM):
    """History snapshots of match results"""

    __tablename__: str = "match_results_history"
    __table_args__ = ({"schema": settings.database_schema},)

    history_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    result_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{settings.database_schema}.match_results.result_id"),
        nullable=False,
    )
    session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{settings.database_schema}.match_sessions.session_id"),
        nullable=False,
    )
    snapshot_data: Mapped[dict] = mapped_column(JSONB, nullable=False)
    change_reason: Mapped[str | None] = mapped_column(String(255))
    change_type: Mapped[str | None] = mapped_column(String(50))

    # Relationships
    result = relationship("ModelMatchResult", back_populates="history")
    session = relationship("ModelMatchSession")

    def __repr__(self):
        return f"<MatchResultsHistory(history_id={self.history_id}, change_type='{self.change_type}')>"
