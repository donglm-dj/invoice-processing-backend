# app/core/matching/candidate/candidate_finder.py

"""
Candidate Finder - PO Candidate Discovery

Responsibility: Find and filter PO candidates for invoice matching

Architecture:
1. Fetch PO candidates from ERP Integration Service
2. Apply filters in priority order (MANDATORY → HIGH → MEDIUM → LOW)
3. Stop early if MANDATORY filters fail
4. Return filtered candidates with filter results

Data Flow:
Invoice → [Fetch POs] → [Apply Filters] → Filtered PO Candidates
"""

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Dict, List, Optional

from app.clients.client_erp_integration_service import ERPIntegrationServiceClient
from app.core.matching.candidate.filters.base import (
    BaseCandidateFilter,
    FilterPriority,
    FilterResult,
)
from app.utils.logging import get_logger

if TYPE_CHECKING:
    from app.core.matching.context.matching_context import MatchingProcessContext

logger = get_logger(__name__)


@dataclass
class CandidateFilterResult:
    """Result of filtering a single PO candidate"""

    po_candidate: Dict[str, Any]
    passed: bool
    filter_results: Dict[str, FilterResult]  # filter_name -> result
    failed_at_filter: Optional[str] = None  # Name of first failed filter
    failed_at_priority: Optional[FilterPriority] = None


@dataclass
class CandidateFindingResult:
    """Result of candidate finding process"""

    invoice_id: str
    total_fetched: int
    total_passed: int
    total_failed: int
    passed_candidates: List[Dict[str, Any]]
    failed_candidates: List[CandidateFilterResult]
    filter_statistics: Dict[str, Dict[str, int]]  # filter_name -> stats


