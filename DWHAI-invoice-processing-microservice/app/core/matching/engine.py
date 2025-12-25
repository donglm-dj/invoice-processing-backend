# app/core/matching/engine.py

"""
Core Matching Engine - Refactored (Orchestration Only)

Simplified responsibilities:
1. Orchestrate candidate discovery → line matching → tolerance checking
2. Aggregate results
3. NO direct database operations (done by service layer)
4. Works with Dict data from API, NOT ORM models

Architecture:
Invoice → [Find Candidates] → [Match Lines] → [Check Tolerances] → Results
"""

import time
import uuid
from decimal import Decimal
from enum import Enum
from typing import TYPE_CHECKING, Any, Dict, List, Optional
from dataclasses import dataclass
from sqlalchemy.orm import Session

from app.clients.client_erp_integration_service import ERPIntegrationServiceClient
from app.core.mapping.material_mapper import (
    MaterialMapper,
    convert_mapping_results_to_context_format,
    create_material_mapper,
)
from app.core.matching.candidate.candidate_finder import (
    CandidateFinder,
    CandidateFindingResult,
)
from app.core.matching.candidate.candidate_ranker import CandidateRanker
from app.core.matching.line_matching.line_match_context import (
    LineMatchingContext,
    LineMatchingResult,
    MatchingStrategy,
    MatchType,
    build_po_availability_cache,
    update_po_availability_after_allocation,
    parse_allocation_config,
)
from app.core.matching.line_matching.line_matcher import (
    LineMatcher,
)
from app.core.matching.tolerance_checker import ToleranceChecker
from app.utils.logging import get_logger
from app.domain.enums import ItemMatchingStatusEnum

if TYPE_CHECKING:
    from app.core.matching.context.matching_context import MatchingProcessContext

logger = get_logger(__name__)


# ==================== ENUMS ====================
class MatchingType(Enum):
    """Types of matching supported"""

    TWO_WAY = "2way"
    THREE_WAY = "3way"

# ==================== CONFIGURATION ====================
class MatchingEngineConfig:
    """Configuration for matching engine behavior"""

    def __init__(
        self,
        # Scoring thresholds
        default_score_threshold: float = 0.75,
        perfect_match_threshold: float = 0.95,
        # Performance settings
        batch_size: int = 50,
        enable_parallel_processing: bool = True,
        max_candidates_per_item: int = 10,
        # Tolerance checking
        enable_tolerance_check: bool = True,
        tolerance_strict_mode: bool = False,
    ):
        self.default_score_threshold = default_score_threshold
        self.perfect_match_threshold = perfect_match_threshold
        self.batch_size = batch_size
        self.enable_parallel_processing = enable_parallel_processing
        self.max_candidates_per_item = max_candidates_per_item
        self.enable_tolerance_check = enable_tolerance_check
        self.tolerance_strict_mode = tolerance_strict_mode


