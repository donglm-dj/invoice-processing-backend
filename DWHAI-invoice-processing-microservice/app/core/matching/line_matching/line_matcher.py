# app/core/matching/line_matching/line_matcher.py

"""
Line Matcher - Main orchestrator for invoice line matching

High-level interface for matching invoice lines against PO/GR items.
Coordinates:
- Strategy selection (rule-based, LLM, hybrid)
- Batch processing
- Performance tracking
- Result aggregation

Works with Dict data from API, NOT ORM models.
NO tolerance checking - that's done separately after matching.
"""

import time
import uuid
from typing import Any, Dict, List, Optional

from app.core.matching.line_matching.line_match_context import (
    BatchMatchingResult,
    LineMatchingContext,
    LineMatchingResult,
    create_no_match_result,
)
from app.core.matching.line_matching.line_match_context import (
    MatchingStrategy as MatchingStrategyEnum,
)
from app.core.matching.line_matching.strategies.base import BaseMatchingStrategy
from app.core.matching.line_matching.strategies.llm_strategy import create_llm_strategy
from app.core.matching.line_matching.strategies.rule_based_strategy import (
    create_rule_based_strategy,
)
from app.utils.logging import get_logger

logger = get_logger(__name__)


class LineMatcher:
    """
    Main orchestrator for invoice line matching.

    Responsibilities:
    - Strategy selection and initialization
    - Single and batch matching coordination
    - Performance tracking
    - Result aggregation
    - Error handling

    Usage:
        matcher = LineMatcher()
        result = await matcher.match_single(invoice_item, po_candidates, context)
        batch_result = await matcher.match_batch(invoice_items, po_candidates, context)
    """

    def __init__(self) -> None:
        """Initialize line matcher with all strategies"""
        self.strategies: Dict[MatchingStrategyEnum, BaseMatchingStrategy] = {}

        # Initialize available strategies
        self._initialize_strategies()

        # Statistics
        self._stats = {
            "total_matches": 0,
            "successful_matches": 0,
            "failed_matches": 0,
            "total_processing_time_ms": 0,
            "average_score": 0.0,
        }

        logger.info(
            f"LineMatcher initialized with strategies: "
            f"{list(self.strategies.keys())}"
        )

    def _initialize_strategies(self):
        """Initialize all available matching strategies"""
        try:
            # Rule-based strategy (always available)
            self.strategies[MatchingStrategyEnum.RULE_BASED] = (
                create_rule_based_strategy()
            )
            logger.info("Rule-based strategy initialized")

            # LLM strategy (placeholder for now)
            self.strategies[MatchingStrategyEnum.LLM] = create_llm_strategy()
            logger.info("LLM strategy initialized (placeholder mode)")

            # Hybrid strategy - TODO: implement later
            # self.strategies[MatchingStrategyEnum.HYBRID] = create_hybrid_strategy()

        except Exception as e:
            logger.error(f"Error initializing strategies: {e}", exc_info=True)
            # Ensure at least rule-based is available
            if MatchingStrategyEnum.RULE_BASED not in self.strategies:
                self.strategies[MatchingStrategyEnum.RULE_BASED] = (
                    create_rule_based_strategy()
                )

    async def match_single(
        self,
        invoice_item: Dict[str, Any],
        po_candidates: List[Dict[str, Any]],
        gr_candidates: List[Dict[str, Any]],
        context: LineMatchingContext,
    ) -> LineMatchingResult:
        """
        Match a single invoice item against candidates.

        Args:
            invoice_item: Invoice line item (Dict from API)
            po_candidates: List of PO candidates (Dict from API)
            gr_candidates: List of GR candidates (Dicts)
            context: Matching context with strategy and configuration
                     (includes material_mappings from MaterialMapper)

        Returns:
            LineMatchingResult with match details
        """
        start_time = time.time()

        try:
            # Validate inputs
            self._validate_single_match_inputs(invoice_item, context)

            # Get strategy
            strategy = self._get_strategy(context.strategy)

            # Perform matching
            result = await strategy.match_invoice_item(
                invoice_item=invoice_item,
                po_candidates=po_candidates,
                gr_candidates=gr_candidates,
                context=context,
            )

            # Update statistics
            processing_time_ms = (time.time() - start_time) * 1000
            self._update_statistics(
                processing_time_ms=processing_time_ms,
                score=result.match_score,
                success=result.has_allocation,
            )

            logger.info(
                f"Single match completed for invoice item "
                f"{invoice_item.get('invoice_item_id')}: "
                f"status={result.matching_status}, score={result.match_score:.3f}, "
                f"time={processing_time_ms:.1f}ms"
            )            
            
            return result

        except Exception as e:
            logger.error(
                f"Error matching invoice item {invoice_item.get('invoice_item_id')}: {e}",
                exc_info=True,
            )

            # Update failure statistics
            processing_time_ms = (time.time() - start_time) * 1000
            self._update_statistics(
                processing_time_ms=processing_time_ms,
                score=0.0,
                success=False,
            )

            # Return error result
            return create_no_match_result(
                invoice_item=invoice_item,
                matching_type=context.matching_type,
                strategy=context.strategy,
                reason=f"Matching error: {str(e)}",
            )

    async def match_batch(
        self,
        invoice_items: List[Dict[str, Any]],
        po_candidates: List[Dict[str, Any]],
        gr_candidates: List[Dict[str, Any]],
        context: LineMatchingContext,
    ) -> BatchMatchingResult:
        """
        Match multiple invoice items in batch.

        Args:
            invoice_items: List of invoice line items
            po_candidates: List of PO candidates (Dict from API, shared across items)
            gr_candidates: List of GR candidates (shared across items)
            context: Matching context (includes material_mappings)

        Returns:
            BatchMatchingResult with results for all items
        """
        start_time = time.time()
        line_results = []
        error_messages = []

        try:
            # Validate inputs
            self._validate_batch_match_inputs(invoice_items, context)

            # Get strategy
            strategy = self._get_strategy(context.strategy)

            logger.info(
                f"Starting batch matching: {len(invoice_items)} invoice items, "
                f"{len(po_candidates)} PO candidates, "
                f"strategy={context.strategy.value}"
            )

            # Match each invoice item
            # TODO: Implement parallel processing for better performance
            for idx, invoice_item in enumerate(invoice_items):
                try:
                    result = await strategy.match_invoice_item(
                        invoice_item=invoice_item,
                        po_candidates=po_candidates,
                        gr_candidates=gr_candidates,
                        context=context,
                    )
                    line_results.append(result)

                    # Log progress for large batches
                    if (idx + 1) % 10 == 0:
                        logger.debug(
                            f"Batch progress: {idx + 1}/{len(invoice_items)} items processed"
                        )

                except Exception as e:
                    logger.error(
                        f"Error matching item {invoice_item.get('invoice_item_id')}: {e}",
                        exc_info=True,
                    )
                    error_messages.append(
                        f"Item {invoice_item.get('invoice_item_id')}: {str(e)}"
                    )

                    # Add error result
                    error_result = create_no_match_result(
                        invoice_item=invoice_item,
                        matching_type=context.matching_type,
                        strategy=context.strategy,
                        reason=f"Processing error: {str(e)}",
                    )
                    line_results.append(error_result)

            # Calculate total processing time
            processing_time_seconds = time.time() - start_time

            # Get invoice ID (from first item or context)
            invoice_id = self._extract_invoice_id(invoice_items, context)

            # Build batch result
            batch_result = BatchMatchingResult(
                invoice_id=invoice_id,
                matching_type=context.matching_type,
                strategy_used=context.strategy,
                line_results=line_results,
                processing_time_seconds=processing_time_seconds,
                error_messages=error_messages,
            )

            logger.info(
                f"Batch matching completed: "
                f"total={batch_result.total_lines}, "
                f"matched={batch_result.matched_lines}, "
                f"unmatched={batch_result.unmatched_lines}, "
                f"avg_score={batch_result.average_score:.3f}, "
                f"time={processing_time_seconds:.2f}s"
            )

            return batch_result

        except Exception as e:
            logger.error(f"Error in batch matching: {e}", exc_info=True)

            # Return error batch result
            processing_time_seconds = time.time() - start_time
            invoice_id = self._extract_invoice_id(invoice_items, context)

            return BatchMatchingResult(
                invoice_id=invoice_id,
                matching_type=context.matching_type,
                strategy_used=context.strategy,
                line_results=line_results,
                processing_time_seconds=processing_time_seconds,
                error_messages=[f"Batch matching error: {str(e)}"],
            )

    def get_available_strategies(self) -> List[MatchingStrategyEnum]:
        """Get list of available strategies"""
        return list(self.strategies.keys())

    def get_strategy_statistics(
        self, strategy: MatchingStrategyEnum
    ) -> Optional[Dict[str, Any]]:
        """Get statistics for a specific strategy"""
        if strategy in self.strategies:
            return self.strategies[strategy].get_statistics()
        return None

    def get_all_statistics(self) -> Dict[str, Any]:
        """Get statistics for all strategies"""
        stats = {
            "line_matcher": self._get_line_matcher_stats(),
            "strategies": {},
        }

        for strategy_type, strategy in self.strategies.items():
            stats["strategies"][strategy_type.value] = strategy.get_statistics()

        return stats

    def reset_statistics(self):
        """Reset all statistics"""
        self._stats = {
            "total_matches": 0,
            "successful_matches": 0,
            "failed_matches": 0,
            "total_processing_time_ms": 0,
            "average_score": 0.0,
        }

        for strategy in self.strategies.values():
            strategy.reset_statistics()

        logger.info("All statistics reset")

    # ==================== PRIVATE METHODS ====================

    def _get_strategy(
        self, strategy_type: MatchingStrategyEnum
    ) -> BaseMatchingStrategy:
        """
        Get strategy instance.

        Falls back to rule-based if requested strategy not available.
        """
        if strategy_type in self.strategies:
            return self.strategies[strategy_type]

        logger.warning(
            f"Strategy {strategy_type.value} not available, "
            f"falling back to rule-based"
        )
        return self.strategies[MatchingStrategyEnum.RULE_BASED]

    def _validate_single_match_inputs(
        self, invoice_item: Dict[str, Any], context: LineMatchingContext
    ):
        """Validate inputs for single match"""
        if not invoice_item:
            raise ValueError("Invoice item is required")

        if "invoice_item_id" not in invoice_item:
            raise ValueError("Invoice item must have invoice_item_id")

        if not context:
            raise ValueError("LineMatchingContext is required")

    def _validate_batch_match_inputs(
        self, invoice_items: List[Dict[str, Any]], context: LineMatchingContext
    ):
        """Validate inputs for batch match"""
        if not invoice_items:
            raise ValueError("Invoice items list cannot be empty")

        if not context:
            raise ValueError("LineMatchingContext is required")

        # Validate each item has required fields
        for item in invoice_items:
            if "invoice_item_id" not in item:
                raise ValueError(f"Invoice item missing invoice_item_id: {item}")

    def _extract_invoice_id(
        self, invoice_items: List[Dict[str, Any]], context: LineMatchingContext
    ) -> uuid.UUID:
        """Extract invoice ID from items or context"""
        # Try to get from context first
        if context.invoice_header:
            invoice_id_str = context.invoice_header.get("invoice_id")
            if invoice_id_str:
                return uuid.UUID(invoice_id_str)

        # Try to get from first invoice item
        if invoice_items:
            first_item = invoice_items[0]
            invoice_id_str = first_item.get("invoice_id")
            if invoice_id_str:
                return uuid.UUID(invoice_id_str)

        # Generate a dummy UUID if not found
        logger.warning("Could not extract invoice_id, using dummy UUID")
        return uuid.uuid4()

    def _update_statistics(
        self, processing_time_ms: float, score: float, success: bool
    ):
        """Update internal statistics"""
        self._stats["total_matches"] += 1

        if success:
            self._stats["successful_matches"] += 1
        else:
            self._stats["failed_matches"] += 1

        # Update average score
        total = self._stats["total_matches"]
        current_avg = self._stats["average_score"]
        self._stats["average_score"] = (current_avg * (total - 1) + score) / total

        # Update processing time
        self._stats["total_processing_time_ms"] += processing_time_ms

    def _get_line_matcher_stats(self) -> Dict[str, Any]:
        """Get line matcher statistics"""
        stats = self._stats.copy()

        if stats["total_matches"] > 0:
            stats["success_rate"] = (
                stats["successful_matches"] / stats["total_matches"] * 100
            )
            stats["average_processing_time_ms"] = (
                stats["total_processing_time_ms"] / stats["total_matches"]
            )
        else:
            stats["success_rate"] = 0.0
            stats["average_processing_time_ms"] = 0.0

        return stats


