"""
Company Schema Definitions
File: app/schemas/main/schema_company.py
"""

import uuid
from datetime import datetime
from typing import Optional

from pydantic import Field, field_validator

from app.schemas.base import BaseSchema


class CompanyBase(BaseSchema):
    """Base Company schema with common fields"""

    company_code: str = Field(..., max_length=10, description="Company Code")
    company_short_name: str = Field(
        ..., max_length=35, description="Company Short Name"
    )
    company_full_name: str = Field(..., max_length=255, description="Company Full Name")
    company_address: str = Field(..., max_length=255, description="Company Address")
    company_tax_code: str = Field(..., max_length=20, description="Tax Code")
    is_holding_company: bool = Field(
        default=True,
        description="Whether this is a holding company (True/False)",
    )

    @field_validator("company_code", "company_tax_code")
    @classmethod
    def validate_no_whitespace(cls, v: str) -> str:
        """Validate no leading/trailing whitespace"""
        return v.strip()


class CompanyCreate(CompanyBase):
    """Schema for creating a new company"""

    pass


class CompanyUpdate(BaseSchema):
    """Schema for updating a company - all fields optional"""

    company_code: Optional[str] = Field(None, max_length=10)
    company_short_name: Optional[str] = Field(None, max_length=35)
    company_full_name: Optional[str] = Field(None, max_length=255)
    company_address: Optional[str] = Field(None, max_length=255)
    company_tax_code: Optional[str] = Field(None, max_length=20)
    is_holding_company: Optional[bool] = Field(None)


class CompanyResponse(CompanyBase):
    """Schema for company response"""

    id: uuid.UUID
    created_at: datetime
    updated_at: Optional[datetime]

    class Config:
        from_attributes = True


class CompanyListResponse(BaseSchema):
    """Schema for paginated company list response"""

    total: int
    page: int
    page_size: int
    items: list[CompanyResponse]
