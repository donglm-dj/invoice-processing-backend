"""
Department Schema Definitions
File: app/schemas/main/schema_department.py
"""

import uuid
from datetime import datetime
from typing import Optional

from pydantic import Field, field_validator

from app.schemas.base import BaseSchema


class DepartmentBase(BaseSchema):
    """Base Department schema with common fields"""

    company_id: uuid.UUID = Field(..., description="Company ID")
    department_code: str = Field(..., max_length=10, description="Department Code")
    department_short_name: str = Field(
        ..., max_length=35, description="Department Short Name"
    )
    department_full_name: str = Field(
        ..., max_length=255, description="Department Full Name"
    )
    department_type: Optional[str] = Field(
        None,
        max_length=20,
        description="Department type (e.g., OPERATIONS, SUPPORT, MANAGEMENT)",
    )
    cost_center: Optional[str] = Field(
        None, max_length=20, description="Associated cost center code"
    )

    @field_validator("department_code", "cost_center")
    @classmethod
    def validate_no_whitespace(cls, v: Optional[str]) -> Optional[str]:
        """Validate no leading/trailing whitespace"""
        return v.strip() if v is not None else None

    @field_validator("department_type")
    @classmethod
    def validate_department_type(cls, v: Optional[str]) -> Optional[str]:
        """Validate and uppercase department type"""
        if v is not None:
            v = v.strip().upper()
        return v


class DepartmentCreate(DepartmentBase):
    """Schema for creating a new department"""

    pass


class DepartmentUpdate(BaseSchema):
    """Schema for updating a department - all fields optional"""

    company_id: Optional[uuid.UUID] = Field(None)
    department_code: Optional[str] = Field(None, max_length=10)
    department_short_name: Optional[str] = Field(None, max_length=35)
    department_full_name: Optional[str] = Field(None, max_length=255)
    department_type: Optional[str] = Field(None, max_length=20)
    cost_center: Optional[str] = Field(None, max_length=20)

    @field_validator("department_code", "cost_center")
    @classmethod
    def validate_no_whitespace(cls, v: Optional[str]) -> Optional[str]:
        """Validate no leading/trailing whitespace"""
        return v.strip() if v is not None else None

    @field_validator("department_type")
    @classmethod
    def validate_department_type(cls, v: Optional[str]) -> Optional[str]:
        """Validate and uppercase department type"""
        if v is not None:
            v = v.strip().upper()
        return v


class DepartmentResponse(DepartmentBase):
    """Schema for department response"""

    id: uuid.UUID
    created_at: datetime
    updated_at: Optional[datetime]

    class Config:
        from_attributes = True


class DepartmentListResponse(BaseSchema):
    """Schema for paginated department list response"""

    total: int
    page: int
    page_size: int
    items: list[DepartmentResponse]
