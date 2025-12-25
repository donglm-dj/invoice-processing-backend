"""
Match Mapping Schemas (Material and Vendor)
"""

from datetime import datetime
from decimal import Decimal
from typing import Optional
from uuid import UUID

from pydantic import Field

from app.database.schemas.base import BaseSchema


class MatchMaterialMapBase(BaseSchema):
    company_code: Optional[str] = None
    vendor_tax_code: Optional[str] = None
    invoice_product_name: str
    material_code: str
    confidence_score: Decimal = Field(default=Decimal("1.0"), ge=0, le=1)
    mapping_source: str = "manual"


class MatchMaterialMapCreate(MatchMaterialMapBase):
    pass


class MatchMaterialMapUpdate(BaseSchema):
    invoice_product_name: Optional[str] = None
    material_code: Optional[str] = None
    confidence_score: Optional[Decimal] = None
    mapping_source: Optional[str] = None


class MatchMaterialMap(MatchMaterialMapBase):
    mapping_id: UUID
    is_active: bool = True
    created_at: datetime
    updated_at: datetime
    created_by: str
    updated_by: str