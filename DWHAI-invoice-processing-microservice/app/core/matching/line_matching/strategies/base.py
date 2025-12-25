"""
Base Matching Strategy - Abstract class for line matching strategies

Defines the interface for different matching strategies (rule-based, LLM, hybrid).
Each strategy implements its own logic for scoring and matching invoice items
against PO/GR candidates.

IMPORTANT:
- Works with Dict data from API, NOT ORM models
- NO tolerance checking - that's handled separately
- LINE-LEVEL scoring only (material, quantity, price)
"""

from abc import ABC, abstractmethod
from decimal import Decimal
from typing import Any, Dict, List, Optional

from app.core.matching.line_matching.line_match_context import (
    LineMatchingContext,
    LineMatchingResult,
    LineAllocationCandidate,
    ScoredCandidate,    
)
from app.utils.logging import get_logger

logger = get_logger(__name__)


class BaseMatchingStrategy(ABC):
    """
    Abstract base class for invoice line matching strategies.

    Each strategy implements its own approach to matching:
    - RuleBasedStrategy: Traditional rule-based scoring
    - LLMStrategy: AI-powered matching
    - HybridStrategy: Combination of both

    All strategies work with Dict data from API and produce
    LineMatchingResult without tolerance checking.
    """

    def __init__(self, strategy_name: str):
        """
        Initialize strategy.

        Args:
            strategy_name: Name of the strategy (for logging/debugging)
        """
        self.strategy_name = strategy_name

        # Statistics tracking
        self._stats = {
            "total_matches_attempted": 0,
            "successful_matches": 0,
            "failed_matches": 0,
            "average_score": 0.0,
            "total_processing_time_ms": 0,
        }

        logger.info(f"{self.strategy_name} strategy initialized")

    @abstractmethod
    async def match_invoice_item(
        self,
        invoice_item: Dict[str, Any],
        po_candidates: List[Dict[str, Any]],
        gr_candidates: List[Dict[str, Any]],
        context: LineMatchingContext,
    ) -> LineMatchingResult:
        """
        Match a single invoice item against PO/GR candidates.

        Args:
            invoice_item: Invoice line item (Dict from API)
            po_candidates: List of PO candidates (Dict from API)
            gr_candidates: List of GR candidates (Dicts from API)
            context: Matching context with configuration
                    (includes material_mappings from MaterialMapper)

        Returns:
            LineMatchingResult with candidates and best match

        Note:
            - NO tolerance checking in this method
            - Returns LINE-LEVEL match scores only
            - Material mapping metadata available via context.material_mappings
        """
        pass

    @abstractmethod
    async def calculate_match_score(
        self,
        invoice_item: Dict[str, Any],
        po_item: Dict[str, Any],
        gr_item: Optional[Dict[str, Any]],
        context: LineMatchingContext,
    ) -> float:
        """
        Calculate match score for a specific PO (and optionally GR) candidate.

        Args:
            invoice_item: Invoice line item
            po_item: PO candidate (Dict from API)
            gr_item: Optional GR item (for 3-way matching)
            context: Matching context (includes material_mappings)

        Returns:
            Match score between 0.0 and 1.0

        Note:
            - LINE-LEVEL scoring only (material, quantity, price)
            - NO header-level factors (vendor, date already filtered)
            - Material mapping available via context.get_material_mapping(po_item_id)
        """
        pass

    async def match_batch(
        self,
        invoice_items: List[Dict[str, Any]],
        po_candidates: List[Dict[str, Any]],
        gr_candidates: List[Dict[str, Any]],
        context: LineMatchingContext,
    ) -> List[LineMatchingResult]:
        """
        Match multiple invoice items in batch.

        Default implementation: sequential processing.
        Subclasses can override for parallel/optimized processing.

        Args:
            invoice_items: List of invoice items
            po_candidates: List of PO candidates (Dict from API)
            gr_candidates: List of GR candidates
            context: Matching context (includes material_mappings)

        Returns:
            List of LineMatchingResult for each invoice item
        """
        results = []

        for invoice_item in invoice_items:
            try:
                result = await self.match_invoice_item(
                    invoice_item=invoice_item,
                    po_candidates=po_candidates,
                    gr_candidates=gr_candidates,
                    context=context,
                )
                results.append(result)

            except Exception as e:
                logger.error(
                    f"Error matching invoice item {invoice_item.get('invoice_item_id')}: {e}",
                    exc_info=True,
                )
                # Create error result
                from app.core.matching.line_matching.line_match_context import (
                    create_no_match_result,
                )

                error_result = create_no_match_result(
                    invoice_item=invoice_item,
                    matching_type=context.matching_type,
                    strategy=context.strategy,
                    reason=f"Processing error: {str(e)}",
                )
                results.append(error_result)

        return results

    def _update_statistics(
        self,
        processing_time_ms: float,
        score: float,
        success: bool,
    ):
        """Update internal statistics"""
        self._stats["total_matches_attempted"] += 1

        if success:
            self._stats["successful_matches"] += 1
        else:
            self._stats["failed_matches"] += 1

        # Update average score
        total_attempts = self._stats["total_matches_attempted"]
        current_avg = self._stats["average_score"]
        self._stats["average_score"] = (
            current_avg * (total_attempts - 1) + score
        ) / total_attempts

        # Update processing time
        self._stats["total_processing_time_ms"] += processing_time_ms

    def get_statistics(self) -> Dict[str, Any]:
        """Get strategy statistics"""
        stats = self._stats.copy()

        if stats["total_matches_attempted"] > 0:
            stats["success_rate"] = (
                stats["successful_matches"] / stats["total_matches_attempted"] * 100
            )
            stats["average_processing_time_ms"] = (
                stats["total_processing_time_ms"] / stats["total_matches_attempted"]
            )
        else:
            stats["success_rate"] = 0.0
            stats["average_processing_time_ms"] = 0.0

        return stats

    def reset_statistics(self):
        """Reset statistics counters"""
        self._stats = {
            "total_matches_attempted": 0,
            "successful_matches": 0,
            "failed_matches": 0,
            "average_score": 0.0,
            "total_processing_time_ms": 0,
        }

    # ==================== HELPER METHODS ====================

    def _validate_inputs(
        self,
        invoice_item: Dict[str, Any],
        po_candidates: List[Dict[str, Any]],
        context: LineMatchingContext,
    ):
        """
        Validate input parameters.

        Raises:
            ValueError: If inputs are invalid
        """
        if not invoice_item:
            raise ValueError("Invoice item is required")

        if "invoice_item_id" not in invoice_item:
            raise ValueError("Invoice item must have invoice_item_id")

        if not po_candidates:
            logger.warning(
                f"No PO candidates provided for invoice item "
                f"{invoice_item.get('invoice_item_id')}"
            )

        if not context:
            raise ValueError("LineMatchingContext is required")

    def _extract_invoice_item_data(
        self, invoice_item: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Extract and normalize invoice item data for matching.

        Args:
            invoice_item: Raw invoice item Dict from API

        Returns:
            Normalized data Dict with standard fields
        """
        return {
            "invoice_item_id": invoice_item.get("invoice_item_id"),
            "material_code": invoice_item.get("product_code")
            or invoice_item.get("product_name"),
            "material_name": invoice_item.get("product_name"),
            "quantity": float(invoice_item.get("quantity", 0)),
            "unit_price": float(invoice_item.get("unit_price", 0)),
            "amount": float(invoice_item.get("amount_after_vat", 0)),
            "unit_name": invoice_item.get("unit_name"),
        }

    def _extract_po_item_data(
        self,
        po_item: Dict[str, Any],
        context: Optional[LineMatchingContext] = None,
    ) -> Dict[str, Any]:
        """
        Extract and normalize PO item data for matching.

        Args:
            po_item: PO item Dict from API
            context: Optional context to get material mapping metadata

        Returns:
            Normalized data Dict with standard fields
        """
        normalized = {
            "po_item_id": po_item.get("po_item_id"),
            "po_number": po_item.get("po_number"),
            "item_number": po_item.get("item_number"),
            "material_code": po_item.get("material_number"),
            "material_name": po_item.get("short_text"),
            "quantity": float(po_item.get("order_quantity", 0)),
            "unit_price": float(po_item.get("net_price", 0)),
            "amount": float(po_item.get("net_value", 0)),
            "unit_name": po_item.get("order_unit"),
        }
        
        return normalized

    def _extract_gr_item_data(self, gr_item: Dict[str, Any]) -> Dict[str, Any]:
        """
        Extract and normalize GR item data for matching.

        Args:
            gr_item: GR item Dict from API

        Returns:
            Normalized data Dict with standard fields
        """
        return {
            "gr_item_id": gr_item.get("gr_item_id"),
            "material_document_number": gr_item.get("material_document_number"),
            "material_code": gr_item.get("material_number"),
            "quantity": float(gr_item.get("quantity", 0)),
            "po_number": gr_item.get("purchase_order_number"),
            "po_item": gr_item.get("purchase_order_item"),
        }

    def _calculate_string_similarity(self, str1: str, str2: str) -> float:
        """
        Calculate string similarity (simple implementation).

        Args:
            str1: First string
            str2: Second string

        Returns:
            Similarity score between 0.0 and 1.0
        """
        if not str1 or not str2:
            return 0.0

        # Normalize
        str1 = str1.upper().strip()
        str2 = str2.upper().strip()

        if str1 == str2:
            return 1.0

        # Simple character-by-character comparison
        max_len = max(len(str1), len(str2))
        if max_len == 0:
            return 1.0

        matches = sum(c1 == c2 for c1, c2 in zip(str1, str2))
        return matches / max_len

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}(strategy_name='{self.strategy_name}')"


class SimpleMatchingStrategy(BaseMatchingStrategy):
    """
    Simple/mock strategy for testing purposes.

    Returns a constant score for all matches.
    Useful for testing the matching pipeline without complex logic.
    """

    def __init__(self, constant_score: float = 0.75):
        super().__init__(strategy_name="simple")
        self.constant_score = constant_score

    async def match_invoice_item(
        self,
        invoice_item: Dict[str, Any],
        po_candidates: List[Dict[str, Any]],
        gr_candidates: List[Dict[str, Any]],
        context: LineMatchingContext,
    ) -> LineMatchingResult:
        """Simple implementation that returns constant score"""
        import uuid

        from app.core.matching.line_matching.line_match_context import MatchingStrategy

        scored_candidates = []

        for po_item in po_candidates[: context.max_candidates_per_item]:
            candidate = ScoredCandidate(
                invoice_item_id=uuid.UUID(invoice_item["invoice_item_id"]),
                po_item_id=uuid.UUID(str(po_item.get("po_item_id"))),
                score=self.constant_score, 
                score_components={
                    "material_score": self.constant_score,
                    "quantity_score": self.constant_score,
                    "price_score": self.constant_score,
                },
                po_available_quantity=Decimal(str(po_item.get("order_quantity", 100))),
                is_allocated=True,
                allocation_rank=1,
                po_allocated_quantity=Decimal(str(invoice_item.get("quantity", 100))),
                allocation_reason="Simple strategy: auto-allocated",
            )
            scored_candidates.append(candidate)
        
        allocated_candidates = []
        if scored_candidates:
            first = scored_candidates[0]
            allocated = LineAllocationCandidate(
                invoice_item_id=first.invoice_item_id,
                po_item_id=first.po_item_id,
                allocated_quantity=first.po_allocated_quantity,
                allocated_amount=Decimal(str(invoice_item.get("amount_after_vat", 10000))),
                score=first.score,
                score_components=first.score_components,
                rank=1,
                po_available_quantity=first.po_available_quantity,
                po_allocated_quantity=first.po_allocated_quantity,
                gr_details=[],
                allocation_reason=first.allocation_reason,
                risk_flags=[],
            )
            allocated_candidates.append(allocated)
        
        return LineMatchingResult(
            invoice_item_id=uuid.UUID(invoice_item["invoice_item_id"]),
            matching_type=context.matching_type,
            strategy_used=MatchingStrategy.RULE_BASED,
            candidates=scored_candidates,
            allocated_candidates=allocated_candidates,            
            matching_status="matched" if allocated_candidates else "no_candidates",
        )
    
    async def calculate_match_score(
        self,
        invoice_item: Dict[str, Any],
        po_item: Dict[str, Any],
        gr_item: Optional[Dict[str, Any]],
        context: LineMatchingContext,
    ) -> float:
        """Return constant score"""
        return self.constant_score
