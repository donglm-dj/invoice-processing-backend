"""
Company Filter - Simple Implementation

Logic:
1. Compare invoice company_code with PO company_code
2. Pass if match, Fail if mismatch
3. Optional: Support multiple company codes per PO

Data Sources:
- Invoice data: Dict from API (company_code)
- PO data: Dict from API (company_code or company_codes list)
"""

from typing import Any, Dict, List, Optional

from app.core.matching.candidate.filters.base import (
    BaseCandidateFilter,
    FilterPriority,
    FilterResult,
)
from app.utils.logging import get_logger

logger = get_logger(__name__)


class CompanyFilter(BaseCandidateFilter):
    """
    Company Filter - Simple Company Code Matching
    
    Responsibility: Ensure PO company matches invoice company
    
    Configuration:
    - case_sensitive: Case-sensitive comparison (default: False)
    - allow_wildcard: Allow '*' as wildcard to match any company (default: False)
    """

    def __init__(
        self,
        case_sensitive: bool = False,
        allow_wildcard: bool = False,
        priority: FilterPriority = FilterPriority.HIGH,
        enabled: bool = True,
    ):
        super().__init__(priority=priority, enabled=enabled)

        self.case_sensitive = case_sensitive
        self.allow_wildcard = allow_wildcard

        # Stats
        self._stats = {
            "total_checks": 0,
            "passed": 0,
            "failed": 0,
            "exact_matches": 0,
            "wildcard_matches": 0,
            "missing_company": 0,
        }

        logger.info(
            f"CompanyFilter initialized: "
            f"case_sensitive={case_sensitive}, "
            f"allow_wildcard={allow_wildcard}"
        )

    @property
    def filter_name(self) -> str:
        return "company"

    async def apply(
        self,
        invoice_data: Dict[str, Any],
        po_candidate: Dict[str, Any],
        config: Optional[Dict[str, Any]] = None,
    ) -> FilterResult:
        """
        Apply company matching logic.

        Args:
            invoice_data: Invoice fields from API:
                - company_code: str

            po_candidate: PO fields from API:
                - po_number: str
                - company_code: str (single company)
                OR
                - company_codes: List[str] (multiple companies)

            config: Runtime config overrides:
                - case_sensitive: bool
                - allow_wildcard: bool

        Returns:
            FilterResult with pass/fail
        """
        self._stats["total_checks"] += 1

        try:
            # Extract data
            po_number: str = po_candidate.get("po_number") or "UNKNOWN"
            invoice_company = invoice_data.get("company_code")

            # Get PO company codes (support both single and multiple)
            po_companies = self._extract_po_companies(po_candidate)

            # Validation
            if not invoice_company:
                return self._fail_missing(
                    "Missing invoice company_code",
                    {"po_number": po_number, "invoice_company": None},
                )

            if not po_companies:
                return self._fail_missing(
                    f"Missing PO company_code for {po_number}",
                    {"po_number": po_number, "po_companies": None},
                )

            # Apply config overrides
            case_sensitive = (
                config.get("case_sensitive", self.case_sensitive) if config else self.case_sensitive
            )
            allow_wildcard = (
                config.get("allow_wildcard", self.allow_wildcard) if config else self.allow_wildcard
            )

            # Check wildcard
            if allow_wildcard and "*" in po_companies:
                return self._pass_wildcard(invoice_company, po_number)

            # Normalize for comparison
            invoice_company_normalized = (
                invoice_company if case_sensitive else invoice_company.upper()
            )
            po_companies_normalized = [
                c if case_sensitive else c.upper() for c in po_companies
            ]

            # Check match
            if invoice_company_normalized in po_companies_normalized:
                return self._pass_exact(invoice_company, po_companies, po_number)
            else:
                return self._fail_mismatch(invoice_company, po_companies, po_number)

        except Exception as e:
            logger.error(f"Error in CompanyFilter: {e}", exc_info=True)
            return self._fail_missing(
                f"Company filter error: {str(e)}",
                {"error": str(e), "error_type": type(e).__name__},
            )

    def _extract_po_companies(self, po_candidate: Dict[str, Any]) -> List[str]:
        """Extract company codes from PO (support single or multiple)"""
        # Try company_codes (list) first
        companies = po_candidate.get("company_codes")
        if companies and isinstance(companies, list):
            return [str(c).strip() for c in companies if c]

        # Try company_code (single string)
        company = po_candidate.get("company_code")
        if company:
            return [str(company).strip()]

        return []

    def _pass_exact(
        self, invoice_company: str, po_companies: List[str], po_number: str
    ) -> FilterResult:
        """Create pass result for exact match"""
        self._stats["passed"] += 1
        self._stats["exact_matches"] += 1

        return FilterResult(
            passed=True,
            reason=f"Company match: '{invoice_company}'",
            metadata={
                "po_number": po_number,
                "invoice_company": invoice_company,
                "po_companies": po_companies,
                "match_type": "exact",
            },
        )

    def _pass_wildcard(self, invoice_company: str, po_number: str) -> FilterResult:
        """Create pass result for wildcard match"""
        self._stats["passed"] += 1
        self._stats["wildcard_matches"] += 1

        return FilterResult(
            passed=True,
            reason=f"Company match: wildcard accepted (invoice: '{invoice_company}')",
            metadata={
                "po_number": po_number,
                "invoice_company": invoice_company,
                "match_type": "wildcard",
            },
        )

    def _fail_mismatch(
        self, invoice_company: str, po_companies: List[str], po_number: str
    ) -> FilterResult:
        """Create fail result for company mismatch"""
        self._stats["failed"] += 1

        return FilterResult(
            passed=False,
            reason=f"Company mismatch: invoice='{invoice_company}' not in PO companies={po_companies}",
            metadata={
                "po_number": po_number,
                "invoice_company": invoice_company,
                "po_companies": po_companies,
            },
        )

    def _fail_missing(self, reason: str, metadata: Dict[str, Any]) -> FilterResult:
        """Create fail result for missing data"""
        self._stats["failed"] += 1
        self._stats["missing_company"] += 1
        return FilterResult(passed=False, reason=reason, metadata=metadata)

    def get_statistics(self) -> Dict[str, Any]:
        """Get filter statistics"""
        total = self._stats["total_checks"]

        return {
            **self._stats,
            "pass_rate": (self._stats["passed"] / total * 100) if total > 0 else 0.0,
            "exact_match_rate": (self._stats["exact_matches"] / total * 100) if total > 0 else 0.0,
            "wildcard_match_rate": (self._stats["wildcard_matches"] / total * 100) if total > 0 else 0.0,
            "missing_company_rate": (self._stats["missing_company"] / total * 100) if total > 0 else 0.0,
        }

    def clear_statistics(self):
        """Reset statistics"""
        self._stats = {
            "total_checks": 0,
            "passed": 0,
            "failed": 0,
            "exact_matches": 0,
            "wildcard_matches": 0,
            "missing_company": 0,
        }


# Factory function
def create_company_filter(
    config: Optional[Dict[str, Any]] = None,
) -> CompanyFilter:
    """
    Create company filter with optional configuration.

    Config options:
    - case_sensitive: bool (default: False)
    - allow_wildcard: bool (default: False)
    - priority: str (default: "HIGH")
    - enabled: bool (default: True)
    """
    if not config:
        return CompanyFilter()

    priority_map = {
        "MANDATORY": FilterPriority.MANDATORY,
        "HIGH": FilterPriority.HIGH,
        "MEDIUM": FilterPriority.MEDIUM,
        "LOW": FilterPriority.LOW,
    }

    priority = priority_map.get(config.get("priority", "HIGH"), FilterPriority.HIGH)

    return CompanyFilter(
        case_sensitive=config.get("case_sensitive", False),
        allow_wildcard=config.get("allow_wildcard", False),
        priority=priority,
        enabled=config.get("enabled", True),
    )