class CandidateFinder:
    """
    PO Candidate Finder with Filter Pipeline

    Finds PO candidates for invoice matching by:
    1. Fetching POs from ERP Integration Service
    2. Applying filters in priority order
    3. Early stopping for MANDATORY filter failures
    """

    def __init__(
        self,
        erp_client: ERPIntegrationServiceClient,
        filters: List[BaseCandidateFilter],
        stop_on_mandatory_fail: bool = True,
        context: Optional["MatchingProcessContext"] = None,
    ):
        """
        Initialize candidate finder.

        Args:
            erp_client: Client to fetch PO data from ERP service
            filters: List of filters to apply (will be sorted by priority)
            stop_on_mandatory_fail: Stop filtering if MANDATORY filter fails
            context: Optional matching context for PO header caching
        """
        self.erp_client = erp_client
        self.stop_on_mandatory_fail = stop_on_mandatory_fail
        self.context = context

        # Sort filters by priority (MANDATORY first)
        self.filters = self._sort_filters(filters)

        # Statistics
        self._stats = {
            "total_invocations": 0,
            "total_pos_fetched": 0,
            "total_pos_passed": 0,
            "total_pos_failed": 0,
            "cache_hits": 0,
            "cache_misses": 0,
            "pos_from_cache": 0,
            "pos_from_api": 0,
        }

        logger.info(
            f"CandidateFinder initialized with {len(self.filters)} filters: "
            f"{[f.filter_name for f in self.filters]}"
        )

    def _sort_filters(
        self, filters: List[BaseCandidateFilter]
    ) -> List[BaseCandidateFilter]:
        """Sort filters by priority (MANDATORY first) and filter only enabled ones"""
        enabled_filters = [f for f in filters if f.enabled]

        # Sort by priority value (MANDATORY=0, HIGH=1, MEDIUM=2, LOW=3)
        sorted_filters = sorted(enabled_filters, key=lambda f: f.priority.value)

        logger.info(
            f"Filter pipeline: {[f'{f.filter_name}({f.priority.name})' for f in sorted_filters]}"
        )

        return sorted_filters

    async def find_candidates(
        self,
        invoice_data: Dict[str, Any],
        config: Optional[Dict[str, Any]] = None,
        context: Optional["MatchingProcessContext"] = None,
    ) -> CandidateFindingResult:
        """
        Find PO candidates for invoice.

        Args:
            invoice_data: Invoice data from API containing:
                - invoice_id: str
                - vendor_code: str (after vendor mapping)
                - company_code: str
                - currency: str
                - total_amount: float
                - invoice_date: str
                - ... (other invoice fields)

            config: Optional configuration for:
                - fetch_config: Config for PO fetching
                - filter_configs: Dict[filter_name, config] for individual filters

            context: Optional context override

        Returns:
            CandidateFindingResult with passed/failed candidates
        """
        self._stats["total_invocations"] += 1

        invoice_id = invoice_data.get("invoice_id")
        if not invoice_id:
            raise ValueError("Missing 'invoice_id' in invoice_data")

        logger.info(f"Finding PO candidates for invoice: {invoice_id}")

        # ✅ NEW: Use context parameter or instance context
        effective_context = context or self.context

        # ✅ NEW: Temporarily set context for _fetch_po_candidates
        original_context = self.context
        self.context = effective_context

        try:

            # Step 1: Fetch PO candidates from ERP service
            po_candidates = await self._fetch_po_candidates(invoice_data, config)

            if not po_candidates:
                logger.warning(f"No PO candidates found for invoice {invoice_id}")
                return self._create_empty_result(invoice_id)

            logger.info(
                f"Fetched {len(po_candidates)} PO candidates for invoice {invoice_id}"
            )

            # Step 2: Apply filters to each candidate
            filter_results = await self._apply_filters_to_candidates(
                invoice_data, po_candidates, config
            )

            # Step 3: Separate passed and failed candidates
            passed_candidates = [r.po_candidate for r in filter_results if r.passed]
            failed_results = [r for r in filter_results if not r.passed]

            # Update statistics
            self._stats["total_pos_fetched"] += len(po_candidates)
            self._stats["total_pos_passed"] += len(passed_candidates)
            self._stats["total_pos_failed"] += len(failed_results)

            # Compute filter statistics
            filter_stats = self._compute_filter_statistics(filter_results)

            logger.info(
                f"Candidate finding completed for {invoice_id}: "
                f"{len(passed_candidates)} passed, {len(failed_results)} failed"
            )

            return CandidateFindingResult(
                invoice_id=invoice_id,
                total_fetched=len(po_candidates),
                total_passed=len(passed_candidates),
                total_failed=len(failed_results),
                passed_candidates=passed_candidates,
                failed_candidates=failed_results,
                filter_statistics=filter_stats,
            )

        except Exception as e:
            logger.error(
                f"Error finding candidates for invoice {invoice_id}: {e}", exc_info=True
            )
            return self._create_error_result(invoice_id, str(e))

        finally:
            # ✅ NEW: Restore original context
            self.context = original_context

    async def _fetch_po_candidates(
        self,
        invoice_data: Dict[str, Any],
        config: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        """
        Fetch PO candidates from ERP Integration Service.

        Uses vendor_code and company_code as default filters,
        allows dynamic extension via fetch_config.

        Logic:
        1. If context available: Check cache for PO headers (vendor + company)
        2. If cache hit: Return cached PO headers
        3. If cache miss: Fetch from API
        4. Cache API results in context for reuse
        """

        vendor_code = invoice_data.get("vendor_code")
        company_code = invoice_data.get("company_code")

        if not vendor_code or not company_code:
            logger.warning(
                "Missing vendor_code or company_code, cannot fetch PO candidates"
            )
            return []

        # ============================================================
        # ✅ NEW: Try context cache first
        # ============================================================
        if self.context:
            logger.debug(
                f"Checking context cache for PO headers: "
                f"vendor={vendor_code}, company={company_code}"
            )

            # Get all cached PO headers
            all_cached_pos = self.context.get_all_po_headers()

            if all_cached_pos:
                # Filter by vendor + company
                vendor_pos = [
                    po
                    for po in all_cached_pos
                    if po.get("vendor_code") == vendor_code
                    and po.get("company_code") == company_code
                ]

                if vendor_pos:
                    logger.info(
                        f"🎯 Cache HIT: Found {len(vendor_pos)} PO headers for "
                        f"vendor={vendor_code}, company={company_code} "
                        f"(from {len(all_cached_pos)} total cached POs)"
                    )
                    # ✅ Update cache metrics
                    self._stats["cache_hits"] += 1
                    self._stats["pos_from_cache"] += len(vendor_pos)
                    return vendor_pos
                else:
                    logger.debug(
                        f"Cache MISS: No PO headers for vendor={vendor_code}, "
                        f"company={company_code} in cache "
                        f"({len(all_cached_pos)} total POs)"
                    )
            else:
                logger.debug("Context cache is empty")

        # ============================================================
        # EXISTING: API fetch (fallback or no context)
        # ============================================================
        logger.info(
            f"Fetching PO headers from API: vendor={vendor_code}, company={company_code}"
        )

        fetch_config = (config or {}).get("fetch_config", {}) or {}
        default_filters = {}

        # Default filters
        if vendor_code:
            default_filters["vendor_code"] = vendor_code
        if company_code:
            default_filters["company_code"] = company_code

        # Optional business filters (from fetch_config.default_filters)
        default_filters.update(fetch_config.get("default_filters", {}))

        # Build final filters by skipping None/empty values
        filters = {}
        for key, value in default_filters.items():
            if value is None:
                continue
            if isinstance(value, (list, tuple)) and len(value) == 0:
                continue
            filters[key] = value

        try:
            po_candidates = await self.erp_client.get_po_headers_by_dynamic_filters(
                filters=filters,
                fields="po_id,po_number,vendor_code,company_code,currency_code,document_date,overall_status,total_net_value,total_gross_value",
                is_active=True,
            )

            po_candidates = po_candidates or []

            if self.context and po_candidates:
                cached_count = 0
                for po in po_candidates:
                    po_id = po.get("po_id")
                    if not po_id:
                        continue

                    # Skip if already cached
                    if not self.context.get_po_header(po_id):
                        self.context.po_cache.add_header(po)
                        cached_count += 1

                if cached_count > 0:
                    logger.debug(
                        f"Cached {cached_count} new PO headers from API "
                        f"(for future cache hits)"
                    )

            # ✅ Update cache metrics
            self._stats["cache_misses"] += 1
            self._stats["pos_from_api"] += len(po_candidates)

            return po_candidates

        except Exception:
            logger.exception("Error fetching PO candidates")
            return []

    async def _apply_filters_to_candidates(
        self,
        invoice_data: Dict[str, Any],
        po_candidates: List[Dict[str, Any]],
        config: Optional[Dict[str, Any]] = None,
    ) -> List[CandidateFilterResult]:
        """Apply all filters to each PO candidate"""
        filter_configs = config.get("filter_configs", {}) if config else {}

        results = []

        for po_candidate in po_candidates:
            result = await self._apply_filters_to_single_candidate(
                invoice_data, po_candidate, filter_configs
            )
            results.append(result)

        return results

    async def _apply_filters_to_single_candidate(
        self,
        invoice_data: Dict[str, Any],
        po_candidate: Dict[str, Any],
        filter_configs: Dict[str, Dict[str, Any]],
    ) -> CandidateFilterResult:
        """
        Apply filters to a single PO candidate.

        Logic:
        1. Apply filters in priority order
        2. If MANDATORY filter fails and stop_on_mandatory_fail=True, stop immediately
        3. Otherwise, continue applying all filters
        """
        po_number = po_candidate.get("po_number", "UNKNOWN")

        filter_results: Dict[str, FilterResult] = {}
        passed = True
        failed_at_filter = None
        failed_at_priority = None

        for filter_obj in self.filters:
            filter_name = filter_obj.filter_name

            # Get filter-specific config
            filter_config = filter_configs.get(filter_name)

            # Apply filter
            try:
                result = await filter_obj.apply(
                    invoice_data, po_candidate, filter_config
                )
                filter_results[filter_name] = result

                # Check if filter failed
                if not result.passed:
                    passed = False

                    if failed_at_filter is None:
                        failed_at_filter = filter_name
                        failed_at_priority = filter_obj.priority

                    # Early stop for MANDATORY failures
                    if filter_obj.is_mandatory and self.stop_on_mandatory_fail:
                        logger.debug(
                            f"PO {po_number} failed MANDATORY filter '{filter_name}': {result.reason}"
                        )
                        break

                    logger.debug(
                        f"PO {po_number} failed filter '{filter_name}' ({filter_obj.priority.name}): {result.reason}"
                    )

            except Exception as e:
                logger.error(
                    f"Error applying filter '{filter_name}' to PO {po_number}: {e}",
                    exc_info=True,
                )
                # Treat exception as filter failure
                filter_results[filter_name] = FilterResult(
                    passed=False,
                    reason=f"Filter error: {str(e)}",
                    metadata={"error_type": type(e).__name__},
                )
                passed = False

                if failed_at_filter is None:
                    failed_at_filter = filter_name
                    failed_at_priority = filter_obj.priority

        return CandidateFilterResult(
            po_candidate=po_candidate,
            passed=passed,
            filter_results=filter_results,
            failed_at_filter=failed_at_filter,
            failed_at_priority=failed_at_priority,
        )

    def _compute_filter_statistics(
        self, results: List[CandidateFilterResult]
    ) -> Dict[str, Dict[str, int]]:
        """Compute statistics for each filter"""
        filter_stats: Dict[str, Dict[str, int]] = {}

        for filter_obj in self.filters:
            filter_name = filter_obj.filter_name
            filter_stats[filter_name] = {
                "total": 0,
                "passed": 0,
                "failed": 0,
            }

        for result in results:
            for filter_name, filter_result in result.filter_results.items():
                if filter_name in filter_stats:
                    filter_stats[filter_name]["total"] += 1
                    if filter_result.passed:
                        filter_stats[filter_name]["passed"] += 1
                    else:
                        filter_stats[filter_name]["failed"] += 1

        return filter_stats

    def _create_empty_result(self, invoice_id: str) -> CandidateFindingResult:
        """Create empty result when no candidates found"""
        return CandidateFindingResult(
            invoice_id=invoice_id,
            total_fetched=0,
            total_passed=0,
            total_failed=0,
            passed_candidates=[],
            failed_candidates=[],
            filter_statistics={},
        )

    def _create_error_result(
        self, invoice_id: str, error: str
    ) -> CandidateFindingResult:
        """Create error result"""
        logger.error(f"Failed to find candidates for {invoice_id}: {error}")
        return CandidateFindingResult(
            invoice_id=invoice_id,
            total_fetched=0,
            total_passed=0,
            total_failed=0,
            passed_candidates=[],
            failed_candidates=[],
            filter_statistics={"error": {"message": len(error)}},
        )

    def get_statistics(self) -> Dict[str, Any]:
        """Get overall finder statistics with cache metrics"""
        stats = {
            **self._stats,
            "filters": [
                {
                    "name": f.filter_name,
                    "priority": f.priority.name,
                    "enabled": f.enabled,
                }
                for f in self.filters
            ],
        }

        total_cache_requests = stats["cache_hits"] + stats["cache_misses"]
        if total_cache_requests > 0:
            stats["cache_hit_rate"] = stats["cache_hits"] / total_cache_requests * 100
        else:
            stats["cache_hit_rate"] = 0.0

        return stats

    def get_filter_by_name(self, filter_name: str) -> Optional[BaseCandidateFilter]:
        """Get filter by name"""
        for f in self.filters:
            if f.filter_name == filter_name:
                return f
        return None

    def add_filter(self, filter_obj: BaseCandidateFilter):
        """Add a new filter and re-sort"""
        self.filters.append(filter_obj)
        self.filters = self._sort_filters(self.filters)
        logger.info(f"Added filter: {filter_obj.filter_name}")

    def remove_filter(self, filter_name: str) -> bool:
        """Remove filter by name"""
        original_len = len(self.filters)
        self.filters = [f for f in self.filters if f.filter_name != filter_name]

        if len(self.filters) < original_len:
            logger.info(f"Removed filter: {filter_name}")
            return True
        return False

    def enable_filter(self, filter_name: str):
        """Enable a filter"""
        filter_obj = self.get_filter_by_name(filter_name)
        if filter_obj:
            filter_obj.enabled = True
            self.filters = self._sort_filters(self.filters)
            logger.info(f"Enabled filter: {filter_name}")

    def disable_filter(self, filter_name: str):
        """Disable a filter"""
        filter_obj = self.get_filter_by_name(filter_name)
        if filter_obj:
            filter_obj.enabled = False
            self.filters = self._sort_filters(self.filters)
            logger.info(f"Disabled filter: {filter_name}")


# Factory function
def create_candidate_finder(
    erp_client: ERPIntegrationServiceClient,
    filters: List[BaseCandidateFilter],
    config: Optional[Dict[str, Any]] = None,
) -> CandidateFinder:
    """
    Create candidate finder with configuration.

    Args:
        erp_client: ERP Integration Service client
        filters: List of filters to apply
        config: Optional configuration:
            - stop_on_mandatory_fail: bool (default: True)

    Returns:
        CandidateFinder instance
    """
    if not config:
        config = {}

    return CandidateFinder(
        erp_client=erp_client,
        filters=filters,
        stop_on_mandatory_fail=config.get("stop_on_mandatory_fail", True),
    )
