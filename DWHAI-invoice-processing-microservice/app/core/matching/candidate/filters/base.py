from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import Any, Dict, List, Optional


class FilterPriority(Enum):
    """Priority levels for filters"""

    MANDATORY = 0  # Must pass (e.g., vendor)
    HIGH = 1  # Should pass (e.g., company, currency)
    MEDIUM = 2  # Nice to have (e.g., date range)
    LOW = 3  # Optional (e.g., amount proximity)


@dataclass
class FilterResult:
    """Result of applying a filter"""

    passed: bool
    reason: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None

    @property
    def is_success(self) -> bool:
        return self.passed

    @property
    def is_failure(self) -> bool:
        return not self.passed


class BaseCandidateFilter(ABC):
    """
    Abstract base class for PO candidate filters.

    Each filter is responsible for one specific criterion
    (vendor, company, currency, date range, etc.)
    """

    def __init__(
        self, priority: FilterPriority = FilterPriority.MEDIUM, enabled: bool = True
    ):
        self.priority = priority
        self.enabled = enabled

    @property
    @abstractmethod
    def filter_name(self) -> str:
        """Unique name of the filter"""
        pass

    @abstractmethod
    async def apply(
        self,
        invoice_data: Dict[str, Any],
        po_candidate: Dict[str, Any],
        config: Optional[Dict[str, Any]] = None,
    ) -> FilterResult:
        """
        Apply filter logic to determine if PO candidate is valid.

        Args:
            invoice_data: Invoice header information
            po_candidate: PO header information to evaluate
            config: Optional configuration for the filter

        Returns:
            FilterResult indicating pass/fail and reason
        """
        pass

    @property
    def is_mandatory(self) -> bool:
        """Check if this is a mandatory filter"""
        return self.priority == FilterPriority.MANDATORY

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}(priority={self.priority.name}, enabled={self.enabled})"


class CompositeFilter(BaseCandidateFilter):
    """
    Composite filter that combines multiple filters with AND/OR logic.
    """

    def __init__(
        self,
        filters: List[BaseCandidateFilter],
        logic: str = "AND",  # "AND" or "OR"
        priority: FilterPriority = FilterPriority.MEDIUM,
        enabled: bool = True,
    ):
        super().__init__(priority=priority, enabled=enabled)
        self.filters = filters
        self.logic = logic.upper()

        if self.logic not in ["AND", "OR"]:
            raise ValueError(f"Invalid logic: {logic}. Must be 'AND' or 'OR'")

    @property
    def filter_name(self) -> str:
        filter_names = [f.filter_name for f in self.filters]
        return f"Composite_{self.logic}({','.join(filter_names)})"

    async def apply(
        self,
        invoice_data: Dict[str, Any],
        po_candidate: Dict[str, Any],
        config: Optional[Dict[str, Any]] = None,
    ) -> FilterResult:
        """Apply all filters with specified logic"""
        results = []
        failed_reasons = []

        for filter_obj in self.filters:
            if not filter_obj.enabled:
                continue

            result = await filter_obj.apply(invoice_data, po_candidate, config)
            results.append(result)

            if not result.passed:
                failed_reasons.append(f"{filter_obj.filter_name}: {result.reason}")

        if not results:
            return FilterResult(passed=True, reason="No enabled filters")

        # Apply logic
        if self.logic == "AND":
            passed = all(r.passed for r in results)
            reason = " AND ".join(failed_reasons) if not passed else None
        else:  # OR
            passed = any(r.passed for r in results)
            reason = " OR ".join(failed_reasons) if not passed else None

        return FilterResult(
            passed=passed, reason=reason, metadata={"individual_results": results}
        )
