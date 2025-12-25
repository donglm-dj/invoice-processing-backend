"""
Currency Filter - Simple Implementation

Logic:
1. Compare invoice currency with PO currency
2. Pass if match, Fail if mismatch
3. Optional: Support currency equivalence (e.g., VND = VNĐ)

Data Sources:
- Invoice data: Dict from API (currency)
- PO data: Dict from API (currency)
"""

from typing import Any, Dict, Optional, Set

from app.core.matching.candidate.filters.base import (
    BaseCandidateFilter,
    FilterPriority,
    FilterResult,
)
from app.utils.logging import get_logger

logger = get_logger(__name__)


class CurrencyFilter(BaseCandidateFilter):
    """
    Currency Filter - Simple Currency Matching

    Responsibility: Ensure PO currency matches invoice currency

    Configuration:
    - case_sensitive: Case-sensitive comparison (default: False)
    - allow_equivalents: Use currency equivalence mapping (default: True)
    - custom_equivalents: Custom currency equivalence mapping (default: None)
    """

    # Default currency equivalence mapping
    DEFAULT_EQUIVALENTS = {
        "VND": {"VND", "VNĐ", "DONG"},
        "USD": {"USD", "$", "DOLLAR"},
        "EUR": {"EUR", "€", "EURO"},
        "JPY": {"JPY", "¥", "YEN"},
        "CNY": {"CNY", "RMB", "YUAN"},
    }

    def __init__(
        self,
        case_sensitive: bool = False,
        allow_equivalents: bool = True,
        custom_equivalents: Optional[Dict[str, Set[str]]] = None,
        priority: FilterPriority = FilterPriority.HIGH,
        enabled: bool = True,
    ):
        super().__init__(priority=priority, enabled=enabled)

        self.case_sensitive = case_sensitive
        self.allow_equivalents = allow_equivalents

        # Build currency equivalence map
        self.equivalents = self._build_equivalents_map(custom_equivalents)

        # Stats
        self._stats = {
            "total_checks": 0,
            "passed": 0,
            "failed": 0,
            "exact_matches": 0,
            "equivalent_matches": 0,
            "missing_currency": 0,
        }

        logger.info(
            f"CurrencyFilter initialized: "
            f"case_sensitive={case_sensitive}, "
            f"allow_equivalents={allow_equivalents}, "
            f"equivalents={len(self.equivalents)} groups"
        )

    @property
    def filter_name(self) -> str:
        return "currency"

    def _build_equivalents_map(
        self, custom_equivalents: Optional[Dict[str, Set[str]]]
    ) -> Dict[str, str]:
        """
        Build a normalized currency -> canonical currency map.

        Example:
        {"VND": "VND", "VNĐ": "VND", "DONG": "VND", "USD": "USD", "$": "USD"}
        """
        if not self.allow_equivalents:
            return {}

        equivalents_map = {}

        # Use custom equivalents if provided, otherwise use defaults
        source = custom_equivalents if custom_equivalents else self.DEFAULT_EQUIVALENTS

        for canonical, variants in source.items():
            # Normalize canonical (uppercase)
            canonical_normalized = canonical.upper()

            # Add all variants
            for variant in variants:
                variant_normalized = variant.upper()
                equivalents_map[variant_normalized] = canonical_normalized

        return equivalents_map

    async def apply(
        self,
        invoice_data: Dict[str, Any],
        po_candidate: Dict[str, Any],
        config: Optional[Dict[str, Any]] = None,
    ) -> FilterResult:
        """
        Apply currency matching logic.

        Args:
            invoice_data: Invoice fields from API:
                - currency: str

            po_candidate: PO fields from API:
                - po_number: str
                - currency: str

            config: Runtime config overrides:
                - case_sensitive: bool
                - allow_equivalents: bool

        Returns:
            FilterResult with pass/fail
        """
        self._stats["total_checks"] += 1

        try:
            # Extract data
            po_number: str = po_candidate.get("po_number") or "UNKNOWN"
            invoice_currency = invoice_data.get("currency_code")
            po_currency = po_candidate.get("currency_code")

            # Validation
            if not invoice_currency:
                return self._fail_missing(
                    "Missing invoice currency",
                    {"po_number": po_number, "invoice_currency": None},
                )

            if not po_currency:
                return self._fail_missing(
                    f"Missing PO currency for {po_number}",
                    {"po_number": po_number, "po_currency": None},
                )

            # Apply config overrides
            case_sensitive = (
                config.get("case_sensitive", self.case_sensitive)
                if config
                else self.case_sensitive
            )
            allow_equivalents = (
                config.get("allow_equivalents", self.allow_equivalents)
                if config
                else self.allow_equivalents
            )

            # Normalize currencies
            invoice_currency_str = str(invoice_currency).strip()
            po_currency_str = str(po_currency).strip()

            if not case_sensitive:
                invoice_currency_normalized = invoice_currency_str.upper()
                po_currency_normalized = po_currency_str.upper()
            else:
                invoice_currency_normalized = invoice_currency_str
                po_currency_normalized = po_currency_str

            # Check exact match first
            if invoice_currency_normalized == po_currency_normalized:
                return self._pass_exact(
                    invoice_currency_str, po_currency_str, po_number
                )

            # Check equivalent match (if enabled)
            if allow_equivalents and self.equivalents:
                invoice_canonical = self.equivalents.get(invoice_currency_normalized)
                po_canonical = self.equivalents.get(po_currency_normalized)

                if (
                    invoice_canonical
                    and po_canonical
                    and invoice_canonical == po_canonical
                ):
                    return self._pass_equivalent(
                        invoice_currency_str,
                        po_currency_str,
                        invoice_canonical,
                        po_number,
                    )

            # No match
            return self._fail_mismatch(invoice_currency_str, po_currency_str, po_number)

        except Exception as e:
            logger.error(f"Error in CurrencyFilter: {e}", exc_info=True)
            return self._fail_missing(
                f"Currency filter error: {str(e)}",
                {"error": str(e), "error_type": type(e).__name__},
            )

    def _pass_exact(
        self, invoice_currency: str, po_currency: str, po_number: str
    ) -> FilterResult:
        """Create pass result for exact match"""
        self._stats["passed"] += 1
        self._stats["exact_matches"] += 1

        return FilterResult(
            passed=True,
            reason=f"Currency match: '{invoice_currency}'",
            metadata={
                "po_number": po_number,
                "invoice_currency": invoice_currency,
                "po_currency": po_currency,
                "match_type": "exact",
            },
        )

    def _pass_equivalent(
        self,
        invoice_currency: str,
        po_currency: str,
        canonical: str,
        po_number: str,
    ) -> FilterResult:
        """Create pass result for equivalent match"""
        self._stats["passed"] += 1
        self._stats["equivalent_matches"] += 1

        return FilterResult(
            passed=True,
            reason=f"Currency equivalent match: '{invoice_currency}' ≈ '{po_currency}' (both → {canonical})",
            metadata={
                "po_number": po_number,
                "invoice_currency": invoice_currency,
                "po_currency": po_currency,
                "canonical_currency": canonical,
                "match_type": "equivalent",
            },
        )

    def _fail_mismatch(
        self, invoice_currency: str, po_currency: str, po_number: str
    ) -> FilterResult:
        """Create fail result for currency mismatch"""
        self._stats["failed"] += 1

        return FilterResult(
            passed=False,
            reason=f"Currency mismatch: invoice='{invoice_currency}' vs po='{po_currency}'",
            metadata={
                "po_number": po_number,
                "invoice_currency": invoice_currency,
                "po_currency": po_currency,
            },
        )

    def _fail_missing(self, reason: str, metadata: Dict[str, Any]) -> FilterResult:
        """Create fail result for missing data"""
        self._stats["failed"] += 1
        self._stats["missing_currency"] += 1
        return FilterResult(passed=False, reason=reason, metadata=metadata)

    def get_statistics(self) -> Dict[str, Any]:
        """Get filter statistics"""
        total = self._stats["total_checks"]

        return {
            **self._stats,
            "pass_rate": (self._stats["passed"] / total * 100) if total > 0 else 0.0,
            "exact_match_rate": (
                (self._stats["exact_matches"] / total * 100) if total > 0 else 0.0
            ),
            "equivalent_match_rate": (
                (self._stats["equivalent_matches"] / total * 100) if total > 0 else 0.0
            ),
            "missing_currency_rate": (
                (self._stats["missing_currency"] / total * 100) if total > 0 else 0.0
            ),
        }

    def clear_statistics(self):
        """Reset statistics"""
        self._stats = {
            "total_checks": 0,
            "passed": 0,
            "failed": 0,
            "exact_matches": 0,
            "equivalent_matches": 0,
            "missing_currency": 0,
        }


