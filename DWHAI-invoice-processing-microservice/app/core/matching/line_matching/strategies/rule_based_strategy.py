# app/core/matching/line_matching/strategies/rule_based_strategy.py

"""
Rule-Based Matching Strategy - Traditional rule-based invoice line matching

Implements rule-based matching logic using configurable scoring weights.
Routes to appropriate matcher (2-way or 3-way) based on matching type.

Key features:
- Uses scoring weights from LineMatchingContext
- Integrates MaterialMapper results
- Generates candidates with detailed scoring
- Identifies risk flags and review requirements

Works with Dict data from API, NOT ORM models.
"""

import time
import uuid
from decimal import Decimal
from typing import Any, Dict, List, Optional

from app.core.matching.line_matching.line_match_context import (
    AllocationConfig,
    LineMatchingContext,
    LineMatchingResult,
    LineAllocationCandidate,
    ScoredCandidate,
    MatchingStrategy,
    MatchType,
    create_allocation_summary,
    create_no_match_result,    
    determine_review_requirement_for_line,
)
from app.core.matching.line_matching.matchers.three_way_matcher import (
    create_three_way_matcher,
)
from app.core.matching.line_matching.matchers.two_way_matcher import (
    create_two_way_matcher,
)
from app.core.matching.line_matching.strategies.base import BaseMatchingStrategy
from app.domain.enums import (
    AllocationPriorityStrategy,
    AllocationReasonEnum,
    GRMovementType,
)
from app.utils.helpers import safe_decimal
from app.utils.logging import get_logger

logger = get_logger(__name__)


