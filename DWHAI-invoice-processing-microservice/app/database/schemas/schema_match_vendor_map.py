"""
Match Mapping Schemas (Material and Vendor)
"""

from datetime import datetime
from decimal import Decimal
from typing import Optional
from uuid import UUID

from pydantic import Field

from app.database.schemas.base import BaseSchema


class MatchVendorMapBase(BaseSchema):
    company_code: Optional[str] = None
    invoice_vendor_name: str
    vendor_tax_code: Optional[str] = None
    vendor_code: str
    confidence_score: Decimal = Field(default=Decimal("1.0"), ge=0, le=1)
    mapping_source: str = "manual"


class MatchVendorMapCreate(MatchVendorMapBase):
    pass


class MatchVendorMapUpdate(BaseSchema):
    invoice_vendor_name: Optional[str] = None
    vendor_tax_code: Optional[str] = None
    vendor_code: Optional[str] = None
    confidence_score: Optional[Decimal] = None
    mapping_source: Optional[str] = None


class MatchVendorMap(MatchVendorMapBase):
    mapping_id: UUID
    is_active: bool = True
    created_at: datetime
    updated_at: datetime
    created_by: str
    updated_by: str