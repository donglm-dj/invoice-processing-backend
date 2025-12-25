# app/core/matching/rule_selector.py

"""
Rule Selection Logic Module

This module handles the selection of matching rules based on various criteria
like invoice type, vendor, company code, and other business conditions.
"""

import logging
from dataclasses import dataclass
from enum import Enum
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from app.database.models import ModelMatchRule, ModelMatchTolerance
from app.utils.exceptions import RuleSelectionError

logger = logging.getLogger(__name__)


class RulePriority(Enum):
    """Rule priority levels"""

    CRITICAL = 1
    HIGH = 2
    MEDIUM = 3
    LOW = 4


@dataclass
class RuleContext:
    """Context information for rule selection"""

    invoice_data: Dict[str, Any]
    company_code: Optional[str] = None
    branch_code: Optional[str] = None
    department_code: Optional[str] = None
    team_code: Optional[str] = None
    vendor_tax_code: Optional[str] = None
    invoice_type: Optional[str] = None
    currency_code: Optional[str] = None
    invoice_amount: Optional[float] = None
    custom_attributes: Optional[Dict[str, Any]] = None

    def get_invoice_field(self, field_name: str, default: Any = None) -> Any:
        """Get field value from invoice data dictionary"""
        return self.invoice_data.get(field_name, default)

    @property
    def invoice_number(self) -> Optional[str]:
        """Get invoice number from invoice data"""
        return self.invoice_data.get("invoice_number")


