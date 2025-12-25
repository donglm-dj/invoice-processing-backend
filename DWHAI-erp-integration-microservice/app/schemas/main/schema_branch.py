"""
Branch Schema Definitions
File: app/schemas/main/schema_branch.py
"""

import uuid
from datetime import datetime
from typing import Optional

from pydantic import Field, field_validator

from app.schemas.base import BaseSchema


class BranchBase(BaseSchema):
    """Base Branch schema with common fields"""

    company_id: uuid.UUID = Field(..., description="Company ID")
    branch_code: str = Field(..., max_length=10, description="Branch Code")
    branch_short_name: str = Field(..., max_length=35, description="Branch Short Name")
    branch_full_name: str = Field(..., max_length=255, description="Branch Full Name")
    branch_address: str = Field(..., max_length=255, description="Branch Address")
    branch_tax_code: str = Field(..., max_length=20, description="Tax Code")
    region: Optional[str] = Field(None, max_length=50, description="Geographic region")
    country_code: Optional[str] = Field(
        None, max_length=3, description="ISO country code"
    )

    @field_validator("branch_code", "branch_tax_code")
    @classmethod
    def validate_no_whitespace(cls, v: str) -> str:
        """Validate no leading/trailing whitespace"""
        return v.strip()

    @field_validator("country_code")
    @classmethod
    def validate_country_code(cls, v: Optional[str]) -> Optional[str]:
        """Validate and uppercase country code"""
        if v is not None:
            v = v.strip().upper()
            if len(v) != 2 and len(v) != 3:
                raise ValueError("Country code must be 2 or 3 characters")
        return v


class BranchCreate(BranchBase):
    """Schema for creating a new branch"""

    pass


class BranchUpdate(BaseSchema):
    """Schema for updating a branch - all fields optional"""

    company_id: Optional[uuid.UUID] = Field(None)
    branch_code: Optional[str] = Field(None, max_length=10)
    branch_short_name: Optional[str] = Field(None, max_length=35)
    branch_full_name: Optional[str] = Field(None, max_length=255)
    branch_address: Optional[str] = Field(None, max_length=255)
    branch_tax_code: Optional[str] = Field(None, max_length=20)
    region: Optional[str] = Field(None, max_length=50)
    country_code: Optional[str] = Field(None, max_length=3)

    @field_validator("branch_code", "branch_tax_code")
    @classmethod
    def validate_no_whitespace(cls, v: Optional[str]) -> Optional[str]:
        """Validate no leading/trailing whitespace"""
        return v.strip() if v is not None else None

    @field_validator("country_code")
    @classmethod
    def validate_country_code(cls, v: Optional[str]) -> Optional[str]:
        """Validate and uppercase country code"""
        if v is not None:
            v = v.strip().upper()
            if len(v) != 2 and len(v) != 3:
                raise ValueError("Country code must be 2 or 3 characters")
        return v


class BranchResponse(BranchBase):
    """Schema for branch response"""

    id: uuid.UUID
    created_at: datetime
    updated_at: Optional[datetime]

    class Config:
        from_attributes = True


class BranchListResponse(BaseSchema):
    """Schema for paginated branch list response"""

    total: int
    page: int
    page_size: int
    items: list[BranchResponse]