# Factory function
def create_currency_filter(
    config: Optional[Dict[str, Any]] = None,
) -> CurrencyFilter:
    """
    Create currency filter with optional configuration.

    Config options:
    - case_sensitive: bool (default: False)
    - allow_equivalents: bool (default: True)
    - custom_equivalents: Dict[str, Set[str]] (default: None)
    - priority: str (default: "HIGH")
    - enabled: bool (default: True)
    """
    if not config:
        return CurrencyFilter()

    priority_map = {
        "MANDATORY": FilterPriority.MANDATORY,
        "HIGH": FilterPriority.HIGH,
        "MEDIUM": FilterPriority.MEDIUM,
        "LOW": FilterPriority.LOW,
    }

    priority = priority_map.get(config.get("priority", "HIGH"), FilterPriority.HIGH)

    # Parse custom equivalents if provided
    custom_equivalents = None
    if "custom_equivalents" in config and config["custom_equivalents"]:
        custom_equivalents = {
            k: set(v) for k, v in config["custom_equivalents"].items()
        }

    return CurrencyFilter(
        case_sensitive=config.get("case_sensitive", False),
        allow_equivalents=config.get("allow_equivalents", True),
        custom_equivalents=custom_equivalents,
        priority=priority,
        enabled=config.get("enabled", True),
    )
