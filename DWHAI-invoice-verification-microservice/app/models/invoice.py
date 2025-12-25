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
    Numeric,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.models.base import BaseAuditORM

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
        String(20), nullable=False
    )

    approval_status: Mapped[str] = mapped_column(
        String(20), nullable=False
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
        String(20), nullable=False
    )
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    approved_by: Mapped[Optional[str]] = mapped_column(String(50))
    approval_comments: Mapped[Optional[str]] = mapped_column(Text)

    # Posting Info
    posting_status: Mapped[str] = mapped_column(
        String(20)
    )
    posted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    posted_by: Mapped[Optional[str]] = mapped_column(String(50))
    posted_document_number: Mapped[Optional[str]] = mapped_column(String(20))    

    __table_args__ = ({"schema": "integration"},)



