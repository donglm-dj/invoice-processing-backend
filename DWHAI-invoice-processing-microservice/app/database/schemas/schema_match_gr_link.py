# app/database/schemas/schema_match_gr_link.py

"""
Match GR Link Schemas
"""

from datetime import datetime
from decimal import Decimal
from typing import Optional
from uuid import UUID

from pydantic import Field

from app.database.schemas.base import BaseSchema
from app.domain.enums import MatchTypeEnum


class MatchGRLinkBase(BaseSchema):
    session_id: UUID
    invoice_item_id: UUID
    gr_id: UUID
    gr_item_id: UUID
    match_score: Decimal = Field(ge=0, le=100)
    match_type: MatchTypeEnum = MatchTypeEnum.AUTO
    allocated_quantity: Optional[Decimal] = None
    allocated_amount: Optional[Decimal] = None

    gr_number: Optional[str] = None
    gr_item_number: Optional[str] = None
    gr_movement_type: Optional[str] = None
    reference_document_number: Optional[str] = None
    reference_item: Optional[str] = None


class MatchGRLinkCreate(MatchGRLinkBase):
    result_id: Optional[UUID] = None
    po_match_id: Optional[UUID] = None


class MatchGRLinkUpdate(BaseSchema):
    match_score: Optional[Decimal] = None
    match_type: Optional[MatchTypeEnum] = None
    match_status: Optional[str] = None
    allocated_quantity: Optional[Decimal] = None
    allocated_amount: Optional[Decimal] = None


class MatchGRLink(MatchGRLinkBase):
    match_id: UUID
    result_id: Optional[UUID] = None
    po_match_id: Optional[UUID] = None
    match_status: str = "active"
    is_active: bool = True
    created_at: datetime
    updated_at: datetime
    created_by: str = "system"
    updated_by: str = "system"


class MatchGRLinkWithDetails(BaseSchema):
    """GR Link with extended GR item details from API"""

    # Base fields from database
    match_id: UUID
    session_id: UUID
    invoice_item_id: UUID
    gr_id: UUID
    gr_item_id: UUID
    result_id: Optional[UUID] = None
    po_match_id: Optional[UUID] = None
    match_score: Decimal
    match_type: str
    match_status: str = "active"
    allocated_quantity: Optional[Decimal] = None
    allocated_amount: Optional[Decimal] = None
    gr_number: Optional[str] = None
    gr_item_number: Optional[str] = None
    gr_movement_type: Optional[str] = None
    reference_document_number: Optional[str] = None
    reference_item: Optional[str] = None
    is_active: bool = True
    created_at: datetime
    updated_at: datetime
    created_by: str = "system"
    updated_by: str = "system"

    # Extended fields from GR Item API
    material_document_number: Optional[str] = None
    item_number: Optional[str] = None
    material_number: Optional[str] = None
    plant: Optional[str] = None
