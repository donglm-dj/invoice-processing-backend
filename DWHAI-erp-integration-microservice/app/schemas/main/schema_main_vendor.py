import uuid
from datetime import date, datetime
from typing import Optional

from app.schemas.base import BaseSchema


class SchemaVendorCreate(BaseSchema):
    vendor_code: str
    vendor_short_name: Optional[str] = None
    vendor_full_name: Optional[str] = None
    vendor_address: Optional[str] = None
    vendor_tax_code: Optional[str] = None

    contact_person: Optional[str] = None
    contact_email: Optional[str] = None
    contact_phone: Optional[str] = None

    # Business classification
    vendor_category: Optional[str] = None
    payment_terms: Optional[str] = None
    currency_code: Optional[str] = None
    country_code: Optional[str] = None

    # Risk and compliance
    risk_rating: Optional[str] = None
    is_blocked: Optional[bool] = None

    created_date: Optional[date] = None
    effective_from: date
    effective_to: Optional[date] = None

    class Config:
        from_attributes = True


class SchemaVendorResponse(BaseSchema):
    """Schema for Vendor response"""

    id: uuid.UUID
    vendor_code: str
    vendor_short_name: Optional[str] = None
    vendor_full_name: Optional[str] = None
    vendor_address: Optional[str] = None
    vendor_tax_code: Optional[str] = None

    contact_person: Optional[str] = None
    contact_email: Optional[str] = None
    contact_phone: Optional[str] = None

    # Business classification
    vendor_category: Optional[str] = None
    payment_terms: Optional[str] = None
    currency_code: Optional[str] = None
    country_code: Optional[str] = None

    # Risk and compliance
    risk_rating: Optional[str] = None
    is_blocked: Optional[bool] = None

    created_date: Optional[date] = None
    effective_from: date
    effective_to: Optional[date] = None

    # Audit fields
    batch_id: Optional[str] = None
    source_system: str
    is_active: bool
    created_at: datetime
    updated_at: Optional[datetime] = None
    sync_timestamp: datetime

    class Config:
        from_attributes = True


class SchemaVendorSummary(BaseSchema):
    """Schema for Vendor summary (minimal info)"""

    id: uuid.UUID
    vendor_code: str
    vendor_short_name: Optional[str] = None
    vendor_full_name: Optional[str] = None
    vendor_tax_code: Optional[str] = None
    is_active: bool

    class Config:
        from_attributes = True


class SchemaVendorStatistics(BaseSchema):
    """Schema for Vendor statistics"""

    total_vendors: int
    active_vendors: int
    inactive_vendors: int

    class Config:
        from_attributes = True
