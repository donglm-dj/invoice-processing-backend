"""
Vendor Mapper - Refactored to use Dict instead of ORM models

Core responsibility: Map invoice vendor information → vendor_code
Uses: Tax code exact match (priority) or fuzzy name matching (fallback)

Changes:
- Replaced ModelVendor with Dict[str, Any]
- Uses API call via ERPIntegrationServiceClient
- Async methods for API calls
- Simplified type hints and data structures
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, Dict, List, Optional

from sqlalchemy.orm import Session

from app.clients.client_erp_integration_service import (
    ERPIntegrationServiceClient,
    get_erp_integration_service_client,
)
from app.core.mapping.fuzzy_matcher import (
    FuzzyMatchConfig,
    FuzzyMatcher,
    create_vendor_matching_config,
)
from app.utils.exceptions import VendorMappingError
from app.utils.helpers import clean_tax_code, normalize_string
from app.utils.logging import get_logger

if TYPE_CHECKING:
    from app.core.matching.context.matching_context import MatchingProcessContext

logger = get_logger(__name__)


@dataclass
class VendorMappingResult:
    """Simple result of vendor mapping"""

    vendor_code: Optional[str]
    vendor_name: Optional[str]
    match_method: str  # TAX_CODE, NAME_FUZZY, NO_MATCH
    confidence_score: float
    match_details: Optional[str] = None


class VendorMapper:
    """
    Refactored VendorMapper - Dict-based, API-driven

    Purpose: Given invoice vendor info (tax code, name), return the vendor_code

    Data Flow:
    1. Invoice vendor info (tax_code, name)
    2. Check cache
    3. Fetch vendor master from API (cached)
    4. Match by tax_code (exact) or name (fuzzy)
    5. Return VendorMappingResult
    """

    def __init__(
        self,
        db_session: Session,
        config: Optional[FuzzyMatchConfig] = None,
        enable_caching: bool = True,
        cache_ttl_hours: int = 24,
    ):
        self.db = db_session
        self.config = config or create_vendor_matching_config()

        # ERP Integration Client
        self.erp_client: ERPIntegrationServiceClient = (
            get_erp_integration_service_client()
        )

        self.fuzzy_matcher = FuzzyMatcher(self.config)
        self.enable_caching = enable_caching
        self.cache_ttl = timedelta(hours=cache_ttl_hours)

        # Cache: (tax_code, name) -> VendorMappingResult
        self._mapping_cache: Dict[str, VendorMappingResult] = {}
        self._cache_timestamps: Dict[str, datetime] = {}

        # Vendor master cache (now Dict instead of ORM)
        self._vendor_master_cache: Optional[List[Dict[str, Any]]] = None
        self._vendor_master_timestamp: Optional[datetime] = None
        self._vendor_master_ttl = timedelta(hours=6)

        self.logger = get_logger(f"{__name__}.{self.__class__.__name__}")

        # Simple stats
        self._stats = {
            "total_mappings": 0,
            "cache_hits": 0,
            "context_cache_hits": 0,
            "tax_code_matches": 0,
            "name_matches": 0,
            "no_matches": 0,
            "api_calls": 0,
        }

    async def map_invoice_vendor(
        self,
        vendor_tax_code: Optional[str],
        vendor_name: Optional[str],
        context: Optional["MatchingProcessContext"] = None,
    ) -> VendorMappingResult:
        """
        Map invoice vendor to vendor_code (async, Dict-based)

        Args:
            vendor_tax_code: Invoice vendor tax code
            vendor_name: Invoice vendor name

        Returns:
            VendorMappingResult with vendor_code and match details
        """
        self._stats["total_mappings"] += 1

        try:
            # Clean inputs
            cleaned_tax_code = (
                clean_tax_code(vendor_tax_code) if vendor_tax_code else ""
            )
            cleaned_name = normalize_string(vendor_name) if vendor_name else ""

            if not cleaned_tax_code and not cleaned_name:
                return self._no_match_result("Missing vendor tax code and name")

            # Check internal cache
            cache_key = self._get_cache_key(cleaned_tax_code, cleaned_name)
            cached_result = self._get_from_cache(cache_key)

            if cached_result:
                self._stats["cache_hits"] += 1
                self.logger.debug(
                    f"Cache hit for vendor: tax_code={cleaned_tax_code}, "
                    f"name={cleaned_name[:30]}"
                )
                return cached_result

            # Get vendor master data from API
            vendor_master = await self._get_vendor_master_data(context=context)

            # Try tax code match first (highest priority)
            if cleaned_tax_code:
                tax_match = self._match_by_tax_code(cleaned_tax_code, vendor_master)
                if tax_match:
                    self._stats["tax_code_matches"] += 1
                    result = VendorMappingResult(
                        vendor_code=tax_match.get("vendor_code"),
                        vendor_name=tax_match.get("vendor_full_name"),
                        match_method="TAX_CODE",
                        confidence_score=100.0,
                        match_details=(
                            f"Exact tax code match: {tax_match.get('vendor_tax_code')}"
                        ),
                    )
                    self._add_to_cache(cache_key, result)
                    self.logger.info(
                        f"✅ Tax code match: {cleaned_tax_code} -> "
                        f"{result.vendor_code}"
                    )
                    return result

            # Fallback to name matching
            if cleaned_name:
                name_match = self._match_by_name(cleaned_name, vendor_master)
                if name_match:
                    self._stats["name_matches"] += 1
                    result = VendorMappingResult(
                        vendor_code=name_match["vendor_code"],
                        vendor_name=name_match["vendor_name"],
                        match_method="NAME_FUZZY",
                        confidence_score=name_match["score"],
                        match_details=(
                            f"Fuzzy name match (score: {name_match['score']:.1f}%)"
                        ),
                    )
                    self._add_to_cache(cache_key, result)
                    self.logger.info(
                        f"✅ Name match: {cleaned_name[:30]} -> "
                        f"{result.vendor_code} (score: {name_match['score']:.1f}%)"
                    )
                    return result

            # No match found
            self._stats["no_matches"] += 1
            result = self._no_match_result(
                f"No vendor found for tax_code='{cleaned_tax_code}', "
                f"name='{cleaned_name[:50]}'"
            )
            self._add_to_cache(cache_key, result)
            self.logger.warning(
                f"❌ No match: tax_code={cleaned_tax_code}, name={cleaned_name[:30]}"
            )
            return result

        except Exception as e:
            self.logger.error(f"Error mapping vendor: {e}", exc_info=True)
            raise VendorMappingError(f"Failed to map vendor: {e}")

    def _match_by_tax_code(
        self,
        tax_code: str,
        vendor_master: List[Dict[str, Any]],
    ) -> Optional[Dict[str, Any]]:
        """
        Match by exact tax code - returns first match (Dict)

        Args:
            tax_code: Cleaned tax code to match
            vendor_master: List of vendor dicts from API

        Returns:
            Matched vendor dict or None
        """
        for vendor in vendor_master:
            vendor_tax = clean_tax_code(vendor.get("vendor_tax_code", ""))
            if tax_code == vendor_tax:
                return vendor
        return None

    def _match_by_name(
        self,
        vendor_name: str,
        vendor_master: List[Dict[str, Any]],
    ) -> Optional[Dict[str, Any]]:
        """
        Match by fuzzy name - returns best match above threshold (Dict-based)

        Args:
            vendor_name: Normalized vendor name to match
            vendor_master: List of vendor dicts from API

        Returns:
            Dict with vendor_code, vendor_name, score or None
        """
        if not vendor_master or not vendor_name:
            return None

        try:
            # Prepare vendor lookup: name -> vendor dict
            vendor_lookup: Dict[str, Dict[str, Any]] = {}

            for vendor in vendor_master:
                full_name = vendor.get("vendor_full_name")
                short_name = vendor.get("vendor_short_name")

                if full_name:
                    vendor_lookup[full_name] = vendor

                if short_name and short_name != full_name:
                    vendor_lookup[short_name] = vendor

            if not vendor_lookup:
                self.logger.warning("No vendor names available for matching")
                return None

            # Prepare data for fuzzy matcher (expects list of dicts)
            vendor_master_data = [
                {
                    "vendor_full_name": name or "",
                    "vendor_short_name": name or "",
                    "vendor_code": v.get("vendor_code", ""),
                    "vendor_tax_code": v.get("vendor_tax_code", ""),
                }
                for name, v in vendor_lookup.items()
            ]

            # Call fuzzy matcher
            fuzzy_matches = self.fuzzy_matcher.match_vendor_by_name(
                invoice_vendor_name=vendor_name,
                vendor_master_data=vendor_master_data,
                return_multiple=False,  # Only best match
                limit=1,
            )

            if not fuzzy_matches:
                return None

            # Handle both single result and list result
            fuzzy_match = (
                fuzzy_matches[0] if isinstance(fuzzy_matches, list) else fuzzy_matches
            )

            # Get vendor from lookup
            matched_vendor = vendor_lookup.get(fuzzy_match.matched_text)
            if not matched_vendor:
                self.logger.warning(
                    f"Fuzzy match text '{fuzzy_match.matched_text}' not found in lookup"
                )
                return None

            return {
                "vendor_code": matched_vendor.get("vendor_code"),
                "vendor_name": matched_vendor.get("vendor_full_name"),
                "score": fuzzy_match.similarity_score,
            }

        except Exception as e:
            self.logger.error(f"Error in name matching: {e}", exc_info=True)
            return None

    def _check_context_cache(
        self,
        context: "MatchingProcessContext",
        vendor_tax_code: str,
        vendor_name: str,
    ) -> Optional[VendorMappingResult]:
        """
        Check if vendor mapping exists in context cache (Step 2)

        Context cache is populated during Phase 2 (batch_map_vendors)
        and contains mappings for all unique vendors in the batch.

        Args:
            context: MatchingProcessContext with vendor_mapping_cache
            vendor_tax_code: Cleaned vendor tax code
            vendor_name: Normalized vendor name (unused for now, tax_code is key)

        Returns:
            VendorMappingResult if found in context, None otherwise
        """
        try:
            if not vendor_tax_code:
                return None

            # Check context's vendor_mapping_cache
            vendor_code = context.get_vendor_code(vendor_tax_code)

            if vendor_code:
                # Found in context cache
                self.logger.debug(
                    f"🎯 Context cache HIT: {vendor_tax_code} -> {vendor_code}"
                )

                return VendorMappingResult(
                    vendor_code=vendor_code,
                    vendor_name=None,  # Context doesn't store vendor name yet
                    match_method="CONTEXT_CACHE",  # New method indicator
                    confidence_score=100.0,
                    match_details=f"Retrieved from batch context cache (tax_code: {vendor_tax_code})",
                )

            # Not found in context
            self.logger.debug(f"Context cache MISS: {vendor_tax_code} not in context")
            return None

        except Exception as e:
            self.logger.error(f"Error checking context cache: {e}", exc_info=True)
            # Don't fail - just fall through to normal lookup
            return None

    # DONGLM: Enhance in future
    async def _get_vendor_master_data(
        self,
        context: Optional["MatchingProcessContext"] = None,
    ) -> List[Dict[str, Any]]:
        """
        Get vendor master data with caching (via API call or context)

        NEW in Step 2:
        - Context doesn't cache full vendor master yet (future enhancement)
        - Just pass through for now, but parameter ready for future

        Returns:
            List of vendor dicts with structure:
            {
                "vendor_code": str,
                "vendor_full_name": str,
                "vendor_short_name": str,
                "vendor_tax_code": str,
                ...
            }
        """
        now = datetime.now()

        # ============================================================
        # NOTE: Context vendor master caching is Phase 2.5 (optional)
        # For now, we only use context for tax_code -> vendor_code mappings
        # Full vendor master is still cached internally
        # ============================================================

        # Check internal cache validity
        if (
            self._vendor_master_cache is not None
            and self._vendor_master_timestamp is not None
            and now - self._vendor_master_timestamp < self._vendor_master_ttl
        ):
            self.logger.debug(
                f"Using cached vendor master: {len(self._vendor_master_cache)} vendors"
            )
            return self._vendor_master_cache

        # Refresh cache from API
        try:
            self._stats["api_calls"] += 1

            self.logger.info("Fetching vendor master data from API...")
            vendors = await self.erp_client.get_vendor_master()

            if not vendors:
                self.logger.warning("API returned empty vendor master list")
                return []

            # Validate vendor data structure
            validated_vendors = []
            for vendor in vendors:
                if not isinstance(vendor, dict):
                    self.logger.warning(f"Invalid vendor data type: {type(vendor)}")
                    continue

                # Ensure required fields exist
                if not vendor.get("vendor_code"):
                    self.logger.warning(f"Vendor missing vendor_code: {vendor}")
                    continue

                validated_vendors.append(vendor)

            # Update internal cache
            self._vendor_master_cache = validated_vendors
            self._vendor_master_timestamp = now

            self.logger.info(
                f"✅ Refreshed vendor master cache: {len(validated_vendors)} vendors"
            )
            return validated_vendors

        except Exception as e:
            self.logger.error(
                f"Error fetching vendor master data from API: {e}",
                exc_info=True,
            )

            # Fallback to stale cache if available
            if self._vendor_master_cache is not None:
                self.logger.warning("Using stale vendor master cache due to API error")
                return self._vendor_master_cache

            raise VendorMappingError(f"Failed to fetch vendor master data: {e}")

    def _no_match_result(self, reason: str) -> VendorMappingResult:
        """Create a no-match result"""
        return VendorMappingResult(
            vendor_code=None,
            vendor_name=None,
            match_method="NO_MATCH",
            confidence_score=0.0,
            match_details=reason,
        )

    def _get_cache_key(self, tax_code: str, vendor_name: str) -> str:
        """Generate cache key from tax code and vendor name"""
        # Use deterministic hash for consistent cache keys
        return f"{hash(tax_code)}:{hash(vendor_name)}"

    def _get_from_cache(self, cache_key: str) -> Optional[VendorMappingResult]:
        """Get from cache if valid and not expired"""
        if not self.enable_caching or cache_key not in self._mapping_cache:
            return None

        # Check expiry
        if cache_key in self._cache_timestamps:
            age = datetime.now() - self._cache_timestamps[cache_key]
            if age > self.cache_ttl:
                # Cache expired
                del self._mapping_cache[cache_key]
                del self._cache_timestamps[cache_key]
                self.logger.debug(f"Cache expired: {cache_key}")
                return None

        return self._mapping_cache[cache_key]

    def _add_to_cache(self, cache_key: str, result: VendorMappingResult):
        """Add mapping result to cache with timestamp"""
        if not self.enable_caching:
            return

        self._mapping_cache[cache_key] = result
        self._cache_timestamps[cache_key] = datetime.now()

        # Simple size management: Remove oldest 10% if cache exceeds limit
        max_cache_size = 1000
        if len(self._mapping_cache) > max_cache_size:
            # Sort by timestamp, remove oldest 100 entries
            oldest_keys = sorted(
                self._cache_timestamps.keys(),
                key=lambda k: self._cache_timestamps[k],
            )[:100]

            for key in oldest_keys:
                self._mapping_cache.pop(key, None)
                self._cache_timestamps.pop(key, None)

            self.logger.debug(
                f"Cache cleanup: removed {len(oldest_keys)} oldest entries"
            )

    def clear_cache(self):
        """Clear all caches (mapping cache and vendor master cache)"""
        mapping_count = len(self._mapping_cache)

        self._mapping_cache.clear()
        self._cache_timestamps.clear()
        self._vendor_master_cache = None
        self._vendor_master_timestamp = None

        self.logger.info(
            f"✅ Vendor mapper cache cleared: {mapping_count} mappings removed"
        )

    def clear_vendor_master_cache(self):
        """Clear only vendor master cache (force refresh on next call)"""
        self._vendor_master_cache = None
        self._vendor_master_timestamp = None
        self.logger.info("✅ Vendor master cache cleared")

    def get_statistics(self) -> Dict[str, Any]:
        """
        Get comprehensive mapping statistics

        Returns:
            Dict with statistics including rates and cache info
        """
        total = self._stats["total_mappings"]

        stats = {
            **self._stats,
            "mapping_cache_size": len(self._mapping_cache),
            "vendor_master_cache_size": (
                len(self._vendor_master_cache) if self._vendor_master_cache else 0
            ),
            "vendor_master_cache_age_minutes": (
                (datetime.now() - self._vendor_master_timestamp).total_seconds() / 60
                if self._vendor_master_timestamp
                else None
            ),
        }

        if total > 0:
            stats.update(
                {
                    "cache_hit_rate": (self._stats["cache_hits"] / total) * 100,
                    "context_cache_hit_rate": (  # NEW
                        self._stats["context_cache_hits"] / total
                    )
                    * 100,
                    "tax_match_rate": (self._stats["tax_code_matches"] / total) * 100,
                    "name_match_rate": (self._stats["name_matches"] / total) * 100,
                    "no_match_rate": (self._stats["no_matches"] / total) * 100,
                }
            )

        return stats

    def get_cache_info(self) -> Dict[str, Any]:
        """Get detailed cache information for debugging"""
        return {
            "mapping_cache": {
                "size": len(self._mapping_cache),
                "enabled": self.enable_caching,
                "ttl_hours": self.cache_ttl.total_seconds() / 3600,
            },
            "vendor_master_cache": {
                "size": (
                    len(self._vendor_master_cache) if self._vendor_master_cache else 0
                ),
                "last_refresh": (
                    self._vendor_master_timestamp.isoformat()
                    if self._vendor_master_timestamp
                    else None
                ),
                "age_minutes": (
                    (datetime.now() - self._vendor_master_timestamp).total_seconds()
                    / 60
                    if self._vendor_master_timestamp
                    else None
                ),
                "ttl_hours": self._vendor_master_ttl.total_seconds() / 3600,
            },
        }


# ==================== FACTORY FUNCTIONS ====================


def create_vendor_mapper(
    db_session: Session,
    config: Optional[FuzzyMatchConfig] = None,
    enable_caching: bool = True,
) -> VendorMapper:
    """
    Create a VendorMapper with default settings

    Args:
        db_session: SQLAlchemy session (for compatibility, not used for queries)
        config: Fuzzy matching configuration
        enable_caching: Enable result caching

    Returns:
        Configured VendorMapper instance
    """
    return VendorMapper(
        db_session=db_session,
        config=config or create_vendor_matching_config(),
        enable_caching=enable_caching,
    )


def create_production_vendor_mapper(db_session: Session) -> VendorMapper:
    """
    Create production-ready VendorMapper with optimized settings

    Features:
    - Aggressive caching (24h mapping cache, 6h vendor master cache)
    - High fuzzy matching thresholds
    """
    config = create_vendor_matching_config()
    # Optionally adjust config for production
    # config.threshold = 85.0

    return VendorMapper(
        db_session=db_session,
        config=config,
        enable_caching=True,
        cache_ttl_hours=24,
    )


def create_development_vendor_mapper(db_session: Session) -> VendorMapper:
    """
    Create development-friendly VendorMapper with debugging features

    Features:
    - Shorter cache TTL for faster testing
    - Lower fuzzy matching thresholds
    """
    config = create_vendor_matching_config()
    # config.threshold = 70.0  # Lower threshold for testing

    return VendorMapper(
        db_session=db_session,
        config=config,
        enable_caching=True,
        cache_ttl_hours=1,  # Short TTL for dev
    )
