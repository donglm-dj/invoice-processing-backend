from datetime import date
from typing import Optional

from pydantic import Field

from app.schemas.base import BaseSchema


class SchemaSAPVendorResponse(BaseSchema):
    """Schema mapping từ SAP API response về vendor"""

    vendor_code: str = Field(..., alias="Supplier", max_length=10)
    vendor_short_name: Optional[str] = Field(
        None, alias="SupplierName", max_length=255
    )
    vendor_full_name: Optional[str] = Field(
        None, alias="SupplierFullName", max_length=255
    )
    vendor_address: Optional[str] = Field(None, alias="SupplierAddress", max_length=255)
    vendor_tax_code: Optional[str] = Field(None, alias="TaxNumber1", max_length=20)
    created_date: Optional[date] = Field(None, alias="CreationDate")

    class Config:
        populate_by_name = True
        str_strip_whitespace = True
