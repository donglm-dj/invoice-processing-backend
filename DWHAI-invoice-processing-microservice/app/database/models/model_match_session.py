from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.config.settings import settings
from app.database.models.base import BaseAuditORM


class ModelMatchSession(BaseAuditORM):
    """Matching session tracking"""

    __tablename__: str = "match_sessions"

    session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    invoice_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    rule_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{settings.database_schema}.match_rules.rule_id"),
        nullable=False,
    )
    matching_type: Mapped[str] = mapped_column(String(10), nullable=False)
    session_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="in_progress"
    )
    total_invoice_lines: Mapped[int] = mapped_column(Integer, nullable=False)
    matched_lines: Mapped[int] = mapped_column(Integer, default=0)
    unmatched_lines: Mapped[int] = mapped_column(Integer, default=0)
    overall_matching_score: Mapped[float | None] = mapped_column(Numeric(5, 2))
    auto_approved: Mapped[bool] = mapped_column(Boolean, default=False)
    requires_manual_review: Mapped[bool] = mapped_column(Boolean, default=False)
    manual_review_reason: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=func.current_timestamp()
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reviewed_by: Mapped[str | None] = mapped_column(String(50))
    review_comments: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        CheckConstraint(
            "matching_type IN ('2way', '3way')", name="ck_match_sessions_type"
        ),
        {"schema": settings.database_schema},
    )

    # Relationships
    rule = relationship("ModelMatchRule", back_populates="sessions")
    results = relationship(
        "ModelMatchResult", back_populates="session", cascade="all, delete-orphan"
    )
    candidates = relationship(
        "ModelMatchCandidate", back_populates="session", cascade="all, delete-orphan"
    )
    po_links = relationship(
        "ModelMatchPOLink", back_populates="session", cascade="all, delete-orphan"
    )
    gr_links = relationship(
        "ModelMatchGRLink", back_populates="session", cascade="all, delete-orphan"
    )

    def __repr__(self):
        return f"<MatchSession(session_id={self.session_id}, session_status='{self.session_status}', matching_type='{self.matching_type}')>"
