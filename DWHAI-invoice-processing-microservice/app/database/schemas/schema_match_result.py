# app/database/schemas/schema_match_result.py
"""
Match Result Schemas
"""

from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional
from uuid import UUID

from pydantic import Field

from app.database.schemas.base import BaseSchema
from app.database.schemas.schema_match_gr_link import MatchGRLink
from app.database.schemas.schema_match_po_link import MatchPOLink
from app.domain.enums import ItemMatchingStatusEnum


class MatchResultBase(BaseSchema):
    session_id: UUID
    invoice_item_id: UUID
    total_po_matches: int = 0
    total_gr_matches: int = 0
    best_match_score: Optional[Decimal] = None
    overall_line_score: Decimal


class MatchResultCreate(MatchResultBase):
    matching_status: ItemMatchingStatusEnum = ItemMatchingStatusEnum.PENDING
    total_allocated_quantity: Decimal = Decimal("0.0")
    total_allocated_amount: Decimal = Decimal("0.0")
    remaining_quantity: Decimal = Decimal("0.0")
    remaining_amount: Decimal = Decimal("0.0")
    within_tolerance: bool = True
    tolerance_issues: Optional[Dict[str, Any]] = None


class MatchResultUpdate(BaseSchema):
    """Schema for updating match result"""

    total_po_matches: Optional[int] = None
    total_gr_matches: Optional[int] = None
    best_match_score: Optional[Decimal] = None
    overall_line_score: Optional[Decimal] = None
    matching_status: Optional[ItemMatchingStatusEnum] = None
    total_allocated_quantity: Optional[Decimal] = None
    total_allocated_amount: Optional[Decimal] = None
    remaining_quantity: Optional[Decimal] = None
    remaining_amount: Optional[Decimal] = None
    total_quantity_variance: Optional[Decimal] = None
    total_price_variance: Optional[Decimal] = None
    total_amount_variance: Optional[Decimal] = None
    within_tolerance: Optional[bool] = None
    tolerance_issues: Optional[Dict[str, Any]] = None

    manual_matched_at: Optional[datetime] = None
    manual_matched_by: Optional[str] = None
    manual_matching_comments: Optional[str] = None

    auto_matched_at: Optional[datetime] = None
    auto_matched_by: Optional[str] = None
    auto_matching_comments: Optional[str] = None


class MatchResult(MatchResultBase):
    """Full match result schema"""

    result_id: UUID
    matching_status: ItemMatchingStatusEnum = ItemMatchingStatusEnum.PENDING
    total_allocated_quantity: Decimal = Decimal("0.0")
    total_allocated_amount: Decimal = Decimal("0.0")
    remaining_quantity: Decimal = Decimal("0.0")
    remaining_amount: Decimal = Decimal("0.0")
    total_quantity_variance: Optional[Decimal] = None
    total_price_variance: Optional[Decimal] = None
    total_amount_variance: Optional[Decimal] = None
    within_tolerance: bool = True
    tolerance_issues: Optional[Dict[str, Any]] = None

    manual_matched_at: Optional[datetime] = None
    manual_matched_by: Optional[str] = None
    manual_matching_comments: Optional[str] = None

    auto_matched_at: Optional[datetime] = None
    auto_matched_by: Optional[str] = None
    auto_matching_comments: Optional[str] = None

    is_active: bool = True
    created_at: datetime
    updated_at: datetime
    created_by: str
    updated_by: str


class MatchResultResponse(BaseSchema):
    """
    Response schema with allocation details.
    Used for API responses to include computed fields.
    """

    result_id: UUID
    session_id: UUID
    invoice_item_id: UUID

    # Match counts
    total_po_matches: int
    total_gr_matches: int

    # Scores
    best_match_score: Optional[float]
    overall_line_score: float

    # Status
    matching_status: str  # matched | partially_matched | unmatched | no_candidates

    # Allocation summary
    total_allocated_quantity: float
    total_allocated_amount: float
    remaining_quantity: float
    remaining_amount: float

    # ✅ NEW: Allocation metadata
    allocation_percentage: Optional[float] = Field(
        None, description="Percentage of invoice quantity allocated (0-100)"
    )
    allocation_status: Optional[str] = Field(
        None, description="Allocation status: matched, partially_matched, unmatched"
    )
    num_po_links: Optional[int] = Field(
        None, description="Number of PO links created for this invoice line"
    )

    # Variances
    total_quantity_variance: Optional[float] = None
    total_price_variance: Optional[float] = None
    total_amount_variance: Optional[float] = None

    # Tolerance
    within_tolerance: bool
    tolerance_issues: Optional[Dict[str, Any]] = None

    # Review flags
    requires_review: bool = Field(
        default=False, description="Whether this result requires manual review"
    )
    review_reasons: List[str] = Field(
        default_factory=list, description="Reasons why manual review is required"
    )

    # Tracking
    manual_matched_at: Optional[datetime] = None
    manual_matched_by: Optional[str] = None
    auto_matched_at: Optional[datetime] = None
    auto_matched_by: Optional[str] = None

    # Timestamps
    created_at: datetime
    updated_at: datetime


class MatchResultWithLinks(MatchResultResponse):
    """
    Extended response schema including all PO/GR links.
    Used when detailed link information is requested.
    """

    po_links: List[MatchPOLink] = Field(
        default_factory=list, description="List of PO links for 1-N allocation"
    )
    gr_links: List[MatchGRLink] = Field(
        default_factory=list, description="List of GR links for 3-way matching"
    )


class MatchResultSummary(BaseSchema):
    """
    Summary statistics for a matching session.
    Used for dashboard/overview displays.
    """

    session_id: UUID
    total_lines: int

    # Status breakdown
    matched_lines: int
    partially_matched_lines: int
    unmatched_lines: int
    no_candidates_lines: int

    # Rates
    match_rate: float = Field(description="Percentage of fully matched lines")
    partial_match_rate: float = Field(
        description="Percentage of partially matched lines"
    )

    # Scores
    average_score: float

    # ✅ NEW: Allocation metrics
    total_po_links: int = Field(description="Total number of PO links created")
    avg_links_per_line: float = Field(description="Average PO links per invoice line")
    max_links_per_line: int = Field(description="Maximum PO links on any single line")

    # Review flags
    requires_review: int = Field(description="Number of lines requiring manual review")


class AllocationDetail(BaseSchema):
    """
    Detailed allocation breakdown for a single invoice line.
    Used for debugging or detailed analysis.
    """

    invoice_item_id: UUID
    invoice_quantity: Decimal
    invoice_amount: Decimal

    # Allocation results
    allocated_quantity: Decimal
    allocated_amount: Decimal
    remaining_quantity: Decimal
    remaining_amount: Decimal
    allocation_percentage: float

    # PO allocations
    po_allocations: List[Dict[str, Any]] = Field(
        default_factory=list,
        description="List of individual PO allocations with details",
    )

    # Status
    allocation_status: str
    requires_review: bool
    review_reasons: List[str] = Field(default_factory=list)
