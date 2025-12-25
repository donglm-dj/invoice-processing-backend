# app/database/models/model_match_result.py

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.config.settings import settings
from app.database.models.base import BaseAuditORM


class ModelMatchResult(BaseAuditORM):
    """Matching results for each invoice line"""

    __tablename__: str = "match_results"
    __table_args__ = (
        # Index for results by session_id and matching_status (for summary queries)
        Index(
            "idx_match_results_session_status",
            "session_id",
            "matching_status",
            postgresql_where="is_active = 'Y'",
        ),
        {"schema": settings.database_schema},
    )

    result_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{settings.database_schema}.match_sessions.session_id"),
        nullable=False,
    )
    invoice_item_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        nullable=False,
    )
    total_po_matches: Mapped[int] = mapped_column(Integer, default=0)
    total_gr_matches: Mapped[int] = mapped_column(Integer, default=0)
    best_match_score: Mapped[float | None] = mapped_column(Numeric(5, 2))
    overall_line_score: Mapped[float] = mapped_column(Numeric(5, 2), nullable=False)
    matching_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending"
    )
    total_allocated_quantity: Mapped[float] = mapped_column(Numeric(15, 4), default=0)
    total_allocated_amount: Mapped[float] = mapped_column(Numeric(15, 2), default=0)
    remaining_quantity: Mapped[float] = mapped_column(Numeric(15, 4), default=0)
    remaining_amount: Mapped[float] = mapped_column(Numeric(15, 2), default=0)
    total_quantity_variance: Mapped[float | None] = mapped_column(Numeric(15, 4))
    total_price_variance: Mapped[float | None] = mapped_column(Numeric(15, 2))
    total_amount_variance: Mapped[float | None] = mapped_column(Numeric(15, 2))
    within_tolerance: Mapped[bool] = mapped_column(Boolean, default=True)
    tolerance_issues: Mapped[dict | None] = mapped_column(JSONB)

    # Manual matching tracking
    manual_matched_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True)
    )
    manual_matched_by: Mapped[Optional[str]] = mapped_column(String(50))
    manual_matching_comments: Mapped[Optional[str]] = mapped_column(Text)

    # Auto matching tracking
    auto_matched_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    auto_matched_by: Mapped[Optional[str]] = mapped_column(String(50))
    auto_matching_comments: Mapped[Optional[str]] = mapped_column(Text)

    # Relationships
    session = relationship("ModelMatchSession", back_populates="results")
    po_links = relationship("ModelMatchPOLink", back_populates="result")
    gr_links = relationship("ModelMatchGRLink", back_populates="result")
    history = relationship(
        "ModelMatchResultsHistory",
        back_populates="result",
        cascade="all, delete-orphan",
    )

    def __repr__(self):
        return f"<MatchResult(result_id={self.result_id}, matching_status='{self.matching_status}', overall_line_score={self.overall_line_score})>"
