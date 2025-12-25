"""
Match Request/Response Schemas
"""

from datetime import datetime
from decimal import Decimal
from typing import List, Optional
from uuid import UUID

from app.database.schemas.base import BaseSchema
from app.domain.enums import MatchingTypeEnum, SessionStatusEnum


# Request/Response Schemas
class MatchingRequest(BaseSchema):
    invoice_ids: List[UUID]
    rule_code: Optional[str] = None
    force_rematch: bool = False
    auto_approve: bool = True
    user_id: Optional[str] = None


class MatchingResponse(BaseSchema):
    session_ids: List[UUID]
    message: str
    total_invoices: int
    success_count: int
    failed_count: int
    warnings: List[str] = []


class SessionSummary(BaseSchema):
    session_id: UUID
    invoice_id: UUID
    invoice_number: str
    vendor_name: str
    matching_type: MatchingTypeEnum
    session_status: SessionStatusEnum
    total_lines: int
    matched_lines: int
    unmatched_lines: int
    overall_score: Optional[Decimal] = None
    auto_approved: bool
    requires_review: bool
    started_at: datetime
    completed_at: Optional[datetime] = None


class MatchingSummaryResponse(BaseSchema):
    sessions: List[SessionSummary]
    total_sessions: int
    completed_sessions: int
    pending_sessions: int
    failed_sessions: int