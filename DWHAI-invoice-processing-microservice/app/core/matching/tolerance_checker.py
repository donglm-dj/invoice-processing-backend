"""
Tolerance Checker Module

Core responsibility: Validate tolerance limits for invoice matching
Uses: Dict data structures instead of ORM models

"""

import uuid
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from enum import Enum
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from app.database.models import ModelMatchTolerance
from app.utils.exceptions import ToleranceCheckError
from app.utils.helpers import get_value, safe_float
from app.utils.logging import get_logger

logger = get_logger(__name__)


class ToleranceType(Enum):
    """Types of tolerance checks"""

    PERCENTAGE = "percentage"
    ABSOLUTE = "absolute"
    EXACT = "exact"


class ToleranceField(Enum):
    """Fields that can have tolerance checks"""

    QUANTITY = "quantity"
    PRICE = "price"
    AMOUNT = "amount"
    TOTAL_AMOUNT = "total_amount"
    TAX_AMOUNT = "tax_amount"
    DATE = "date"


class ViolationSeverity(Enum):
    """Severity levels for tolerance violations"""

    WARNING = "warning"  # Within tolerance but flagged
    MINOR = "minor"  # Slight violation, may auto-approve
    MAJOR = "major"  # Significant violation, needs review
    CRITICAL = "critical"  # Must reject or manual approval


@dataclass
class ToleranceViolation:
    """Represents a tolerance violation"""

    field_name: str
    tolerance_type: str
    expected_value: Optional[Decimal] = None
    actual_value: Optional[Decimal] = None
    variance: Optional[Decimal] = None
    variance_percentage: Optional[Decimal] = None
    tolerance_limit: Optional[Decimal] = None
    severity: ViolationSeverity = ViolationSeverity.MINOR
    message: str = ""
    is_blocking: bool = False


@dataclass
class ToleranceCheckResult:
    """Result of tolerance validation"""

    is_within_tolerance: bool = True
    overall_severity: ViolationSeverity = ViolationSeverity.WARNING
    violations: List[ToleranceViolation] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    blocking_violations: List[ToleranceViolation] = field(default_factory=list)
    summary: Dict[str, Any] = field(default_factory=dict)

    def add_violation(self, violation: ToleranceViolation):
        """Add a violation to the result"""
        self.violations.append(violation)
        if violation.is_blocking:
            self.blocking_violations.append(violation)
            self.is_within_tolerance = False

        # Update overall severity
        if violation.severity.value == "critical":
            self.overall_severity = ViolationSeverity.CRITICAL
        elif violation.severity.value == "major" and self.overall_severity.value in [
            "warning",
            "minor",
        ]:
            self.overall_severity = ViolationSeverity.MAJOR
        elif (
            violation.severity.value == "minor"
            and self.overall_severity.value == "warning"
        ):
            self.overall_severity = ViolationSeverity.MINOR


