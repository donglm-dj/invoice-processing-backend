"""
Team Schema Definitions
File: app/schemas/main/schema_team.py
"""

import uuid
from datetime import datetime
from typing import Optional

from pydantic import Field, field_validator

from app.schemas.base import BaseSchema


class TeamBase(BaseSchema):
    """Base Team schema with common fields"""

    company_id: uuid.UUID = Field(..., description="Company ID")
    team_code: str = Field(..., max_length=10, description="Team Code")
    team_short_name: str = Field(..., max_length=35, description="Team Short Name")
    team_full_name: str = Field(..., max_length=255, description="Team Full Name")
    team_function: Optional[str] = Field(
        None, max_length=50, description="Primary function of the team"
    )
    manager_name: Optional[str] = Field(
        None, max_length=100, description="Team manager name"
    )

    @field_validator("team_code")
    @classmethod
    def validate_no_whitespace(cls, v: str) -> str:
        """Validate no leading/trailing whitespace"""
        return v.strip()

    @field_validator("team_function")
    @classmethod
    def validate_team_function(cls, v: Optional[str]) -> Optional[str]:
        """Validate and uppercase team function"""
        if v is not None:
            v = v.strip().upper()
        return v

    @field_validator("manager_name")
    @classmethod
    def validate_manager_name(cls, v: Optional[str]) -> Optional[str]:
        """Validate and title case manager name"""
        if v is not None:
            v = v.strip()
        return v


class TeamCreate(TeamBase):
    """Schema for creating a new team"""

    pass


class TeamUpdate(BaseSchema):
    """Schema for updating a team - all fields optional"""

    company_id: Optional[uuid.UUID] = Field(None)
    team_code: Optional[str] = Field(None, max_length=10)
    team_short_name: Optional[str] = Field(None, max_length=35)
    team_full_name: Optional[str] = Field(None, max_length=255)
    team_function: Optional[str] = Field(None, max_length=50)
    manager_name: Optional[str] = Field(None, max_length=100)

    @field_validator("team_code")
    @classmethod
    def validate_no_whitespace(cls, v: Optional[str]) -> Optional[str]:
        """Validate no leading/trailing whitespace"""
        return v.strip() if v is not None else None

    @field_validator("team_function")
    @classmethod
    def validate_team_function(cls, v: Optional[str]) -> Optional[str]:
        """Validate and uppercase team function"""
        if v is not None:
            v = v.strip().upper()
        return v

    @field_validator("manager_name")
    @classmethod
    def validate_manager_name(cls, v: Optional[str]) -> Optional[str]:
        """Validate and title case manager name"""
        if v is not None:
            v = v.strip()
        return v


class TeamResponse(TeamBase):
    """Schema for team response"""

    id: uuid.UUID
    created_at: datetime
    updated_at: Optional[datetime]

    class Config:
        from_attributes = True


class TeamListResponse(BaseSchema):
    """Schema for paginated team list response"""

    total: int
    page: int
    page_size: int
    items: list[TeamResponse]
