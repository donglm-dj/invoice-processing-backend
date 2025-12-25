from datetime import date
from typing import Optional

from sqlalchemy import Boolean, Date, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.config import settings
from app.database.models.base import AuditMixin, BaseORM


class ModelVendor(BaseORM, AuditMixin):
    """Vendor Dimension Table - Processed master data"""

    __tablename__ = "dim_vendor"

    vendor_code: Mapped[str] = mapped_column(
        String(10), nullable=False, comment="Vendor Code"
    )
    vendor_short_name: Mapped[str] = mapped_column(String(255), nullable=True)
    vendor_full_name: Mapped[str] = mapped_column(String(255), nullable=True)
    vendor_address: Mapped[str] = mapped_column(String(255), nullable=True)
    vendor_tax_code: Mapped[str] = mapped_column(String(20), nullable=True)
    created_date: Mapped[date] = mapped_column(Date)

    contact_person: Mapped[Optional[str]] = mapped_column(
        String(100), nullable=True, comment="Primary contact person"
    )
    contact_email: Mapped[Optional[str]] = mapped_column(
        String(100), nullable=True, comment="Primary contact email"
    )
    contact_phone: Mapped[Optional[str]] = mapped_column(
        String(20), nullable=True, comment="Primary contact phone"
    )

    # Business classification
    vendor_category: Mapped[Optional[str]] = mapped_column(
        String(20),
        nullable=True,
        index=True,
        comment="Vendor category (e.g., GOODS, SERVICES, BOTH)",
    )
    payment_terms: Mapped[Optional[str]] = mapped_column(
        String(10), nullable=True, comment="Default payment terms"
    )
    currency_code: Mapped[Optional[str]] = mapped_column(
        String(3), nullable=True, comment="Default currency for transactions"
    )
    country_code: Mapped[Optional[str]] = mapped_column(
        String(3), nullable=True, index=True, comment="Vendor country code"
    )

    # Risk and compliance
    risk_rating: Mapped[Optional[str]] = mapped_column(
        String(10), nullable=True, comment="Vendor risk rating (LOW, MEDIUM, HIGH)"
    )
    is_blocked: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        comment="Is vendor blocked",
    )

    # SCD Type 2 fields (bạn có thể bỏ nếu chỉ muốn snapshot)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)

    __table_args__ = (
        Index("idx_vendor_code", "vendor_code"),
        Index("idx_vendor_tax_code", "vendor_tax_code"),
        Index("idx_vendor_active", "is_active"),
        {"schema": settings.DATABASE_SCHEMA},
    )
