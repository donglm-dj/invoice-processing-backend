from datetime import date

from sqlalchemy import Date, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.config import settings
from app.database.models.base import AuditMixin, BaseORM


class ModelVendorStaging(BaseORM, AuditMixin):
    """Vendor Staging Table - Raw data from SAP"""

    __tablename__ = "staging_vendor"

    vendor_code: Mapped[str] = mapped_column(
        String(10), nullable=False, comment="Vendor Code (LIFNR)"
    )
    vendor_short_name: Mapped[str] = mapped_column(
        String(255), nullable=True, comment="Vendor Short Name (NAME1)"
    )
    vendor_full_name: Mapped[str] = mapped_column(
        String(255), nullable=True, comment="Vendor Full Name (NAME2+NAME3+NAME4)"
    )
    vendor_address: Mapped[str] = mapped_column(
        String(255), nullable=True, comment="Vendor Address (Concatenated ADRC fields)"
    )
    vendor_tax_code: Mapped[str] = mapped_column(
        String(20), nullable=True, comment="Vendor Tax Code (TAXNUM)"
    )
    created_date: Mapped[date] = mapped_column(Date, comment="Created Date (ERDAT)")

    __table_args__ = (
        Index("idx_vendor_stg_code", "vendor_code"),
        Index("idx_vendor_stg_tax", "vendor_tax_code"),
        Index("idx_vendor_stg_created_date", "created_date"),
        Index("idx_vendor_stg_batch", "batch_id"),
        Index("idx_vendor_stg_sync", "sync_timestamp"),
        {"schema": settings.DATABASE_SCHEMA},
    )
