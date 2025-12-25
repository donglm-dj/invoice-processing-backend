"""
Vendor Mandatory Filter - Simplified Implementation

THE MOST IMPORTANT FILTER: Vendor matching is mandatory, not optional.

Logic:
1. Use VendorMapper to resolve invoice vendor info → vendor_code
2. Compare invoice vendor_code with PO vendor_code
3. Pass if match, Fail if mismatch

Data Sources:
- Invoice data: Dict from API (vendor_tax_code, vendor_name)
- PO data: Dict from API (vendor_code)
- VendorMapper: Maps invoice vendor → vendor_code using DB
"""

from typing import Any, Dict, Optional

from app.core.mapping.vendor_mapper import VendorMapper
from app.core.matching.candidate.filters.base import (
    BaseCandidateFilter,
    FilterPriority,
    FilterResult,
)
from app.utils.logging import get_logger

logger = get_logger(__name__)


class VendorMandatoryFilter(BaseCandidateFilter):
    """
    Vendor Mandatory Filter - Simple and Clear

    Responsibility: Ensure PO vendor matches invoice vendor

    Configuration:
    - min_confidence: Minimum confidence for name matches (default: 70.0)
    - accept_name_matches: Accept fuzzy name matches (default: True)
    - require_tax_code_match: Only accept exact tax code matches (default: False)
    """

    def __init__(
        self,
        vendor_mapper: VendorMapper,
        min_confidence: float = 70.0,
        accept_name_matches: bool = True,
        require_tax_code_match: bool = False,
    ):
        super().__init__(priority=FilterPriority.MANDATORY, enabled=True)

        self.vendor_mapper = vendor_mapper
        self.min_confidence = min_confidence
        self.accept_name_matches = accept_name_matches
        self.require_tax_code_match = require_tax_code_match

        # Simple cache: invoice_id -> vendor_code
        self._invoice_vendor_cache: Dict[str, Optional[str]] = {}

        # Stats
        self._stats = {
            "total_checks": 0,
            "passed": 0,
            "failed": 0,
            "tax_code_matches": 0,
            "name_matches": 0,
            "no_vendor_found": 0,
            "cache_hits": 0,
        }

        logger.info(
            f"VendorMandatoryFilter initialized: "
            f"min_confidence={min_confidence}, "
            f"accept_name_matches={accept_name_matches}, "
            f"require_tax_code_match={require_tax_code_match}"
        )

    @property
    def filter_name(self) -> str:
        return "vendor_mandatory"

    async def apply(
        self,
        invoice_data: Dict[str, Any],
        po_candidate: Dict[str, Any],
        config: Optional[Dict[str, Any]] = None,
    ) -> FilterResult:
        """
        Apply vendor matching logic.

        Args:
            invoice_data: Invoice fields from API:
                - invoice_id: str
                - vendor_tax_code: str (optional)
                - vendor_name: str (optional)

            po_candidate: PO fields from API:
                - po_number: str
                - vendor_code: str

            config: Runtime config overrides:
                - min_confidence: float
                - accept_name_matches: bool
                - require_tax_code_match: bool

        Returns:
            FilterResult with pass/fail
        """
        self._stats["total_checks"] += 1

        try:
            # Extract data
            invoice_id = invoice_data.get("invoice_id")
            po_number = po_candidate.get("po_number")
            po_vendor_code = po_candidate.get("vendor_code")

            # Validation
            if not invoice_id:
                return self._fail(
                    "Missing invoice_id", {"error": "invoice_id_required"}
                )

            if not po_vendor_code:
                return self._fail(
                    "PO has no vendor_code",
                    {"po_number": po_number, "po_vendor_code": None},
                )

            # Apply config overrides
            min_confidence = (
                config.get("min_confidence", self.min_confidence)
                if config
                else self.min_confidence
            )
            accept_name_matches = (
                config.get("accept_name_matches", self.accept_name_matches)
                if config
                else self.accept_name_matches
            )
            require_tax_code_match = (
                config.get("require_tax_code_match", self.require_tax_code_match)
                if config
                else self.require_tax_code_match
            )

            # Get invoice vendor_code (with caching)
            invoice_vendor_code = await self._get_invoice_vendor_code(invoice_data)

            if not invoice_vendor_code:
                # VendorMapper found no match
                self._stats["no_vendor_found"] += 1
                return self._fail(
                    "Cannot determine invoice vendor (no mapping found)",
                    {
                        "invoice_vendor_tax_code": invoice_data.get("vendor_tax_code"),
                        "invoice_vendor_name": invoice_data.get("vendor_name"),
                        "po_vendor_code": po_vendor_code,
                    },
                )

            # Get mapping details for validation
            mapping_result = await self._get_mapping_result(invoice_data)

            # Check match method restrictions
            if require_tax_code_match and mapping_result.match_method != "TAX_CODE":
                return self._fail(
                    f"Vendor found via {mapping_result.match_method}, but tax code match required",
                    {
                        "invoice_vendor_code": invoice_vendor_code,
                        "po_vendor_code": po_vendor_code,
                        "match_method": mapping_result.match_method,
                    },
                )

            # Check confidence for name matches
            if mapping_result.match_method == "NAME_FUZZY":
                if not accept_name_matches:
                    return self._fail(
                        "Name matches not accepted (accept_name_matches=False)",
                        {
                            "invoice_vendor_code": invoice_vendor_code,
                            "po_vendor_code": po_vendor_code,
                            "confidence": mapping_result.confidence_score,
                        },
                    )

                if mapping_result.confidence_score < min_confidence:
                    return self._fail(
                        f"Name match confidence too low ({mapping_result.confidence_score:.1f}% < {min_confidence}%)",
                        {
                            "invoice_vendor_code": invoice_vendor_code,
                            "po_vendor_code": po_vendor_code,
                            "confidence": mapping_result.confidence_score,
                            "min_confidence": min_confidence,
                        },
                    )

            # Finally: Compare vendor codes
            if invoice_vendor_code == po_vendor_code:
                return self._pass(mapping_result)
            else:
                return self._fail_mismatch(
                    invoice_vendor_code, po_vendor_code, mapping_result
                )

        except Exception as e:
            logger.error(f"Error in VendorMandatoryFilter: {e}", exc_info=True)
            return self._fail(
                f"Vendor filter error: {str(e)}",
                {"error": str(e), "error_type": type(e).__name__},
            )

    async def _get_invoice_vendor_code(self, invoice_data: Dict[str, Any]) -> Optional[str]:
        """Get invoice vendor_code (cached)"""
        invoice_id = invoice_data.get("invoice_id")

        if not invoice_id:
            # Không có invoice_id thì không thể cache, chỉ return luôn
            logger.warning("Missing invoice_id in invoice_data — skipping cache")
            return None

        # Check cache
        if invoice_id in self._invoice_vendor_cache:
            self._stats["cache_hits"] += 1
            return self._invoice_vendor_cache[invoice_id]

        # Map vendor
        mapping_result = await self.vendor_mapper.map_invoice_vendor(
            vendor_tax_code=invoice_data.get("vendor_tax_code"),
            vendor_name=invoice_data.get("vendor_name"),
        )

        vendor_code = mapping_result.vendor_code

        # Cache result
        self._invoice_vendor_cache[invoice_id] = vendor_code

        return vendor_code

    async def _get_mapping_result(self, invoice_data: Dict[str, Any]):
        """Get full mapping result for detailed checks"""

        return await self.vendor_mapper.map_invoice_vendor(
            vendor_tax_code=invoice_data.get("vendor_tax_code"),
            vendor_name=invoice_data.get("vendor_name"),
        )

    def _pass(self, mapping_result) -> FilterResult:
        """Create pass result"""
        self._stats["passed"] += 1

        if mapping_result.match_method == "TAX_CODE":
            self._stats["tax_code_matches"] += 1
        elif mapping_result.match_method == "NAME_FUZZY":
            self._stats["name_matches"] += 1

        return FilterResult(
            passed=True,
            reason=f"Vendor match ({mapping_result.match_method}, confidence: {mapping_result.confidence_score:.1f}%)",
            metadata={
                "vendor_code": mapping_result.vendor_code,
                "vendor_name": mapping_result.vendor_name,
                "match_method": mapping_result.match_method,
                "confidence": mapping_result.confidence_score,
            },
        )

    def _fail(self, reason: str, metadata: Dict[str, Any]) -> FilterResult:
        """Create fail result"""
        self._stats["failed"] += 1
        return FilterResult(passed=False, reason=reason, metadata=metadata)

    def _fail_mismatch(
        self, invoice_vendor: str, po_vendor: str, mapping_result
    ) -> FilterResult:
        """Create fail result for vendor mismatch"""
        self._stats["failed"] += 1
        return FilterResult(
            passed=False,
            reason=f"Vendor mismatch: invoice='{invoice_vendor}' vs po='{po_vendor}'",
            metadata={
                "invoice_vendor_code": invoice_vendor,
                "po_vendor_code": po_vendor,
                "match_method": mapping_result.match_method,
                "confidence": mapping_result.confidence_score,
            },
        )

    def clear_cache(self):
        """Clear invoice vendor cache"""
        self._invoice_vendor_cache.clear()
        logger.info("Invoice vendor cache cleared")

    def get_statistics(self) -> Dict[str, Any]:
        """Get filter statistics"""
        total = self._stats["total_checks"]

        return {
            **self._stats,
            "pass_rate": (self._stats["passed"] / total * 100) if total > 0 else 0.0,
            "tax_code_match_rate": (
                (self._stats["tax_code_matches"] / total * 100) if total > 0 else 0.0
            ),
            "name_match_rate": (
                (self._stats["name_matches"] / total * 100) if total > 0 else 0.0
            ),
            "no_vendor_rate": (
                (self._stats["no_vendor_found"] / total * 100) if total > 0 else 0.0
            ),
            "cache_hit_rate": (
                (self._stats["cache_hits"] / total * 100) if total > 0 else 0.0
            ),
            "cache_size": len(self._invoice_vendor_cache),
        }

    def clear_statistics(self):
        """Reset statistics"""
        self._stats = {
            "total_checks": 0,
            "passed": 0,
            "failed": 0,
            "tax_code_matches": 0,
            "name_matches": 0,
            "no_vendor_found": 0,
            "cache_hits": 0,
        }


# Factory function
def create_vendor_mandatory_filter(
    vendor_mapper: VendorMapper,
    config: Optional[Dict[str, Any]] = None,
) -> VendorMandatoryFilter:
    """
    Create vendor mandatory filter with optional configuration.

    Config options:
    - min_confidence: float (default: 70.0)
    - accept_name_matches: bool (default: True)
    - require_tax_code_match: bool (default: False)
    """
    if not config:
        return VendorMandatoryFilter(vendor_mapper)

    return VendorMandatoryFilter(
        vendor_mapper=vendor_mapper,
        min_confidence=config.get("min_confidence", 70.0),
        accept_name_matches=config.get("accept_name_matches", True),
        require_tax_code_match=config.get("require_tax_code_match", False),
    )
