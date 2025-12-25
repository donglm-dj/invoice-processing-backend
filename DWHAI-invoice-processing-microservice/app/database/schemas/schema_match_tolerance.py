# app/database/schemas/schema_match_tolerance.py
"""
Match Tolerance Schemas
"""

from datetime import datetime
from decimal import Decimal
from typing import Optional
from uuid import UUID

from pydantic import Field, model_validator

from app.database.schemas.base import BaseSchema
from app.domain.enums import ToleranceTypeEnum


class MatchToleranceBase(BaseSchema):
    field_name: str
    tolerance_type: ToleranceTypeEnum
    tolerance_value: Optional[Decimal] = None
    is_mandatory: bool = True
    weight: Decimal = Field(default=Decimal("1.0"), ge=0, le=10)

    @model_validator(mode="after")
    def validate_tolerance_values(self) -> "MatchToleranceBase":
        if self.tolerance_value is not None:
            if self.tolerance_type == ToleranceTypeEnum.PERCENTAGE:
                if self.tolerance_value < 0 or self.tolerance_value > 100:
                    raise ValueError("Percentage tolerance must be between 0 and 100")
            elif self.tolerance_type == ToleranceTypeEnum.ABSOLUTE:
                if self.tolerance_value < 0:
                    raise ValueError("Absolute tolerance must be non-negative")
        return self


class MatchToleranceForRuleCreate(MatchToleranceBase):
    """Tolerance schema for creating within a rule (no rule_id needed)"""
    pass


class MatchToleranceCreate(MatchToleranceBase):
    """Tolerance schema for creating standalone (rule_id required)"""
    rule_id: UUID


class MatchToleranceUpdate(BaseSchema):
    field_name: Optional[str] = None
    tolerance_type: Optional[ToleranceTypeEnum] = None
    tolerance_value: Optional[Decimal] = None
    is_mandatory: Optional[bool] = None
    weight: Optional[Decimal] = None

    @model_validator(mode="after")
    def validate_tolerance_values(self) -> "MatchToleranceUpdate":
        if self.tolerance_value is not None and self.tolerance_type is not None:
            if self.tolerance_type == ToleranceTypeEnum.PERCENTAGE:
                if self.tolerance_value < 0 or self.tolerance_value > 100:
                    raise ValueError("Percentage tolerance must be between 0 and 100")
            elif self.tolerance_type == ToleranceTypeEnum.ABSOLUTE:
                if self.tolerance_value < 0:
                    raise ValueError("Absolute tolerance must be non-negative")
        return self


class MatchTolerance(MatchToleranceBase):
    tolerance_id: UUID
    rule_id: UUID
    is_active: bool = True
    created_at: datetime
    updated_at: datetime
    created_by: str
    updated_by: str