"""
Match Candidate Schemas
"""

from datetime import datetime
from decimal import Decimal
from typing import Optional
from uuid import UUID

from pydantic import Field

from app.database.schemas.base import BaseSchema


class MatchCandidateBase(BaseSchema):
    session_id: UUID
    invoice_id: UUID
    po_id: UUID
    candidate_score: Decimal = Field(ge=0, le=100)
    vendor_match_score: Optional[Decimal] = None
    amount_similarity_score: Optional[Decimal] = None
    date_proximity_score: Optional[Decimal] = None
    material_similarity_score: Optional[Decimal] = None


class MatchCandidateCreate(MatchCandidateBase):
    pass


class MatchCandidateUpdate(BaseSchema):
    candidate_score: Optional[Decimal] = None
    vendor_match_score: Optional[Decimal] = None
    amount_similarity_score: Optional[Decimal] = None
    date_proximity_score: Optional[Decimal] = None
    material_similarity_score: Optional[Decimal] = None
    is_selected: Optional[bool] = None
    selection_reason: Optional[str] = None


class MatchCandidate(MatchCandidateBase):
    candidate_id: UUID
    is_selected: bool = False
    selection_reason: Optional[str] = None
    is_active: bool = True
    created_at: datetime
    updated_at: datetime
    created_by: str
    updated_by: str