class RuleBasedStrategy(BaseMatchingStrategy):
    """
    Rule-based matching strategy.

    Uses traditional scoring rules with configurable weights.
    Routes to 2-way or 3-way matcher based on matching type.
    """

    def __init__(self):
        """Initialize rule-based strategy"""
        super().__init__(strategy_name="rule_based")

        # Initialize matchers
        self.two_way_matcher = create_two_way_matcher()
        self.three_way_matcher = create_three_way_matcher()

        logger.info("RuleBasedStrategy initialized with 2-way and 3-way matchers")

    async def match_invoice_item(
        self,
        invoice_item: Dict[str, Any],
        po_candidates: List[Dict[str, Any]],
        gr_candidates: List[Dict[str, Any]],
        context: LineMatchingContext,
    ) -> LineMatchingResult:
        """
        Match a single invoice item against PO/GR candidates.
        
        Returns:
            LineMatchingResult with allocated_candidates
        """
        start_time = time.time()
        
        try:
            self._validate_inputs(invoice_item, po_candidates, context)
            
            invoice_item_id = uuid.UUID(invoice_item["invoice_item_id"])
            
            if not po_candidates:
                logger.warning(f"No PO candidates for invoice item {invoice_item_id}")
                return create_no_match_result(
                    invoice_item=invoice_item,
                    matching_type=context.matching_type,
                    strategy=MatchingStrategy.RULE_BASED,
                    reason="No PO candidates available",
                )  


            # ✅ Step 1: Generate scored candidates
            scored_candidates = await self._generate_candidates(
                invoice_item=invoice_item,
                po_candidates=po_candidates,
                gr_candidates=gr_candidates,
                context=context,
            )            
           

            # ✅ Step 2: Allocate matches (returns LineAllocationCandidate)
            allocated_candidates, allocation_summary = self._allocate_matches(
                candidates=scored_candidates,
                invoice_item=invoice_item,
                context=context,
            )            

            # ✅ Step 3: Calculate totals
            total_allocated_qty = sum(
                c.po_allocated_quantity for c in allocated_candidates
            ) or Decimal("0")
            total_allocated_amt = sum(
                c.allocated_amount for c in allocated_candidates
            ) or Decimal("0")
            
            required_qty = Decimal(str(invoice_item.get("quantity", 0)))
            required_amt = Decimal(str(invoice_item.get("amount_after_vat", 0)))
            
            remaining_qty = required_qty - total_allocated_qty
            remaining_amt = required_amt - total_allocated_amt
            
            # ✅ Step 4: Get matching status
            matching_status = allocation_summary.get(
                "allocation_status", "no_candidates"
            )
            
            # ✅ Step 5: Determine review requirement
            requires_review, review_reasons = determine_review_requirement_for_line(
                allocated_candidates=allocated_candidates,
                allocation_summary=allocation_summary,
                context=context,
            )
            
            # ✅ Step 6: Build result
            result = LineMatchingResult(
                invoice_item_id=invoice_item_id,
                matching_type=context.matching_type,
                strategy_used=MatchingStrategy.RULE_BASED,
                candidates=scored_candidates,
                allocated_candidates=allocated_candidates,                
                allocation_summary=allocation_summary,
                total_allocated_quantity=total_allocated_qty,
                total_allocated_amount=total_allocated_amt,
                remaining_quantity=remaining_qty,
                remaining_amount=remaining_amt,
                matching_status=matching_status,
                requires_review=requires_review,
                review_reasons=review_reasons,
                performance_metrics={
                    "processing_time_ms": (time.time() - start_time) * 1000,
                    "candidates_evaluated": len(po_candidates),
                    "candidates_generated": len(scored_candidates),
                    "candidates_allocated": len(allocated_candidates),
                    "strategy": "rule_based",
                    "matching_type": context.matching_type.value,
                },
            )
            
            # Update statistics
            processing_time_ms = (time.time() - start_time) * 1000
            self._update_statistics(
                processing_time_ms=processing_time_ms,
                score=result.match_score,
                success=matching_status == "matched",
            )
            
            logger.debug(
                f"Rule-based matching completed for {invoice_item_id}: "
                f"status={matching_status}, "
                f"allocated={len(allocated_candidates)} POs, "
                f"allocation={allocation_summary.get('allocation_percentage', 0):.1f}%"
            )       


            return result
        
        except Exception as e:
            logger.error(
                f"Error in rule-based matching for invoice item "
                f"{invoice_item.get('invoice_item_id')}: {e}",
                exc_info=True,
            )
            return create_no_match_result(
                invoice_item=invoice_item,
                matching_type=context.matching_type,
                strategy=MatchingStrategy.RULE_BASED,
                reason=f"Matching error: {str(e)}",
            )

    async def calculate_match_score(
        self,
        invoice_item: Dict[str, Any],
        po_item: Dict[str, Any],
        gr_item: Optional[Dict[str, Any]],
        context: LineMatchingContext,
    ) -> float:
        """
        Calculate match score for a specific candidate.

        Routes to appropriate matcher based on matching type.

        Args:
            invoice_item: Invoice line item
            po_item: PO candidate (Dict from API)
            gr_item: Optional GR item (for 3-way matching)
            context: Matching context (includes material_mappings)

        Returns:
            Match score between 0.0 and 1.0
        """
        try:
            if context.matching_type == MatchType.TWO_WAY:
                # 2-way matching (Invoice-PO)
                score, _ = await self.two_way_matcher.calculate_match_score(
                    invoice_item=invoice_item,
                    po_item=po_item,
                    context=context,
                )
                return score

            elif context.matching_type == MatchType.THREE_WAY:
                # 3-way matching (Invoice-PO-GR)
                score, _ = await self.three_way_matcher.calculate_match_score(
                    invoice_item=invoice_item,
                    po_item=po_item,
                    gr_item=gr_item,
                    context=context,
                )
                return score

            else:
                logger.error(f"Unknown matching type: {context.matching_type}")
                return 0.0

        except Exception as e:
            logger.error(f"Error calculating match score: {e}", exc_info=True)
            return 0.0

    # ==================== PRIVATE METHODS ====================

    def _allocate_matches(
        self,
        candidates: List[ScoredCandidate],
        invoice_item: Dict[str, Any],
        context: LineMatchingContext,
    ) -> tuple[List[LineAllocationCandidate], Dict[str, Any]]:
        """
        Allocate invoice quantity across multiple PO items.
        
        Always uses allocation logic (1-1 matching = N=1 case).
        
        Args:
            candidates: All scored candidates (ScoredCandidate)
            invoice_item: Invoice line item
            context: Matching context with allocation config
        
        Returns:
            Tuple of (allocated_candidates, allocation_summary)
        """

        config = context.allocation_config       

        # Filter by min_match_score
        acceptable = [c for c in candidates if c.score >= config.min_match_score]

        if not acceptable:
            logger.debug("No candidates meet min_match_score threshold")
            summary = create_allocation_summary([], invoice_item, config, candidates)
            return ([], summary)

        # Sort by priority strategies
        sorted_candidates = self._apply_priority_sorting(
            acceptable, config.priority_strategies, context
        )

        # Perform greedy allocation
        allocated_scored = self._perform_greedy_allocation(
            sorted_candidates=sorted_candidates,
            invoice_item=invoice_item,
            config=config,
            context=context,
        )

        allocated_candidates = [
            self._convert_to_line_allocation_candidate(sc, invoice_item)
            for sc in allocated_scored
        ]

        # Create allocation summary
        summary = create_allocation_summary(
            allocated_candidates, invoice_item, config, sorted_candidates
        )

        logger.debug(
            f"Allocated {len(allocated_candidates)} PO items, "
            f"percentage: {summary.get('allocation_percentage', 0):.1f}%"
        )

        return (allocated_candidates, summary)

    def _convert_to_line_allocation_candidate(
        self,
        scored: ScoredCandidate,
        invoice_item: Dict[str, Any],
    ) -> LineAllocationCandidate:
        """
        Convert ScoredCandidate to LineAllocationCandidate.
        
        Extracts allocation metadata set during _perform_greedy_allocation().
        
        Args:
            scored: ScoredCandidate with allocation metadata
            invoice_item: Invoice line item (for amount calculation)
        
        Returns:
            LineAllocationCandidate ready for persistence
        """
        # Calculate allocated amount (proportional to quantity)
        invoice_qty = Decimal(str(invoice_item.get("quantity", 0)))
        invoice_amt = Decimal(str(invoice_item.get("amount_before_vat", 0)))
        
        allocated_qty = scored.po_allocated_quantity
        
        if invoice_qty > 0:
            allocated_amt = (allocated_qty / invoice_qty) * invoice_amt
        else:
            allocated_amt = Decimal("0")
        
        return LineAllocationCandidate(
            invoice_item_id=scored.invoice_item_id,
            po_item_id=scored.po_item_id,
            allocated_quantity=allocated_qty,
            allocated_amount=allocated_amt,
            score=scored.score,
            score_components=scored.score_components,
            rank=scored.allocation_rank,
            po_available_quantity=scored.po_available_quantity,
            po_allocated_quantity=scored.po_allocated_quantity,
            gr_details=scored.gr_details,
            allocation_reason=scored.allocation_reason,
            risk_flags=scored.risk_flags,
            material_mapping_confidence=scored.material_mapping_confidence,
            material_mapping_status=scored.material_mapping_status,
        )    

    def _perform_greedy_allocation(
        self,
        sorted_candidates: List[ScoredCandidate],
        invoice_item: Dict[str, Any],
        config: AllocationConfig,
        context: LineMatchingContext,
    ) -> List[ScoredCandidate]:
        """
        Core greedy allocation algorithm.
        
        Allocates invoice quantity across PO items in priority order.
        Mutates candidates (sets is_allocated, allocation_rank, po_allocated_quantity).
        
        Args:
            sorted_candidates: Candidates sorted by priority (ScoredCandidate)
            invoice_item: Invoice line item
            config: Allocation configuration
            context: Matching context
        
        Returns:
            List of allocated ScoredCandidate (subset of input, with metadata set)
        """

        allocated: List[ScoredCandidate] = []

        required_qty = Decimal(str(invoice_item.get("quantity", 0)))
        remaining_qty = required_qty

        logger.debug(
            f"Starting greedy allocation: required_qty={required_qty}, "
            f"candidates={len(sorted_candidates)}"
        )

        for rank, candidate in enumerate(sorted_candidates, start=1):
            # Check max links limit
            if len(allocated) >= config.max_links_per_line:
                candidate.allocation_reason = (
                    AllocationReasonEnum.MAX_LINKS_REACHED.value
                )
                logger.debug(f"Max links reached ({config.max_links_per_line})")
                break

            # Get PO available quantity
            po_available = self._get_po_available_quantity(candidate, context)

            if po_available <= 0:
                candidate.allocation_reason = (
                    AllocationReasonEnum.PO_FULLY_ALLOCATED.value
                )
                logger.debug(f"PO {candidate.po_item_id} has no available quantity")
                continue

            # Determine allocation quantity
            if po_available > remaining_qty:
                # PO has more than needed
                if not config.allow_partial_po_consumption:
                    candidate.allocation_reason = (
                        f"PO qty ({po_available}) exceeds remaining ({remaining_qty}), "
                        f"partial consumption not allowed"
                    )
                    logger.debug(
                        f"Skipping PO {candidate.po_item_id}: "
                        f"qty {po_available} > remaining {remaining_qty}"
                    )
                    continue
                else:
                    # Partial consumption allowed (future feature)
                    allocated_qty = remaining_qty
            else:
                # PO has less than or equal to needed - allocate all
                allocated_qty = po_available

            # Allocate this PO (mutate candidate)
            candidate.is_allocated = True
            candidate.allocation_rank = rank
            candidate.po_allocated_quantity = allocated_qty
            candidate.allocation_reason = AllocationReasonEnum.ALLOCATED_SUCCESS.value
            
            allocated.append(candidate)
            remaining_qty -= allocated_qty

            logger.debug(
                f"Allocated PO {candidate.po_item_id}: "
                f"qty={allocated_qty}, remaining={remaining_qty}"
            )

            # Check if fully allocated
            if remaining_qty <= 0:
                logger.debug("Invoice item fully allocated")
                break

        logger.debug(
            f"Allocation complete: allocated={len(allocated)} POs, "
            f"remaining={remaining_qty}"
        )

        return allocated

    def _apply_priority_sorting(
        self,
        candidates: List[ScoredCandidate],
        strategies: List[str],
        context: LineMatchingContext,
    ) -> List[ScoredCandidate]:
        """
        Sort candidates by priority strategies.

        Applies multiple sorting criteria in order (e.g., score then date).

        Args:
            candidates: List of candidates to sort
            strategies: List of strategy names (from AllocationPriorityStrategy)
            context: Matching context (for PO metadata)

        Returns:
            Sorted list of candidates
        """

        def multi_key(candidate: ScoredCandidate):
            """Generate sort key tuple for multiple criteria"""
            keys: list[Any] = []
            for strategy in strategies:
                if strategy == AllocationPriorityStrategy.BEST_SCORE.value:
                    # Higher score first → negative for ascending sort
                    keys.append(-candidate.score)

                elif strategy == AllocationPriorityStrategy.EARLIEST_DATE.value:
                    # Earlier date first
                    po_date = self._get_po_date(candidate, context)
                    keys.append(po_date or "9999-99-99")

                elif strategy == AllocationPriorityStrategy.LATEST_DATE.value:
                    # Later date first → negative
                    po_date = self._get_po_date(candidate, context)
                    # Convert to comparable value
                    if po_date:
                        keys.append(po_date)
                    else:
                        keys.append("0000-00-00")

                elif strategy == AllocationPriorityStrategy.LARGEST_QUANTITY.value:
                    # Largest quantity first → negative
                    po_qty = candidate.po_available_quantity or Decimal("0")
                    keys.append(-po_qty)

                elif strategy == AllocationPriorityStrategy.SMALLEST_QUANTITY.value:
                    # Smallest quantity first (exact fit preference)
                    po_qty = candidate.po_available_quantity or Decimal("0")
                    keys.append(po_qty)

                else:
                    logger.warning(f"Unknown priority strategy: {strategy}")

            return tuple(keys)

        return sorted(candidates, key=multi_key)

    def _get_po_available_quantity(
        self,
        candidate: ScoredCandidate,
        context: LineMatchingContext,
    ) -> Decimal:
        """
        Get available quantity for PO item.
        
        Since po_available_quantity is set during _generate_candidates(),
        we can directly return it.
        
        Args:
            candidate: ScoredCandidate with po_available_quantity set
            context: Matching context (for fallback)
        
        Returns:
            Available quantity (Decimal)
        """
        # ✅ SIMPLE: Just return from candidate (already calculated)
        po_available = candidate.po_available_quantity
        
        if po_available > 0:
            logger.debug(
                f"Using candidate's po_available_quantity: {candidate.po_item_id} = {po_available}"
            )
            return po_available
        
        # ❌ Fallback (should not happen if _generate_candidates works correctly)
        logger.warning(
            f"Candidate {candidate.po_item_id} has po_available_quantity=0, "
            f"trying cache fallback"
        )
        
        po_item_id = str(candidate.po_item_id)
        
        # Try cache
        if po_item_id in context.po_availability:
            cached_qty = context.po_availability[po_item_id]
            logger.debug(f"Fallback: Using cached PO availability: {po_item_id} = {cached_qty}")
            return cached_qty
        
        # Last resort: return 0 (should log error)
        logger.error(
            f"Cannot determine PO availability for {po_item_id}, "
            f"returning 0 (will be skipped in allocation)"
        )
        return Decimal("0")

    def _get_po_date(
        self,
        candidate: ScoredCandidate,
        context: LineMatchingContext,
    ) -> Optional[str]:
        """
        Get PO document date for sorting.

        Args:
            candidate: Match candidate
            context: Matching context (with po_headers)

        Returns:
            Date string (YYYY-MM-DD) or None
        """
        # TODO: Proper lookup from context.po_headers
        # For now, return None (will sort to end)

        # This is a simplified version
        # In Phase 3, implement proper PO header lookup
        po_item_id = str(candidate.po_item_id)

        # Find PO header from context
        for po_number, po_header in context.po_headers.items():
            # Check if this PO contains the item (simplified)
            if "document_date" in po_header:
                return po_header["document_date"]

        return None

    def _calculate_po_allocated_amount(
        self,
        candidate: ScoredCandidate,
        allocated_qty: Decimal,
        invoice_item: Dict[str, Any],
    ) -> Decimal:
        """
        Calculate allocated amount for this PO.

        Proportional to quantity allocated.

        Formula:
        allocated_amount = (allocated_qty / invoice_qty) * invoice_amount

        Args:
            candidate: Match candidate
            allocated_qty: Quantity allocated from this PO
            invoice_item: Invoice line item

        Returns:
            Allocated amount (Decimal)
        """
        invoice_qty = Decimal(str(invoice_item.get("quantity", 0)))
        invoice_amt = Decimal(str(invoice_item.get("amount_after_vat", 0)))

        if invoice_qty > 0:
            return (allocated_qty / invoice_qty) * invoice_amt

        return Decimal("0")

    async def _generate_candidates(
        self,
        invoice_item: Dict[str, Any],
        po_candidates: List[Dict[str, Any]],
        gr_candidates: List[Dict[str, Any]],
        context: LineMatchingContext,
    ) -> List[ScoredCandidate]:
        """
        Generate match candidates for all PO items.

        Evaluates each PO candidate and creates MatchCandidate objects.

        Returns:
            List of MatchCandidate, sorted by score (descending)
        """
        candidates = []
        invoice_item_id = uuid.UUID(invoice_item["invoice_item_id"])

        # Limit number of candidates to evaluate
        max_candidates = min(
            len(po_candidates),
            context.max_candidates_per_item,
        )

        for po_item in po_candidates[:max_candidates]:
            try:
                # Find matching GR item (for 3-way)
                gr_details = self._find_all_matching_grs(po_item, gr_candidates)

                gr_summary = self._build_gr_summary_for_validation(po_item, gr_details)

                # Calculate score using appropriate matcher
                overall_score, component_scores = (
                    await self._calculate_score_with_components(
                        invoice_item=invoice_item,
                        po_item=po_item,
                        gr_item=gr_summary,
                        context=context,
                    )
                )

                # Generate match reasons
                match_reasons = self._generate_match_reasons(
                    invoice_item=invoice_item,
                    po_item=po_item,
                    gr_item=gr_summary,
                    overall_score=overall_score,
                    component_scores=component_scores,
                    context=context,
                )

                # Identify risk flags
                risk_flags = self._identify_risk_flags(
                    invoice_item=invoice_item,
                    po_item=po_item,
                    gr_item=gr_summary,
                    component_scores=component_scores,
                    context=context,
                )

                # ✅ Get material mapping confidence from context
                po_item_id = str(po_item.get("po_item_id", ""))
                material_confidence = None
                material_mapping_status = None
                po_available_qty = Decimal("0")

                if context.use_material_mapper and po_item_id:
                    mapping = context.get_material_mapping(
                        invoice_item_id=str(invoice_item_id), po_item_id=po_item_id
                    )
                    if mapping:
                        material_confidence = mapping.get("confidence")
                        material_mapping_status = mapping.get("status")

                # Try cache first
                if po_item_id in context.po_availability:
                    po_available_qty = context.po_availability[po_item_id]
                    logger.debug(f"✅ Using cached PO availability: {po_item_id} = {po_available_qty}")
                else:
                    # Cache miss - calculate manually
                    logger.debug(f"❌ Cache miss for PO {po_item_id}, calculating manually")
                    po_available_qty = self._calculate_po_net_quantity(
                        po_item=po_item,
                        gr_details=gr_details,
                        context=context,
                    )

                # Create candidate
                candidate = ScoredCandidate(
                    invoice_item_id=invoice_item_id,
                    po_item_id=uuid.UUID(str(po_item.get("po_item_id"))),
                    score=overall_score,
                    score_components=component_scores,
                    po_available_quantity=po_available_qty,
                    gr_details=gr_details,
                    material_mapping_confidence=material_confidence,
                    material_mapping_status=material_mapping_status,
                    risk_flags=risk_flags,
                    match_reasons=match_reasons,
                    # ✅ Allocation fields (default values, will be set later)
                    is_allocated=False,
                    allocation_rank=0,
                    po_allocated_quantity=Decimal("0"),
                    allocation_reason="",
                )
                
                candidates.append(candidate)

            except Exception as e:
                logger.error(
                    f"Error generating candidate for PO item {po_item.get('id')}: {e}",
                    exc_info=True,
                )
                continue

        # Sort by score (descending)
        candidates.sort(key=lambda c: c.score, reverse=True)

        logger.debug(
            f"Generated {len(candidates)} candidates for invoice item {invoice_item_id}"
        )

        return candidates

    async def _calculate_score_with_components(
        self,
        invoice_item: Dict[str, Any],
        po_item: Dict[str, Any],
        gr_item: Optional[Dict[str, Any]],
        context: LineMatchingContext,
    ) -> tuple[float, Dict[str, float]]:
        """
        Calculate score and return components.

        Routes to appropriate matcher.

        Returns:
            Tuple of (overall_score, component_scores_dict)
        """
        if context.matching_type == MatchType.TWO_WAY:
            return await self.two_way_matcher.calculate_match_score(
                invoice_item=invoice_item,
                po_item=po_item,
                context=context,
            )
        else:  # THREE_WAY
            return await self.three_way_matcher.calculate_match_score(
                invoice_item=invoice_item,
                po_item=po_item,
                gr_item=gr_item,
                context=context,
            )

    def _generate_match_reasons(
        self,
        invoice_item: Dict[str, Any],
        po_item: Dict[str, Any],
        gr_item: Optional[Dict[str, Any]],
        overall_score: float,
        component_scores: Dict[str, float],
        context: LineMatchingContext,
    ) -> List[str]:
        """Generate match reasons using appropriate matcher"""
        if context.matching_type == MatchType.TWO_WAY:
            return self.two_way_matcher.generate_match_reasons(
                invoice_item=invoice_item,
                po_item=po_item,
                overall_score=overall_score,
                component_scores=component_scores,
                context=context,
            )
        else:  # THREE_WAY
            return self.three_way_matcher.generate_match_reasons(
                invoice_item=invoice_item,
                po_item=po_item,
                gr_item=gr_item,
                overall_score=overall_score,
                component_scores=component_scores,
                context=context,
            )

    def _identify_risk_flags(
        self,
        invoice_item: Dict[str, Any],
        po_item: Dict[str, Any],
        gr_item: Optional[Dict[str, Any]],
        component_scores: Dict[str, float],
        context: LineMatchingContext,
    ) -> List[str]:
        """Identify risk flags using appropriate matcher"""
        if context.matching_type == MatchType.TWO_WAY:
            return self.two_way_matcher.identify_risk_flags(
                invoice_item=invoice_item,
                po_item=po_item,
                component_scores=component_scores,
                context=context,
            )
        else:  # THREE_WAY
            return self.three_way_matcher.identify_risk_flags(
                invoice_item=invoice_item,
                po_item=po_item,
                gr_item=gr_item,
                component_scores=component_scores,
                context=context,
            )

    def _apply_gr_sign(
        self,
        quantity: Decimal,
        movement_type: str,
    ) -> Decimal:
        """
        Apply sign to GR quantity based on movement type.

        Args:
            quantity: Unsigned quantity from source (always positive)
            movement_type: SAP movement type

        Returns:
            Signed quantity (positive for receipts, negative for reversals)
        """
        # Force absolute value first (safety)
        abs_qty = abs(quantity)

        # Check if reversal
        if GRMovementType.is_reversal(movement_type):
            return -abs_qty  # Negative
        elif GRMovementType.is_receipt(movement_type):
            return abs_qty  # Positive
        else:
            # Unknown movement type - log warning and treat as receipt
            logger.warning(
                f"Unknown GR movement type: {movement_type}, treating as receipt"
            )
            return abs_qty

    def _calculate_gr_amount(
        self,
        gr_quantity: Decimal,
        po_unit_price: Decimal,
    ) -> Decimal:
        """
        Calculate GR amount = gr_quantity * po_unit_price.

        Args:
            gr_quantity: SIGNED quantity
            po_unit_price: PO unit price (always positive)

        Returns:
            SIGNED amount
        """
        return gr_quantity * po_unit_price

    def _get_po_order_quantity(
        self,
        po_item_id: str,
        context: LineMatchingContext,
    ) -> Decimal:
        """
        Get PO order quantity from context.

        Args:
            po_item_id: PO item UUID as string
            context: Matching context with po_headers

        Returns:
            PO order quantity (Decimal)
        """
        # Search in po_headers
        for po_number, po_header in context.po_headers.items():
            po_items = po_header.get("items", [])

            for po_item in po_items:
                if str(po_item.get("po_item_id")) == po_item_id:
                    order_qty = safe_decimal(po_item.get("order_quantity", 0))
                    logger.debug(f"PO {po_item_id} order_quantity: {order_qty}")
                    return order_qty

        # Not found - log warning and return 0
        logger.warning(f"PO item {po_item_id} not found in context.po_headers")
        return Decimal("0")

    def _find_all_matching_grs(
        self,
        po_item: Dict[str, Any],
        gr_candidates: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        """
        Tìm tất cả GR Items thuộc PO Item và apply signed quantities.

        Args:
            po_item: PO line item (Dict from API)
            gr_candidates: List of all GR candidates

        Returns:
            List of GR details with SIGNED quantities and amounts
        """
        gr_details: list[dict] = []

        po_item_id = str(po_item.get("po_item_id", ""))
        po_number = po_item.get("po_number", "").strip()
        po_item_number = po_item.get("item_number", "").strip()

        if not po_item_id or po_item_id == "None":
            logger.debug("PO item missing po_item_id")
            return gr_details

        po_unit_price = safe_decimal(po_item.get("net_price", 0))

        for gr_item in gr_candidates:
            # Check if GR belongs to this PO
            gr_po_number = gr_item.get("purchase_order_number", "").strip()
            if gr_po_number != po_number:
                continue

            # Check PO item number match (if available)
            gr_po_item = gr_item.get("purchase_order_item", "").strip()
            if gr_po_item and po_item_number and gr_po_item != po_item_number:
                continue

            # Get unsigned quantity from source
            unsigned_qty = safe_decimal(gr_item.get("quantity", 0))
            movement_type = gr_item.get("movement_type", "101")

            # ✅ Apply sign based on movement type
            signed_qty = self._apply_gr_sign(unsigned_qty, movement_type)

            # Skip zero quantity
            if signed_qty == 0:
                logger.warning(f"GR Item {gr_item.get('gr_item_id')} has zero quantity")
                continue

            # ✅ Calculate signed amount
            signed_amount = self._calculate_gr_amount(signed_qty, po_unit_price)

            gr_details.append(
                {
                    "gr_item_id": str(gr_item.get("gr_item_id", "")),
                    "gr_number": gr_item.get("material_document_number", ""),
                    "gr_item_number": gr_item.get("item_number", ""),
                    "gr_quantity": signed_qty,  # SIGNED
                    "gr_amount": signed_amount,  # SIGNED
                    "movement_type": movement_type,
                    "reference_document_number": gr_item.get(
                        "reference_document_number", ""
                    ),
                    "reference_item": gr_item.get("reference_item", ""),
                }
            )

        # Log summary
        if gr_details:
            total_net_qty = sum(gr["gr_quantity"] for gr in gr_details)
            logger.debug(
                f"Found {len(gr_details)} GR items for PO {po_item_id}, "
                f"total net qty: {total_net_qty}"
            )

        return gr_details

    def _calculate_po_net_quantity(
        self,
        po_item: Dict[str, Any],
        gr_details: List[Dict[str, Any]],
        context: LineMatchingContext,
    ) -> Decimal:
        """
        Calculate PO net available quantity.

        Args:
            po_item: PO line item
            gr_details: List of GR details with signed quantities
            context: Matching context

        Returns:
            Net available quantity (Decimal)
        """
        po_item_id = str(po_item.get("po_item_id", ""))

        # Get PO order quantity
        po_order_qty = safe_decimal(po_item.get("order_quantity", 0))

        # For 2-way matching: return full order quantity
        if context.matching_type == MatchType.TWO_WAY:
            logger.debug(f"2-way matching: PO {po_item_id} full qty = {po_order_qty}")
            return po_order_qty

        # For 3-way matching: calculate net
        # Net = Order qty - Sum(SIGNED GR quantities)
        total_gr_qty = sum(gr["gr_quantity"] for gr in gr_details)
        po_net_qty = po_order_qty - total_gr_qty

        # Safety check: negative net qty indicates data issue
        if po_net_qty < 0:
            logger.warning(
                f"PO {po_item_id} has NEGATIVE net_qty: {po_net_qty} "
                f"(order={po_order_qty}, gr_total={total_gr_qty}). "
                f"Possible data sync issue. Setting to 0."
            )
            return Decimal("0")

        logger.debug(
            f"3-way matching: PO {po_item_id} order={po_order_qty}, "
            f"gr_total={total_gr_qty}, net={po_net_qty}"
        )

        return po_net_qty

    def _build_gr_summary_for_validation(
        self,
        po_item: Dict[str, Any],
        gr_details: List[Dict[str, Any]],
    ) -> Optional[Dict[str, Any]]:
        """
        Build GR summary dict for Three-Way Matcher validation.

        Three-Way Matcher expects a single gr_item dict.
        This method aggregates gr_details into a summary format.

        Args:
            po_item: PO item dict
            gr_details: List of GR items with signed quantities

        Returns:
            GR summary dict (compatible with Three-Way Matcher) or None if no GRs
        """
        if not gr_details:
            return None

        # Use first GR as base (for PO reference info)
        first_gr = gr_details[0]

        # Calculate net quantity (sum of signed quantities)
        total_gr_quantity = sum(gr["gr_quantity"] for gr in gr_details)

        # Build summary dict (compatible with Three-Way Matcher interface)
        gr_summary = {
            # ✅ PO reference (from first GR)
            "purchase_order_number": po_item.get("po_number", ""),
            "purchase_order_item": po_item.get("item_number", ""),
            "material_number": po_item.get("material_number", ""),
            # ✅ Aggregated quantity (net of receipts & reversals)
            "quantity": float(total_gr_quantity),
            # ✅ GR document info (from first GR for reference)
            "goods_receipt_number": first_gr.get("gr_number", ""),
            "item_number": first_gr.get("gr_item_number", ""),
            "movement_type": first_gr.get("movement_type", "101"),
            "posting_date": first_gr.get("posting_date", ""),
            # ✅ Metadata for debugging
            "_is_aggregated": True,
            "_num_gr_items": len(gr_details),
            "_gr_details": gr_details,  # Keep full details for reference
        }

        logger.debug(
            f"Built GR summary for PO {po_item.get('po_item_id')}: "
            f"{len(gr_details)} GR items, net qty = {total_gr_quantity}"
        )

        return gr_summary    

    def get_detailed_statistics(self) -> Dict[str, Any]:
        """Get detailed statistics including matcher stats"""
        stats = self.get_statistics()

        # Add matcher-specific statistics
        stats["two_way_matcher"] = self.two_way_matcher.get_statistics()
        stats["three_way_matcher"] = self.three_way_matcher.get_statistics()

        return stats

    def reset_all_statistics(self):
        """Reset all statistics including matchers"""
        self.reset_statistics()
        self.two_way_matcher.reset_statistics()
        self.three_way_matcher.reset_statistics()


# Factory function
def create_rule_based_strategy() -> RuleBasedStrategy:
    """Create a rule-based matching strategy instance"""
    return RuleBasedStrategy()
