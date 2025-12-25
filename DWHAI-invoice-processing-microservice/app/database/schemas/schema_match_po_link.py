# app/database/schemas/schema_match_po_link.py

"""
Match PO Link Schemas
"""

from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, Optional
from uuid import UUID
from pydantic import Field

from app.database.schemas.base import BaseSchema
from app.domain.enums import MatchTypeEnum


class MatchPOLinkBase(BaseSchema):
    session_id: UUID
    invoice_item_id: UUID
    po_id: UUID
    po_item_id: UUID
    match_score: Decimal = Field(ge=0, le=100)
    score_components: Optional[Dict[str, Any]] = None
    allocation_rank: Optional[int] = None
    allocation_reason: Optional[str] = None
    match_type: MatchTypeEnum = MatchTypeEnum.AUTO
    allocated_quantity: Optional[Decimal] = None
    allocated_amount: Optional[Decimal] = None


class MatchPOLinkCreate(MatchPOLinkBase):
    result_id: Optional[UUID] = None


class MatchPOLinkUpdate(BaseSchema):
    match_score: Optional[Decimal] = None
    match_type: Optional[MatchTypeEnum] = None
    match_status: Optional[str] = None
    allocated_quantity: Optional[Decimal] = None
    allocated_amount: Optional[Decimal] = None
    quantity_variance: Optional[Decimal] = None
    price_variance: Optional[Decimal] = None
    amount_variance: Optional[Decimal] = None
    within_tolerance: Optional[bool] = None
    tolerance_violations: Optional[Dict[str, Any]] = None


class MatchPOLink(MatchPOLinkBase):
    match_id: UUID
    result_id: Optional[UUID] = None
    match_status: str = "active"
    quantity_variance: Optional[Decimal] = None
    price_variance: Optional[Decimal] = None
    amount_variance: Optional[Decimal] = None
    within_tolerance: bool = True
    tolerance_violations: Optional[Dict[str, Any]] = None
    is_active: bool = True
    created_at: datetime
    updated_at: datetime
    created_by: str = "system"
    updated_by: str = "system"


class MatchPOLinkWithDetails(BaseSchema):
    """PO Link with extended PO item details from API"""

    # Base fields from database
    match_id: UUID
    session_id: UUID
    invoice_item_id: UUID
    po_id: UUID
    po_item_id: UUID
    result_id: Optional[UUID] = None
    match_score: Decimal
    match_type: str
    match_status: str = "active"
    allocated_quantity: Optional[Decimal] = None
    allocated_amount: Optional[Decimal] = None
    quantity_variance: Optional[Decimal] = None
    price_variance: Optional[Decimal] = None
    amount_variance: Optional[Decimal] = None
    within_tolerance: bool = True
    tolerance_violations: Optional[dict] = None
    is_active: bool = True
    created_at: datetime
    updated_at: datetime
    created_by: str = "system"
    updated_by: str = "system"

    # Extended fields from PO Item API
    po_number: Optional[str] = None
    item_number: Optional[str] = None
    material_number: Optional[str] = None
    plant: Optional[str] = None
    order_unit: Optional[str] = None
    tax_code: Optional[str] = None