class ToleranceChecker:
    """
    Handles tolerance validation for matching operations - Dict-based

    Data Flow:
    1. Receive invoice/PO/GR items as Dict
    2. Load tolerance rules from DB (ModelMatchTolerance)
    3. Compare values with tolerance limits
    4. Return ToleranceCheckResult
    """

    def __init__(self, db: Session):
        self.db = db

        # Default tolerance configurations if not found in rules
        self.default_tolerances = {
            ToleranceField.QUANTITY.value: {
                ToleranceType.PERCENTAGE.value: Decimal("5.0")  # 5%
            },
            ToleranceField.PRICE.value: {
                ToleranceType.PERCENTAGE.value: Decimal("2.0")  # 2%
            },
            ToleranceField.AMOUNT.value: {
                ToleranceType.PERCENTAGE.value: Decimal("5.0")  # 5%
            },
            ToleranceField.TOTAL_AMOUNT.value: {
                ToleranceType.PERCENTAGE.value: Decimal("3.0")  # 3%
            },
        }

        self.logger = get_logger(f"{__name__}.{self.__class__.__name__}")

    # ==================== PUBLIC API (ALL ASYNC) ====================

    async def check_invoice_po_tolerance(
        self,
        invoice_item: Dict[str, Any],
        po_item: Dict[str, Any],
        rule_id: uuid.UUID,
        allocated_quantity: Optional[Decimal] = None,
        allocated_amount: Optional[Decimal] = None,
    ) -> ToleranceCheckResult:
        """
        Check tolerance between invoice item and PO item (Dict-based, async)

        Args:
            invoice_item: Invoice line item dict with keys:
                - invoice_item_id: str
                - quantity: float
                - unit_price: float
                - amount_before_vat: float

            po_item: PO line item dict with keys:
                - id: str
                - order_quantity: float
                - net_price: float
                - net_value: float

            rule_id: Matching rule ID for tolerance config
            allocated_quantity: Quantity being allocated (if partial)
            allocated_amount: Amount being allocated (if partial)

        Returns:
            ToleranceCheckResult with violations and warnings
        """
        try:
            result = ToleranceCheckResult()

            # Get tolerance configuration for the rule
            tolerances = await self._get_rule_tolerances(rule_id)

            # Extract invoice item data
            invoice_qty = self._get_decimal(invoice_item, "quantity")
            po_qty = self._get_decimal(po_item, "order_quantity")

            # Check quantity tolerance
            if invoice_qty is not None and po_qty is not None:
                qty_violation = self._check_quantity_tolerance(
                    invoice_qty=invoice_qty,
                    po_qty=po_qty,
                    tolerances=tolerances,
                    allocated_quantity=allocated_quantity,
                )
                if qty_violation:
                    result.add_violation(qty_violation)

            # Check price tolerance
            price_violation = self._check_price_tolerance(
                invoice_item, po_item, tolerances
            )
            if price_violation:
                result.add_violation(price_violation)

            # Check line amount tolerance
            amount_violation = self._check_amount_tolerance(
                invoice_item, po_item, tolerances, allocated_amount
            )
            if amount_violation:
                result.add_violation(amount_violation)

            # Update summary
            result.summary = self._build_tolerance_summary(
                result, invoice_item, po_item
            )

            self.logger.debug(
                f"Tolerance check completed for invoice item "
                f"{invoice_item.get('invoice_item_id', 'unknown')} "
                f"vs PO item {po_item.get('id', 'unknown')}: "
                f"{len(result.violations)} violations"
            )

            return result

        except Exception as e:
            self.logger.error(f"Error in tolerance checking: {str(e)}", exc_info=True)
            raise ToleranceCheckError(f"Tolerance validation failed: {str(e)}")

    async def check_invoice_gr_tolerance(
        self,
        invoice_item: Dict[str, Any],
        gr_item: Dict[str, Any],
        rule_id: uuid.UUID,
        allocated_quantity: Optional[Decimal] = None,
    ) -> ToleranceCheckResult:
        """
        Check tolerance between invoice item and GR item (Dict-based, async)

        Args:
            invoice_item: Invoice line item dict
            gr_item: GR line item dict with keys:
                - id: str
                - quantity: float
            rule_id: Matching rule ID
            allocated_quantity: Allocated quantity (if partial)

        Returns:
            ToleranceCheckResult
        """
        try:
            result = ToleranceCheckResult()
            tolerances = await self._get_rule_tolerances(rule_id)

            # For GR matching, mainly check quantity
            invoice_qty = self._get_decimal(invoice_item, "quantity")
            gr_qty = self._get_decimal(gr_item, "quantity")

            if invoice_qty is not None and gr_qty is not None:
                qty_violation = self._check_gr_quantity_tolerance(
                    invoice_qty=invoice_qty,
                    gr_qty=gr_qty,
                    tolerances=tolerances,
                    allocated_quantity=allocated_quantity,
                )
                if qty_violation:
                    result.add_violation(qty_violation)

            result.summary = self._build_gr_tolerance_summary(
                result, invoice_item, gr_item
            )

            return result

        except Exception as e:
            self.logger.error(
                f"Error in GR tolerance checking: {str(e)}", exc_info=True
            )
            raise ToleranceCheckError(f"GR tolerance validation failed: {str(e)}")

    async def check_total_invoice_tolerance(
        self, invoice_total: Decimal, matched_total: Decimal, rule_id: uuid.UUID
    ) -> ToleranceCheckResult:
        """Check tolerance for total invoice amount vs total matched amount (async)"""
        try:
            result = ToleranceCheckResult()
            tolerances = await self._get_rule_tolerances(rule_id)

            violation = self._check_total_amount_tolerance(
                invoice_total, matched_total, tolerances
            )
            if violation:
                result.add_violation(violation)

            result.summary = {
                "invoice_total": float(invoice_total),
                "matched_total": float(matched_total),
                "variance": float(abs(invoice_total - matched_total)),
                "variance_percentage": float(
                    self._calculate_percentage_variance(invoice_total, matched_total)
                ),
            }

            return result

        except Exception as e:
            self.logger.error(
                f"Error in total tolerance checking: {str(e)}", exc_info=True
            )
            raise ToleranceCheckError(f"Total tolerance validation failed: {str(e)}")

    async def check_po_tolerances(
        self,
        invoice_item: Dict[str, Any],
        po_item: Dict[str, Any],
        tolerances: Dict[str, Any],
    ) -> Dict[str, Any]:
        """
        Check tolerance between invoice and PO items (Dict-based, async)

        Args:
            invoice_item: Invoice item dict
            po_item: PO item dict
            tolerances: Tolerance configuration dict with keys:
                - quantity_tolerance_percent: float
                - price_tolerance_percent: float
                - amount_tolerance_percent: float (optional)

        Returns:
            Dict with check results
        """
        try:
            result = {
                "within_tolerance": True,
                "violations": [],
                "quantity_check": True,
                "price_check": True,
                "amount_check": True,
            }

            # =========================
            # ✅ Quantity tolerance check
            # =========================
            invoice_qty = safe_float(get_value(invoice_item, "quantity"))
            po_qty = safe_float(get_value(po_item, "order_quantity"))

            if po_qty > 0:
                qty_variance_pct = abs(invoice_qty - po_qty) / po_qty * 100
                qty_tolerance = safe_float(
                    tolerances.get("quantity_tolerance_percent", 10)
                )

                if qty_variance_pct > qty_tolerance:
                    result["quantity_check"] = False
                    result["within_tolerance"] = False
                    result["violations"].append(
                        f"Quantity variance {qty_variance_pct:.2f}% exceeds "
                        f"tolerance {qty_tolerance}%"
                    )

            # =========================
            # ✅ Price tolerance check
            # =========================
            invoice_price = safe_float(get_value(invoice_item, "unit_price"))
            po_price = safe_float(get_value(po_item, "net_price"))

            if po_price > 0:
                price_variance_pct = abs(invoice_price - po_price) / po_price * 100
                price_tolerance = safe_float(
                    tolerances.get("price_tolerance_percent", 15)
                )

                if price_variance_pct > price_tolerance:
                    result["price_check"] = False
                    result["within_tolerance"] = False
                    result["violations"].append(
                        f"Price variance {price_variance_pct:.2f}% exceeds "
                        f"tolerance {price_tolerance}%"
                    )

            return result

        except Exception as e:
            self.logger.error(f"Error checking PO tolerances: {e}", exc_info=True)
            return {
                "within_tolerance": False,
                "violations": [f"Error checking tolerances: {str(e)}"],
                "quantity_check": False,
                "price_check": False,
                "amount_check": False,
            }

    async def check_invoice_po_tolerance_allocated(
        self,
        invoice_item: Dict[str, Any],
        po_item: Dict[str, Any],  # First PO item for price reference
        rule_id: uuid.UUID,
        allocated_quantity: Optional[Decimal] = None,
        allocated_amount: Optional[Decimal] = None,
    ) -> ToleranceCheckResult:
        """
        ✅ NEW: Check tolerance for 1-N matching with allocated values

        Key differences from check_invoice_po_tolerance:
        - Quantity check: invoice_qty vs ALLOCATED_qty (sum of N PO lines)
        - Amount check: invoice_amount vs ALLOCATED_amount (sum of N PO lines)
        - Price check: Still check invoice_price vs po_price (must be same across PO lines)

        Args:
            invoice_item: Invoice line item dict
            po_item: First PO item dict (for price reference)
            rule_id: Matching rule ID for tolerance config
            allocated_quantity: Total quantity allocated from N PO lines
            allocated_amount: Total amount allocated from N PO lines

        Returns:
            ToleranceCheckResult with violations and warnings
        """
        try:
            result = ToleranceCheckResult()

            # Get tolerance configuration for the rule
            tolerances = await self._get_rule_tolerances(rule_id)

            # ============================================================
            # ✅ QUANTITY CHECK: Invoice vs ALLOCATED (not single PO)
            # ============================================================
            invoice_qty = self._get_decimal(invoice_item, "quantity")

            if invoice_qty is not None and allocated_quantity is not None:
                qty_violation = self._check_allocated_quantity_tolerance(
                    invoice_qty=invoice_qty,
                    allocated_qty=allocated_quantity,  # ← Total from N PO lines
                    tolerances=tolerances,
                )
                if qty_violation:
                    result.add_violation(qty_violation)

            # ============================================================
            # ✅ PRICE CHECK: Still check against PO price (must be same)
            # ============================================================
            price_violation = self._check_price_tolerance(
                invoice_item, po_item, tolerances
            )
            if price_violation:
                result.add_violation(price_violation)

            # ============================================================
            # ✅ AMOUNT CHECK: Invoice vs ALLOCATED (not single PO)
            # ============================================================
            invoice_amount = self._get_decimal(invoice_item, "amount_before_vat")

            if invoice_amount is not None and allocated_amount is not None:
                amount_violation = self._check_allocated_amount_tolerance(
                    invoice_amount=invoice_amount,
                    allocated_amount=allocated_amount,  # ← Total from N PO lines
                    tolerances=tolerances,
                )
                if amount_violation:
                    result.add_violation(amount_violation)

            # ============================================================
            # Update summary
            # ============================================================
            result.summary = self._build_allocated_tolerance_summary(
                result, invoice_item, po_item, allocated_quantity, allocated_amount
            )

            self.logger.debug(
                f"Allocated tolerance check completed for invoice item "
                f"{invoice_item.get('invoice_item_id', 'unknown')}: "
                f"{len(result.violations)} violations"
            )

            return result

        except Exception as e:
            self.logger.error(
                f"Error in allocated tolerance checking: {str(e)}", exc_info=True
            )
            raise ToleranceCheckError(
                f"Allocated tolerance validation failed: {str(e)}"
            )

    def _check_allocated_quantity_tolerance(
        self,
        invoice_qty: Decimal,
        allocated_qty: Decimal,
        tolerances: Dict[str, Dict[str, Decimal]],
    ) -> Optional[ToleranceViolation]:
        """
        ✅ NEW: Check quantity tolerance for allocated total

        Compare: invoice_qty vs SUM(po_quantities)
        """
        if invoice_qty == 0 and allocated_qty == 0:
            return None

        variance = abs(invoice_qty - allocated_qty)
        variance_pct = self._calculate_percentage_variance(invoice_qty, allocated_qty)

        # Get tolerance limits
        qty_tolerances = tolerances.get(ToleranceField.QUANTITY.value, {})
        pct_limit = qty_tolerances.get(ToleranceType.PERCENTAGE.value, Decimal("5.0"))

        if variance_pct > pct_limit:
            severity = self._determine_violation_severity(
                variance_pct, pct_limit, "allocated_quantity"
            )

            return ToleranceViolation(
                field_name="allocated_quantity",
                tolerance_type="percentage",
                expected_value=allocated_qty,  # Total allocated
                actual_value=invoice_qty,
                variance=variance,
                variance_percentage=variance_pct,
                tolerance_limit=pct_limit,
                severity=severity,
                message=(
                    f"Allocated quantity variance {variance_pct:.2f}% exceeds tolerance of "
                    f"{pct_limit}% (Invoice: {invoice_qty}, Allocated: {allocated_qty})"
                ),
                is_blocking=(severity == ViolationSeverity.CRITICAL),
            )

        return None

    def _check_allocated_amount_tolerance(
        self,
        invoice_amount: Decimal,
        allocated_amount: Decimal,
        tolerances: Dict[str, Dict[str, Decimal]],
    ) -> Optional[ToleranceViolation]:
        """
        ✅ NEW: Check amount tolerance for allocated total

        Compare: invoice_amount vs SUM(po_amounts)
        """
        if invoice_amount == 0 and allocated_amount == 0:
            return None

        variance = abs(invoice_amount - allocated_amount)
        variance_pct = self._calculate_percentage_variance(
            invoice_amount, allocated_amount
        )

        amount_tolerances = tolerances.get(ToleranceField.AMOUNT.value, {})
        pct_limit = amount_tolerances.get(
            ToleranceType.PERCENTAGE.value, Decimal("5.0")
        )

        if variance_pct > pct_limit:
            severity = self._determine_violation_severity(
                variance_pct, pct_limit, "allocated_amount"
            )

            return ToleranceViolation(
                field_name="allocated_amount",
                tolerance_type="percentage",
                expected_value=allocated_amount,  # Total allocated
                actual_value=invoice_amount,
                variance=variance,
                variance_percentage=variance_pct,
                tolerance_limit=pct_limit,
                severity=severity,
                message=(
                    f"Allocated amount variance {variance_pct:.2f}% exceeds tolerance of "
                    f"{pct_limit}% (Invoice: {invoice_amount}, Allocated: {allocated_amount})"
                ),
                is_blocking=(severity == ViolationSeverity.CRITICAL),
            )

        return None

    def _build_allocated_tolerance_summary(
        self,
        result: ToleranceCheckResult,
        invoice_item: Dict[str, Any],
        po_item: Dict[str, Any],
        allocated_quantity: Optional[Decimal],
        allocated_amount: Optional[Decimal],
    ) -> Dict[str, Any]:
        """
        ✅ NEW: Build summary for allocated tolerance check
        """
        return {
            "invoice_item_id": invoice_item.get("invoice_item_id", "unknown"),
            "reference_po_item_id": po_item.get("po_item_id", "unknown"),  # First PO
            "invoice_quantity": float(self._get_decimal(invoice_item, "quantity") or 0),
            "allocated_quantity": float(
                allocated_quantity or 0
            ),  # ← Total from N PO lines
            "invoice_price": float(self._get_decimal(invoice_item, "unit_price") or 0),
            "po_price": float(self._get_decimal(po_item, "net_price") or 0),
            "invoice_amount": float(
                self._get_decimal(invoice_item, "amount_before_vat") or 0
            ),
            "allocated_amount": float(allocated_amount or 0),  # ← Total from N PO lines
            "violations_count": len(result.violations),
            "blocking_violations_count": len(result.blocking_violations),
            "overall_severity": result.overall_severity.value,
            "is_within_tolerance": result.is_within_tolerance,
            "matching_type": "1-to-N (allocated check)",  # ← Indicator
        }

    async def check_3way_tolerances(
        self,
        invoice_item: Dict[str, Any],
        po_item: Dict[str, Any],
        gr_item: Dict[str, Any],
        tolerances: Dict[str, Any],
    ) -> Dict[str, Any]:
        """
        Check tolerance for 3-way matching (Invoice-PO-GR) (Dict-based, async)

        Args:
            invoice_item: Invoice item dict
            po_item: PO item dict
            gr_item: GR item dict
            tolerances: Tolerance configuration dict with keys:
                - quantity_tolerance_percent: float
                - price_tolerance_percent: float
                - gr_quantity_tolerance_percent: float
                - po_gr_tolerance_percent: float

        Returns:
            Dict with check results
        """
        try:
            result = {
                "within_tolerance": True,
                "violations": [],
                "po_tolerance_check": {},
                "gr_tolerance_check": {},
                "po_gr_consistency": True,
            }

            # First check invoice vs PO tolerance
            po_check = await self.check_po_tolerances(invoice_item, po_item, tolerances)
            result["po_tolerance_check"] = po_check

            if not po_check["within_tolerance"]:
                result["within_tolerance"] = False
                result["violations"].extend(po_check["violations"])

            # Check invoice vs GR tolerance
            gr_result = {
                "within_tolerance": True,
                "violations": [],
                "quantity_check": True,
            }

            invoice_qty = safe_float(get_value(invoice_item, "quantity"))
            gr_qty = safe_float(get_value(gr_item, "quantity"))

            if gr_qty > 0:
                qty_variance_pct = abs(invoice_qty - gr_qty) / gr_qty * 100
                gr_qty_tolerance = safe_float(
                    tolerances.get("gr_quantity_tolerance_percent", 5)
                )

                if qty_variance_pct > gr_qty_tolerance:
                    gr_result["quantity_check"] = False
                    gr_result["within_tolerance"] = False
                    gr_result["violations"].append(
                        f"GR quantity variance {qty_variance_pct:.2f}% exceeds "
                        f"tolerance {gr_qty_tolerance}%"
                    )

            result["gr_tolerance_check"] = gr_result

            if not gr_result["within_tolerance"]:
                result["within_tolerance"] = False
                result["violations"].extend(gr_result["violations"])

            # Check PO vs GR consistency
            po_qty = safe_float(get_value(po_item, "order_quantity"))

            if po_qty > 0:
                po_gr_variance = abs(po_qty - gr_qty) / po_qty * 100
                po_gr_tolerance = safe_float(
                    tolerances.get("po_gr_tolerance_percent", 10)
                )

                if po_gr_variance > po_gr_tolerance:
                    result["po_gr_consistency"] = False
                    result["within_tolerance"] = False
                    result["violations"].append(
                        f"PO-GR quantity variance {po_gr_variance:.2f}% exceeds "
                        f"tolerance {po_gr_tolerance}%"
                    )

            return result

        except Exception as e:
            self.logger.error(f"Error checking 3-way tolerances: {e}", exc_info=True)
            return {
                "within_tolerance": False,
                "violations": [f"Error checking 3-way tolerances: {str(e)}"],
                "po_tolerance_check": {},
                "gr_tolerance_check": {},
                "po_gr_consistency": False,
            }

    # ==================== UTILITY METHODS ====================

    def format_tolerance_violations(
        self, violations: List[ToleranceViolation]
    ) -> List[Dict[str, Any]]:
        """Format violations for API response or logging"""
        return [
            {
                "field": violation.field_name,
                "type": violation.tolerance_type,
                "expected": float(violation.expected_value or 0),
                "actual": float(violation.actual_value or 0),
                "variance": float(violation.variance or 0),
                "variance_percentage": float(violation.variance_percentage or 0),
                "tolerance_limit": float(violation.tolerance_limit or 0),
                "severity": violation.severity.value,
                "message": violation.message,
                "is_blocking": violation.is_blocking,
            }
            for violation in violations
        ]

    def is_auto_approvable(self, result: ToleranceCheckResult) -> bool:
        """Determine if tolerance result allows auto-approval"""
        # No auto-approval if there are blocking violations
        if result.blocking_violations:
            return False

        # No auto-approval for critical or major violations
        if result.overall_severity in [
            ViolationSeverity.CRITICAL,
            ViolationSeverity.MAJOR,
        ]:
            return False

        # Allow auto-approval for minor violations or warnings only
        return result.overall_severity in [
            ViolationSeverity.MINOR,
            ViolationSeverity.WARNING,
        ]

    # ==================== PRIVATE METHODS ====================

    async def _get_rule_tolerances(
        self, rule_id: uuid.UUID
    ) -> Dict[str, Dict[str, Decimal]]:
        """
        Get tolerance configuration for a matching rule (async for consistency)

        Returns:
            Dict with structure:
            {
                "quantity": {"percentage": Decimal("5.0")},
                "price": {"percentage": Decimal("2.0")},
                ...
            }
        """
        try:
            tolerances = (
                self.db.query(ModelMatchTolerance)
                .filter(
                    ModelMatchTolerance.rule_id == rule_id,
                    ModelMatchTolerance.is_active == "Y",
                )
                .all()
            )

            result: Dict[str, Any] = {}
            for tolerance in tolerances:
                field_name = tolerance.field_name
                tolerance_type = tolerance.tolerance_type
                tolerance_value = (
                    Decimal(str(tolerance.tolerance_value))
                    if tolerance.tolerance_value
                    else Decimal("0")
                )

                if field_name not in result:
                    result[field_name] = {}
                result[field_name][tolerance_type] = tolerance_value

            # Merge with defaults for missing configurations
            for field, config in self.default_tolerances.items():
                if field not in result:
                    result[field] = config.copy()
                else:
                    for tol_type, value in config.items():
                        if tol_type not in result[field]:
                            result[field][tol_type] = value

            return result

        except Exception as e:
            self.logger.warning(
                f"Error getting rule tolerances, using defaults: {str(e)}"
            )
            return self.default_tolerances.copy()

    def _get_decimal(self, data: Dict[str, Any], key: str) -> Optional[Decimal]:
        """Safely extract Decimal value from dict"""
        value = data.get(key)
        if value is None:
            return None

        try:
            if isinstance(value, Decimal):
                return value
            return Decimal(str(value))
        except (ValueError, TypeError):
            self.logger.warning(f"Could not convert {key}={value} to Decimal")
            return None

    def _check_quantity_tolerance(
        self,
        invoice_qty: Decimal,
        po_qty: Decimal,
        tolerances: Dict[str, Dict[str, Decimal]],
        allocated_quantity: Optional[Decimal] = None,
    ) -> Optional[ToleranceViolation]:
        """Check quantity tolerance (internal logic, sync)"""

        # Use allocated quantity if provided (for partial matching)
        check_qty = allocated_quantity if allocated_quantity is not None else po_qty

        if invoice_qty == 0 and check_qty == 0:
            return None  # Both zero, no violation

        variance = abs(invoice_qty - check_qty)
        variance_pct = self._calculate_percentage_variance(invoice_qty, check_qty)

        # Get tolerance limits
        qty_tolerances = tolerances.get(ToleranceField.QUANTITY.value, {})
        pct_limit = qty_tolerances.get(ToleranceType.PERCENTAGE.value, Decimal("5.0"))

        if variance_pct > pct_limit:
            severity = self._determine_violation_severity(
                variance_pct, pct_limit, "quantity"
            )

            return ToleranceViolation(
                field_name="quantity",
                tolerance_type="percentage",
                expected_value=check_qty,
                actual_value=invoice_qty,
                variance=variance,
                variance_percentage=variance_pct,
                tolerance_limit=pct_limit,
                severity=severity,
                message=(
                    f"Quantity variance {variance_pct:.2f}% exceeds tolerance of "
                    f"{pct_limit}%"
                ),
                is_blocking=(severity == ViolationSeverity.CRITICAL),
            )

        return None

    def _check_price_tolerance(
        self,
        invoice_item: Dict[str, Any],
        po_item: Dict[str, Any],
        tolerances: Dict[str, Dict[str, Decimal]],
    ) -> Optional[ToleranceViolation]:
        """Check price tolerance (internal logic, sync)"""

        invoice_price = self._get_decimal(invoice_item, "unit_price") or Decimal("0")
        po_price = self._get_decimal(po_item, "net_price") or Decimal("0")

        if invoice_price == 0 and po_price == 0:
            return None

        variance = abs(invoice_price - po_price)
        variance_pct = self._calculate_percentage_variance(invoice_price, po_price)

        price_tolerances = tolerances.get(ToleranceField.PRICE.value, {})
        pct_limit = price_tolerances.get(ToleranceType.PERCENTAGE.value, Decimal("2.0"))

        if variance_pct > pct_limit:
            severity = self._determine_violation_severity(
                variance_pct, pct_limit, "price"
            )

            return ToleranceViolation(
                field_name="price",
                tolerance_type="percentage",
                expected_value=po_price,
                actual_value=invoice_price,
                variance=variance,
                variance_percentage=variance_pct,
                tolerance_limit=pct_limit,
                severity=severity,
                message=(
                    f"Price variance {variance_pct:.2f}% exceeds tolerance of "
                    f"{pct_limit}%"
                ),
                is_blocking=(severity == ViolationSeverity.CRITICAL),
            )

        return None

    def _check_amount_tolerance(
        self,
        invoice_item: Dict[str, Any],
        po_item: Dict[str, Any],
        tolerances: Dict[str, Dict[str, Decimal]],
        allocated_amount: Optional[Decimal] = None,
    ) -> Optional[ToleranceViolation]:
        """Check line amount tolerance (internal logic, sync)"""

        invoice_amount = self._get_decimal(
            invoice_item, "amount_before_vat"
        ) or Decimal("0")
        po_amount = self._get_decimal(po_item, "net_value") or Decimal("0")

        # Use allocated amount if provided
        check_amount = allocated_amount if allocated_amount is not None else po_amount

        if invoice_amount == 0 and check_amount == 0:
            return None

        variance = abs(invoice_amount - check_amount)
        variance_pct = self._calculate_percentage_variance(invoice_amount, check_amount)

        amount_tolerances = tolerances.get(ToleranceField.AMOUNT.value, {})
        pct_limit = amount_tolerances.get(
            ToleranceType.PERCENTAGE.value, Decimal("5.0")
        )

        if variance_pct > pct_limit:
            severity = self._determine_violation_severity(
                variance_pct, pct_limit, "amount"
            )

            return ToleranceViolation(
                field_name="amount",
                tolerance_type="percentage",
                expected_value=check_amount,
                actual_value=invoice_amount,
                variance=variance,
                variance_percentage=variance_pct,
                tolerance_limit=pct_limit,
                severity=severity,
                message=(
                    f"Amount variance {variance_pct:.2f}% exceeds tolerance of "
                    f"{pct_limit}%"
                ),
                is_blocking=(severity == ViolationSeverity.CRITICAL),
            )

        return None

    def _check_gr_quantity_tolerance(
        self,
        invoice_qty: Decimal,
        gr_qty: Decimal,
        tolerances: Dict[str, Dict[str, Decimal]],
        allocated_quantity: Optional[Decimal] = None,
    ) -> Optional[ToleranceViolation]:
        """Check quantity tolerance between invoice and GR (internal logic, sync)"""

        check_qty = allocated_quantity if allocated_quantity is not None else gr_qty

        if invoice_qty == 0 and check_qty == 0:
            return None

        variance = abs(invoice_qty - check_qty)
        variance_pct = self._calculate_percentage_variance(invoice_qty, check_qty)

        qty_tolerances = tolerances.get(ToleranceField.QUANTITY.value, {})
        pct_limit = qty_tolerances.get(ToleranceType.PERCENTAGE.value, Decimal("5.0"))

        if variance_pct > pct_limit:
            severity = self._determine_violation_severity(
                variance_pct, pct_limit, "gr_quantity"
            )

            return ToleranceViolation(
                field_name="gr_quantity",
                tolerance_type="percentage",
                expected_value=check_qty,
                actual_value=invoice_qty,
                variance=variance,
                variance_percentage=variance_pct,
                tolerance_limit=pct_limit,
                severity=severity,
                message=(
                    f"GR quantity variance {variance_pct:.2f}% exceeds tolerance of "
                    f"{pct_limit}%"
                ),
                is_blocking=(severity == ViolationSeverity.CRITICAL),
            )

        return None

    def _check_total_amount_tolerance(
        self,
        invoice_total: Decimal,
        matched_total: Decimal,
        tolerances: Dict[str, Dict[str, Decimal]],
    ) -> Optional[ToleranceViolation]:
        """Check total amount tolerance (internal logic, sync)"""

        if invoice_total == 0 and matched_total == 0:
            return None

        variance = abs(invoice_total - matched_total)
        variance_pct = self._calculate_percentage_variance(invoice_total, matched_total)

        total_tolerances = tolerances.get(ToleranceField.TOTAL_AMOUNT.value, {})
        pct_limit = total_tolerances.get(ToleranceType.PERCENTAGE.value, Decimal("3.0"))

        if variance_pct > pct_limit:
            severity = self._determine_violation_severity(
                variance_pct, pct_limit, "total_amount"
            )

            return ToleranceViolation(
                field_name="total_amount",
                tolerance_type="percentage",
                expected_value=matched_total,
                actual_value=invoice_total,
                variance=variance,
                variance_percentage=variance_pct,
                tolerance_limit=pct_limit,
                severity=severity,
                message=(
                    f"Total amount variance {variance_pct:.2f}% exceeds tolerance of "
                    f"{pct_limit}%"
                ),
                is_blocking=(severity == ViolationSeverity.CRITICAL),
            )

        return None

    def _calculate_percentage_variance(
        self, value1: Decimal, value2: Decimal
    ) -> Decimal:
        """Calculate percentage variance between two values"""
        if value1 == 0 and value2 == 0:
            return Decimal("0")

        if value1 == 0 or value2 == 0:
            return Decimal("100.0")  # 100% variance if one is zero

        base_value = max(abs(value1), abs(value2))
        variance_pct = (abs(value1 - value2) / base_value * 100).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )

        return variance_pct

    def _determine_violation_severity(
        self, variance_pct: Decimal, tolerance_limit: Decimal, field_type: str
    ) -> ViolationSeverity:
        """Determine violation severity based on variance percentage"""

        # Define severity thresholds based on how much the variance exceeds tolerance
        excess_ratio = (variance_pct - tolerance_limit) / tolerance_limit

        if excess_ratio >= 2.0:  # 200% over limit
            return ViolationSeverity.CRITICAL
        elif excess_ratio >= 1.0:  # 100% over limit
            return ViolationSeverity.MAJOR
        elif excess_ratio >= 0.5:  # 50% over limit
            return ViolationSeverity.MINOR
        else:
            return ViolationSeverity.WARNING

    def _build_tolerance_summary(
        self,
        result: ToleranceCheckResult,
        invoice_item: Dict[str, Any],
        po_item: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Build summary information for tolerance check result (Dict-based)"""
        return {
            "invoice_item_id": invoice_item.get("invoice_item_id", "unknown"),
            "po_item_id": po_item.get("po_item_id", "unknown"),
            "invoice_quantity": safe_float(invoice_item.get("quantity", 0)),
            "po_quantity": safe_float(po_item.get("order_quantity", 0)),
            "invoice_price": safe_float(invoice_item.get("unit_price", 0)),
            "po_price": safe_float(po_item.get("net_price", 0)),
            "invoice_amount": safe_float(invoice_item.get("amount_before_vat", 0)),
            "po_amount": safe_float(po_item.get("net_value", 0)),
            "violations_count": len(result.violations),
            "blocking_violations_count": len(result.blocking_violations),
            "overall_severity": result.overall_severity.value,
            "is_within_tolerance": result.is_within_tolerance,
        }

    def _build_gr_tolerance_summary(
        self,
        result: ToleranceCheckResult,
        invoice_item: Dict[str, Any],
        gr_item: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Build summary for GR tolerance check (Dict-based)"""
        return {
            "invoice_item_id": invoice_item.get("invoice_item_id", "unknown"),
            "gr_item_id": gr_item.get("gr_item_id", "unknown"),
            "invoice_quantity": safe_float(invoice_item.get("quantity", 0)),
            "gr_quantity": safe_float(gr_item.get("quantity", 0)),
            "violations_count": len(result.violations),
            "blocking_violations_count": len(result.blocking_violations),
            "overall_severity": result.overall_severity.value,
            "is_within_tolerance": result.is_within_tolerance,
        }


# ==================== FACTORY FUNCTIONS ====================


def create_tolerance_checker(db: Session) -> ToleranceChecker:
    """
    Create a ToleranceChecker instance with default settings

    Args:
        db: SQLAlchemy session for loading tolerance rules

    Returns:
        Configured ToleranceChecker instance
    """
    return ToleranceChecker(db=db)


def create_production_tolerance_checker(db: Session) -> ToleranceChecker:
    """
    Create production-ready ToleranceChecker with strict settings

    Features:
    - Strict default tolerances
    - Enhanced logging
    """
    checker = ToleranceChecker(db=db)

    # Override defaults for production (stricter)
    checker.default_tolerances = {
        ToleranceField.QUANTITY.value: {
            ToleranceType.PERCENTAGE.value: Decimal("3.0")  # 3% (stricter)
        },
        ToleranceField.PRICE.value: {
            ToleranceType.PERCENTAGE.value: Decimal("1.0")  # 1% (stricter)
        },
        ToleranceField.AMOUNT.value: {
            ToleranceType.PERCENTAGE.value: Decimal("3.0")  # 3% (stricter)
        },
        ToleranceField.TOTAL_AMOUNT.value: {
            ToleranceType.PERCENTAGE.value: Decimal("2.0")  # 2% (stricter)
        },
    }

    return checker


def create_development_tolerance_checker(db: Session) -> ToleranceChecker:
    """
    Create development-friendly ToleranceChecker with relaxed settings

    Features:
    - Relaxed default tolerances for testing
    - Detailed logging
    """
    checker = ToleranceChecker(db=db)

    # Override defaults for development (more lenient)
    checker.default_tolerances = {
        ToleranceField.QUANTITY.value: {
            ToleranceType.PERCENTAGE.value: Decimal("10.0")  # 10% (lenient)
        },
        ToleranceField.PRICE.value: {
            ToleranceType.PERCENTAGE.value: Decimal("5.0")  # 5% (lenient)
        },
        ToleranceField.AMOUNT.value: {
            ToleranceType.PERCENTAGE.value: Decimal("10.0")  # 10% (lenient)
        },
        ToleranceField.TOTAL_AMOUNT.value: {
            ToleranceType.PERCENTAGE.value: Decimal("5.0")  # 5% (lenient)
        },
    }

    return checker
