from datetime import date
from typing import Optional

from app.schemas.base import BaseSchema


class SchemaVendorStagingCreate(BaseSchema):
    vendor_code: str
    vendor_short_name: Optional[str] = None
    vendor_full_name: Optional[str] = None
    vendor_address: Optional[str] = None
    vendor_tax_code: Optional[str] = None
    created_date: Optional[date] = None

    batch_id: Optional[str] = None
    source_system: str = "SAP"

    class Config:
        from_attributes = True


class SchemaVendorStagingResponse(SchemaVendorStagingCreate):
    is_active: str
    created_at: date
    updated_at: date
    sync_timestamp: date
