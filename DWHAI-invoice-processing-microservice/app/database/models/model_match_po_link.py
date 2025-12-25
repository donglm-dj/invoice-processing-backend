# app/database/models/model_match_po_link.py

from __future__ import annotations

import uuid

from sqlalchemy import (
    Boolean,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.config.settings import settings
from app.database.models.base import BaseAuditORM


class ModelMatchPOLink(BaseAuditORM):
    """Links between invoice items and PO items"""

    __tablename__: str = "match_po_links"
    __table_args__ = (
        # Index for PO links by result_id
        Index(
            "idx_match_po_links_result_id",
            "result_id",
            postgresql_where="is_active = 'Y'",
        ),
        # Index for PO links by session_id and invoice_item_id
        Index(
            "idx_match_po_links_session_invoice",
            "session_id",
            "invoice_item_id",
            postgresql_where="is_active = 'Y'",
        ),
        {"schema": settings.database_schema},
    )

    match_id: Mapped[uuid.UUID] = mapped_column(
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
    po_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    po_item_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    result_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{settings.database_schema}.match_results.result_id"),
    )
    # Scoring
    match_score: Mapped[float] = mapped_column(Numeric(5, 2), nullable=False)
    score_components: Mapped[JSONB] = mapped_column(JSONB, nullable=True)
    
    # Allocation metadata
    allocation_rank: Mapped[Integer] = mapped_column(Integer, nullable=True)
    """Position in allocation priority (1=first, 2=second, ...)"""
    
    allocation_reason: Mapped[str] = mapped_column(String, nullable=True)
    """Why this PO was allocated or skipped"""

    match_type: Mapped[str] = mapped_column(String(20), default="auto")
    match_status: Mapped[str] = mapped_column(String(20), default="active")
    allocated_quantity: Mapped[float | None] = mapped_column(Numeric(15, 4))
    allocated_amount: Mapped[float | None] = mapped_column(Numeric(15, 2))
    quantity_variance: Mapped[float | None] = mapped_column(Numeric(15, 4))
    price_variance: Mapped[float | None] = mapped_column(Numeric(15, 2))
    amount_variance: Mapped[float | None] = mapped_column(Numeric(15, 2))
    within_tolerance: Mapped[bool] = mapped_column(Boolean, default=True)
    tolerance_violations: Mapped[dict | None] = mapped_column(JSONB)

    # Relationships
    session = relationship("ModelMatchSession", back_populates="po_links")
    result = relationship("ModelMatchResult", back_populates="po_links")
    gr_links = relationship("ModelMatchGRLink", back_populates="po_match")

    def __repr__(self):
        return f"<MatchPOLink(match_id={self.match_id}, match_score={self.match_score}, match_status='{self.match_status}')>"
