"""
Match Session Schemas
"""

from datetime import datetime
from decimal import Decimal
from typing import Optional
from uuid import UUID, uuid4

from pydantic import Field

from app.database.schemas.base import BaseSchema
from app.domain.enums import MatchingTypeEnum, SessionStatusEnum


class MatchSessionBase(BaseSchema):
    invoice_id: UUID
    rule_id: UUID
    matching_type: MatchingTypeEnum
    total_invoice_lines: int


class MatchSessionCreate(MatchSessionBase):
    session_id: UUID = Field(default_factory=uuid4)


class MatchSessionUpdate(BaseSchema):
    session_status: Optional[SessionStatusEnum] = None
    matched_lines: Optional[int] = None
    unmatched_lines: Optional[int] = None
    overall_matching_score: Optional[Decimal] = None
    auto_approved: Optional[bool] = None
    completed_at: Optional[datetime] = None


class MatchSession(MatchSessionBase):
    session_id: UUID
    session_status: SessionStatusEnum = SessionStatusEnum.IN_PROGRESS
    matched_lines: int = 0
    unmatched_lines: int = 0
    overall_matching_score: Optional[Decimal] = None
    auto_approved: bool = False
    requires_manual_review: bool = False
    manual_review_reason: Optional[str] = None
    started_at: datetime
    completed_at: Optional[datetime] = None
    reviewed_at: Optional[datetime] = None
    reviewed_by: Optional[str] = None
    review_comments: Optional[str] = None
    is_active: bool = True
    created_at: datetime
    updated_at: datetime
    created_by: str = "system"
    updated_by: str = "system"