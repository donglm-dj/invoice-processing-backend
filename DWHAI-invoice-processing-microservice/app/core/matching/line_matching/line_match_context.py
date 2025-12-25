# app/core/matching/line_matching/line_match_context.py

"""
Match Context - Data structures for line matching

Contains context objects and result structures for invoice line matching.
NO tolerance checking logic - tolerance is handled separately after matching.

IMPORTANT: Uses Dict data from API, NOT ORM models for ERP data.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum
from typing import Any, Dict, List, Optional
from uuid import UUID
from app.domain.enums import (
    AllocationPriorityStrategy,
    AllocationReasonEnum,
    AllocationStatusEnum,
    ItemMatchingStatusEnum,
)
from app.utils.helpers import safe_decimal
from app.utils.logging import get_logger

logger = get_logger(__name__)


class MatchType(Enum):
    """Types of matching operations"""

    TWO_WAY = "2way"  # Invoice-PO matching
    THREE_WAY = "3way"  # Invoice-PO-GR matching


class MatchStatus(Enum):
    """Status of individual matches (based on score only, NO tolerance)"""

    PERFECT = "perfect"  # Score >= 0.95
    EXCELLENT = "excellent"  # Score >= 0.90
    GOOD = "good"  # Score >= 0.80
    ACCEPTABLE = "acceptable"  # Score >= 0.65
    POOR = "poor"  # Score >= 0.40
    NO_MATCH = "no_match"  # Score < 0.40


class MatchingStrategy(Enum):
    """Available matching strategies"""

    RULE_BASED = "rule_based"  # Traditional rule-based matching
    LLM = "llm"  # LLM-based matching
    HYBRID = "hybrid"  # Combination of both

@dataclass
class ScoredCandidate:
    """
    Intermediate type: PO candidate with match score (before allocation decision).
    
    Represents the result of SCORING phase - evaluating how well a PO item
    matches an invoice item. Does NOT represent allocation decision yet.
    
    Usage:
    1. Generate ScoredCandidates (all PO items evaluated)
    2. Select best N candidates
    3. Convert to LineAllocationCandidate (allocation decision)
    
    Kept in LineMatchingResult.candidates for audit trail.
    
    Note: Not to be confused with MatchCandidate (from candidate_finder module).
    """
    
    # Core IDs
    invoice_item_id: UUID
    po_item_id: UUID
    
    # Scoring results
    score: float
    """Match score (0.0 - 1.0)"""
    
    score_components: Dict[str, float]
    """Component breakdown: material_score, quantity_score, price_score"""
    
    # PO metadata
    po_available_quantity: Decimal
    """Available quantity in this PO item"""
    
    gr_details: List[Dict[str, Any]] = field(default_factory=list)
    """GR items associated with this PO (for 3-way matching)"""
    
    # Material mapping metadata (from MaterialMapper)
    material_mapping_confidence: Optional[float] = None
    """Material mapping confidence (0-100) if MaterialMapper was used"""
    
    material_mapping_status: Optional[str] = None
    """Material mapping status: EXACT_MATCH, FUZZY_MATCH, NO_MATCH, etc."""
    
    # Quality indicators
    risk_flags: List[str] = field(default_factory=list)
    """Quality warnings (informational, not errors)"""
    
    # Allocation metadata (set during allocation phase)
    is_allocated: bool = False
    """True if this candidate was allocated"""
    
    allocation_rank: int = 0
    """Position in allocation priority (1=first, 2=second, ...). 0=not allocated"""
    
    po_allocated_quantity: Decimal = Decimal("0")
    """Quantity allocated from this PO (set during allocation)"""
    
    allocation_reason: str = ""
    """Why allocated or skipped"""
    
    match_reasons: List[str] = field(default_factory=list)

    @property
    def is_acceptable(self) -> bool:
        """Check if score is acceptable (>= 0.65)"""
        return self.score >= 0.65
    
@dataclass
class AllocationConfig:
    """
    Configuration for 1-N PO allocation.

    Controls how invoice line items are allocated across multiple PO items.
    """

    # ==================== FEATURE TOGGLE ====================
    enabled: bool = True  # ⚠️ Default False for backward compatibility
    """Enable 1-N allocation feature. If False, system uses old 1-1 matching."""

    # ==================== ALLOCATION LIMITS ====================
    max_links_per_line: int = 10
    """Maximum number of PO links allowed per invoice line item."""

    # ==================== PRIORITY STRATEGIES ====================
    priority_strategies: List[str] = field(
        default_factory=lambda: ["best_score", "earliest_date"]
    )
    """
    List of priority strategies for PO ordering (applied in sequence).
    
    Available strategies:
    - "best_score": Highest match score first
    - "earliest_date": Earliest PO date first (FIFO)
    - "latest_date": Latest PO date first (LIFO)  
    - "largest_quantity": Largest available quantity first
    - "smallest_quantity": Smallest quantity first (exact fit preference)
    
    Example: ["best_score", "earliest_date"]
    - Primary sort: By match score (descending)
    - Secondary sort: By PO date (ascending) when scores are equal
    """

    # ==================== MATCHING THRESHOLDS ====================
    min_match_score: float = 0.65
    """Minimum match score required to consider a PO for allocation."""

    # ==================== ALLOCATION THRESHOLDS ====================
    min_allocation_percentage: float = 80.0
    """
    Minimum allocation percentage for PARTIALLY_ALLOCATED status.
    
    Examples:
    - 100% allocated → FULLY_ALLOCATED (matched)
    - 90% allocated → PARTIALLY_ALLOCATED (review_required)
    - 70% allocated → NOT_ALLOCATED (unmatched)
    """

    require_full_allocation: bool = False
    """
    If True, reject if not 100% allocated (treat partial as unmatched).
    If False, accept partial allocation within min_allocation_percentage.
    """

    # ==================== PO CONSUMPTION RULES ====================
    allow_partial_po_consumption: bool = False
    """
    If True, allow consuming partial quantity from a PO item.
    If False, must fully consume each PO item allocated.
    
    ⚠️ Current requirement: Must be False (full consumption only)
    """

    skip_fully_allocated_pos: bool = True
    """Skip PO items that have no available quantity remaining."""

    # ==================== AUTO-APPROVAL RULES ====================
    auto_approve_partial_match: bool = False
    """Auto-approve PARTIALLY_ALLOCATED matches (risky, not recommended)."""

    auto_approve_if_within_tolerance: bool = True
    """
    Auto-approve PARTIALLY_ALLOCATED if within tolerance check.
    Requires tolerance_checker integration.
    """

    def validate(self) -> List[str]:
        """
        Validate configuration.

        Returns:
            List of validation error messages (empty if valid)
        """
        errors = []

        if self.max_links_per_line < 1:
            errors.append("max_links_per_line must be >= 1")

        if self.max_links_per_line > 100:
            errors.append("max_links_per_line too high (> 100), may impact performance")

        if not (0.0 <= self.min_match_score <= 1.0):
            errors.append("min_match_score must be between 0.0 and 1.0")

        if not (0.0 <= self.min_allocation_percentage <= 100.0):
            errors.append("min_allocation_percentage must be between 0.0 and 100.0")

        # Validate priority strategies
        valid_strategies = [s.value for s in AllocationPriorityStrategy]
        for strategy in self.priority_strategies:
            if strategy not in valid_strategies:
                errors.append(
                    f"Invalid strategy '{strategy}'. "
                    f"Must be one of: {valid_strategies}"
                )

        if not self.priority_strategies:
            errors.append("priority_strategies cannot be empty")

        # Validate partial consumption rule
        if self.allow_partial_po_consumption:
            errors.append(
                "allow_partial_po_consumption=True is not supported yet. "
                "Must be False for current implementation."
            )

        return errors

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON serialization"""
        return {
            "enabled": self.enabled,
            "max_links_per_line": self.max_links_per_line,
            "priority_strategies": self.priority_strategies,
            "min_match_score": self.min_match_score,
            "min_allocation_percentage": self.min_allocation_percentage,
            "require_full_allocation": self.require_full_allocation,
            "allow_partial_po_consumption": self.allow_partial_po_consumption,
            "skip_fully_allocated_pos": self.skip_fully_allocated_pos,
            "auto_approve_partial_match": self.auto_approve_partial_match,
            "auto_approve_if_within_tolerance": self.auto_approve_if_within_tolerance,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AllocationConfig":
        """Create from dictionary"""
        return cls(
            enabled=data.get("enabled", False),
            max_links_per_line=data.get("max_links_per_line", 10),
            priority_strategies=data.get(
                "priority_strategies", ["best_score", "earliest_date"]
            ),
            min_match_score=data.get("min_match_score", 0.65),
            min_allocation_percentage=data.get("min_allocation_percentage", 80.0),
            require_full_allocation=data.get("require_full_allocation", False),
            allow_partial_po_consumption=data.get(
                "allow_partial_po_consumption", False
            ),
            skip_fully_allocated_pos=data.get("skip_fully_allocated_pos", True),
            auto_approve_partial_match=data.get("auto_approve_partial_match", False),
            auto_approve_if_within_tolerance=data.get(
                "auto_approve_if_within_tolerance", True
            ),
        )


# ==================== CONTEXT OBJECTS ====================


@dataclass
class LineMatchingContext:
    """
    Context for line-level matching operation.

    Contains all configuration and data needed for matching,
    WITHOUT tolerance settings (tolerance handled separately).

    NOTE: All ERP data (invoice, PO, GR) are Dict from API, not ORM models.
    """

    # Basic configuration
    matching_type: MatchType
    strategy: MatchingStrategy
    rule_id: uuid.UUID

    # Invoice context (Dict from API)
    invoice_header: Optional[Dict[str, Any]] = None
    """
    Example structure from API:
    {
        "invoice_id": "uuid",
        "invoice_number": "INV-001",
        "vendor_tax_code": "0123456789",
        "vendor_name": "ABC Company",
        "company_code": "C001",
        "currency_code": "VND",
        "total_amount_after_vat": 10000000,
        "issued_date": "2025-01-15",
        ...
    }
    """

    # PO headers cache (Dict from API, keyed by po_number)
    po_headers: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    """
    Example:
    {
        "PO-001": {
            "po_number": "PO-001",
            "vendor_code": "V001",
            "company_code": "C001",
            "total_net_value": 10000000,
            "document_date": "2025-01-10",
            ...
        }
    }
    """

    # LINE-LEVEL scoring configuration (from rule.line_matching_config)
    # NOTE: NO vendor_weight, date_weight - those are filtered at candidate level
    scoring_weights: Dict[str, float] = field(default_factory=dict)
    """
    LINE-LEVEL factors only:
    {
        "material_weight": 0.40,    # Material matching
        "quantity_weight": 0.30,    # Quantity proximity
        "price_weight": 0.30,       # Price proximity
    }
    
    Header-level factors (vendor, date) are NOT here - they're in candidate_config.
    """

    # Mapper configuration
    use_material_mapper: bool = True
    material_confidence_threshold: float = 65.0

    # Matching behavior
    max_candidates_per_item: int = 5
    fuzzy_threshold: float = 0.8
    allow_partial_matches: bool = True

    # Material mappings (from MaterialMapper in line matching phase)
    material_mappings: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    """
    Material mapping results from MaterialMapper.
    ✅ Maps invoice_item_id -> dict of {po_item_id -> mapping metadata}
    
    Structure:
    {
        "invoice_item_uuid_1": {
            "po_item_uuid_a": {
                "confidence": 95.0,           # 0-100 scale
                "status": "EXACT_MATCH",
                "material_number": "MAT-001",
                "match_score": 0.95,          # 0-1 scale
            },
            "po_item_uuid_b": {
                "confidence": 85.0,
                "status": "FUZZY_MATCH",
                "material_number": "MAT-002",
                "match_score": 0.85,
            },
        },
        "invoice_item_uuid_2": {
            "po_item_uuid_c": { ... }
        }
    }
    
    Usage in matching:
    - When scoring invoice_item_1 vs po_item_a:
      mapping = context.material_mappings["invoice_item_1"]["po_item_a"]
    """

    # Performance settings
    enable_caching: bool = True

    # ✅ NEW: Allocation configuration
    allocation_config: AllocationConfig = field(default_factory=AllocationConfig)
    """Configuration for 1-N PO allocation (disabled by default)."""

    # ✅ NEW: PO availability cache
    po_availability: Dict[str, Decimal] = field(default_factory=dict)
    """
    Cache of available quantities per PO item.
    Key: po_item_id (str)
    Value: Available quantity (Decimal)
    
    For 3-way matching: PO order qty - GR received qty
    For 2-way matching: PO order qty (full)
    
    Should be populated by engine before line matching.
    """

    def get_scoring_weight(self, component: str, default: float = 0.0) -> float:
        """Get scoring weight for a component"""
        return self.scoring_weights.get(component, default)

    def get_material_mapping(
        self, invoice_item_id: str, po_item_id: str
    ) -> Optional[Dict[str, Any]]:
        """
        Get material mapping data for a specific invoice-PO pair.

        Args:
            invoice_item_id: Invoice item UUID as string
            po_item_id: PO item UUID as string

        Returns:
            Mapping dict if exists, None otherwise
        """
        invoice_mappings = self.material_mappings.get(invoice_item_id, {})
        return invoice_mappings.get(po_item_id)

    def get_po_availability(self, po_item_id: str) -> Decimal:
        """
        Get available quantity for a PO item.

        Args:
            po_item_id: PO item UUID as string

        Returns:
            Available quantity (Decimal), 0 if not found
        """
        return self.po_availability.get(po_item_id, Decimal("0"))

    def validate(self) -> List[str]:
        """
        Validate context configuration.

        Returns:
            List of validation errors (empty if valid)
        """
        errors = []

        if not self.rule_id:
            errors.append("rule_id is required")

        # Validate allocation config
        if self.allocation_config:
            allocation_errors = self.allocation_config.validate()
            errors.extend(allocation_errors)

        return errors


# ==================== MATCH RESULTS ====================

@dataclass
class LineAllocationCandidate:
    """
    A PO line allocated to an invoice line.
    
    Represents a concrete allocation decision after matching.
    This is the RESULT of allocation phase, not a candidate being evaluated.
    
    Naming:
    - "Line" = Invoice line level (vs PO header level)
    - "Allocation" = Actual allocation decision (vs just scored)
    - "Candidate" = One of potentially many PO lines allocated
    
    Used for both:
    - 1-1 matching: Single candidate allocated
    - 1-N matching: Multiple candidates allocated    
    
    """
    
    # ============================================
    # Core IDs (explicit, no ambiguity)
    # ============================================
    invoice_item_id: UUID
    """Invoice line item being matched"""
    
    po_item_id: UUID
    """PO line item allocated"""
    
    # ============================================
    # Allocation quantities
    # ============================================
    allocated_quantity: Decimal
    """Quantity allocated from this PO to this invoice line"""
    
    allocated_amount: Decimal
    """Amount allocated (proportional to quantity)"""
    
    # ============================================
    # Scoring (match quality)
    # ============================================
    score: float
    """Match score (0.0 - 1.0)"""
    
    score_components: Dict[str, float]
    """
    Component breakdown:
    {
        "material_score": 0.95,
        "quantity_score": 0.85,
        "price_score": 0.90,
    }
    """
    
    rank: int
    """
    Allocation priority order.
    1 = first allocated (highest priority)
    2 = second allocated, etc.
    """
    
    # ============================================
    # PO availability tracking
    # ============================================
    po_available_quantity: Decimal
    """Total available quantity in this PO before allocation"""
    
    po_allocated_quantity: Decimal
    """Quantity taken from this PO for this invoice line"""
    
    # ============================================
    # 3-way matching data
    # ============================================
    gr_details: List[Dict[str, Any]] = field(default_factory=list)
    """
    GR items associated with this PO item (for 3-way matching).
    
    Structure:
    [
        {
            "gr_item_id": str,
            "gr_number": str,
            "gr_item_number": str,
            "gr_quantity": Decimal,     # SIGNED (positive/negative)
            "gr_amount": Decimal,       # SIGNED
            "movement_type": str,       # "101", "102", etc.
            "posting_date": str,
        }
    ]
    """
    
    # ============================================
    # Allocation reasoning
    # ============================================
    allocation_reason: str = ""
    """
    Why allocated or skipped:
    - "Allocated successfully"
    - "PO qty exceeds remaining, partial consumption not allowed"
    - "Max links reached"
    - "PO fully allocated"
    """
    
    risk_flags: List[str] = field(default_factory=list)
    """
    Quality warnings (informational, not errors):
    - "Low material mapping confidence"
    - "Large quantity variance"
    - "Price mismatch detected"
    """
    
    # ============================================
    # Material mapping metadata
    # ============================================
    material_mapping_confidence: Optional[float] = None
    """Material mapping confidence score (0-100) if MaterialMapper was used"""
    
    material_mapping_status: Optional[str] = None
    """Material mapping status: EXACT_MATCH, FUZZY_MATCH, NO_MATCH, etc."""  
   
    
    # ============================================
    # Computed properties
    # ============================================
    @property
    def is_primary(self) -> bool:
        """Check if this is the primary (first) allocated candidate"""
        return self.rank == 1
    
    @property
    def score_percentage(self) -> str:
        """Get score as percentage string for display"""
        return f"{self.score * 100:.1f}%"
    
    @property
    def has_gr_details(self) -> bool:
        """Check if GR details are available (3-way matching)"""
        return len(self.gr_details) > 0
        
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for serialization"""
        return {
            "invoice_item_id": str(self.invoice_item_id),
            "po_item_id": str(self.po_item_id),
            "allocated_quantity": float(self.allocated_quantity),
            "allocated_amount": float(self.allocated_amount),
            "score": self.score,
            "score_components": self.score_components,
            "rank": self.rank,
            "po_available_quantity": float(self.po_available_quantity),
            "po_allocated_quantity": float(self.po_allocated_quantity),
            "gr_details": self.gr_details,
            "allocation_reason": self.allocation_reason,
            "risk_flags": self.risk_flags,
            "material_mapping_confidence": self.material_mapping_confidence,
            "material_mapping_status": self.material_mapping_status,
        }


@dataclass
class LineMatchingResult:
    """
    Complete matching result for a single invoice line.
    
    Contains:
    - All evaluated candidates (scored, for audit trail)
    - Actually allocated candidates (1 or more)
    - Allocation summary statistics
    """

    # ============================================
    # Basic info
    # ============================================
    invoice_item_id: UUID
    matching_type: MatchType
    strategy_used: MatchingStrategy

    # ============================================
    # Candidates
    # ============================================
    candidates: List[ScoredCandidate] = field(default_factory=list)
    """
    All PO candidates evaluated during matching.
    Includes both allocated and skipped candidates.
    Used for audit trail and debugging.    
    """   
    
    allocated_candidates: List[LineAllocationCandidate] = field(default_factory=list)
    
    # Allocation summary
    allocation_summary: Dict[str, Any] = field(default_factory=dict)
    """
    Detailed allocation statistics:
    {
        "total_required_quantity": Decimal("100"),
        "total_allocated_quantity": Decimal("90"),
        "remaining_quantity": Decimal("10"),
        "allocation_percentage": 90.0,
        "num_po_links": 2,
        "allocation_status": "partially_allocated",
        "is_fully_allocated": False,
        "allocation_strategy_used": ["best_score", "earliest_date"],
        "skipped_candidates": 3,
        "skipped_reasons": {
            "po_qty_exceeds_remaining": 2,
            "max_links_reached": 1
        }
    }
    """

    # Allocation totals (from allocated matches)
    total_allocated_quantity: Decimal = Decimal("0")
    total_allocated_amount: Decimal = Decimal("0")
    remaining_quantity: Decimal = Decimal("0")
    remaining_amount: Decimal = Decimal("0")

    # Status (based on matching only, NO tolerance)
    matching_status: str = "pending"  # matched, unmatched, no_candidates
    requires_review: bool = False
    review_reasons: List[str] = field(default_factory=list)

    # Mapper results (optional, for audit)
    material_mapping_result: Optional[Dict] = None

    # Performance metrics
    performance_metrics: Dict[str, Any] = field(default_factory=dict)
    """
    Example:
    {
        "processing_time_ms": 150,
        "candidates_evaluated": 5,
        "mapper_enhanced": true,
        "strategy": "rule_based"
    }
    """

    # ============================================
    # Computed properties
    # ============================================
    @property
    def has_allocation(self) -> bool:
        """Check if any PO was allocated"""
        return len(self.allocated_candidates) > 0
    
    @property
    def primary_candidate(self) -> Optional[LineAllocationCandidate]:  
        """
        Get primary (first) allocated candidate.
        
        Replaces old best_match field.
        Returns None if no allocation.
        """
        return self.allocated_candidates[0] if self.allocated_candidates else None
    
    @property
    def match_score(self) -> float:
        """
        Get best match score.
        
        Returns primary candidate's score, or 0.0 if no match.
        """
        
        return self.primary_candidate.score if self.primary_candidate else 0.0
    
    @property
    def is_fully_allocated(self) -> bool:
        """Check if invoice line is fully allocated (100%)"""
        return self.remaining_quantity <= Decimal("0")
    
    @property
    def num_po_links(self) -> int:
        """Number of PO lines allocated to this invoice line"""
        return len(self.allocated_candidates)
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for serialization"""
        return {
            "invoice_item_id": str(self.invoice_item_id),
            "matching_type": self.matching_type.value,
            "strategy_used": self.strategy_used.value,            
            "allocated_candidates": [c.to_dict() for c in self.allocated_candidates],
            "allocation_summary": self.allocation_summary,
            "total_allocated_quantity": float(self.total_allocated_quantity),
            "total_allocated_amount": float(self.total_allocated_amount),
            "remaining_quantity": float(self.remaining_quantity),
            "remaining_amount": float(self.remaining_amount),
            "matching_status": self.matching_status,
            "requires_review": self.requires_review,
            "review_reasons": self.review_reasons,
            "performance_metrics": self.performance_metrics,
        }


# ==================== BATCH RESULTS ====================


@dataclass
class BatchMatchingResult:
    """Result of matching multiple invoice items"""

    invoice_id: uuid.UUID
    matching_type: MatchType
    strategy_used: MatchingStrategy
    line_results: List[LineMatchingResult]
    processing_time_seconds: float
    error_messages: List[str] = field(default_factory=list)

    @property
    def total_lines(self) -> int:
        return len(self.line_results)

    @property
    def matched_lines(self) -> int:
        """Lines with status = matched"""
        return sum(
            1
            for r in self.line_results
            if r.matching_status == ItemMatchingStatusEnum.MATCHED.value
        )

    @property
    def partially_matched_lines(self) -> int:
        """Lines with partial allocation (review required)"""
        return sum(
            1
            for r in self.line_results
            if r.matching_status == ItemMatchingStatusEnum.REVIEW_REQUIRED.value
            and r.has_allocation
        )

    @property
    def unmatched_lines(self) -> int:
        """Lines with status = unmatched"""
        return sum(
            1
            for r in self.line_results
            if r.matching_status == ItemMatchingStatusEnum.UNMATCHED.value
        )

    @property
    def no_candidates_lines(self) -> int:
        """Lines with no candidates found"""
        return sum(
            1
            for r in self.line_results
            if r.matching_status == ItemMatchingStatusEnum.NO_CANDIDATES.value
        )

    @property
    def average_score(self) -> float:
        if not self.line_results:
            return 0.0
        return sum(r.match_score for r in self.line_results) / len(self.line_results)

    @property
    def match_rate(self) -> float:
        """Percentage of lines matched"""
        if self.total_lines == 0:
            return 0.0
        return (self.matched_lines / self.total_lines) * 100

    @property
    def total_po_links(self) -> int:
        """Total number of PO links created"""
        return sum(r.num_po_links for r in self.line_results)

    @property
    def avg_links_per_line(self) -> float:
        """Average number of PO links per line"""
        if self.total_lines == 0:
            return 0.0
        return self.total_po_links / self.total_lines


# ==================== HELPER FUNCTIONS ====================


def determine_match_status_from_score(score: float) -> MatchStatus:
    """
    Determine match status based on score only.

    NO tolerance checking - pure score-based classification.
    """
    if score >= 0.95:
        return MatchStatus.PERFECT
    elif score >= 0.90:
        return MatchStatus.EXCELLENT
    elif score >= 0.80:
        return MatchStatus.GOOD
    elif score >= 0.65:
        return MatchStatus.ACCEPTABLE
    elif score >= 0.40:
        return MatchStatus.POOR
    else:
        return MatchStatus.NO_MATCH


def determine_line_matching_status(
    allocated_qty: Decimal,
    required_qty: Decimal,
    config: AllocationConfig,
) -> str:
    """
    Determine matching status based on allocation percentage.

    Maps to ItemMatchingStatusEnum values:
    - 100% → MATCHED
    - 80-99% → REVIEW_REQUIRED (if partial allowed)
    - 0-79% → UNMATCHED
    - 0% → NO_CANDIDATES

    Args:
        allocated_qty: Total quantity allocated
        required_qty: Required quantity (from invoice)
        config: Allocation configuration

    Returns:
        Status string (from ItemMatchingStatusEnum)
    """
    if required_qty <= 0:
        return ItemMatchingStatusEnum.UNMATCHED.value

    allocation_pct = (allocated_qty / required_qty) * 100

    # No allocation
    if allocation_pct == 0:
        return ItemMatchingStatusEnum.NO_CANDIDATES.value

    # Full allocation
    if allocation_pct >= 100:
        return ItemMatchingStatusEnum.MATCHED.value

    # Partial allocation
    if allocation_pct >= config.min_allocation_percentage:
        # Check if require_full_allocation
        if config.require_full_allocation:
            return ItemMatchingStatusEnum.UNMATCHED.value
        # Partial is acceptable → requires review
        return ItemMatchingStatusEnum.REVIEW_REQUIRED.value

    # Below threshold
    return ItemMatchingStatusEnum.UNMATCHED.value


def map_allocation_status_to_matching_status(
    allocation_status: AllocationStatusEnum,
) -> ItemMatchingStatusEnum:
    """
    Map AllocationStatusEnum to ItemMatchingStatusEnum.

    Mapping:
    - FULLY_ALLOCATED → MATCHED
    - PARTIALLY_ALLOCATED → REVIEW_REQUIRED
    - NOT_ALLOCATED → UNMATCHED
    - NO_CANDIDATES → NO_CANDIDATES
    """
    mapping = {
        AllocationStatusEnum.FULLY_ALLOCATED: ItemMatchingStatusEnum.MATCHED,
        AllocationStatusEnum.PARTIALLY_ALLOCATED: ItemMatchingStatusEnum.REVIEW_REQUIRED,
        AllocationStatusEnum.NOT_ALLOCATED: ItemMatchingStatusEnum.UNMATCHED,
        AllocationStatusEnum.NO_CANDIDATES: ItemMatchingStatusEnum.NO_CANDIDATES,
    }
    return mapping.get(allocation_status, ItemMatchingStatusEnum.UNMATCHED)


def create_allocation_summary(
    allocated_candidates: List[LineAllocationCandidate],
    invoice_item: Dict[str, Any],
    config: AllocationConfig,
    all_candidates: List[ScoredCandidate],
) -> Dict[str, Any]:
    """
    Create detailed allocation summary.
    
    Args:
        allocated_candidates: List of allocated LineAllocationCandidate
        invoice_item: Invoice line item (Dict from API)
        config: Allocation configuration
        all_candidates: All evaluated candidates (for statistics)
    
    Returns:
        Summary dictionary with allocation statistics
    """
    required_qty = safe_decimal(invoice_item.get("quantity", 0))
    required_amt = safe_decimal(invoice_item.get("amount_after_vat", 0))    
    
    allocated_qty = sum(
        c.po_allocated_quantity for c in allocated_candidates
    ) or Decimal("0")

    allocated_amt = sum(
        c.allocated_amount for c in allocated_candidates
    )

    # Calculate remaining
    remaining_qty = required_qty - allocated_qty
    remaining_amt = required_amt - allocated_amt

    # Calculate allocation percentage
    allocation_pct = (
        float((allocated_qty / required_qty * 100)) if required_qty > 0 else 0.0
    )

    # Determine allocation status
    matching_status = determine_line_matching_status(
        allocated_qty=allocated_qty,
        required_qty=required_qty,
        config=config,
    )

    # Count skipped candidates
    skipped_candidates = [c for c in all_candidates if not c.is_allocated]

    # Group skipped reasons
    skipped_reasons: Dict[str, int] = {}
    for candidate in skipped_candidates:
        reason = (
            candidate.allocation_reason or AllocationReasonEnum.INSUFFICIENT_DATA.value
        )
        skipped_reasons[reason] = skipped_reasons.get(reason, 0) + 1

    return {
        "total_required_quantity": required_qty,
        "total_required_amount": required_amt,
        "total_allocated_quantity": allocated_qty,
        "total_allocated_amount": allocated_amt,
        "remaining_quantity": remaining_qty,
        "remaining_amount": remaining_amt,
        "allocation_percentage": allocation_pct,
        "num_po_links": len(allocated_candidates),
        "allocation_status": matching_status,
        "is_fully_allocated": allocated_qty >= required_qty,
        "allocation_strategy_used": config.priority_strategies,
        "skipped_candidates": len(skipped_candidates),
        "skipped_reasons": skipped_reasons,
    }


def determine_review_requirement_for_line(
    allocated_candidates: List[LineAllocationCandidate],
    allocation_summary: Dict[str, Any],
    context: LineMatchingContext,
) -> tuple[bool, List[str]]:
    """
    Determine if line matching result requires manual review.
    
    ⭐ ENHANCED: Add GR quantity validation for 3-way matching
    
    Args:
        allocated_candidates: List of allocated LineAllocationCandidate
        allocation_summary: Allocation summary dict
        context: Matching context
    
    Returns:
        Tuple of (requires_review, reasons)
    """

    requires_review = False
    reasons = []

    # ============================================================
    # 1. Check allocation status
    # ============================================================
    allocation_status = allocation_summary.get("allocation_status")
    allocation_pct = allocation_summary.get("allocation_percentage", 0)

    if allocation_status == AllocationStatusEnum.PARTIALLY_ALLOCATED.value:
        requires_review = True
        reasons.append(
            f"Partially allocated: {allocation_pct:.1f}% of required quantity"
        )

    elif allocation_status == AllocationStatusEnum.NOT_ALLOCATED.value:
        requires_review = True
        reasons.append("Insufficient allocation (below threshold)")

    elif allocation_status == AllocationStatusEnum.NO_CANDIDATES.value:
        requires_review = True
        reasons.append("No suitable PO candidates found")

    # ============================================================
    # 2. Check individual match quality
    # ============================================================
    for candidate in allocated_candidates:
        if candidate.score < 0.70:
            requires_review = True
            reasons.append(
                f"Low match score in allocated PO: {candidate.score_percentage}"
            )
            break

    # ============================================================
    # 3. Check risk flags (existing candidate-level risks)
    # ============================================================
    total_risk_flags = sum(len(c.risk_flags) for c in allocated_candidates)
    if total_risk_flags > 3:
        requires_review = True
        reasons.append(
            f"Multiple risk flags across allocated POs: {total_risk_flags}"
        )

    # ============================================================
    # 4. Check material mapping confidence (if used)
    # ============================================================
    if context.use_material_mapper:
        low_confidence_candidates = [
            c
            for c in allocated_candidates
            if c.material_mapping_confidence
            and c.material_mapping_confidence < context.material_confidence_threshold
        ]
        if low_confidence_candidates:
            requires_review = True
            reasons.append(
                f"{len(low_confidence_candidates)} allocated POs have low material confidence"
            )

    # ============================================================
    # ⭐ 5. NEW: Check GR quantity validation (3-way matching)
    # ============================================================
    if context.matching_type == MatchType.THREE_WAY:
        gr_validation_issues = _validate_allocated_quantities_vs_gr(
            allocated_candidates=allocated_candidates,
            context=context,
        )
        
        if gr_validation_issues:
            requires_review = True
            reasons.extend(gr_validation_issues)

    # ============================================================
    # Limit reasons to top 5
    # ============================================================
    return requires_review, reasons[:5]


def _validate_allocated_quantities_vs_gr(
    allocated_candidates: List[LineAllocationCandidate],
    context: LineMatchingContext,
    tolerance_pct: float = 5.0,  # 5% tolerance
) -> List[str]:
    """
    Validate allocated quantities against GR quantities (3-way matching).
    
    ⭐ NEW HELPER: Check if allocated quantities match GR receipts
    
    Logic:
    - For each allocated PO, compare po_allocated_quantity vs total GR quantity
    - Flag if allocated > GR (claiming more than received)
    - Flag if allocated << GR (significantly under-utilizing received goods)
    
    Args:
        allocated_candidates: List of allocated candidates
        context: Matching context
        tolerance_pct: Tolerance percentage (default 5%)
    
    Returns:
        List of validation issue descriptions (empty if all OK)
    """
    
    issues = []
    
    try:
        for idx, candidate in enumerate(allocated_candidates, start=1):
            # Skip if no GR details
            if not candidate.gr_details:
                continue
            
            # Get allocated quantity for this PO
            allocated_qty = candidate.po_allocated_quantity
            
            if allocated_qty <= 0:
                continue
            
            # Calculate total GR quantity (sum of signed quantities)
            total_gr_qty = sum(
                gr["gr_quantity"] for gr in candidate.gr_details
            )
            
            # Skip if no GR quantity
            if total_gr_qty <= 0:
                issues.append(
                    f"PO#{idx}: Has GR records but total quantity is {total_gr_qty}"
                )
                continue
            
            # Calculate ratio
            ratio = float(allocated_qty / total_gr_qty)
            threshold = 1.0 + (tolerance_pct / 100.0)  # e.g., 1.05 for 5%
            
            # ============================================================
            # Check 1: Allocated > GR (over-claiming)
            # ============================================================
            if ratio > threshold:
                excess_pct = (ratio - 1.0) * 100
                issues.append(
                    f"PO#{idx}: Allocated qty exceeds GR by {excess_pct:.1f}% "
                    f"({float(allocated_qty):.2f} allocated vs {float(total_gr_qty):.2f} received)"
                )
            
            # ============================================================
            # Check 2: Allocated << GR (significant under-allocation)
            # ============================================================
            elif ratio < 0.5:  # Less than 50% of GR
                usage_pct = ratio * 100
                issues.append(
                    f"PO#{idx}: Allocated qty only {usage_pct:.1f}% of GR "
                    f"({float(allocated_qty):.2f} allocated vs {float(total_gr_qty):.2f} received)"
                )
            
            # ============================================================
            # Optional: Log successful validations for debugging
            # ============================================================
            else:
                logger.debug(
                    f"✅ PO#{idx} GR validation passed: "
                    f"allocated={float(allocated_qty):.2f}, "
                    f"gr={float(total_gr_qty):.2f}, "
                    f"ratio={ratio:.2%}"
                )
    
    except Exception as e:
        logger.error(f"Error validating allocated quantities vs GR: {e}", exc_info=True)
        issues.append(f"GR validation error: {str(e)}")
    
    return issues


# ============================================================
# Optional: Add summary-level GR validation (total check)
# ============================================================
def _validate_total_allocation_vs_total_gr(
    allocated_candidates: List[LineAllocationCandidate],
    tolerance_pct: float = 5.0,
) -> Optional[str]:
    """
    Validate TOTAL allocated quantity vs TOTAL GR quantity.
    
    This is a summary-level check across all allocated POs.
    
    Returns:
        Issue description if validation fails, None if OK
    """
    
    try:
        # Calculate totals
        total_allocated = sum(c.po_allocated_quantity for c in allocated_candidates)
        
        total_gr = Decimal("0")
        for candidate in allocated_candidates:
            if candidate.gr_details:
                total_gr += sum(gr["gr_quantity"] for gr in candidate.gr_details)
        
        # Skip if no data
        if total_allocated <= 0 or total_gr <= 0:
            return None
        
        # Check ratio
        ratio = float(total_allocated / total_gr)
        threshold = 1.0 + (tolerance_pct / 100.0)
        
        if ratio > threshold:
            excess_pct = (ratio - 1.0) * 100
            return (
                f"Total allocated qty exceeds total GR by {excess_pct:.1f}% "
                f"({float(total_allocated):.2f} vs {float(total_gr):.2f})"
            )
        
        return None
    
    except Exception as e:
        logger.error(f"Error in total GR validation: {e}")
        return f"Total GR validation error: {str(e)}"


def create_no_match_result(
    invoice_item: Dict[str, Any],
    matching_type: MatchType,
    strategy: MatchingStrategy,
    reason: str = "No suitable candidates found",
) -> LineMatchingResult:
    """
    Create a result for no match scenario.
    
    Returns LineMatchingResult with empty allocated_candidates.
    """
    invoice_item_id = uuid.UUID(invoice_item["invoice_item_id"])
    required_qty = Decimal(str(invoice_item.get("quantity", 0)))
    required_amt = Decimal(str(invoice_item.get("amount_after_vat", 0)))
    
    return LineMatchingResult(
        invoice_item_id=invoice_item_id,
        matching_type=matching_type,
        strategy_used=strategy,
        candidates=[],
        allocated_candidates=[],       
        allocation_summary={
            "total_required_quantity": required_qty,
            "total_required_amount": required_amt,
            "total_allocated_quantity": Decimal("0"),
            "total_allocated_amount": Decimal("0"),
            "remaining_quantity": required_qty,
            "remaining_amount": required_amt,
            "allocation_percentage": 0.0,
            "num_po_links": 0,
            "allocation_status": AllocationStatusEnum.NO_CANDIDATES.value,
            "is_fully_allocated": False,
            "allocation_strategy_used": [],
            "skipped_candidates": 0,
            "skipped_reasons": {},
        },
        remaining_quantity=required_qty,
        remaining_amount=required_amt,
        matching_status=ItemMatchingStatusEnum.NO_CANDIDATES.value,
        requires_review=True,
        review_reasons=[reason],
    )

# ==================== VALIDATION HELPERS ====================


def validate_allocation_config(config: AllocationConfig) -> None:
    """
    Validate allocation configuration and raise error if invalid.

    Raises:
        ValueError: If configuration is invalid
    """
    errors = config.validate()
    if errors:
        raise ValueError(
            "Invalid allocation configuration:\n" + "\n".join(f"- {e}" for e in errors)
        )


def validate_line_matching_context(context: LineMatchingContext) -> None:
    """
    Validate line matching context and raise error if invalid.

    Raises:
        ValueError: If context is invalid
    """
    errors = context.validate()
    if errors:
        raise ValueError(
            "Invalid line matching context:\n" + "\n".join(f"- {e}" for e in errors)
        )


def build_po_availability_cache(
    po_headers: Dict[str, Dict[str, Any]],
    matching_type: str = "2way",
    previous_allocations: Dict[str, Decimal] | None = None,
) -> Dict[str, Decimal]:
    """
    Build cache of available quantities per PO item.

    Calculation logic:
    - 2-way: available = order_qty - previous_allocations
    - 3-way: available = order_qty - gr_net_qty - previous_allocations

    Args:
        po_headers: Dict of PO headers with items
            Format: {po_id: {header_data, "items": [...]}}
        matching_type: "2way" or "3way"
        previous_allocations: Optional dict of {po_item_id -> allocated_qty}
            Used for multi-line matching to track consumption

    Returns:
        Dict mapping po_item_id (str) -> available_quantity (Decimal)
    """
    po_availability: Dict[str, Decimal] = {}
    previous_allocations = previous_allocations or {}

    logger.info(
        f"Building PO availability cache: {len(po_headers)} POs, "
        f"type={matching_type}, "
        f"previous_allocations={len(previous_allocations)}"
    )

    for po_id, po_header in po_headers.items():
        po_items = po_header.get("items", [])

        if not po_items:
            logger.debug(f"PO {po_id} has no items")
            continue

        for po_item in po_items:
            po_item_id = str(po_item.get("po_item_id"))

            if not po_item_id or po_item_id == "None":
                logger.warning(f"PO item in {po_id} missing po_item_id")
                continue

            # Get base order quantity
            order_qty = safe_decimal(po_item.get("order_quantity", 0))

            if order_qty <= 0:
                logger.debug(f"PO item {po_item_id} has zero order_quantity")
                po_availability[po_item_id] = Decimal("0")
                continue

            net_available = order_qty

            # Subtract previous allocations (if any)
            allocated_qty = previous_allocations.get(po_item_id, Decimal("0"))
            final_available = net_available - allocated_qty

            # Safety: Ensure non-negative
            if final_available < 0:
                logger.warning(
                    f"PO item {po_item_id} has NEGATIVE available quantity: {final_available} "
                    f"(order={order_qty}, allocated={allocated_qty}). Setting to 0."
                )
                final_available = Decimal("0")

            po_availability[po_item_id] = final_available

            logger.debug(
                f"PO {po_item_id}: order={order_qty}, "
                f"allocated={allocated_qty}, available={final_available}"
            )

    logger.info(
        f"Built PO availability cache: {len(po_availability)} items, "
        f"total_available={sum(po_availability.values())}"
    )

    return po_availability

def update_po_availability_after_allocation(
    po_availability: Dict[str, Decimal],
    allocated_candidates: List[LineAllocationCandidate],
) -> Dict[str, Decimal]:
    """
    Update PO availability cache after allocation.

    Called after each invoice line matching to track consumption.

    Args:
        po_availability: Current PO availability cache (MUTABLE)
        allocated_candidates: List of allocated candidates

    Returns:
        Updated po_availability dict (same object, modified in place)

    Example:
        # After matching line 1
        update_po_availability_after_allocation(cache, line1_allocated)
        # After matching line 2
        update_po_availability_after_allocation(cache, line2_allocated)
    """
    for candidate in allocated_candidates:
        po_item_id = str(candidate.po_item_id)
        allocated_qty = candidate.po_allocated_quantity

        if allocated_qty <= 0:
            continue

        # Get current available
        current_available = po_availability.get(po_item_id, Decimal("0"))

        # Subtract allocated quantity
        new_available = current_available - allocated_qty

        # Safety: Ensure non-negative
        if new_available < 0:
            logger.warning(
                f"PO item {po_item_id} available went NEGATIVE after allocation: "
                f"{new_available} (was {current_available}, allocated {allocated_qty}). "
                f"Setting to 0."
            )
            new_available = Decimal("0")

        # Update cache
        po_availability[po_item_id] = new_available

        logger.debug(
            f"Updated PO {po_item_id}: available {current_available} -> {new_available} "
            f"(allocated {allocated_qty})"
        )

    return po_availability

def get_po_allocation_summary(
    po_availability_initial: Dict[str, Decimal],
    po_availability_final: Dict[str, Decimal],
) -> Dict[str, Any]:
    """
    Generate summary of PO allocations across all invoice lines.

    Useful for audit trail and debugging.

    Args:
        po_availability_initial: Initial cache (before matching)
        po_availability_final: Final cache (after all matching)

    Returns:
        Summary dict with allocation statistics
        
    NOTE: Add this to app/core/matching/line_matching/line_match_context.py
    """
    total_initial = sum(po_availability_initial.values())
    total_final = sum(po_availability_final.values())
    total_allocated = total_initial - total_final

    # Find fully consumed POs
    fully_consumed = []
    partially_consumed = []

    for po_item_id in po_availability_initial.keys():
        initial = po_availability_initial[po_item_id]
        final = po_availability_final.get(po_item_id, Decimal("0"))

        if initial > 0:
            if final == 0:
                fully_consumed.append(po_item_id)
            elif final < initial:
                partially_consumed.append(po_item_id)

    return {
        "total_initial_available": float(total_initial),
        "total_final_available": float(total_final),
        "total_allocated": float(total_allocated),
        "allocation_percentage": float(
            (total_allocated / total_initial * 100) if total_initial > 0 else 0
        ),
        "num_pos_tracked": len(po_availability_initial),
        "num_fully_consumed": len(fully_consumed),
        "num_partially_consumed": len(partially_consumed),
        "fully_consumed_po_items": fully_consumed,
        "partially_consumed_po_items": partially_consumed,
    }

def parse_allocation_config(
    config_dict: Dict[str, Any],
) -> "AllocationConfig":
    """
    Parse allocation config from rule JSON.

    ✅ Phase 3: Extract allocation configuration with safe defaults

    Args:
        config_dict: allocation_config section from rule JSON

    Returns:
        AllocationConfig with validated values
    """

    try:
        # Extract with safe defaults
        enabled = config_dict.get("enabled", True)  # ⚠️ Default False for safety
        max_links = config_dict.get("max_links_per_line", 10)

        # Validate max_links range
        if not isinstance(max_links, int) or max_links < 1 or max_links > 50:
            logger.warning(f"Invalid max_links_per_line: {max_links}, using default 10")
            max_links = 10

        # Extract priority strategies
        priority_strategies = config_dict.get(
            "priority_strategies", ["best_score", "earliest_date"]
        )

        # Validate strategies
        valid_strategies = [
            "best_score",
            "earliest_date",
            "latest_date",
            "largest_quantity",
            "smallest_quantity",
        ]

        validated_strategies = []
        for strategy in priority_strategies:
            if strategy in valid_strategies:
                validated_strategies.append(strategy)
            else:
                logger.warning(f"Invalid priority strategy: {strategy}, skipping")

        if not validated_strategies:
            validated_strategies = ["best_score"]
            logger.warning("No valid strategies, using default: best_score")

        # Extract numeric thresholds with validation
        min_score = config_dict.get("min_match_score", 0.65)
        if not isinstance(min_score, (int, float)) or min_score < 0 or min_score > 1:
            logger.warning(f"Invalid min_match_score: {min_score}, using 0.65")
            min_score = 0.65

        min_allocation_pct = config_dict.get("min_allocation_percentage", 80.0)
        if (
            not isinstance(min_allocation_pct, (int, float))
            or min_allocation_pct < 0
            or min_allocation_pct > 100
        ):
            logger.warning(
                f"Invalid min_allocation_percentage: {min_allocation_pct}, using 80.0"
            )
            min_allocation_pct = 80.0

        # Extract boolean flags
        require_full = config_dict.get("require_full_allocation", False)
        allow_partial_po = config_dict.get("allow_partial_po_consumption", False)
        skip_allocated = config_dict.get("skip_fully_allocated_pos", True)
        auto_approve_partial = config_dict.get("auto_approve_partial_match", False)
        auto_approve_tolerance = config_dict.get(
            "auto_approve_if_within_tolerance", True
        )

        # Create config
        allocation_config = AllocationConfig(
            enabled=enabled,
            max_links_per_line=max_links,
            priority_strategies=validated_strategies,
            min_match_score=min_score,
            min_allocation_percentage=min_allocation_pct,
            require_full_allocation=require_full,
            allow_partial_po_consumption=allow_partial_po,
            skip_fully_allocated_pos=skip_allocated,
            auto_approve_partial_match=auto_approve_partial,
            auto_approve_if_within_tolerance=auto_approve_tolerance,
        )

        logger.info(
            f"Parsed allocation config: enabled={enabled}, "
            f"max_links={max_links}, strategies={validated_strategies}"
        )

        return allocation_config

    except Exception as e:
        logger.error(
            f"Error parsing allocation config: {e}, using defaults", exc_info=True
        )
        # Return safe defaults on error
        return AllocationConfig(
            enabled=False,  # Safe default
            max_links_per_line=10,
            priority_strategies=["best_score"],
            min_match_score=0.65,
            min_allocation_percentage=80.0,
        )
