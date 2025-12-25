"""
Amount Filter - Simple Implementation

Logic:
1. Compare invoice total amount with PO remaining amount
2. Pass if invoice amount is within acceptable range of PO remaining
3. Support both absolute and percentage tolerance

Data Sources:
- Invoice data: Dict from API (total_amount)
- PO data: Dict from API (total_amount, remaining_amount)
"""

from typing import Any, Dict, Optional

from app.core.matching.candidate.filters.base import (
    BaseCandidateFilter,
    FilterPriority,
    FilterResult,
)
from app.utils.logging import get_logger

logger = get_logger(__name__)


class AmountFilter(BaseCandidateFilter):
    """
    Amount Filter - Simple Amount Range Validation
    
    Responsibility: Ensure invoice amount is within acceptable range of PO remaining
    
    Configuration:
    - tolerance_percentage: Percentage tolerance (default: 10.0)
    - tolerance_absolute: Absolute tolerance amount (default: None)
    - allow_over_po: Allow invoice > PO remaining (default: False)
    - use_remaining_amount: Use PO remaining_amount instead of total_amount (default: True)
    """

    def __init__(
        self,
        tolerance_percentage: float = 10.0,
        tolerance_absolute: Optional[float] = None,
        allow_over_po: bool = False,
        use_remaining_amount: bool = True,
        priority: FilterPriority = FilterPriority.MEDIUM,
        enabled: bool = True,
    ):
        super().__init__(priority=priority, enabled=enabled)

        self.tolerance_percentage = tolerance_percentage
        self.tolerance_absolute = tolerance_absolute
        self.allow_over_po = allow_over_po
        self.use_remaining_amount = use_remaining_amount

        # Stats
        self._stats = {
            "total_checks": 0,
            "passed": 0,
            "failed": 0,
            "failed_too_high": 0,
            "failed_too_low": 0,
            "failed_invalid_amount": 0,
            "within_percentage": 0,
            "within_absolute": 0,
        }

        logger.info(
            f"AmountFilter initialized: "
            f"tolerance_percentage={tolerance_percentage}%, "
            f"tolerance_absolute={tolerance_absolute}, "
            f"allow_over_po={allow_over_po}, "
            f"use_remaining_amount={use_remaining_amount}"
        )

    @property
    def filter_name(self) -> str:
        return "amount"

    async def apply(
        self,
        invoice_data: Dict[str, Any],
        po_candidate: Dict[str, Any],
        config: Optional[Dict[str, Any]] = None,
    ) -> FilterResult:
        """
        Apply amount range validation.

        Args:
            invoice_data: Invoice fields from API:
                - total_amount: float

            po_candidate: PO fields from API:
                - po_number: str
                - total_amount: float
                - remaining_amount: float (optional)

            config: Runtime config overrides:
                - tolerance_percentage: float
                - tolerance_absolute: float
                - allow_over_po: bool
                - use_remaining_amount: bool

        Returns:
            FilterResult with pass/fail
        """
        self._stats["total_checks"] += 1

        try:
            # Extract data
            po_number: str = po_candidate.get("po_number") or "UNKNOWN"
            invoice_amount_raw = invoice_data.get("total_amount")
            po_total_raw = po_candidate.get("total_amount")
            po_remaining_raw = po_candidate.get("remaining_amount")

            # Parse amounts
            invoice_amount = self._parse_amount(invoice_amount_raw)
            po_total = self._parse_amount(po_total_raw)
            po_remaining = self._parse_amount(po_remaining_raw)

            # Validation
            if invoice_amount is None:
                return self._fail_invalid(
                    f"Invalid invoice amount: {invoice_amount_raw}",
                    {"invoice_amount": invoice_amount_raw},
                )

            if po_total is None:
                return self._fail_invalid(
                    f"Invalid PO total amount for {po_number}: {po_total_raw}",
                    {"po_number": po_number, "po_total": po_total_raw},
                )

            # Apply config overrides
            tolerance_percentage = (
                config.get("tolerance_percentage", self.tolerance_percentage) if config else self.tolerance_percentage
            )
            tolerance_absolute = (
                config.get("tolerance_absolute", self.tolerance_absolute) if config else self.tolerance_absolute
            )
            allow_over_po = (
                config.get("allow_over_po", self.allow_over_po) if config else self.allow_over_po
            )
            use_remaining_amount = (
                config.get("use_remaining_amount", self.use_remaining_amount) if config else self.use_remaining_amount
            )

            # Determine reference amount (remaining or total)
            if use_remaining_amount and po_remaining is not None:
                reference_amount = po_remaining
                reference_type = "remaining"
            else:
                reference_amount = po_total
                reference_type = "total"

            # Calculate tolerance range
            min_amount, max_amount = self._calculate_tolerance_range(
                reference_amount,
                tolerance_percentage,
                tolerance_absolute,
                allow_over_po,
            )

            # Check if invoice amount is in range
            if invoice_amount < min_amount:
                return self._fail_too_low(
                    invoice_amount,
                    reference_amount,
                    min_amount,
                    reference_type,
                    po_number,
                )

            if invoice_amount > max_amount:
                return self._fail_too_high(
                    invoice_amount,
                    reference_amount,
                    max_amount,
                    reference_type,
                    po_number,
                )

            # Pass
            return self._pass(
                invoice_amount,
                reference_amount,
                min_amount,
                max_amount,
                reference_type,
                po_number,
            )

        except Exception as e:
            logger.error(f"Error in AmountFilter: {e}", exc_info=True)
            return self._fail_invalid(
                f"Amount filter error: {str(e)}",
                {"error": str(e), "error_type": type(e).__name__},
            )

    def _parse_amount(self, amount_value: Any) -> Optional[float]:
        """Parse amount from various formats"""
        if amount_value is None:
            return None

        try:
            # Handle numeric types
            if isinstance(amount_value, (int, float)):
                return float(amount_value)

            # Handle string
            if isinstance(amount_value, str):
                # Remove common formatting (commas, currency symbols)
                cleaned = amount_value.strip().replace(",", "").replace("$", "").replace("€", "").replace("¥", "")
                return float(cleaned)

            return None

        except (ValueError, TypeError):
            logger.warning(f"Could not parse amount: {amount_value}")
            return None

    def _calculate_tolerance_range(
        self,
        reference_amount: float,
        tolerance_percentage: float,
        tolerance_absolute: Optional[float],
        allow_over_po: bool,
    ) -> tuple[float, float]:
        """
        Calculate min and max allowed amounts.
        
        Logic:
        1. If tolerance_absolute is set, use it
        2. Otherwise, use tolerance_percentage
        3. If allow_over_po=False, max is limited to reference_amount
        """
        if tolerance_absolute is not None:
            # Use absolute tolerance
            tolerance = tolerance_absolute
        else:
            # Use percentage tolerance
            tolerance = reference_amount * (tolerance_percentage / 100.0)

        # Calculate range
        min_amount = max(0, reference_amount - tolerance)

        if allow_over_po:
            max_amount = reference_amount + tolerance
        else:
            # Don't allow invoice to exceed PO amount
            max_amount = reference_amount

        return min_amount, max_amount

    def _pass(
        self,
        invoice_amount: float,
        reference_amount: float,
        min_amount: float,
        max_amount: float,
        reference_type: str,
        po_number: str,
    ) -> FilterResult:
        """Create pass result"""
        self._stats["passed"] += 1

        # Check which tolerance was used
        if self.tolerance_absolute is not None:
            self._stats["within_absolute"] += 1
            tolerance_info = f"absolute ±{self.tolerance_absolute}"
        else:
            self._stats["within_percentage"] += 1
            tolerance_info = f"{self.tolerance_percentage}%"

        diff_amount = invoice_amount - reference_amount
        diff_percentage = (diff_amount / reference_amount * 100) if reference_amount > 0 else 0

        return FilterResult(
            passed=True,
            reason=f"Amount within range ({tolerance_info}, {reference_type}: {reference_amount:,.2f})",
            metadata={
                "po_number": po_number,
                "invoice_amount": invoice_amount,
                "reference_amount": reference_amount,
                "reference_type": reference_type,
                "min_amount": min_amount,
                "max_amount": max_amount,
                "difference_amount": diff_amount,
                "difference_percentage": diff_percentage,
            },
        )

    def _fail_too_low(
        self,
        invoice_amount: float,
        reference_amount: float,
        min_amount: float,
        reference_type: str,
        po_number: str,
    ) -> FilterResult:
        """Invoice amount too low"""
        self._stats["failed"] += 1
        self._stats["failed_too_low"] += 1

        diff_amount = min_amount - invoice_amount
        diff_percentage = (diff_amount / reference_amount * 100) if reference_amount > 0 else 0

        return FilterResult(
            passed=False,
            reason=f"Amount too low: {invoice_amount:,.2f} < min {min_amount:,.2f} ({reference_type}: {reference_amount:,.2f})",
            metadata={
                "po_number": po_number,
                "invoice_amount": invoice_amount,
                "reference_amount": reference_amount,
                "reference_type": reference_type,
                "min_amount": min_amount,
                "shortfall_amount": diff_amount,
                "shortfall_percentage": diff_percentage,
            },
        )

    def _fail_too_high(
        self,
        invoice_amount: float,
        reference_amount: float,
        max_amount: float,
        reference_type: str,
        po_number: str,
    ) -> FilterResult:
        """Invoice amount too high"""
        self._stats["failed"] += 1
        self._stats["failed_too_high"] += 1

        diff_amount = invoice_amount - max_amount
        diff_percentage = (diff_amount / reference_amount * 100) if reference_amount > 0 else 0

        return FilterResult(
            passed=False,
            reason=f"Amount too high: {invoice_amount:,.2f} > max {max_amount:,.2f} ({reference_type}: {reference_amount:,.2f})",
            metadata={
                "po_number": po_number,
                "invoice_amount": invoice_amount,
                "reference_amount": reference_amount,
                "reference_type": reference_type,
                "max_amount": max_amount,
                "excess_amount": diff_amount,
                "excess_percentage": diff_percentage,
            },
        )

    def _fail_invalid(self, reason: str, metadata: Dict[str, Any]) -> FilterResult:
        """Invalid amount data"""
        self._stats["failed"] += 1
        self._stats["failed_invalid_amount"] += 1
        return FilterResult(passed=False, reason=reason, metadata=metadata)

    def get_statistics(self) -> Dict[str, Any]:
        """Get filter statistics"""
        total = self._stats["total_checks"]

        return {
            **self._stats,
            "pass_rate": (self._stats["passed"] / total * 100) if total > 0 else 0.0,
            "too_high_rate": (self._stats["failed_too_high"] / total * 100) if total > 0 else 0.0,
            "too_low_rate": (self._stats["failed_too_low"] / total * 100) if total > 0 else 0.0,
            "invalid_amount_rate": (self._stats["failed_invalid_amount"] / total * 100) if total > 0 else 0.0,
        }

    def clear_statistics(self):
        """Reset statistics"""
        self._stats = {
            "total_checks": 0,
            "passed": 0,
            "failed": 0,
            "failed_too_high": 0,
            "failed_too_low": 0,
            "failed_invalid_amount": 0,
            "within_percentage": 0,
            "within_absolute": 0,
        }


# Factory function
def create_amount_filter(
    config: Optional[Dict[str, Any]] = None,
) -> AmountFilter:
    """
    Create amount filter with optional configuration.

    Config options:
    - tolerance_percentage: float (default: 10.0)
    - tolerance_absolute: float (default: None)
    - allow_over_po: bool (default: False)
    - use_remaining_amount: bool (default: True)
    - priority: str (default: "MEDIUM")
    - enabled: bool (default: True)
    """
    if not config:
        return AmountFilter()

    priority_map = {
        "MANDATORY": FilterPriority.MANDATORY,
        "HIGH": FilterPriority.HIGH,
        "MEDIUM": FilterPriority.MEDIUM,
        "LOW": FilterPriority.LOW,
    }

    priority = priority_map.get(config.get("priority", "MEDIUM"), FilterPriority.MEDIUM)

    return AmountFilter(
        tolerance_percentage=config.get("tolerance_percentage", 10.0),
        tolerance_absolute=config.get("tolerance_absolute"),
        allow_over_po=config.get("allow_over_po", False),
        use_remaining_amount=config.get("use_remaining_amount", True),
        priority=priority,
        enabled=config.get("enabled", True),
    )