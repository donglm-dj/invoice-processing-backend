from datetime import date
from typing import Optional

from pydantic import Field

from app.schemas.base import BaseSchema


class SchemaSAPMaterialResponse(BaseSchema):
    """Schema mapping từ SAP API response về material"""

    material_code: str = Field(..., alias="MaterialNumber", max_length=40)
    material_short_name: Optional[str] = Field(
        None, alias="Description", max_length=40
    )
    material_long_name: Optional[str] = Field(
        None, alias="MaterialLongName", max_length=255
    )
    material_type: Optional[str] = Field(None, alias="MaterialType", max_length=10)
    material_group: Optional[str] = Field(None, alias="MaterialGroup", max_length=20)
    base_unit: Optional[str] = Field(None, alias="BaseUnit", max_length=10)
    created_date: Optional[date] = Field(None, alias="CreatedDate")
    updated_date: Optional[date] = Field(None, alias="UpdatedDate")

    class Config:
        populate_by_name = True
        str_strip_whitespace = True
