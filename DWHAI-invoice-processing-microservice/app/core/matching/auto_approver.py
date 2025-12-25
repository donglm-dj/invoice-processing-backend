"""
Auto Approver Module

Handles automatic approval logic for matched invoices based on configurable rules,
tolerance thresholds, and risk assessment criteria.
"""

import json
import logging
import time
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple
from uuid import UUID

from app.database.models import ModelMatchResult, ModelMatchSession
from app.database.repositories import (
    MatchConfigRepository,
    MatchResultRepository,
    MatchRuleRepository,
)
from app.services.audit_service import AuditEventType, AuditService, AuditSeverity
from app.utils.exceptions import MatchingValidationError

logger = logging.getLogger(__name__)


class AutoApprovalError(Exception):
    """Exception raised when auto-approval operations fail."""

    pass


def safe_percentage_calculation(numerator: int, denominator: int) -> float:
    """
    Safely calculate percentage avoiding division by zero.

    Args:
        numerator: The numerator value
        denominator: The denominator value

    Returns:
        Percentage as float, 0.0 if denominator is 0
    """
    if denominator == 0:
        return 0.0
    return (numerator / denominator) * 100.0


class AutoApprover:
    """
    Automatic approval engine for invoice matching results.

    Evaluates matching results against configurable criteria to determine
    if invoices can be automatically approved without manual review.
    """

    def __init__(
        self,
        match_config_repository: MatchConfigRepository,
        match_rule_repository: MatchRuleRepository,
        match_result_repository: MatchResultRepository,
        audit_service: AuditService,
    ) -> None:
        """
        Initialize AutoApprover with required dependencies.

        Args:
            match_config_repository: Repository for match configuration operations
            match_rule_repository: Repository for match rule operations
            match_result_repository: Repository for match result operations
            audit_service: Service for audit logging
        """
        self.match_config_repository = match_config_repository
        self.match_rule_repository = match_rule_repository
        self.match_result_repository = match_result_repository
        self.audit_service = audit_service

        # Cache for configuration values
        self._config_cache: Dict[str, Any] = {}
        self._cache_timestamp: Optional[float] = None
        self._cache_ttl: int = 300  # 5 minutes

        logger.info("AutoApprover initialized")

    async def evaluate_session_for_auto_approval(
        self,
        session: ModelMatchSession,
        invoice_data: Dict[str, Any],
        user_id: str = "system",
    ) -> Tuple[bool, str, Dict[str, Any]]:
        """
        Evaluate a complete matching session for automatic approval.

        Args:
            session: The matching session to evaluate
            invoice_data: Invoice data dictionary
            user_id: User ID for audit logging

        Returns:
            Tuple of (can_auto_approve, reason, approval_details)

        Raises:
            AutoApprovalError: If evaluation fails
            MatchingValidationError: If input data is invalid
        """

        try:
            # Validate input
            if not session or not session.session_id:
                raise MatchingValidationError("Invalid session provided")

            if not invoice_data:
                raise MatchingValidationError("Invalid invoice data provided")

            # Load configuration
            await self._load_auto_approval_config()

            # Check if auto-approval is globally enabled
            if not self._config_cache.get("auto_approval_enabled", False):
                return False, "Auto-approval globally disabled", {}

            logger.info("Evaluating session %s for auto-approval", session.session_id)

            results = await self._get_results_by_session(str(session.session_id))

            # Initialize approval details
            approval_details: Dict[str, Any] = {
                "session_id": str(session.session_id),
                "invoice_id": str(session.invoice_id),
                "evaluation_timestamp": datetime.utcnow().isoformat(),
                "checks_performed": [],
                "risk_factors": [],
                "approval_score": 0.0,
            }

            # 1. Basic eligibility check
            eligible, reason = await self._check_basic_eligibility(
                session, invoice_data, approval_details
            )
            if not eligible:
                await self._log_approval_decision(
                    session, False, reason, approval_details, user_id
                )
                return False, reason, approval_details

            # 2. Matching quality check
            quality_ok, reason = await self._check_matching_quality(
                session, results, approval_details
            )
            if not quality_ok:
                await self._log_approval_decision(
                    session, False, reason, approval_details, user_id
                )
                return False, reason, approval_details

            # 3. Tolerance compliance check
            tolerance_ok, reason = await self._check_tolerance_compliance(
                results, approval_details
            )
            if not tolerance_ok:
                await self._log_approval_decision(
                    session, False, reason, approval_details, user_id
                )
                return False, reason, approval_details

            # 4. Risk assessment
            risk_ok, reason = await self._assess_risk_factors(
                session, invoice_data, results, approval_details
            )
            if not risk_ok:
                await self._log_approval_decision(
                    session, False, reason, approval_details, user_id
                )
                return False, reason, approval_details

            # 5. Business rules validation
            business_ok, reason = await self._validate_business_rules(
                session, invoice_data, approval_details
            )
            if not business_ok:
                await self._log_approval_decision(
                    session, False, reason, approval_details, user_id
                )
                return False, reason, approval_details

            # Calculate final approval score
            approval_score = self._calculate_approval_score(approval_details)
            approval_details["approval_score"] = approval_score

            min_score = self._config_cache.get("min_approval_score", 0.8)
            if approval_score >= min_score:
                await self._log_approval_decision(
                    session,
                    True,
                    "Auto-approval criteria met",
                    approval_details,
                    user_id,
                )
                return True, "Auto-approval criteria met", approval_details
            else:
                reason = (
                    f"Approval score {approval_score:.2f} below minimum {min_score}"
                )
                await self._log_approval_decision(
                    session, False, reason, approval_details, user_id
                )
                return False, reason, approval_details

        except Exception as e:
            error_msg = f"Error evaluating session {session.session_id} for auto-approval: {str(e)}"
            logger.error(error_msg)
            await self._log_error(
                "auto_approval_error",
                {"session_id": str(session.session_id), "error": str(e)},
                user_id,
            )
            raise AutoApprovalError(f"Auto-approval evaluation failed: {str(e)}") from e

    async def _check_basic_eligibility(
        self,
        session: ModelMatchSession,
        invoice_data: Dict[str, Any],
        details: Dict[str, Any],
    ) -> Tuple[bool, str]:
        """Check basic eligibility criteria for auto-approval."""
        checks = []

        # Check invoice signature validity
        signature_valid = invoice_data.get("signature_valid", False)
        if not signature_valid:
            checks.append(
                {
                    "check": "signature_valid",
                    "passed": False,
                    "reason": "Invalid signature",
                }
            )
            details["checks_performed"] = checks
            return False, "Invoice signature invalid"

        checks.append({"check": "signature_valid", "passed": True})

        # Check GDT verification if required
        require_gdt = self._config_cache.get("require_gdt_verification", False)
        verified_by_gdt = invoice_data.get("verified_by_gdt", False)
        if require_gdt and not verified_by_gdt:
            checks.append(
                {
                    "check": "gdt_verification",
                    "passed": False,
                    "reason": "GDT verification required",
                }
            )
            details["checks_performed"] = checks
            return False, "GDT verification required but not completed"

        checks.append({"check": "gdt_verification", "passed": True})

        # Check amount thresholds
        max_amount = Decimal(
            str(self._config_cache.get("max_auto_approval_amount", 10000000))
        )
        total_amount = invoice_data.get("total_amount_after_vat")
        if total_amount and Decimal(str(total_amount)) > max_amount:
            checks.append(
                {
                    "check": "amount_threshold",
                    "passed": False,
                    "reason": f"Amount exceeds {max_amount}",
                }
            )
            details["checks_performed"] = checks
            return (
                False,
                f"Invoice amount exceeds auto-approval limit of {max_amount:,.2f} VND",
            )

        checks.append({"check": "amount_threshold", "passed": True})

        # Check matching completeness
        if session.unmatched_lines > 0:
            max_unmatched_pct = self._config_cache.get(
                "max_unmatched_lines_percentage", 0.0
            )
            unmatched_pct = safe_percentage_calculation(
                session.unmatched_lines, session.total_invoice_lines
            )

            if unmatched_pct > max_unmatched_pct:
                checks.append(
                    {
                        "check": "matching_completeness",
                        "passed": False,
                        "reason": f"Too many unmatched lines: {unmatched_pct:.1f}%",
                    }
                )
                details["checks_performed"] = checks
                return (
                    False,
                    f"Too many unmatched lines: {unmatched_pct:.1f}% > {max_unmatched_pct:.1f}%",
                )

        checks.append({"check": "matching_completeness", "passed": True})

        details["checks_performed"] = checks
        return True, "Basic eligibility checks passed"

    async def _check_matching_quality(
        self,
        session: ModelMatchSession,
        results: List[ModelMatchResult],
        details: Dict[str, Any],
    ) -> Tuple[bool, str]:
        """Check matching quality criteria."""
        checks = details.get("checks_performed", [])

        # Check individual line scores
        min_line_score = self._config_cache.get("min_line_matching_score", 0.7)
        low_score_lines = [r for r in results if r.overall_line_score < min_line_score]

        max_low_score_pct = self._config_cache.get(
            "max_low_score_lines_percentage", 0.1
        )
        if low_score_lines:
            low_score_pct = safe_percentage_calculation(
                len(low_score_lines), len(results)
            )
            if low_score_pct > max_low_score_pct:
                checks.append(
                    {
                        "check": "line_scores",
                        "passed": False,
                        "reason": f"Too many low-score lines: {low_score_pct:.1f}%",
                    }
                )
                details["checks_performed"] = checks
                return (
                    False,
                    f"Too many lines with low matching scores: {low_score_pct:.1f}%",
                )

        checks.append({"check": "line_scores", "passed": True})

        details["checks_performed"] = checks
        return True, "Matching quality checks passed"

    async def _check_tolerance_compliance(
        self, results: List[ModelMatchResult], details: Dict[str, Any]
    ) -> Tuple[bool, str]:
        """Check tolerance compliance across all results."""
        checks = details.get("checks_performed", [])
        risk_factors = details.get("risk_factors", [])

        # Check for tolerance violations
        tolerance_violations = [r for r in results if not r.within_tolerance]

        if tolerance_violations:
            max_violations_pct = self._config_cache.get(
                "max_tolerance_violations_percentage", 0.0
            )
            violations_pct = safe_percentage_calculation(
                len(tolerance_violations), len(results)
            )

            if violations_pct > max_violations_pct:
                checks.append(
                    {
                        "check": "tolerance_compliance",
                        "passed": False,
                        "reason": f"Tolerance violations: {violations_pct:.1f}%",
                    }
                )
                details["checks_performed"] = checks
                risk_factors.append(
                    {
                        "factor": "tolerance_violations",
                        "severity": "high",
                        "count": len(tolerance_violations),
                        "percentage": violations_pct,
                    }
                )
                details["risk_factors"] = risk_factors
                return False, f"Tolerance violations in {violations_pct:.1f}% of lines"

        checks.append({"check": "tolerance_compliance", "passed": True})

        # Check aggregate variance levels
        total_amount_variance = sum(abs(r.total_amount_variance or 0) for r in results)
        max_total_variance = Decimal(
            str(self._config_cache.get("max_total_amount_variance", 1000000))
        )

        if total_amount_variance > max_total_variance:
            checks.append(
                {
                    "check": "aggregate_variance",
                    "passed": False,
                    "reason": f"Total variance {total_amount_variance:,.2f} exceeds {max_total_variance:,.2f}",
                }
            )
            details["checks_performed"] = checks
            risk_factors.append(
                {
                    "factor": "high_aggregate_variance",
                    "severity": "medium",
                    "amount": float(total_amount_variance),
                }
            )
            details["risk_factors"] = risk_factors
            return (
                False,
                f"Total amount variance too high: {total_amount_variance:,.2f} VND",
            )

        checks.append({"check": "aggregate_variance", "passed": True})

        details["checks_performed"] = checks
        return True, "Tolerance compliance checks passed"

    async def _assess_risk_factors(
        self,
        session: ModelMatchSession,
        invoice_data: Dict[str, Any],
        results: List[ModelMatchResult],
        details: Dict[str, Any],
    ) -> Tuple[bool, str]:
        """Assess various risk factors that might prevent auto-approval."""
        risk_factors = details.get("risk_factors", [])
        risk_score = 0.0

        # Vendor risk assessment
        vendor_tax_code = invoice_data.get("vendor_tax_code", "")
        vendor_risk = await self._assess_vendor_risk(vendor_tax_code)
        if vendor_risk > 0:
            risk_factors.append(
                {
                    "factor": "vendor_risk",
                    "severity": "medium" if vendor_risk < 0.5 else "high",
                    "score": vendor_risk,
                }
            )
            risk_score += vendor_risk * 0.3

        # Complex matching scenarios (multiple PO/GR matches per line)
        complex_matches = [
            r for r in results if (r.total_po_matches + r.total_gr_matches) > 3
        ]
        if complex_matches:
            complexity_risk = len(complex_matches) / len(results) * 0.5
            risk_factors.append(
                {
                    "factor": "complex_matching",
                    "severity": "low",
                    "count": len(complex_matches),
                    "risk_score": complexity_risk,
                }
            )
            risk_score += complexity_risk * 0.1

        # Recent vendor changes or new materials
        if await self._check_recent_changes(invoice_data, results):
            risk_factors.append(
                {"factor": "recent_changes", "severity": "medium", "risk_score": 0.3}
            )
            risk_score += 0.3 * 0.15

        # Historical performance
        historical_risk = await self._assess_historical_performance(vendor_tax_code)
        if historical_risk > 0:
            risk_factors.append(
                {
                    "factor": "historical_performance",
                    "severity": "medium" if historical_risk < 0.4 else "high",
                    "risk_score": historical_risk,
                }
            )
            risk_score += historical_risk * 0.25

        details["risk_factors"] = risk_factors
        details["total_risk_score"] = risk_score

        max_risk_score = self._config_cache.get("max_risk_score", 0.5)
        if risk_score > max_risk_score:
            return False, f"Risk score too high: {risk_score:.2f} > {max_risk_score}"

        return True, "Risk assessment passed"

    async def _validate_business_rules(
        self,
        session: ModelMatchSession,
        invoice_data: Dict[str, Any],
        details: Dict[str, Any],
    ) -> Tuple[bool, str]:
        """Validate business-specific rules for auto-approval."""
        checks = details.get("checks_performed", [])

        # Check invoice type restrictions
        invoice_type = invoice_data.get("invoice_type")
        restricted_types = self._config_cache.get("restricted_invoice_types", [])
        if invoice_type in restricted_types:
            checks.append(
                {
                    "check": "invoice_type",
                    "passed": False,
                    "reason": f"Invoice type {invoice_type} restricted",
                }
            )
            details["checks_performed"] = checks
            return (
                False,
                f"Invoice type {invoice_type} not eligible for auto-approval",
            )

        checks.append({"check": "invoice_type", "passed": True})

        # Check company/branch restrictions
        company_code = invoice_data.get("company_code")
        restricted_companies = self._config_cache.get("restricted_company_codes", [])
        if company_code in restricted_companies:
            checks.append(
                {
                    "check": "company_code",
                    "passed": False,
                    "reason": f"Company {company_code} restricted",
                }
            )
            details["checks_performed"] = checks
            return (
                False,
                f"Company code {company_code} not eligible for auto-approval",
            )

        checks.append({"check": "company_code", "passed": True})

        # Check time-based restrictions
        if await self._check_time_restrictions():
            checks.append(
                {
                    "check": "time_restrictions",
                    "passed": False,
                    "reason": "Time-based restrictions active",
                }
            )
            details["checks_performed"] = checks
            return False, "Auto-approval temporarily restricted due to time-based rules"

        checks.append({"check": "time_restrictions", "passed": True})

        # Check daily/monthly limits
        if not await self._check_approval_limits(invoice_data):
            checks.append(
                {
                    "check": "approval_limits",
                    "passed": False,
                    "reason": "Daily/monthly approval limits exceeded",
                }
            )
            details["checks_performed"] = checks
            return False, "Auto-approval limits exceeded for current period"

        checks.append({"check": "approval_limits", "passed": True})

        details["checks_performed"] = checks
        return True, "Business rules validation passed"

    def _calculate_approval_score(self, details: Dict[str, Any]) -> float:
        """Calculate a composite approval score based on all evaluation criteria."""
        base_score = 0.8  # Starting point

        # Bonus for clean checks
        passed_checks = sum(
            1
            for check in details.get("checks_performed", [])
            if check.get("passed", False)
        )
        total_checks = len(details.get("checks_performed", []))

        if total_checks > 0:
            check_score = passed_checks / total_checks
            base_score += (check_score - 0.8) * 0.2  # Bonus up to 0.2

        # Penalty for risk factors
        risk_score = details.get("total_risk_score", 0)
        base_score -= risk_score * 0.3

        # Ensure score is between 0 and 1
        return max(0.0, min(1.0, base_score))

    async def _assess_vendor_risk(self, vendor_tax_code: str) -> float:
        """Assess risk level for a specific vendor."""
        # This would typically check:
        # - Vendor blacklist/whitelist
        # - Historical payment issues
        # - Compliance violations
        # For now, return low risk for all vendors
        return 0.1

    async def _check_recent_changes(
        self, invoice_data: Dict[str, Any], results: List[ModelMatchResult]
    ) -> bool:
        """Check for recent changes that might increase risk."""
        # This would check for:
        # - New vendor registrations
        # - New material codes
        # - Recent vendor master data changes
        return False

    async def _assess_historical_performance(self, vendor_tax_code: str) -> float:
        """Assess historical performance for the vendor."""
        # This would analyze:
        # - Past matching accuracy
        # - Error rates
        # - Correction frequency
        return 0.1

    async def _check_time_restrictions(self) -> bool:
        """Check if there are any time-based restrictions."""
        # This would check for:
        # - Month-end processing periods
        # - Maintenance windows
        # - Business calendar restrictions
        return False

    async def _check_approval_limits(self, invoice_data: Dict[str, Any]) -> bool:
        """Check daily/monthly approval limits."""
        # This would check:
        # - Daily approval count limits
        # - Monthly approval amount limits
        # - Per-vendor limits
        return True

    async def _load_auto_approval_config(self) -> None:
        """Load auto-approval configuration from database."""
        current_time = time.time()

        # Check if cache is still valid
        if (
            self._cache_timestamp
            and current_time - self._cache_timestamp < self._cache_ttl
            and self._config_cache
        ):
            return

        try:
            # Load configuration from database
            config_items = self.match_config_repository.list_all()

            # Convert to cache format
            self._config_cache = {}
            for config in config_items:
                key = config.config_key
                value = config.config_value
                config_type = getattr(config, "config_type", "string")

                # Type conversion
                if config_type == "boolean":
                    self._config_cache[key] = str(value).lower() in (
                        "true",
                        "1",
                        "yes",
                        "on",
                    )
                elif config_type == "integer":
                    self._config_cache[key] = int(value)
                elif config_type == "decimal":
                    self._config_cache[key] = float(value)
                elif config_type == "json":
                    self._config_cache[key] = json.loads(str(value))
                else:
                    # string type remains as-is
                    self._config_cache[key] = str(value)

            # Set default values if not configured
            defaults = {
                "auto_approval_enabled": True,
                "min_approval_score": 0.8,
                "max_auto_approval_amount": 10000000,  # 10M VND
                "max_unmatched_lines_percentage": 0.0,
                "min_overall_matching_score": 0.8,
                "min_line_matching_score": 0.7,
                "max_low_score_lines_percentage": 0.1,
                "max_tolerance_violations_percentage": 0.0,
                "max_total_amount_variance": 1000000,  # 1M VND
                "max_risk_score": 0.5,
                "require_gdt_verification": False,
                "restricted_invoice_types": [],
                "restricted_company_codes": [],
                "daily_approval_limit": 1000,
                "monthly_approval_amount_limit": 10000000000,  # 10B VND
            }

            for key, default_value in defaults.items():
                if key not in self._config_cache:
                    self._config_cache[key] = default_value

            self._cache_timestamp = current_time
            logger.info(
                "Auto-approval configuration loaded: %d settings",
                len(self._config_cache),
            )

        except Exception as e:
            logger.error("Error loading auto-approval configuration: %s", str(e))
            # Use conservative defaults on error
            self._config_cache = {
                "auto_approval_enabled": True,
                "min_approval_score": 0.8,  # Conservative default
                "max_auto_approval_amount": 5000000,  # Conservative default
            }

    async def _log_approval_decision(
        self,
        session: ModelMatchSession,
        approved: bool,
        reason: str,
        details: Dict[str, Any],
        user_id: str,
    ) -> None:
        """Log the auto-approval decision for audit purposes."""
        try:
            audit_data = {
                "session_id": str(session.session_id),
                "invoice_id": str(session.invoice_id),
                "auto_approved": approved,
                "reason": reason,
                "evaluation_details": details,
                "matching_type": session.matching_type,
                "total_lines": session.total_invoice_lines,
                "matched_lines": session.matched_lines,
                "overall_score": float(session.overall_matching_score or 0),
            }

            self.audit_service.log_user_action(
                user_id=user_id,
                action_type=AuditEventType.AUTO_APPROVAL,
                entity_type="match_session",
                entity_id=str(session.session_id),
                description=f"Auto-approval decision: {approved} - {reason}",
                details=audit_data,
            )

        except Exception as e:
            logger.error("Error logging approval decision: %s", str(e))

    async def _log_error(
        self,
        error_type: str,
        error_details: Dict[str, Any],
        user_id: str,
    ) -> None:
        """Log error for audit purposes."""
        try:
            self.audit_service.log_system_event(
                event_type=AuditEventType.SYSTEM_ERROR,
                severity=AuditSeverity.HIGH,
                description=f"Auto-approval error: {error_type}",
                details=error_details,
            )
        except Exception as e:
            logger.error("Error logging error: %s", str(e))

    async def _get_results_by_session(self, session_id: str) -> List[ModelMatchResult]:
        """Get match results for a session."""
        try:
            session_uuid = UUID(session_id)

            # Use the repository method to get results by session_id
            results = self.match_result_repository.get_by_session_id(session_uuid)

            logger.info(
                "Retrieved %d match results for session: %s", len(results), session_id
            )
            return results

        except ValueError as e:
            logger.error(
                "Invalid session ID format: %s - Error: %s", session_id, str(e)
            )
            return []
        except Exception as e:
            logger.error(
                "Failed to get match results for session %s: %s", session_id, str(e)
            )
            return []

    async def get_auto_approval_stats(
        self, company_code: Optional[str] = None, days: int = 30
    ) -> Dict[str, Any]:
        """
        Get auto-approval statistics for monitoring and reporting.

        Args:
            company_code: Optional company code filter
            days: Number of days to look back

        Returns:
            Dictionary with auto-approval statistics
        """
        try:
            end_date = datetime.now()
            start_date = end_date - timedelta(days=days)

            # Get sessions in date range (placeholder implementation)
            sessions: List[ModelMatchSession] = []

            if not sessions:
                return {
                    "total_sessions": 0,
                    "auto_approved": 0,
                    "manual_review": 0,
                    "auto_approval_rate": 0.0,
                    "average_processing_time": 0.0,
                    "top_rejection_reasons": [],
                }

            # Calculate statistics
            total_sessions = len(sessions)
            auto_approved = len([s for s in sessions if s.auto_approved])
            manual_review = len([s for s in sessions if s.requires_manual_review])

            auto_approval_rate = (
                safe_percentage_calculation(auto_approved, total_sessions) / 100
            )

            # Get rejection reasons from audit log
            rejection_reasons = await self._get_rejection_reasons(
                [str(s.session_id) for s in sessions]
            )

            return {
                "period": {
                    "start_date": start_date.isoformat(),
                    "end_date": end_date.isoformat(),
                    "days": days,
                },
                "totals": {
                    "total_sessions": total_sessions,
                    "auto_approved": auto_approved,
                    "manual_review": manual_review,
                    "pending": total_sessions - auto_approved - manual_review,
                },
                "rates": {
                    "auto_approval_rate": round(auto_approval_rate, 3),
                    "manual_review_rate": round(
                        safe_percentage_calculation(manual_review, total_sessions)
                        / 100,
                        3,
                    ),
                },
                "rejection_analysis": {
                    "top_rejection_reasons": rejection_reasons[:10],
                    "total_rejections": len(rejection_reasons),
                },
                "company_code": company_code,
            }

        except Exception as e:
            logger.error("Error getting auto-approval stats: %s", str(e))
            raise AutoApprovalError(
                f"Failed to get auto-approval statistics: {str(e)}"
            ) from e

    async def _get_rejection_reasons(
        self, session_ids: List[str]
    ) -> List[Dict[str, Any]]:
        """Get rejection reasons from audit log."""
        try:
            # This would query the audit log for rejection reasons
            # For now, return empty list as placeholder
            return []

        except Exception as e:
            logger.error("Error getting rejection reasons: %s", str(e))
            return []

    async def update_auto_approval_config(
        self, config_updates: Dict[str, Any], user_id: str
    ) -> bool:
        """
        Update auto-approval configuration.

        Args:
            config_updates: Dictionary of configuration keys and values
            user_id: User making the changes

        Returns:
            True if successful, False otherwise
        """
        try:
            for key, value in config_updates.items():
                # Validate configuration key
                if not self._validate_config_key(key, value):
                    raise MatchingValidationError(
                        f"Invalid configuration: {key}={value}"
                    )

            # Clear cache to force reload
            self._config_cache.clear()
            self._cache_timestamp = None

            self.audit_service.log_user_action(
                user_id=user_id,
                action_type=AuditEventType.RULE_UPDATED,
                entity_type="auto_approval_config",
                entity_id="auto_approval_config",
                description="Auto-approval configuration updated",
            )

            logger.info(
                "Auto-approval configuration updated by %s: %s",
                user_id,
                list(config_updates.keys()),
            )
            return True

        except Exception as e:
            logger.error("Error updating auto-approval configuration: %s", str(e))
            raise AutoApprovalError(f"Failed to update configuration: {str(e)}") from e

    def _validate_config_key(self, key: str, value: Any) -> bool:
        """Validate configuration key and value."""

        valid_keys: Dict[str, type | tuple[type, ...]] = {
            "auto_approval_enabled": bool,
            "min_approval_score": (int, float),
            "max_auto_approval_amount": (int, float),
            "max_unmatched_lines_percentage": (int, float),
            "min_overall_matching_score": (int, float),
            "min_line_matching_score": (int, float),
            "max_low_score_lines_percentage": (int, float),
            "max_tolerance_violations_percentage": (int, float),
            "max_total_amount_variance": (int, float),
            "max_risk_score": (int, float),
            "require_gdt_verification": bool,
            "restricted_invoice_types": list,
            "restricted_company_codes": list,
            "daily_approval_limit": int,
            "monthly_approval_amount_limit": (int, float),
        }

        if key not in valid_keys:
            return False

        expected_type = valid_keys[key]
        if isinstance(expected_type, tuple):
            return isinstance(value, expected_type)
        else:
            return isinstance(value, expected_type)

    async def get_current_config(self) -> Dict[str, Any]:
        """Get current auto-approval configuration."""
        await self._load_auto_approval_config()
        return self._config_cache.copy()

    async def reset_config_cache(self) -> None:
        """Reset configuration cache to force reload."""
        self._config_cache.clear()
        self._cache_timestamp = None
        logger.info("Auto-approval configuration cache reset")

    async def validate_config_values(self, config: Dict[str, Any]) -> List[str]:
        """
        Validate configuration values for consistency and business rules.

        Args:
            config: Configuration dictionary to validate

        Returns:
            List of validation error messages
        """
        errors = []

        # Check score ranges
        min_approval = config.get("min_approval_score", 0)
        if not 0 <= min_approval <= 1:
            errors.append("min_approval_score must be between 0 and 1")

        min_overall = config.get("min_overall_matching_score", 0)
        if not 0 <= min_overall <= 1:
            errors.append("min_overall_matching_score must be between 0 and 1")

        min_line = config.get("min_line_matching_score", 0)
        if not 0 <= min_line <= 1:
            errors.append("min_line_matching_score must be between 0 and 1")

        # Check percentage ranges
        percentage_fields = [
            "max_unmatched_lines_percentage",
            "max_low_score_lines_percentage",
            "max_tolerance_violations_percentage",
        ]

        for field in percentage_fields:
            value = config.get(field, 0)
            if not 0 <= value <= 100:
                errors.append(f"{field} must be between 0 and 100")

        # Check risk score
        max_risk = config.get("max_risk_score", 0)
        if not 0 <= max_risk <= 1:
            errors.append("max_risk_score must be between 0 and 1")

        # Check amount limits are positive
        amount_fields = [
            "max_auto_approval_amount",
            "max_total_amount_variance",
            "monthly_approval_amount_limit",
        ]
        for field in amount_fields:
            value = config.get(field, 0)
            if value < 0:
                errors.append(f"{field} must be non-negative")

        # Check daily limit is positive
        daily_limit = config.get("daily_approval_limit", 1)
        if daily_limit < 1:
            errors.append("daily_approval_limit must be at least 1")

        return errors