# ==================== RESULT CLASSES ====================
@dataclass
class InvoiceLineMatchResult:
    """Result of matching a single invoice line"""

    def __init__(
        self,
        invoice_item_id: uuid.UUID,
        matching_status: ItemMatchingStatusEnum = None,
        best_match_score: float = 0.0,
        po_item_id: Optional[uuid.UUID] = None,
        gr_item_id: Optional[uuid.UUID] = None,
        allocated_quantity: Optional[Decimal] = None,
        allocated_amount: Optional[Decimal] = None,
        remaining_quantity: Optional[Decimal] = None,
        remaining_amount: Optional[Decimal] = None,
        variances: Optional[Dict] = None,
        tolerance_issues: Optional[List[str]] = None,
        review_reasons: Optional[List[str]] = None,
        # Tolerance check result
        within_tolerance: bool = True,
        tolerance_check_result: Optional[Dict] = None,
        allocated_matches: Optional[List[Any]] = None
        
    ):
        self.invoice_item_id = invoice_item_id
        self.matching_status = matching_status
        self.best_match_score = best_match_score
        self.po_item_id = po_item_id
        self.gr_item_id = gr_item_id

        self.allocated_quantity = allocated_quantity or Decimal("0")
        self.allocated_amount = allocated_amount or Decimal("0")
        self.remaining_quantity = remaining_quantity or Decimal("0")
        self.remaining_amount = remaining_amount or Decimal("0")

        self.variances = variances or {}
        self.tolerance_issues = tolerance_issues or []
        self.review_reasons = review_reasons or []

        # Tolerance check
        self.within_tolerance = within_tolerance
        self.tolerance_check_result = tolerance_check_result or {}
        self.allocated_matches = allocated_matches or []

        # Computed properties
        self.matched = matching_status == ItemMatchingStatusEnum.MATCHED
        self.unmatched = matching_status == ItemMatchingStatusEnum.UNMATCHED
        self.requires_review = matching_status == ItemMatchingStatusEnum.REVIEW_REQUIRED

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for serialization"""
        return {
            "invoice_item_id": str(self.invoice_item_id),
            "po_item_id": self.po_item_id,
            "gr_item_id": self.gr_item_id,
            "matching_status": self.matching_status,
            "allocated_matches": [m.to_dict() for m in self.allocated_matches],            
            "allocated_quantity": self.allocated_quantity,
            "allocated_amount": self.allocated_amount,
            "remaining_quantity": self.remaining_quantity,
            "remaining_amount": self.remaining_amount,
        }


class InvoiceMatchingResult:
    """Complete result of invoice matching process"""

    def __init__(
        self,
        invoice_id: uuid.UUID,
        matching_type: MatchingType,
        rule_id: uuid.UUID,
        line_results: List[InvoiceLineMatchResult],
        processing_time_seconds: float,
        error_messages: Optional[List[str]] = None,
        session_id: Optional[uuid.UUID] = None,
        # Candidate discovery stats
        candidate_stats: Optional[Dict[str, Any]] = None,
    ):
        self.invoice_id = invoice_id
        self.matching_type = matching_type
        self.rule_id = rule_id
        self.line_results = line_results
        self.processing_time_seconds = processing_time_seconds
        self.error_messages = error_messages or []
        self.session_id = session_id
        self.candidate_stats = candidate_stats or {}

        # Calculate summary statistics
        self.total_lines = len(line_results)
        self.matched_lines = sum(1 for r in line_results if r.matched)
        self.unmatched_lines = sum(1 for r in line_results if not r.unmatched)
        self.review_lines = sum(1 for r in line_results if r.requires_review)
        self.error_lines = sum(
            1 for r in line_results if r.matching_status == ItemMatchingStatusEnum.PROCESSING_ERROR
        )

        # Calculate overall score
        if self.total_lines > 0:
            total_score = sum(r.best_match_score for r in line_results)
            self.overall_score = total_score / self.total_lines
            self.match_rate = (self.matched_lines / self.total_lines) * 100
        else:
            self.overall_score = 0.0
            self.match_rate = 0.0


# ==================== MAIN ENGINE ====================
class MatchingEngine:
    """
    Core matching engine - orchestration only

    Responsibilities:
    1. Orchestrate 3 phases: candidate discovery → line matching → tolerance check
    2. Convert between different data formats
    3. Aggregate results
    4. NO database operations

    Does NOT handle:
    - Session management (done by MatchingService)
    - Audit logging (done by MatchingService)
    - Auto-approval (done by MatchingService)
    - Database persistence (done by MatchingService)
    """

    def __init__(
        self,
        erp_client: ERPIntegrationServiceClient,
        candidate_finder: CandidateFinder,
        candidate_ranker: CandidateRanker,
        line_matcher: LineMatcher,
        material_mapper: Optional[MaterialMapper] = None,
        tolerance_checker: Optional[ToleranceChecker] = None,
        config: Optional[MatchingEngineConfig] = None,
        db_session: Optional[Session] = None,
    ):
        self.erp_client = erp_client
        self.candidate_finder = candidate_finder
        self.candidate_ranker = candidate_ranker
        self.line_matcher = line_matcher
        self.material_mapper = material_mapper or create_material_mapper()
        self.tolerance_checker = tolerance_checker
        self.config = config or MatchingEngineConfig()
        self.db_session = db_session

        # Performance tracking
        self._performance_stats = {
            "total_invoices_processed": 0,
            "total_lines_processed": 0,
            "average_processing_time": 0.0,
            "average_match_score": 0.0,
        }

        logger.info("MatchingEngine initialized")

    async def match_invoice(
        self,
        invoice_data: Dict[str, Any],
        invoice_items: List[Dict[str, Any]],
        rule: Dict[str, Any],
        matching_type: Optional[MatchingType] = None,
        session_id: Optional[uuid.UUID] = None,
        user_id: Optional[str] = None,
        context: Optional["MatchingProcessContext"] = None,
    ) -> InvoiceMatchingResult:
        """
        Main entry point: match invoice against PO candidates

        Args:
            invoice_data: Invoice header data from API (Dict)
            invoice_items: Invoice line items from API (List[Dict])
            rule: Matching rule configuration (Dict)
            matching_type: Optional override for matching type
            session_id: Optional session ID for tracking
            user_id: Optional user ID for audit
            context: Optional matching context for caching

        Returns:
            InvoiceMatchingResult with all matching details
        """
        start_time = time.time()
        invoice_id = uuid.UUID(invoice_data["invoice_id"])
        rule_id = uuid.UUID(rule["rule_id"])

        try:
            logger.info(
                f"Starting matching for invoice {invoice_id}, "
                f"{len(invoice_items)} items"
            )

            # Determine matching type
            effective_type = matching_type or self._determine_matching_type(rule)

            # === PHASE 1: Candidate Discovery ===
            candidate_result = await self._discover_candidates(
                invoice_data=invoice_data,
                rule=rule,
                session_id=session_id,
                user_id=user_id,
                context=context,
            )

            if not candidate_result.passed_candidates:
                logger.warning(f"No candidates found for invoice {invoice_id}")
                return self._create_no_candidates_result(
                    invoice_id,
                    rule_id,
                    effective_type,
                    len(invoice_items),
                    time.time() - start_time,
                    session_id,
                )

            logger.info(
                f"Found {candidate_result.total_passed} candidates "
                f"(filtered from {candidate_result.total_fetched})"
            )

            if context:
                await self._prefetch_po_items_if_needed(
                    context,
                    candidate_result.passed_candidates,
                )

            # === PHASE 2: Line Matching ===
            line_results = await self._match_invoice_lines(
                invoice_data=invoice_data,
                invoice_items=invoice_items,
                po_candidates=candidate_result.passed_candidates,
                rule=rule,
                matching_type=effective_type,
                context=context,
            )

            # === PHASE 3: Tolerance Checking ===
            if self.config.enable_tolerance_check and self.tolerance_checker:
                line_results = await self._apply_tolerance_checks(
                    line_results, invoice_items, rule, context=context
                )

            # Calculate processing time
            processing_time = time.time() - start_time

            # Update statistics
            self._update_performance_stats(
                processing_time, len(invoice_items), line_results
            )

            # Build final result
            result = InvoiceMatchingResult(
                invoice_id=invoice_id,
                matching_type=effective_type,
                rule_id=rule_id,
                line_results=line_results,
                processing_time_seconds=processing_time,
                session_id=session_id,
                candidate_stats={
                    "total_fetched": candidate_result.total_fetched,
                    "total_passed": candidate_result.total_passed,
                    "total_failed": candidate_result.total_failed,
                },
            )

            logger.info(
                f"Matching completed for invoice {invoice_id}: "
                f"{result.matched_lines}/{result.total_lines} matched, "
                f"score: {result.overall_score:.3f}, "
                f"time: {processing_time:.2f}s"
            )            

            return result

        except Exception as e:
            processing_time = time.time() - start_time
            logger.error(
                f"Matching failed for invoice {invoice_id}: {e}", exc_info=True
            )

            return InvoiceMatchingResult(
                invoice_id=invoice_id,
                matching_type=matching_type or MatchingType.TWO_WAY,
                rule_id=rule_id,
                line_results=[],
                processing_time_seconds=processing_time,
                error_messages=[str(e)],
                session_id=session_id,
            )

    # ==================== PRIVATE METHODS ====================

    def _determine_matching_type(self, rule: Dict[str, Any]) -> MatchingType:
        """Determine matching type from rule"""
        rule_type = rule.get("matching_type", "2way")
        return MatchingType(rule_type)

    async def _discover_candidates(
        self,
        invoice_data: Dict[str, Any],
        rule: Dict[str, Any],
        session_id: Optional[uuid.UUID],
        user_id: Optional[str],
        context: Optional["MatchingProcessContext"] = None,
    ) -> CandidateFindingResult:
        """
        Discover and filter PO candidates

        Uses CandidateFinder with configured filters
        """
        try:
            # Prepare candidate config from rule
            candidate_config = rule.get("candidate_config", {})

            # Call candidate finder
            result = await self.candidate_finder.find_candidates(
                invoice_data=invoice_data,
                config={
                    "fetch_config": candidate_config.get("fetch_config", {}),
                    "filter_configs": candidate_config.get("filter_configs", {}),
                },
                context=context,
            )

            # === RANK CANDIDATES ===
            if result.passed_candidates and session_id and self.db_session:
                logger.info(
                    f"Ranking {len(result.passed_candidates)} passed candidates"
                )

                try:
                    scorer_config = candidate_config.get("scorer_config", {})

                    # Pass db_session vào ranker
                    ranked_candidates = self.candidate_ranker.rank_candidates(
                        session_id=session_id,
                        invoice_id=uuid.UUID(invoice_data["invoice_id"]),
                        invoice_data=invoice_data,
                        filtered_candidates=result.passed_candidates,
                        db_session=self.db_session,
                        scorer_config=scorer_config,
                    )

                    result.passed_candidates = ranked_candidates

                    logger.info(
                        f"Ranked {len(ranked_candidates)} candidates. "
                        f"Top score: {ranked_candidates[0]['overall_candidate_score']:.2f}"
                    )

                except Exception as rank_error:
                    logger.error(
                        f"Failed to rank candidates: {rank_error}", exc_info=True
                    )

            return result

        except Exception as e:
            logger.error(f"Candidate discovery failed: {e}", exc_info=True)
            # Return empty result
            return CandidateFindingResult(
                invoice_id=invoice_data["invoice_id"],
                total_fetched=0,
                total_passed=0,
                total_failed=0,
                passed_candidates=[],
                failed_candidates=[],
                filter_statistics={},
            )

    async def _prefetch_po_items_if_needed(
        self,
        context: "MatchingProcessContext",
        po_candidates: List[Dict[str, Any]],
    ) -> None:
        """
        Prefetch PO items for candidates if context available (Step 3)

        This method is called internally by the engine after candidate
        discovery to batch fetch PO items before line matching.

        Args:
            context: MatchingProcessContext to cache items in
            po_candidates: List of PO candidates from candidate_finder

        Note: Non-critical - failures are logged but don't stop matching
        """
        try:
            logger.info(
                f"📦 Prefetching PO items for {len(po_candidates)} candidates..."
            )

            prefetch_stats = await context.prefetch_po_items_for_candidates(
                po_candidates=po_candidates,
                force_refresh=False,
            )

            logger.info(
                f"✅ PO items prefetch complete: "
                f"{prefetch_stats['newly_fetched']} POs fetched, "
                f"{prefetch_stats['already_cached']} already cached, "
                f"{prefetch_stats['total_items_cached']} items total "
                f"({prefetch_stats['api_calls']} API call)"
            )

            # Log error if prefetch failed but continue
            if "error" in prefetch_stats:
                logger.warning(
                    f"⚠️ PO items prefetch failed: {prefetch_stats['error']} "
                    f"(will fallback to individual fetches during line matching)"
                )

        except Exception as e:
            # Non-critical error - log and continue
            logger.error(
                f"❌ PO items prefetch failed: {e}, "
                f"will fallback to individual fetches during line matching",
                exc_info=True,
            )

    async def _match_invoice_lines(
        self,
        invoice_data: Dict[str, Any],
        invoice_items: List[Dict[str, Any]],
        po_candidates: List[Dict[str, Any]],
        rule: Dict[str, Any],
        matching_type: MatchingType,
        context: Optional["MatchingProcessContext"] = None,
    ) -> List[InvoiceLineMatchResult]:
        """
        Phase 2: Match invoice lines against PO candidates

        Uses LineMatcher with configured strategy

        1. Fetch PO items
        2. Run MaterialMapper on invoice items vs PO items
        3. Build context with material_mappings
        4. Match lines using LineMatcher
        """
        try:
            # Fetch PO items for candidates
            po_items = await self._fetch_po_items_for_candidates(
                po_candidates=po_candidates, context=context
            )

            if not po_items:
                logger.warning("No PO items fetched, cannot proceed with matching")
                return [
                    self._create_error_line_result(item, "No PO items available")
                    for item in invoice_items
                ]

            # ============================================================
            # ✅ NEW: Build po_headers dict for context
            # ============================================================
            po_headers = self._build_po_headers_dict(
                po_candidates=po_candidates,
                po_items=po_items,
                context=context,
            )

            # === NEW: Run MaterialMapper FIRST ===
            material_mappings = {}
            line_config = rule.get("line_matching_config", {})
            use_material_mapper = line_config.get("use_material_mapper", True)

            if use_material_mapper and invoice_items:
                logger.info(
                    f"Running MaterialMapper: {len(invoice_items)} invoice items "
                    f"vs {len(po_items)} PO items"
                )
                try:
                    # Run material mapping
                    mapping_results = self.material_mapper.map_batch(
                        invoice_items=invoice_items,
                        po_items=po_items,
                        top_k=5,
                        min_confidence=line_config.get(
                            "material_confidence_threshold", 60.0
                        ),
                    )

                    # Convert to context format
                    material_mappings = convert_mapping_results_to_context_format(
                        mapping_results
                    )

                    logger.info(
                        f"MaterialMapper completed: {len(material_mappings)} mappings found"
                    )

                except Exception as mapper_error:
                    logger.error(
                        f"MaterialMapper failed: {mapper_error}", exc_info=True
                    )
                    # Continue without material mappings (fallback to basic matching)
                    material_mappings = {}

            # Build line matching context (with material_mappings)
            line_matching_context = self._build_line_matching_context(
                invoice_data,
                rule,
                matching_type,
                material_mappings=material_mappings,
                po_headers=po_headers,
            )

            # For 3-way matching, fetch GR items
            gr_items = []
            if matching_type == MatchingType.THREE_WAY:
                if context:
                    # Use context prefetch (batch + cache)
                    gr_items = await self._prefetch_gr_items_if_needed(
                        context=context,
                        po_items=po_items,
                    )
                else:
                    # Fallback: Traditional fetch (no cache)
                    gr_items = await self._fetch_gr_items_for_pos(po_items)

            # Match each invoice item (NO wrapping needed!)
            line_results = []
            for invoice_item in invoice_items:
                try:
                    result = await self.line_matcher.match_single(
                        invoice_item=invoice_item,
                        po_candidates=po_items,
                        gr_candidates=gr_items,
                        context=line_matching_context,
                    )

                    if result.allocated_candidates:
                        update_po_availability_after_allocation(
                            po_availability=line_matching_context.po_availability,
                            allocated_candidates=result.allocated_candidates,
                        )

                    # Convert to engine result format
                    engine_result = self._convert_line_result(result)

                    line_results.append(engine_result)

                except Exception as e:
                    logger.error(
                        f"Failed to match item {invoice_item.get('invoice_item_id')}: {e}",
                        exc_info=True,
                    )
                    line_results.append(
                        self._create_error_line_result(invoice_item, str(e))
                    )

            return line_results

        except Exception as e:
            logger.error(f"Line matching failed: {e}", exc_info=True)
            return [
                self._create_error_line_result(item, str(e)) for item in invoice_items
            ]

    def _build_po_headers_dict(
        self,
        po_candidates: List[Dict[str, Any]],
        po_items: List[Dict[str, Any]],
        context: Optional["MatchingProcessContext"] = None,
    ) -> Dict[str, Dict[str, Any]]:
        """
        Build po_headers dict for context building (Phase 3)

        Strategy:
        1. Try to get from batch context first (if available)
        2. Otherwise, construct from po_candidates + po_items

        Args:
            po_candidates: List of PO header dicts from candidate_finder
            po_items: List of PO item dicts fetched/cached
            context: Optional batch context

        Returns:
            Dict[po_id -> {header_data, "items": [...]}]
        """
        po_headers: Dict[str, Dict[str, Any]] = {}

        # ============================================================
        # Strategy 1: Try context first (batch mode)
        # ============================================================
        if context:
            logger.debug("Building po_headers from batch context...")

            # Get all PO headers from context
            context_headers = context.get_all_po_headers()

            for po_header in context_headers:
                po_id = str(po_header.get("po_id"))
                if not po_id or po_id == "None":
                    continue

                # Get items for this PO from context
                items = context.get_po_items_for_po(po_id)

                # Build header dict
                po_headers[po_id] = {
                    **po_header,  # Include all header fields
                    "items": items,  # Attach items
                }

            if po_headers:
                logger.debug(
                    f"Built po_headers from context: {len(po_headers)} POs, "
                    f"{sum(len(h['items']) for h in po_headers.values())} items"
                )
                return po_headers

        # ============================================================
        # Strategy 2: Construct from candidates + items (single mode)
        # ============================================================
        logger.debug("Building po_headers from candidates + items...")

        # Group items by po_id
        items_by_po: Dict[str, List[Dict[str, Any]]] = {}
        for item in po_items:
            po_id = str(item.get("po_id"))
            if not po_id or po_id == "None":
                continue

            if po_id not in items_by_po:
                items_by_po[po_id] = []
            items_by_po[po_id].append(item)

        # Build headers dict
        for candidate in po_candidates:
            po_id = str(candidate.get("po_id"))
            if not po_id or po_id == "None":
                continue

            # Get items for this PO
            items = items_by_po.get(po_id, [])

            # Build header dict
            po_headers[po_id] = {
                **candidate,  # Include all header fields from candidate
                "items": items,  # Attach items
            }

        logger.debug(
            f"Built po_headers from candidates: {len(po_headers)} POs, "
            f"{sum(len(h['items']) for h in po_headers.values())} items"
        )

        return po_headers

    def _build_line_matching_context(
        self,
        invoice_data: Dict[str, Any],
        rule: Dict[str, Any],
        matching_type: MatchingType,
        material_mappings: Optional[Dict[str, Dict[str, Any]]] = None,
        po_headers: Optional[Dict[str, Dict[str, Any]]] = None,
    ) -> LineMatchingContext:
        """
        Build context for line matching

        Args:
            material_mappings: Material mapping results from MaterialMapper
        """
        line_config = rule.get("line_matching_config", {})

        # Convert MatchingType to MatchType
        match_type = (
            MatchType.TWO_WAY
            if matching_type == MatchingType.TWO_WAY
            else MatchType.THREE_WAY
        )

        # Determine strategy
        strategy = MatchingStrategy.RULE_BASED

        # ============================================================
        # ✅ NEW: Extract allocation config from rule
        # ============================================================
        allocation_cfg_dict = line_config.get("allocation_config", {})
        allocation_config = parse_allocation_config(allocation_cfg_dict)

        # ============================================================
        # ✅ NEW: Build PO availability cache
        # ============================================================
        po_availability = {}
        if po_headers:
            po_availability = build_po_availability_cache(
                po_headers=po_headers,
                previous_allocations=None,
            )

            logger.debug(f"Built PO availability cache: {len(po_availability)} items")
        else:
            logger.debug("No PO headers provided, po_availability cache empty")

        context = LineMatchingContext(
            matching_type=match_type,
            strategy=strategy,
            rule_id=uuid.UUID(rule["rule_id"]),
            invoice_header=invoice_data,
            scoring_weights=line_config.get(
                "scoring_weights",
                {
                    "material_weight": 0.40,
                    "quantity_weight": 0.30,
                    "price_weight": 0.30,
                },
            ),
            use_material_mapper=line_config.get("use_material_mapper", True),
            material_confidence_threshold=line_config.get(
                "material_confidence_threshold", 65.0
            ),
            max_candidates_per_item=self.config.max_candidates_per_item,
            material_mappings=material_mappings or {},
            allocation_config=allocation_config,
            po_availability=po_availability,
        )

        logger.debug(
            f"Built LineMatchingContext: "
            f"type={match_type.value}, "
            f"strategy={strategy.value}, "
            f"allocation_enabled={allocation_config.enabled}, "
            f"po_items_cached={len(po_availability)}"
        )

        return context

    async def _fetch_po_items_for_candidates(
        self,
        po_candidates: List[Dict[str, Any]],
        context: Optional["MatchingProcessContext"] = None,
    ) -> List[Dict[str, Any]]:
        """
        Fetch PO items for selected candidates

        Args:
            po_candidates: List of PO candidate dicts
            context: Optional context with prefetched PO items

        Returns:
            List of PO item dicts

        """
        try:
            po_items: List[Dict[str, Any]] = []

            # Track cache statistics
            cache_hits = 0
            cache_misses = 0

            for candidate in po_candidates:
                po_id_raw = candidate.get("po_id")
                if not po_id_raw:
                    continue

                if context:
                    cached_items = context.get_po_items_for_po(po_id_raw)

                    if cached_items:
                        # ✅ Cache HIT
                        cache_hits += 1
                        logger.debug(
                            f"✅ PO items cache HIT: {po_id_raw} ({len(cached_items)} items)"
                        )
                        po_items.extend(cached_items)
                        continue  # Skip API call
                    else:
                        # ❌ Cache MISS
                        cache_misses += 1
                        logger.debug(f"❌ PO items cache MISS: {po_id_raw}")

                # Fetch items via ERP client
                logger.debug(f"Fetching PO items from API: {po_id_raw}")

                items = await self.erp_client.get_po_items_by_po_id(po_id=po_id_raw)
                if items:
                    po_items.extend(items)
                    logger.debug(
                        f"Fetched {len(items)} items from API for PO {po_id_raw}"
                    )

            # ============================================================
            # Log cache performance summary
            # ============================================================
            total_pos = len(po_candidates)
            if context and total_pos > 0:
                cache_hit_rate = (cache_hits / total_pos) * 100
                logger.info(
                    f"PO items cache performance: "
                    f"{cache_hits} hits, {cache_misses} misses "
                    f"({cache_hit_rate:.1f}% hit rate)"
                )
            else:
                logger.debug(
                    f"Fetched {len(po_items)} PO items from API "
                    f"(no context available)"
                )

            logger.debug(
                f"Total PO items collected: {len(po_items)} "
                f"from {len(po_candidates)} candidates"
            )

            return po_items

        except Exception as e:
            logger.error(f"Failed to fetch PO items: {e}", exc_info=True)
            return []

    async def _prefetch_gr_items_if_needed(
        self,
        context: "MatchingProcessContext",
        po_items: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        """
        Prefetch GR items for ALL PO items (3-way matching only)

        Strategy:
        1. Extract ALL (po_number, po_item_number) pairs from po_items
        2. Call context.prefetch_gr_items_for_po_refs() to batch fetch
        3. Return ALL GR items from cache (for line matching)

        Args:
            context: MatchingProcessContext with gr_cache
            po_items: All PO items from candidates

        Returns:
            List of ALL GR items (from cache)

        Note: Non-critical - failures logged but don't stop matching
        """
        try:
            logger.info(f"📦 Prefetching GR items for {len(po_items)} PO items...")

            # ============================================================
            # Step 1: Extract ALL PO references as dicts
            # ============================================================
            po_refs = []
            for po_item in po_items:
                po_number = po_item.get("po_number")
                item_number = po_item.get("item_number")
                if po_number and item_number:
                    po_refs.append(
                        {"po_number": po_number, "po_item_number": item_number}
                    )

            if not po_refs:
                logger.warning("No PO references found in PO items")
                return []

            logger.info(f"Found {len(po_refs)} PO references to prefetch GR items")

            # ============================================================
            # Step 2: Batch prefetch via context
            # ============================================================
            prefetch_stats = await context.prefetch_gr_items_for_po_refs(
                po_refs=po_refs,
                force_refresh=False,
            )

            logger.info(
                f"✅ GR items prefetch complete: "
                f"{prefetch_stats['newly_fetched']} newly fetched, "
                f"{prefetch_stats['already_cached']} already cached, "
                f"{prefetch_stats['total_items_cached']} items total "
                f"({prefetch_stats['api_calls']} API calls)"
            )

            # Log error if prefetch failed but continue
            if "error" in prefetch_stats:
                logger.warning(
                    f"⚠️ GR items prefetch failed: {prefetch_stats['error']} "
                    f"(will fallback to traditional fetch)"
                )
                # Fallback to traditional fetch
                return await self._fetch_gr_items_for_pos(po_items, context=None)

            # ============================================================
            # Step 3: Get ALL GR items from cache for line matching
            # ============================================================
            gr_items = context.gr_cache.get_all_items()

            logger.info(f"Returning {len(gr_items)} GR items for line matching")

            return gr_items

        except Exception as e:
            # Non-critical error - log and fallback
            logger.error(
                f"❌ GR items prefetch failed: {e}, "
                f"will fallback to traditional fetch",
                exc_info=True,
            )

            # Fallback to traditional fetch (no cache)
            return await self._fetch_gr_items_for_pos(po_items, context=None)

    async def _fetch_gr_items_for_pos(
        self,
        po_items: List[Dict[str, Any]],
        context: Optional["MatchingProcessContext"] = None,  # ⭐ NEW param
    ) -> List[Dict[str, Any]]:
        """
        Fetch GR items for PO items (3-way matching)

        ⭐ UPDATED: Check context cache first before API calls

        Args:
            po_items: List of PO item dicts
            context: Optional context with gr_cache

        Returns:
            List of GR item dicts

        Note:
        - If context available: Check cache first, fetch only uncached
        - If no context: Traditional individual API calls
        """
        try:
            gr_items: List[Dict[str, Any]] = []

            # Track cache statistics
            cache_hits = 0
            cache_misses = 0

            # ============================================================
            # Step 1: Extract PO references
            # ============================================================
            po_refs = set()
            for po_item in po_items:
                po_number = po_item.get("po_number")
                item_number = po_item.get("item_number")
                if po_number and item_number:
                    po_refs.add((po_number, item_number))

            if not po_refs:
                logger.warning("No PO references found")
                return []

            # ============================================================
            # Step 2: Check cache if context available
            # ============================================================
            uncached_refs = []

            if context:
                for po_number, item_number in po_refs:
                    # Check cache
                    cached_item = context.get_gr_item_by_po_ref(po_number, item_number)

                    if cached_item:
                        # ✅ Cache HIT
                        cache_hits += 1
                        gr_items.append(cached_item)
                        logger.debug(f"✅ GR cache HIT: {po_number}-{item_number}")
                    else:
                        # ❌ Cache MISS
                        cache_misses += 1
                        uncached_refs.append((po_number, item_number))
                        logger.debug(f"❌ GR cache MISS: {po_number}-{item_number}")
            else:
                # No context - need to fetch all
                uncached_refs = list(po_refs)

            # ============================================================
            # Step 3: Fetch uncached refs via API
            # ============================================================
            if uncached_refs:
                logger.info(
                    f"Fetching {len(uncached_refs)} uncached GR items from API..."
                )

                for po_number, item_number in uncached_refs:
                    try:
                        items = await self.erp_client.get_gr_items_by_po_reference(
                            po_number=po_number, po_item_number=item_number
                        )

                        if items:
                            gr_items.extend(items)
                            logger.debug(
                                f"Fetched {len(items)} GR items for "
                                f"{po_number}-{item_number}"
                            )

                    except Exception as e:
                        logger.error(
                            f"Failed to fetch GR items for "
                            f"{po_number}-{item_number}: {e}"
                        )
                        continue

            # ============================================================
            # Step 4: Log cache performance summary
            # ============================================================
            if context and po_refs:
                total_refs = len(po_refs)
                cache_hit_rate = (cache_hits / total_refs) * 100

                logger.info(
                    f"GR items cache performance: "
                    f"{cache_hits} hits, {cache_misses} misses "
                    f"({cache_hit_rate:.1f}% hit rate)"
                )
            else:
                logger.debug(
                    f"Fetched {len(gr_items)} GR items from API "
                    f"(no context available)"
                )

            logger.debug(
                f"Total GR items collected: {len(gr_items)} "
                f"from {len(po_refs)} PO references"
            )

            return gr_items

        except Exception as e:
            logger.error(f"Failed to fetch GR items: {e}", exc_info=True)
            return []

    async def _apply_tolerance_checks(
        self,
        line_results: List[InvoiceLineMatchResult],
        invoice_items: List[Dict[str, Any]],
        rule: Dict[str, Any],
        context: Optional["MatchingProcessContext"] = None,
    ) -> List[InvoiceLineMatchResult]:
        """
        Phase 3: Apply tolerance checking to matched lines

        Uses ToleranceChecker to validate variances
        """
        if not self.tolerance_checker:
            return line_results

        try:
            for i, line_result in enumerate(line_results):
                # Only check tolerance for matched lines
                if not line_result.has_match:
                    continue

                try:
                    # Get corresponding invoice item
                    invoice_item = next(
                        (
                            item
                            for item in invoice_items
                            if uuid.UUID(item["invoice_item_id"])
                            == line_result.invoice_item_id
                        ),
                        None,
                    )

                    if not invoice_item:
                        continue

                    # ✅ Use ALLOCATED totals for tolerance check
                    allocated_quantity = line_result.allocated_quantity
                    allocated_amount = line_result.allocated_amount
                    
                    # Get first allocated candidate for price check
                    first_po_item = None
                    if (
                        line_result.allocated_matches
                        and len(line_result.allocated_matches) > 0
                    ):
                        # Get first allocated candidate
                        first_candidate = line_result.allocated_matches[0]
                        first_po_item = await self._fetch_po_item_by_id(
                            str(first_candidate.po_item_id),
                            context=context,
                        )            
                    
                    if not first_po_item:
                        logger.warning(
                            f"Cannot fetch PO item for tolerance check: "
                            f"invoice_item_id={line_result.invoice_item_id}"
                        )
                        continue
                    
                    # Check tolerance with allocated values
                    tolerance_result = await self.tolerance_checker.check_invoice_po_tolerance_allocated(
                        invoice_item=invoice_item,
                        po_item=first_po_item,
                        rule_id=uuid.UUID(rule["rule_id"]),
                        allocated_quantity=allocated_quantity,
                        allocated_amount=allocated_amount,
                    )
                    
                    # Update line result with tolerance info
                    line_result.within_tolerance = tolerance_result.is_within_tolerance
                    
                    line_result.tolerance_check_result = {
                        "within_tolerance": tolerance_result.is_within_tolerance,
                        "violations": self.tolerance_checker.format_tolerance_violations(
                            tolerance_result.violations
                        ),
                        "overall_severity": tolerance_result.overall_severity.value,
                        "summary": tolerance_result.summary,
                    }
                    
                    line_result.tolerance_issues = [
                        v.message for v in tolerance_result.violations
                    ]
                    
                    # If tolerance violated, require review
                    if not tolerance_result.is_within_tolerance:
                        line_result.matching_status = ItemMatchingStatusEnum.REVIEW_REQUIRED
                        line_result.requires_review = True
                        line_result.review_reasons.append(
                            f"Tolerance violation: {tolerance_result.overall_severity.value}"
                        )
                        
                        logger.info(
                            f"Tolerance violation for invoice item {line_result.invoice_item_id}: "
                            f"{len(tolerance_result.violations)} violations, "
                            f"severity: {tolerance_result.overall_severity.value}"
                        )
                
                except Exception as e:
                    logger.error(
                        f"Tolerance check failed for item {line_result.invoice_item_id}: {e}",
                        exc_info=True,
                    )
                    continue
            
            return line_results
        
        except Exception as e:
            logger.error(f"Tolerance checking phase failed: {e}", exc_info=True)
            return line_results

    async def _fetch_po_item_by_id(
        self,
        po_item_id: Optional[str],
        context: Optional["MatchingProcessContext"] = None,
    ) -> Optional[Dict[str, Any]]:
        """Fetch single PO item by ID"""
        if not po_item_id:
            return None

        try:
            # ============================================================
            # Step 1: Try cache first (O(1) lookup)
            # ============================================================
            if context:
                po_item = context.get_po_item(po_item_id)
                if po_item:
                    logger.debug(f"✅ PO item cache HIT: {po_item_id}")
                    return po_item
                else:
                    logger.debug(f"❌ PO item cache MISS: {po_item_id}")

            # ============================================================
            # Step 2: Fallback to API call
            # ============================================================
            logger.debug(f"Fetching PO item from API: {po_item_id}")
            po_item = await self.erp_client.get_po_item(po_item_id)

            # ⭐ Optional: Cache for future use (if context available)
            if context and po_item:
                # Extract po_id from po_item to maintain cache structure
                po_id = po_item.get("po_id")
                if po_id:
                    context.po_cache.add_items(po_id, [po_item])
                    logger.debug(f"Cached fetched PO item: {po_item_id}")

            return po_item
        except Exception as e:
            logger.error(f"Failed to fetch PO item {po_item_id}: {e}")
            return None

    def _convert_line_result(
        self, line_result: LineMatchingResult
    ) -> InvoiceLineMatchResult:
        """
        Convert LineMatcher result to engine result format

        """        

        # ============================================================
        # Extract best match details
        # ============================================================
        po_item_id = None
        gr_item_id = None
        allocated_qty = line_result.total_allocated_quantity
        allocated_amt = line_result.total_allocated_amount       

        invoice_line_result = InvoiceLineMatchResult(
            invoice_item_id=line_result.invoice_item_id,
            matching_status=line_result.matching_status,
            best_match_score=line_result.match_score,
            po_item_id=po_item_id,
            gr_item_id=gr_item_id,
            allocated_quantity=allocated_qty,
            allocated_amount=allocated_amt,
            review_reasons=line_result.review_reasons,
            allocated_matches=line_result.allocated_candidates,
        )       
        
        return invoice_line_result
    
    def _create_error_line_result(
        self, invoice_item: Dict[str, Any], error_msg: str
    ) -> InvoiceLineMatchResult:
        """Create error result for a line"""
        return InvoiceLineMatchResult(
            invoice_item_id=uuid.UUID(invoice_item["invoice_item_id"]),
            matching_status=ItemMatchingStatusEnum.PROCESSING_ERROR,
            review_reasons=[f"Processing error: {error_msg}"],
        )

    def _create_no_candidates_result(
        self,
        invoice_id: uuid.UUID,
        rule_id: uuid.UUID,
        matching_type: MatchingType,
        item_count: int,
        processing_time: float,
        session_id: Optional[uuid.UUID],
    ) -> InvoiceMatchingResult:
        """Create result when no candidates found"""
        return InvoiceMatchingResult(
            invoice_id=invoice_id,
            matching_type=matching_type,
            rule_id=rule_id,
            line_results=[],
            processing_time_seconds=processing_time,
            error_messages=["No PO candidates found"],
            session_id=session_id,
        )

    def _update_performance_stats(
        self,
        processing_time: float,
        line_count: int,
        line_results: List[InvoiceLineMatchResult],
    ):
        """Update internal performance statistics"""
        self._performance_stats["total_invoices_processed"] += 1
        self._performance_stats["total_lines_processed"] += line_count

        # Update running averages
        total_invoices = self._performance_stats["total_invoices_processed"]
        self._performance_stats["average_processing_time"] = (
            self._performance_stats["average_processing_time"] * (total_invoices - 1)
            + processing_time
        ) / total_invoices

        if line_results:
            avg_score = sum(r.best_match_score for r in line_results) / len(
                line_results
            )
            self._performance_stats["average_match_score"] = (
                self._performance_stats["average_match_score"] * (total_invoices - 1)
                + avg_score
            ) / total_invoices

    def get_performance_stats(self) -> Dict[str, Any]:
        """Get current performance statistics"""
        return self._performance_stats.copy()

    def reset_performance_stats(self):
        """Reset performance statistics"""
        self._performance_stats = {
            "total_invoices_processed": 0,
            "total_lines_processed": 0,
            "average_processing_time": 0.0,
            "average_match_score": 0.0,
        }


# ==================== FACTORY FUNCTIONS ====================


def create_matching_engine(
    erp_client: ERPIntegrationServiceClient,
    candidate_finder: CandidateFinder,
    candidate_ranker: CandidateRanker,
    line_matcher: LineMatcher,
    material_mapper: Optional[MaterialMapper] = None,
    tolerance_checker: Optional[ToleranceChecker] = None,
    config: Optional[MatchingEngineConfig] = None,
    db_session: Optional[Session] = None,
) -> MatchingEngine:
    """Create a matching engine with components"""
    return MatchingEngine(
        erp_client=erp_client,
        candidate_finder=candidate_finder,
        candidate_ranker=candidate_ranker,
        line_matcher=line_matcher,
        material_mapper=material_mapper,
        tolerance_checker=tolerance_checker,
        config=config,
        db_session=db_session,
    )


def create_production_matching_engine(
    erp_client: ERPIntegrationServiceClient,
    candidate_finder: CandidateFinder,
    candidate_ranker: CandidateRanker,
    line_matcher: LineMatcher,
    tolerance_checker: ToleranceChecker,
    material_mapper: Optional[MaterialMapper] = None,
) -> MatchingEngine:
    """Create production-optimized matching engine"""
    config = MatchingEngineConfig(
        default_score_threshold=0.80,
        perfect_match_threshold=0.95,
        batch_size=100,
        enable_parallel_processing=True,
        max_candidates_per_item=8,
        enable_tolerance_check=True,
        tolerance_strict_mode=True,
    )

    return MatchingEngine(
        erp_client=erp_client,
        candidate_finder=candidate_finder,
        candidate_ranker=candidate_ranker,
        line_matcher=line_matcher,
        material_mapper=material_mapper or create_material_mapper(),
        tolerance_checker=tolerance_checker,
        config=config,
    )
