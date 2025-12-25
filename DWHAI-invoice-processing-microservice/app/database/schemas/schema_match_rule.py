# app/database/schemas/schema_match_rule.py
"""
Match Rule Schemas
"""

from datetime import datetime
from typing import List, Optional
from uuid import UUID

from app.database.schemas.base import BaseSchema
from app.database.schemas.schema_match_tolerance import (
    MatchTolerance,
    MatchToleranceForRuleCreate,
)
from app.domain.enums import MatchingTypeEnum


class MatchRuleBase(BaseSchema):
    rule_code: str
    rule_name: str
    description: Optional[str] = None
    company_code: Optional[str] = None
    branch_code: Optional[str] = None
    department_code: Optional[str] = None
    team_code: Optional[str] = None
    invoice_type: Optional[str] = None
    matching_type: MatchingTypeEnum
    priority_order: int = 0


class MatchRuleCreate(MatchRuleBase):
    tolerances: Optional[List[MatchToleranceForRuleCreate]] = []


class MatchRuleUpdate(BaseSchema):
    rule_code: Optional[str] = None
    rule_name: Optional[str] = None
    description: Optional[str] = None
    company_code: Optional[str] = None
    branch_code: Optional[str] = None
    department_code: Optional[str] = None
    team_code: Optional[str] = None
    invoice_type: Optional[str] = None
    matching_type: Optional[MatchingTypeEnum] = None
    priority_order: Optional[int] = None


class MatchRule(MatchRuleBase):
    rule_id: UUID
    is_active: bool = True
    created_at: datetime
    updated_at: datetime
    created_by: str
    updated_by: str
    tolerances: List[MatchTolerance] = []