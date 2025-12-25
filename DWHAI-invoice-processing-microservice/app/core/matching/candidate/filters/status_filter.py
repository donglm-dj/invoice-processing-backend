"""
Status Filter - Simple Implementation

Logic:
1. Check if PO status is in allowed statuses list
2. Pass if status is allowed, Fail if not allowed
3. Optional: Check if PO is fully matched/closed

Data Sources:
- PO data: Dict from API (status, is_closed, is_fully_matched)
"""

from typing import Any, Dict, List, Optional, Set

from app.core.matching.candidate.filters.base import (
    BaseCandidateFilter,
    FilterPriority,
    FilterResult,
)
from app.utils.logging import get_logger

logger = get_logger(__name__)


class StatusFilter(BaseCandidateFilter):
    """
    Status Filter - PO Status Validation
    
    Responsibility: Ensure PO status is valid for matching
    
    Configuration:
    - allowed_statuses: List of allowed PO statuses (default: ["OPEN", "APPROVED"])
    - exclude_closed: Exclude closed POs (default: True)
    - exclude_fully_matched: Exclude fully matched POs (default: True)
    - case_sensitive: Case-sensitive status comparison (default: False)
    """

    # Default allowed statuses
    DEFAULT_ALLOWED_STATUSES = {"OPEN", "APPROVED", "ACTIVE"}

    def __init__(
        self,
        allowed_statuses: Optional[List[str]] = None,
        exclude_closed: bool = True,
        exclude_fully_matched: bool = True,
        case_sensitive: bool = False,
        priority: FilterPriority = FilterPriority.HIGH,
        enabled: bool = True,
    ):
        super().__init__(priority=priority, enabled=enabled)

        self.exclude_closed = exclude_closed
        self.exclude_fully_matched = exclude_fully_matched
        self.case_sensitive = case_sensitive

        # Build allowed statuses set
        self.allowed_statuses = self._build_allowed_statuses(allowed_statuses)

        # Stats
        self._stats = {
            "total_checks": 0,
            "passed": 0,
            "failed": 0,
            "failed_status": 0,
            "failed_closed": 0,
            "failed_fully_matched": 0,
            "failed_missing_status": 0,
        }

        logger.info(
            f"StatusFilter initialized: "
            f"allowed_statuses={self.allowed_statuses}, "
            f"exclude_closed={exclude_closed}, "
            f"exclude_fully_matched={exclude_fully_matched}"
        )

    @property
    def filter_name(self) -> str:
        return "status"

    def _build_allowed_statuses(self, allowed_statuses: Optional[List[str]]) -> Set[str]:
        """Build normalized set of allowed statuses"""
        if allowed_statuses is None:
            statuses = self.DEFAULT_ALLOWED_STATUSES
        else:
            statuses = set(allowed_statuses)

        # Normalize to uppercase if not case-sensitive
        if not self.case_sensitive:
            statuses = {s.upper() for s in statuses}

        return statuses

    async def apply(
        self,
        invoice_data: Dict[str, Any],
        po_candidate: Dict[str, Any],
        config: Optional[Dict[str, Any]] = None,
    ) -> FilterResult:
        """
        Apply status validation logic.

        Args:
            invoice_data: Invoice fields from API (not used in this filter)

            po_candidate: PO fields from API:
                - po_number: str
                - status: str
                - is_closed: bool (optional)
                - is_fully_matched: bool (optional)

            config: Runtime config overrides:
                - allowed_statuses: List[str]
                - exclude_closed: bool
                - exclude_fully_matched: bool
                - case_sensitive: bool

        Returns:
            FilterResult with pass/fail
        """
        self._stats["total_checks"] += 1

        try:
            # Extract data
            po_number: str = po_candidate.get("po_number") or "UNKNOWN"
            po_status = po_candidate.get("status")
            is_closed = po_candidate.get("is_closed", False)
            is_fully_matched = po_candidate.get("is_fully_matched", False)

            # Validation
            if not po_status:
                return self._fail_missing(
                    f"Missing PO status for {po_number}",
                    {"po_number": po_number},
                )

            # Apply config overrides
            if config:
                allowed_statuses = self._build_allowed_statuses(config.get("allowed_statuses"))
                exclude_closed = config.get("exclude_closed", self.exclude_closed)
                exclude_fully_matched = config.get("exclude_fully_matched", self.exclude_fully_matched)
                case_sensitive = config.get("case_sensitive", self.case_sensitive)
            else:
                allowed_statuses = self.allowed_statuses
                exclude_closed = self.exclude_closed
                exclude_fully_matched = self.exclude_fully_matched
                case_sensitive = self.case_sensitive

            # Normalize status for comparison
            po_status_str = str(po_status).strip()
            if not case_sensitive:
                po_status_normalized = po_status_str.upper()
            else:
                po_status_normalized = po_status_str

            # Check 1: Status is in allowed list
            if po_status_normalized not in allowed_statuses:
                return self._fail_status(
                    po_status_str,
                    allowed_statuses,
                    po_number,
                )

            # Check 2: Not closed (if exclude_closed=True)
            if exclude_closed and is_closed:
                return self._fail_closed(po_status_str, po_number)

            # Check 3: Not fully matched (if exclude_fully_matched=True)
            if exclude_fully_matched and is_fully_matched:
                return self._fail_fully_matched(po_status_str, po_number)

            # Pass
            return self._pass(po_status_str, po_number)

        except Exception as e:
            logger.error(f"Error in StatusFilter: {e}", exc_info=True)
            return self._fail_missing(
                f"Status filter error: {str(e)}",
                {"error": str(e), "error_type": type(e).__name__},
            )

    def _pass(self, po_status: str, po_number: str) -> FilterResult:
        """Create pass result"""
        self._stats["passed"] += 1

        return FilterResult(
            passed=True,
            reason=f"PO status valid: '{po_status}'",
            metadata={
                "po_number": po_number,
                "po_status": po_status,
            },
        )

    def _fail_status(
        self, po_status: str, allowed_statuses: Set[str], po_number: str
    ) -> FilterResult:
        """PO status not allowed"""
        self._stats["failed"] += 1
        self._stats["failed_status"] += 1

        return FilterResult(
            passed=False,
            reason=f"PO status not allowed: '{po_status}' (allowed: {allowed_statuses})",
            metadata={
                "po_number": po_number,
                "po_status": po_status,
                "allowed_statuses": list(allowed_statuses),
            },
        )

    def _fail_closed(self, po_status: str, po_number: str) -> FilterResult:
        """PO is closed"""
        self._stats["failed"] += 1
        self._stats["failed_closed"] += 1

        return FilterResult(
            passed=False,
            reason=f"PO is closed (status: '{po_status}')",
            metadata={
                "po_number": po_number,
                "po_status": po_status,
                "is_closed": True,
            },
        )

    def _fail_fully_matched(self, po_status: str, po_number: str) -> FilterResult:
        """PO is fully matched"""
        self._stats["failed"] += 1
        self._stats["failed_fully_matched"] += 1

        return FilterResult(
            passed=False,
            reason=f"PO is fully matched (status: '{po_status}')",
            metadata={
                "po_number": po_number,
                "po_status": po_status,
                "is_fully_matched": True,
            },
        )

    def _fail_missing(self, reason: str, metadata: Dict[str, Any]) -> FilterResult:
        """Missing status data"""
        self._stats["failed"] += 1
        self._stats["failed_missing_status"] += 1
        return FilterResult(passed=False, reason=reason, metadata=metadata)

    def get_statistics(self) -> Dict[str, Any]:
        """Get filter statistics"""
        total = self._stats["total_checks"]

        return {
            **self._stats,
            "pass_rate": (self._stats["passed"] / total * 100) if total > 0 else 0.0,
            "failed_status_rate": (self._stats["failed_status"] / total * 100) if total > 0 else 0.0,
            "failed_closed_rate": (self._stats["failed_closed"] / total * 100) if total > 0 else 0.0,
            "failed_fully_matched_rate": (self._stats["failed_fully_matched"] / total * 100) if total > 0 else 0.0,
            "missing_status_rate": (self._stats["failed_missing_status"] / total * 100) if total > 0 else 0.0,
        }

    def clear_statistics(self):
        """Reset statistics"""
        self._stats = {
            "total_checks": 0,
            "passed": 0,
            "failed": 0,
            "failed_status": 0,
            "failed_closed": 0,
            "failed_fully_matched": 0,
            "failed_missing_status": 0,
        }


# Factory function
def create_status_filter(
    config: Optional[Dict[str, Any]] = None,
) -> StatusFilter:
    """
    Create status filter with optional configuration.

    Config options:
    - allowed_statuses: List[str] (default: ["OPEN", "APPROVED", "ACTIVE"])
    - exclude_closed: bool (default: True)
    - exclude_fully_matched: bool (default: True)
    - case_sensitive: bool (default: False)
    - priority: str (default: "HIGH")
    - enabled: bool (default: True)
    """
    if not config:
        return StatusFilter()

    priority_map = {
        "MANDATORY": FilterPriority.MANDATORY,
        "HIGH": FilterPriority.HIGH,
        "MEDIUM": FilterPriority.MEDIUM,
        "LOW": FilterPriority.LOW,
    }

    priority = priority_map.get(config.get("priority", "HIGH"), FilterPriority.HIGH)

    return StatusFilter(
        allowed_statuses=config.get("allowed_statuses"),
        exclude_closed=config.get("exclude_closed", True),
        exclude_fully_matched=config.get("exclude_fully_matched", True),
        case_sensitive=config.get("case_sensitive", False),
        priority=priority,
        enabled=config.get("enabled", True),
    )