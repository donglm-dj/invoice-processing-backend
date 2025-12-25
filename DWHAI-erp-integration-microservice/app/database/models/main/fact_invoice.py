"""
Invoice Models Module

SQLAlchemy 2.0 style models for invoice data
"""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.config import settings
from app.database.models.base import BaseAuditORM
from app.domain.enums import (
    ApprovalStatusEnum,
    ApprovalTypeEnum,
    HeaderMatchingStatusEnum,
    ItemMatchingStatusEnum,
    PostingStatusEnum,
)


class ModelInvoiceHeader(BaseAuditORM):
    """Invoice header information"""

    __tablename__: str = "fact_invoice_header"

    invoice_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    company_code: Mapped[Optional[str]] = mapped_column(String(20))
    branch_code: Mapped[Optional[str]] = mapped_column(String(20))
    department_code: Mapped[Optional[str]] = mapped_column(String(20))
    team_code: Mapped[Optional[str]] = mapped_column(String(20))
    invoice_type: Mapped[str] = mapped_column(String(20), nullable=False)
    vendor_tax_code: Mapped[str] = mapped_column(String(20), nullable=False)
    vendor_name: Mapped[str] = mapped_column(String(255), nullable=False)
    vendor_address: Mapped[Optional[str]] = mapped_column(String(255))
    buyer_tax_code: Mapped[str] = mapped_column(String(20), nullable=False)
    buyer_name: Mapped[Optional[str]] = mapped_column(String(255))
    buyer_address: Mapped[Optional[str]] = mapped_column(String(255))
    invoice_number: Mapped[str] = mapped_column(String(50), nullable=False)
    template_code: Mapped[str] = mapped_column(String(20), nullable=False)
    invoice_series: Mapped[str] = mapped_column(String(20), nullable=False)
    issued_date: Mapped[date] = mapped_column(Date, nullable=False)
    received_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    currency_code: Mapped[str] = mapped_column(String(10), default="VND")
    total_amount_before_vat: Mapped[Optional[Decimal]] = mapped_column(Numeric)
    total_vat_amount: Mapped[Optional[Decimal]] = mapped_column(Numeric)
    total_amount_after_vat: Mapped[Optional[Decimal]] = mapped_column(Numeric)
    vat_rate_summary: Mapped[Optional[dict]] = mapped_column(JSONB)
    signature_valid: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    verified_by_gdt: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )

    # Status fields
    matching_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default=HeaderMatchingStatusEnum.NOT_STARTED.value
    )

    approval_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default=ApprovalStatusEnum.PENDING.value
    )

    # Matching Info
    matching_type: Mapped[Optional[str]] = mapped_column(String(20))
    matching_rule_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True))
    matching_score: Mapped[Optional[Decimal]] = mapped_column(Numeric(5, 2))
    matching_completed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True)
    )
    matching_completed_by: Mapped[Optional[str]] = mapped_column(String(50))

    # Approval Info
    approval_type: Mapped[str] = mapped_column(
        String(20), nullable=False, default=ApprovalTypeEnum.AUTO.value
    )
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    approved_by: Mapped[Optional[str]] = mapped_column(String(50))
    approval_comments: Mapped[Optional[str]] = mapped_column(Text)

    # Posting Info
    posting_status: Mapped[str] = mapped_column(
        String(20), default=PostingStatusEnum.PENDING.value
    )
    posted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    posted_by: Mapped[Optional[str]] = mapped_column(String(50))
    posted_document_number: Mapped[Optional[str]] = mapped_column(String(20))

    # Relationships
    items = relationship(
        "ModelInvoiceItem", back_populates="header", cascade="all, delete-orphan"
    )
    post_queues = relationship("ModelPostQueue", back_populates="invoice")

    __table_args__ = ({"schema": settings.DATABASE_SCHEMA},)

    def __repr__(self) -> str:
        return (
            f"<InvoiceHeader(invoice_id={self.invoice_id}, "
            f"invoice_number='{self.invoice_number}', vendor_name='{self.vendor_name}')>"
        )


class ModelInvoiceItem(BaseAuditORM):
    """Invoice line items"""

    __tablename__: str = "fact_invoice_items"

    invoice_item_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    invoice_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{settings.DATABASE_SCHEMA}.fact_invoice_header.invoice_id"),
        nullable=False,
    )
    line_number: Mapped[Optional[int]] = mapped_column(Integer)
    product_code: Mapped[Optional[str]] = mapped_column(String(50))
    product_name: Mapped[str] = mapped_column(String(255), nullable=False)
    unit_name: Mapped[Optional[str]] = mapped_column(String(50))
    quantity: Mapped[Decimal] = mapped_column(Numeric, default=0)
    unit_price: Mapped[Decimal] = mapped_column(Numeric, default=0)
    amount_before_vat: Mapped[Optional[Decimal]] = mapped_column(Numeric)
    vat_rate: Mapped[Optional[Decimal]] = mapped_column(Numeric)
    vat_amount: Mapped[Optional[Decimal]] = mapped_column(Numeric)
    amount_after_vat: Mapped[Optional[Decimal]] = mapped_column(Numeric)
    promotion_flag: Mapped[bool] = mapped_column(Boolean, default=False)
    line_type: Mapped[str] = mapped_column(String(20), default="goods")
    barcode: Mapped[Optional[str]] = mapped_column(String(50))

    # Matching Results
    line_matching_score: Mapped[Optional[Decimal]] = mapped_column(Numeric(5, 2))
    matching_count: Mapped[int] = mapped_column(Integer, default=0)
    best_match_score: Mapped[Optional[Decimal]] = mapped_column(Numeric(5, 2))
    variance_amount: Mapped[Optional[Decimal]] = mapped_column(Numeric(15, 2))
    variance_percentage: Mapped[Optional[Decimal]] = mapped_column(Numeric(5, 2))
    tolerance_status: Mapped[str] = mapped_column(
        String(20), default="within_tolerance"
    )

    # Status fields
    matching_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default=ItemMatchingStatusEnum.PENDING.value
    )

    # Manual matching tracking
    manual_matched_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True)
    )
    manual_matched_by: Mapped[Optional[str]] = mapped_column(String(50))
    manual_matching_reason: Mapped[Optional[str]] = mapped_column(Text)

    # Auto matching tracking
    auto_matched_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    auto_matching_session_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True)
    )

    # Relationships
    header = relationship("ModelInvoiceHeader", back_populates="items")
    post_queue_items = relationship("ModelPostQueueItem", back_populates="invoice_item")

    __table_args__ = ({"schema": settings.DATABASE_SCHEMA},)

    def __repr__(self) -> str:
        return (
            f"<InvoiceItem(invoice_item_id={self.invoice_item_id}, "
            f"product_name='{self.product_name}', quantity={self.quantity})>"
        )
