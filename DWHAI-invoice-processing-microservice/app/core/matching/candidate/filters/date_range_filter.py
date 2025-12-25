"""
Date Range Filter - Simple Implementation

Logic:
1. Check if PO date is within acceptable range of invoice date
2. Default: PO date must be BEFORE or EQUAL invoice date (plus tolerance)
3. Optional: Allow tolerance in both directions

Data Sources:
- Invoice data: Dict from API (invoice_date)
- PO data: Dict from API (po_date)
"""

from datetime import datetime, timedelta
from typing import Any, Dict, Optional

from app.core.matching.candidate.filters.base import (
    BaseCandidateFilter,
    FilterPriority,
    FilterResult,
)
from app.utils.logging import get_logger

logger = get_logger(__name__)


class DateRangeFilter(BaseCandidateFilter):
    """
    Date Range Filter - Simple Date Validation
    
    Responsibility: Ensure PO date is within acceptable range of invoice date
    
    Configuration:
    - days_before: Maximum days PO can be before invoice (default: 365)
    - days_after: Maximum days PO can be after invoice (default: 30)
    - strict_mode: If True, PO must be before invoice (default: False)
    """

    def __init__(
        self,
        days_before: int = 365,
        days_after: int = 30,
        strict_mode: bool = False,
        priority: FilterPriority = FilterPriority.MEDIUM,
        enabled: bool = True,
    ):
        super().__init__(priority=priority, enabled=enabled)

        self.days_before = days_before
        self.days_after = days_after if not strict_mode else 0
        self.strict_mode = strict_mode

        # Stats
        self._stats = {
            "total_checks": 0,
            "passed": 0,
            "failed": 0,
            "failed_too_old": 0,
            "failed_too_new": 0,
            "failed_invalid_date": 0,
        }

        logger.info(
            f"DateRangeFilter initialized: "
            f"days_before={days_before}, "
            f"days_after={self.days_after}, "
            f"strict_mode={strict_mode}"
        )

    @property
    def filter_name(self) -> str:
        return "date_range"

    async def apply(
        self,
        invoice_data: Dict[str, Any],
        po_candidate: Dict[str, Any],
        config: Optional[Dict[str, Any]] = None,
    ) -> FilterResult:
        """
        Apply date range validation.

        Args:
            invoice_data: Invoice fields from API:
                - invoice_date: str (ISO format) or datetime

            po_candidate: PO fields from API:
                - po_number: str
                - po_date: str (ISO format) or datetime

            config: Runtime config overrides:
                - days_before: int
                - days_after: int
                - strict_mode: bool

        Returns:
            FilterResult with pass/fail
        """
        self._stats["total_checks"] += 1

        try:
            # Extract data
            po_number: str = po_candidate.get("po_number") or "UNKNOWN"
            invoice_date_raw = invoice_data.get("invoice_date")
            po_date_raw = po_candidate.get("po_date")

            # Parse dates
            invoice_date = self._parse_date(invoice_date_raw)
            po_date = self._parse_date(po_date_raw)

            # Validation
            if not invoice_date:
                return self._fail_invalid(
                    f"Invalid invoice_date: {invoice_date_raw}",
                    {"invoice_date": invoice_date_raw},
                )

            if not po_date:
                return self._fail_invalid(
                    f"Invalid PO date for {po_number}: {po_date_raw}",
                    {"po_number": po_number, "po_date": po_date_raw},
                )

            # Apply config overrides
            days_before = config.get("days_before", self.days_before) if config else self.days_before
            days_after = config.get("days_after", self.days_after) if config else self.days_after
            strict_mode = config.get("strict_mode", self.strict_mode) if config else self.strict_mode

            if strict_mode:
                days_after = 0

            # Calculate date range
            min_date = invoice_date - timedelta(days=days_before)
            max_date = invoice_date + timedelta(days=days_after)

            # Check if PO date is in range
            if po_date < min_date:
                return self._fail_too_old(po_date, invoice_date, days_before, po_number)

            if po_date > max_date:
                return self._fail_too_new(po_date, invoice_date, days_after, po_number)

            # Pass
            return self._pass(po_date, invoice_date, po_number)

        except Exception as e:
            logger.error(f"Error in DateRangeFilter: {e}", exc_info=True)
            return self._fail_invalid(
                f"Date filter error: {str(e)}",
                {"error": str(e), "error_type": type(e).__name__},
            )

    def _parse_date(self, date_value: Any) -> Optional[datetime]:
        """Parse date from string or datetime"""
        if not date_value:
            return None

        if isinstance(date_value, datetime):
            return date_value

        if isinstance(date_value, str):
            try:
                # Try ISO format first: YYYY-MM-DD or YYYY-MM-DDTHH:MM:SS
                if "T" in date_value:
                    return datetime.fromisoformat(date_value.replace("Z", "+00:00"))
                else:
                    return datetime.strptime(date_value, "%Y-%m-%d")
            except ValueError:
                # Try other common formats
                for fmt in ["%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y"]:
                    try:
                        return datetime.strptime(date_value, fmt)
                    except ValueError:
                        continue

        logger.warning(f"Could not parse date: {date_value}")
        return None

    def _pass(self, po_date: datetime, invoice_date: datetime, po_number: str) -> FilterResult:
        """Create pass result"""
        self._stats["passed"] += 1

        days_diff = (invoice_date - po_date).days

        return FilterResult(
            passed=True,
            reason=f"PO date within range (PO: {po_date.date()}, Invoice: {invoice_date.date()}, diff: {days_diff} days)",
            metadata={
                "po_number": po_number,
                "po_date": po_date.isoformat(),
                "invoice_date": invoice_date.isoformat(),
                "days_difference": days_diff,
            },
        )

    def _fail_too_old(
        self, po_date: datetime, invoice_date: datetime, days_before: int, po_number: str
    ) -> FilterResult:
        """PO date is too old"""
        self._stats["failed"] += 1
        self._stats["failed_too_old"] += 1

        days_diff = (invoice_date - po_date).days

        return FilterResult(
            passed=False,
            reason=f"PO date too old: {days_diff} days before invoice (max: {days_before} days)",
            metadata={
                "po_number": po_number,
                "po_date": po_date.isoformat(),
                "invoice_date": invoice_date.isoformat(),
                "days_difference": days_diff,
                "max_days_before": days_before,
            },
        )

    def _fail_too_new(
        self, po_date: datetime, invoice_date: datetime, days_after: int, po_number: str
    ) -> FilterResult:
        """PO date is too new"""
        self._stats["failed"] += 1
        self._stats["failed_too_new"] += 1

        days_diff = (po_date - invoice_date).days

        return FilterResult(
            passed=False,
            reason=f"PO date too new: {days_diff} days after invoice (max: {days_after} days)",
            metadata={
                "po_number": po_number,
                "po_date": po_date.isoformat(),
                "invoice_date": invoice_date.isoformat(),
                "days_difference": days_diff,
                "max_days_after": days_after,
            },
        )

    def _fail_invalid(self, reason: str, metadata: Dict[str, Any]) -> FilterResult:
        """Invalid date data"""
        self._stats["failed"] += 1
        self._stats["failed_invalid_date"] += 1
        return FilterResult(passed=False, reason=reason, metadata=metadata)

    def get_statistics(self) -> Dict[str, Any]:
        """Get filter statistics"""
        total = self._stats["total_checks"]

        return {
            **self._stats,
            "pass_rate": (self._stats["passed"] / total * 100) if total > 0 else 0.0,
            "too_old_rate": (self._stats["failed_too_old"] / total * 100) if total > 0 else 0.0,
            "too_new_rate": (self._stats["failed_too_new"] / total * 100) if total > 0 else 0.0,
            "invalid_date_rate": (self._stats["failed_invalid_date"] / total * 100) if total > 0 else 0.0,
        }

    def clear_statistics(self):
        """Reset statistics"""
        self._stats = {
            "total_checks": 0,
            "passed": 0,
            "failed": 0,
            "failed_too_old": 0,
            "failed_too_new": 0,
            "failed_invalid_date": 0,
        }


# Factory function
def create_date_range_filter(
    config: Optional[Dict[str, Any]] = None,
) -> DateRangeFilter:
    """
    Create date range filter with optional configuration.

    Config options:
    - days_before: int (default: 365)
    - days_after: int (default: 30)
    - strict_mode: bool (default: False)
    - priority: str (default: "MEDIUM")
    - enabled: bool (default: True)
    """
    if not config:
        return DateRangeFilter()

    priority_map = {
        "MANDATORY": FilterPriority.MANDATORY,
        "HIGH": FilterPriority.HIGH,
        "MEDIUM": FilterPriority.MEDIUM,
        "LOW": FilterPriority.LOW,
    }

    priority = priority_map.get(config.get("priority", "MEDIUM"), FilterPriority.MEDIUM)

    return DateRangeFilter(
        days_before=config.get("days_before", 365),
        days_after=config.get("days_after", 30),
        strict_mode=config.get("strict_mode", False),
        priority=priority,
        enabled=config.get("enabled", True),
    )