# Factory function
def create_line_matcher() -> LineMatcher:
    """Create a line matcher instance"""
    return LineMatcher()


# ==================== HELPER FUNCTIONS ====================


def print_batch_summary(batch_result: BatchMatchingResult):
    """
    Print a human-readable summary of batch matching results.

    Useful for debugging and logging.
    """
    print("\n" + "=" * 80)
    print("BATCH MATCHING SUMMARY")
    print("=" * 80)
    print(f"Invoice ID: {batch_result.invoice_id}")
    print(f"Matching Type: {batch_result.matching_type.value}")
    print(f"Strategy: {batch_result.strategy_used.value}")
    print(f"Processing Time: {batch_result.processing_time_seconds:.2f}s")
    print("-" * 80)
    print(f"Total Lines: {batch_result.total_lines}")
    print(f"Matched: {batch_result.matched_lines} ({batch_result.match_rate:.1f}%)")
    print(f"Unmatched: {batch_result.unmatched_lines}")
    print(f"Average Score: {batch_result.average_score:.3f}")
    print("-" * 80)

    if batch_result.error_messages:
        print(f"Errors: {len(batch_result.error_messages)}")
        for error in batch_result.error_messages[:5]:  # Show first 5
            print(f"  - {error}")
        if len(batch_result.error_messages) > 5:
            print(f"  ... and {len(batch_result.error_messages) - 5} more")

    print("=" * 80 + "\n")