class RuleSelector:
    """Handles rule selection logic for invoice matching"""

    def __init__(self, db_session: Session):
        self.db = db_session
        self._rule_cache: Dict[str, Any] = {}

    def select_rules(self, context: RuleContext) -> List[ModelMatchRule]:
        """
        Select applicable matching rules based on context

        Args:
            context: Rule selection context containing invoice and criteria

        Returns:
            List of applicable matching rules ordered by priority

        Raises:
            RuleSelectionError: If rule selection fails
        """
        try:
            invoice_num = context.invoice_number or "Unknown"
            logger.info(f"Selecting rules for invoice {invoice_num}")

            # Get base rules query
            query = self._build_base_query()

            # Apply context filters
            filtered_rules = self._apply_context_filters(query, context)

            # Apply business logic filters
            applicable_rules = self._apply_business_logic(filtered_rules, context)

            # Sort by priority and specificity
            sorted_rules = self._sort_rules(applicable_rules, context)

            logger.info(
                f"Selected {len(sorted_rules)} rules for invoice {invoice_num}"
            )

            return sorted_rules

        except Exception as e:
            logger.error(f"Rule selection failed: {str(e)}")
            raise RuleSelectionError(f"Failed to select rules: {str(e)}")

    def _build_base_query(self):
        """Build base query for active rules"""
        return self.db.query(ModelMatchRule).filter(ModelMatchRule.is_active == "Y")

    def _apply_context_filters(self, query, context: RuleContext):
        """Apply context-based filters to rule query"""

        # Filter by company code
        if context.company_code:
            query = query.filter(
                (ModelMatchRule.company_code == context.company_code)
                | (ModelMatchRule.company_code.is_(None))  # Global rules
            )

        # Filter by branch code
        if context.branch_code:
            query = query.filter(
                (ModelMatchRule.branch_code == context.branch_code)
                | (ModelMatchRule.branch_code.is_(None))  # Global rules
            )

        # Filter by department code
        if context.department_code:
            query = query.filter(
                (ModelMatchRule.department_code == context.department_code)
                | (ModelMatchRule.department_code.is_(None))  # Global rules
            )

        # Filter by team code
        if context.team_code:
            query = query.filter(
                (ModelMatchRule.team_code == context.team_code)
                | (ModelMatchRule.team_code.is_(None))  # Global rules
            )

        # Filter by invoice type
        if context.invoice_type:
            query = query.filter(
                (ModelMatchRule.invoice_type == context.invoice_type)
                | (ModelMatchRule.invoice_type.is_(None))  # Global rules
            )

        return query.all()

    def _apply_business_logic(
        self, rules: List[ModelMatchRule], context: RuleContext
    ) -> List[ModelMatchRule]:
        """Apply business logic to filter applicable rules"""
        applicable_rules = []

        for rule in rules:
            try:
                if self._is_rule_applicable(rule, context):
                    applicable_rules.append(rule)
            except Exception as e:
                logger.warning(f"Error evaluating rule {rule.rule_id}: {str(e)}")
                continue

        return applicable_rules

    def _is_rule_applicable(self, rule: ModelMatchRule, context: RuleContext) -> bool:
        """Check if a specific rule is applicable to the context"""

        # Check vendor matching
        if not self._check_vendor_match(rule, context):
            return False

        # Check tolerance conditions
        if not self._check_tolerance_conditions(rule, context):
            return False

        # Check time-based conditions (if needed)
        if not self._check_time_conditions(rule):
            return False

        return True

    def _check_vendor_match(self, rule: ModelMatchRule, context: RuleContext) -> bool:
        """Check if vendor matches rule criteria"""
        # If rule doesn't specify vendor constraints, it applies to all vendors
        if not hasattr(rule, "vendor_constraints"):
            return True

        # Add vendor-specific matching logic here if needed
        return True

    def _check_tolerance_conditions(
        self, rule: ModelMatchRule, context: RuleContext
    ) -> bool:
        """Check tolerance-based conditions"""
        if not rule.tolerances:
            return True

        for tolerance in rule.tolerances:
            if not self._evaluate_tolerance(tolerance, context):
                return False

        return True

    def _evaluate_tolerance(
        self, tolerance: ModelMatchTolerance, context: RuleContext
    ) -> bool:
        """Evaluate individual tolerance condition"""
        try:
            # Get field value from invoice data dictionary
            field_value = context.get_invoice_field(tolerance.field_name)

            if field_value is None and tolerance.is_mandatory:
                return False

            # Basic tolerance checks based on tolerance type
            if tolerance.tolerance_type == "exact":
                # For exact matches, no tolerance needed - will be checked during matching
                return True
            elif tolerance.tolerance_type == "percentage":
                # Percentage tolerance will be applied during matching
                return True
            elif tolerance.tolerance_type == "absolute":
                # Absolute tolerance will be applied during matching
                return True
            else:
                logger.warning(f"Unknown tolerance type: {tolerance.tolerance_type}")
                return True

        except Exception as e:
            logger.error(
                f"Error evaluating tolerance {tolerance.tolerance_id}: {str(e)}"
            )
            return False

    def _check_time_conditions(self, rule: ModelMatchRule) -> bool:
        """Check time-based rule conditions"""
        # Add time-based validation if your MatchRule model has time fields
        # For now, assume all rules are valid time-wise
        return True

    def _sort_rules(
        self, rules: List[ModelMatchRule], context: RuleContext
    ) -> List[ModelMatchRule]:
        """Sort rules by priority and specificity"""

        def rule_score(rule: ModelMatchRule) -> tuple:
            # Primary: priority order (lower number = higher priority)
            priority = rule.priority_order or 999

            # Secondary: specificity (more specific rules first)
            specificity = self._calculate_specificity(rule, context)

            # Tertiary: creation order (use rule_id as tiebreaker)
            creation_order = str(rule.rule_id) if rule.rule_id else "zzz"

            return (priority, -specificity, creation_order)

        return sorted(rules, key=rule_score)

    def _calculate_specificity(self, rule: ModelMatchRule, context: RuleContext) -> int:
        """Calculate rule specificity score"""
        specificity = 0

        # More specific if it has company code restrictions
        if rule.company_code:
            specificity += 10

        # More specific if it has branch code restrictions
        if rule.branch_code:
            specificity += 8

        # More specific if it has department code restrictions
        if rule.department_code:
            specificity += 6

        # More specific if it has team code restrictions
        if rule.team_code:
            specificity += 4

        # More specific if it has invoice type restrictions
        if rule.invoice_type:
            specificity += 5

        # More specific if it has tolerances defined
        if rule.tolerances:
            specificity += len(rule.tolerances) * 3

        return specificity

    def get_rule_by_id(self, rule_id: str) -> Optional[ModelMatchRule]:
        """Get a specific rule by ID"""
        try:
            return (
                self.db.query(ModelMatchRule)
                .filter(
                    ModelMatchRule.rule_id == rule_id, ModelMatchRule.is_active == "Y"
                )
                .first()
            )
        except Exception as e:
            logger.error(f"Error getting rule {rule_id}: {str(e)}")
            return None

    def get_rule_by_code(self, rule_code: str) -> Optional[ModelMatchRule]:
        """Get a specific rule by code"""
        try:
            return (
                self.db.query(ModelMatchRule)
                .filter(
                    ModelMatchRule.rule_code == rule_code,
                    ModelMatchRule.is_active == "Y",
                )
                .first()
            )
        except Exception as e:
            logger.error(f"Error getting rule with code {rule_code}: {str(e)}")
            return None

    def validate_rule_configuration(self, rule: ModelMatchRule) -> List[str]:
        """Validate rule configuration and return any issues"""
        issues = []

        # Check rule code
        if not rule.rule_code:
            issues.append("Rule code is required")

        # Check rule name
        if not rule.rule_name:
            issues.append("Rule name is required")

        # Check matching type
        if rule.matching_type not in ["2way", "3way"]:
            issues.append("Matching type must be '2way' or '3way'")

        # Validate tolerances
        for tolerance in rule.tolerances or []:
            tolerance_issues = self._validate_tolerance(tolerance)
            issues.extend(tolerance_issues)

        return issues

    def _validate_tolerance(self, tolerance: ModelMatchTolerance) -> List[str]:
        """Validate individual tolerance configuration"""
        issues = []

        if not tolerance.field_name:
            issues.append("Tolerance field name is required")

        if tolerance.tolerance_type not in ["percentage", "absolute", "exact"]:
            issues.append(f"Invalid tolerance type: {tolerance.tolerance_type}")

        if (
            tolerance.tolerance_type in ["percentage", "absolute"]
            and tolerance.tolerance_value is None
        ):
            issues.append(
                f"Tolerance value is required for type: {tolerance.tolerance_type}"
            )

        if tolerance.tolerance_type == "percentage" and tolerance.tolerance_value:
            if tolerance.tolerance_value < 0 or tolerance.tolerance_value > 100:
                issues.append("Percentage tolerance must be between 0 and 100")

        if tolerance.weight is not None:
            if tolerance.weight < 0 or tolerance.weight > 1:
                issues.append("Tolerance weight must be between 0 and 1")

        return issues

    def get_rules_for_invoice_type(
        self, invoice_type: str, company_code: Optional[str] = None
    ) -> List[ModelMatchRule]:
        """Get all rules applicable for a specific invoice type"""
        try:
            query = self._build_base_query()

            # Filter by invoice type
            query = query.filter(
                (ModelMatchRule.invoice_type == invoice_type)
                | (ModelMatchRule.invoice_type.is_(None))
            )

            # Filter by company if provided
            if company_code:
                query = query.filter(
                    (ModelMatchRule.company_code == company_code)
                    | (ModelMatchRule.company_code.is_(None))
                )

            # Order by priority
            query = query.order_by(ModelMatchRule.priority_order.asc())

            return query.all()

        except Exception as e:
            logger.error(
                f"Error getting rules for invoice type {invoice_type}: {str(e)}"
            )
            return []

    def get_default_rule(self, matching_type: str = "2way") -> Optional[ModelMatchRule]:
        """Get the default/fallback rule for matching"""
        try:
            return (
                self.db.query(ModelMatchRule)
                .filter(
                    ModelMatchRule.matching_type == matching_type,
                    ModelMatchRule.is_active == "Y",
                    ModelMatchRule.company_code.is_(None),  # Global rule
                    ModelMatchRule.invoice_type.is_(None),  # All invoice types
                )
                .order_by(ModelMatchRule.priority_order.asc())
                .first()
            )
        except Exception as e:
            logger.error(f"Error getting default rule: {str(e)}")
            return None

    def clear_cache(self):
        """Clear rule cache"""
        self._rule_cache.clear()
        logger.info("Rule cache cleared")

    def refresh_rules(self) -> int:
        """Refresh rule cache and return count of active rules"""
        try:
            self.clear_cache()
            active_rules = self._build_base_query().count()
            logger.info(f"Refreshed rules cache. Found {active_rules} active rules")
            return active_rules
        except Exception as e:
            logger.error(f"Error refreshing rules: {str(e)}")
            return 0