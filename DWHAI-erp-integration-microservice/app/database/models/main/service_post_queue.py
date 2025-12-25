# app/database/models/main/service_post_queue.py

"""
Posting Models Module

SQLAlchemy models for posting queue and SAP integration
"""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Dict

from sqlalchemy import (
    JSON,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.core.config import settings
from app.database.models.base import BaseAuditORM


class ModelPostQueue(BaseAuditORM):
    """Enhanced posting queue for both FI and MM invoice posting"""

    __tablename__: str = "post_queue"

    queue_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    invoice_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{settings.DATABASE_SCHEMA}.fact_invoice_header.invoice_id"),
        nullable=False,
    )
    session_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)

    posting_priority: Mapped[int] = mapped_column(Integer, default=5)
    posting_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="queued"
    )
    posting_type: Mapped[str] = mapped_column(
        String(10), nullable=False, default="MIRO"
    )

    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    max_retry: Mapped[int] = mapped_column(Integer, default=3)

    sap_company_code: Mapped[str | None] = mapped_column(String(4))
    sap_document_type: Mapped[str | None] = mapped_column(String(4))
    sap_posting_date: Mapped[datetime | None] = mapped_column(Date)
    sap_reference: Mapped[str | None] = mapped_column(String(16))
    sap_vendor_code: Mapped[str | None] = mapped_column(String(20))

    sap_net_amount: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    sap_tax_amount: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))
    sap_gross_amount: Mapped[Decimal | None] = mapped_column(Numeric(15, 2))

    sap_document_number: Mapped[str | None] = mapped_column(String(20))
    sap_fiscal_year: Mapped[int | None] = mapped_column(Integer)

    sap_message_type: Mapped[str | None] = mapped_column(String(10))
    sap_error_code: Mapped[str | None] = mapped_column(String(10))
    sap_error_number: Mapped[str | None] = mapped_column(String(10))
    sap_response_message: Mapped[str | None] = mapped_column(String)

    queued_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=func.current_timestamp()
    )
    processing_started_at: Mapped[datetime | None] = mapped_column(DateTime)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime)
    next_retry_at: Mapped[datetime | None] = mapped_column(DateTime)

    # Relationships
    invoice = relationship("ModelInvoiceHeader", back_populates="post_queues")
    attempts = relationship(
        "ModelPostQueueAttempt", back_populates="queue", cascade="all, delete-orphan"
    )
    items = relationship(
        "ModelPostQueueItem", back_populates="queue", cascade="all, delete-orphan"
    )

    __table_args__ = ({"schema": settings.DATABASE_SCHEMA},)

    def __repr__(self):
        return f"<PostQueue(queue_id={self.queue_id}, posting_status='{self.posting_status}', posting_type='{self.posting_type}')>"


class ModelPostQueueItem(BaseAuditORM):
    """Posting queue items supporting both FI and MM posting structures"""

    __tablename__ = "post_queue_items"

    queue_item_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    queue_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{settings.DATABASE_SCHEMA}.post_queue.queue_id"),
        nullable=False,
    )
    invoice_item_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{settings.DATABASE_SCHEMA}.fact_invoice_items.invoice_item_id"),
        nullable=False,
    )
    result_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    line_number: Mapped[int] = mapped_column(Integer)

    # Common fields for both FI and MM
    sap_line_item: Mapped[int | None] = mapped_column(Integer, nullable=True)
    line_posting_status: Mapped[str] = mapped_column(String(20), default="pending")
    sap_line_response: Mapped[str | None] = mapped_column(String, nullable=True)

    # FI Invoice specific fields
    sap_gl_account: Mapped[str | None] = mapped_column(String(10), nullable=True)
    sap_cost_center: Mapped[str | None] = mapped_column(String(10), nullable=True)
    sap_internal_order: Mapped[str | None] = mapped_column(String(12), nullable=True)

    # MM Invoice specific fields (MIRO BAPI structure)
    sap_po_number: Mapped[str | None] = mapped_column(String(10), nullable=True)
    sap_po_item: Mapped[str | None] = mapped_column(String(5), nullable=True)
    sap_tax_code: Mapped[str | None] = mapped_column(String(2), nullable=True)
    sap_item_amount: Mapped[Decimal | None] = mapped_column(
        Numeric(15, 2), nullable=True
    )
    sap_quantity: Mapped[Decimal | None] = mapped_column(Numeric(15, 4), nullable=True)
    sap_po_unit: Mapped[str | None] = mapped_column(String(3), nullable=True)
    sap_ref_doc: Mapped[str | None] = mapped_column(String(10), nullable=True)
    sap_ref_doc_item: Mapped[str | None] = mapped_column(String(4), nullable=True)

    # Material and plant info
    sap_material_code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    sap_plant: Mapped[str | None] = mapped_column(String(4), nullable=True)
    sap_storage_location: Mapped[str | None] = mapped_column(String(4), nullable=True)

    # Relationships
    queue = relationship("ModelPostQueue", back_populates="items")
    invoice_item = relationship("ModelInvoiceItem", back_populates="post_queue_items")

    __table_args__ = ({"schema": settings.DATABASE_SCHEMA},)

    def __repr__(self):
        return f"<PostQueueItem(queue_item_id={self.queue_item_id}, line_posting_status='{self.line_posting_status}', sap_po_number='{self.sap_po_number}')>"


class ModelPostQueueAttempt(BaseAuditORM):
    """History log of each attempt to post invoice to SAP"""

    __tablename__ = "post_queue_attempts"

    attempt_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )

    queue_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{settings.DATABASE_SCHEMA}.post_queue.queue_id"),
        nullable=False,
    )

    attempt_no: Mapped[int] = mapped_column(Integer, nullable=False)
    attempt_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=func.current_timestamp()
    )

    request_payload: Mapped[Dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    response_payload: Mapped[Dict[str, Any] | None] = mapped_column(JSON, nullable=True)

    status: Mapped[str] = mapped_column(
        String(20), nullable=False
    )  # success, failed, timeout, etc.
    error_message: Mapped[str | None] = mapped_column(
        String, nullable=True
    )  # error reason

    # Relationships
    queue = relationship("ModelPostQueue", back_populates="attempts")

    __table_args__ = ({"schema": settings.DATABASE_SCHEMA},)

    def __repr__(self):
        return (
            f"<PostQueueAttempt(attempt_id={self.attempt_id}, "
            f"queue_id={self.queue_id}, status='{self.status}', attempt_no={self.attempt_no})>"
        )
