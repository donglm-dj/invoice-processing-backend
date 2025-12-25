# app/database/models/model_match_gr_link.py

from __future__ import annotations

import uuid

from sqlalchemy import (
    ForeignKey,
    Index,
    Numeric,
    String,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.config.settings import settings
from app.database.models.base import BaseAuditORM


class ModelMatchGRLink(BaseAuditORM):
    """Links between invoice items and GR items for 3-way matching"""

    __tablename__: str = "match_gr_links"
    __table_args__ = (
        # Index for GR links by result_id
        Index(
            "idx_match_gr_links_result_id",
            "result_id",
            postgresql_where="is_active = 'Y'",
        ),
        # Index for GR links by session_id and invoice_item_id
        Index(
            "idx_match_gr_links_session_invoice",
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
    gr_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    gr_item_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    result_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{settings.database_schema}.match_results.result_id"),
    )
    po_match_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{settings.database_schema}.match_po_links.match_id"),
    )
    match_score: Mapped[float] = mapped_column(Numeric(5, 2), nullable=False)
    match_type: Mapped[str] = mapped_column(String(20), default="auto")
    match_status: Mapped[str] = mapped_column(String(20), default="active")
    allocated_quantity: Mapped[float | None] = mapped_column(Numeric(15, 4))
    allocated_amount: Mapped[float | None] = mapped_column(Numeric(15, 2))

    gr_number: Mapped[str] = mapped_column(
        String(10), nullable=True, comment="Material Document Number"
    )
    gr_item_number: Mapped[str] = mapped_column(
        String(5), nullable=True, comment="Item Number"
    )

    gr_movement_type: Mapped[str] = mapped_column(
        String(3), nullable=True, comment="Movement Type"
    )

    reference_document_number: Mapped[str | None] = mapped_column(
        String(10), comment="Reference Document Number"
    )
    reference_item: Mapped[str | None] = mapped_column(
        String(5), comment="Reference Item"
    )

    # Relationships
    session = relationship("ModelMatchSession", back_populates="gr_links")
    result = relationship("ModelMatchResult", back_populates="gr_links")
    po_match = relationship("ModelMatchPOLink", back_populates="gr_links")

    def __repr__(self):
        return f"<MatchGRLink(match_id={self.match_id}, match_score={self.match_score}, match_status='{self.match_status}')>"
