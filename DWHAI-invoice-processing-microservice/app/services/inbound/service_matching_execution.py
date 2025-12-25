# app/services/inbound/service_matching_execution.py

"""
Matching Service - High-level business orchestration layer (Refactored)

Changes from old version:
1. Uses refactored engine that works with Dict data from API
2. Converts ORM models to Dict for engine, then back to ORM for DB
3. Uses ERPIntegrationServiceClient to fetch PO/GR data instead of querying DB
4. Adds tolerance check results to database
"""

import asyncio
import json
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple, TypedDict
from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from app.clients.client_erp_integration_service import (
    ERPIntegrationServiceClient,
    get_erp_integration_service_client,
)
from app.core.mapping.vendor_mapper import VendorMappingResult
from app.core.matching.auto_approver import AutoApprover
from app.core.matching.candidate.candidate_finder import CandidateFinder
from app.core.matching.candidate.candidate_ranker import CandidateRanker
from app.core.matching.context.matching_context import (
    MatchingProcessContext,
    PrefetchConfig,
)
from app.core.matching.engine import (
    InvoiceLineMatchResult,
    InvoiceMatchingResult,
    MatchingEngineConfig,
    MatchingType,    
    create_matching_engine,
)
from app.core.matching.line_matching.line_matcher import LineMatcher
from app.core.matching.tolerance_checker import create_tolerance_checker
from app.database.models import ModelMatchGRLink, ModelMatchPOLink, ModelMatchResult
from app.database.models.model_match_rule import ModelMatchRule
from app.database.models.model_match_session import ModelMatchSession
from app.database.repositories import (
    MatchAuditLogRepository,
    MatchCandidateRepository,
    MatchConfigRepository,
    MatchGRLinkRepository,
    MatchPOLinkRepository,
    MatchResultRepository,
    MatchRuleRepository,
    MatchSessionRepository,
)
from app.database.schemas import (
    MatchGRLinkCreate,
    MatchPOLinkCreate,
    MatchSessionCreate,
    MatchSessionUpdate,
)
from app.domain.enums import (
    ApprovalStatusEnum,
    HeaderMatchingStatusEnum,
    ItemMatchingStatusEnum,
    MatchingTypeEnum,
    MatchTypeEnum,
    SessionStatusEnum,
)
from app.services.audit_service import AuditEventType, AuditService, AuditSeverity
from app.services.inbound.service_match_result_creator import MatchResultCreator
from app.services.notification_service import NotificationService
from app.utils.exceptions import (
    BusinessLogicError,
    DataAccessError,
    MatchingEngineError,
    ValidationError,
    VendorMappingError,
)
from app.utils.helpers import json_encoder, safe_float
from app.utils.logging import get_logger

logger = get_logger(__name__)


class ReferenceGroup(TypedDict):
    """Type definition for reference group data"""

    links: List["ModelMatchGRLink"]
    total_quantity: Decimal
    total_amount: Decimal


class BatchMatchingResult:
    """Result of batch matching operation"""

    def __init__(
        self,
        total_invoices: int,
        successful_invoices: int,
        failed_invoices: int,
        individual_results: List["MatchingSessionResult"],
        total_processing_time: float,
        error_summary: Optional[Dict[str, List[Dict[str, str]]]] = None,
    ):
        self.total_invoices = total_invoices
        self.successful_invoices = successful_invoices
        self.failed_invoices = failed_invoices
        self.individual_results = individual_results
        self.total_processing_time = total_processing_time
        self.error_summary = error_summary or {}

    @property
    def overall_success_rate(self) -> float:
        return (
            (self.successful_invoices / self.total_invoices * 100)
            if self.total_invoices > 0
            else 0.0
        )

    @property
    def average_processing_time(self) -> float:
        return (
            (self.total_processing_time / self.total_invoices)
            if self.total_invoices > 0
            else 0.0
        )

    @property
    def total_items_processed(self) -> int:
        return sum(r.total_items for r in self.individual_results)

    @property
    def total_items_matched(self) -> int:
        return sum(r.matched_items for r in self.individual_results)


# ==================== LOGIC HANDLED CLASS ====================


class NoCandidatesFoundError(BusinessLogicError):
    """Raised when no PO candidates are found for matching"""

    def __init__(self, invoice_id: UUID, reason: str):
        self.invoice_id = invoice_id
        self.reason = reason
        super().__init__(f"No PO candidates found for invoice {invoice_id}: {reason}")


class NoMatchesFoundError(BusinessLogicError):
    """Raised when no invoice items could be matched"""

    def __init__(self, session_id: UUID, invoice_id: UUID, reason: str):
        self.session_id = session_id
        self.invoice_id = invoice_id
        self.reason = reason
        super().__init__(
            f"No items matched in session {session_id} for invoice {invoice_id}: {reason}"
        )


# ==================== CONFIGURATION ====================


class MatchingServiceConfig:
    """Configuration for matching service orchestration"""

    def __init__(
        self,
        enable_auto_approval: bool = True,
        enable_notifications: bool = True,
        enable_posting_queue: bool = True,
        session_timeout_minutes: int = 120,
        max_concurrent_sessions: int = 10,
        cleanup_completed_sessions_days: int = 30,
        auto_approval_confidence_threshold: float = 0.90,
        manual_review_notification_threshold: float = 0.60,
        batch_processing_enabled: bool = True,
        max_batch_size: int = 50,
    ):
        self.enable_auto_approval = enable_auto_approval
        self.enable_notifications = enable_notifications
        self.enable_posting_queue = enable_posting_queue
        self.session_timeout_minutes = session_timeout_minutes
        self.max_concurrent_sessions = max_concurrent_sessions
        self.cleanup_completed_sessions_days = cleanup_completed_sessions_days
        self.auto_approval_confidence_threshold = auto_approval_confidence_threshold
        self.manual_review_notification_threshold = manual_review_notification_threshold
        self.batch_processing_enabled = batch_processing_enabled
        self.max_batch_size = max_batch_size


class MatchingSessionResult:
    """Business-level result of a matching session"""

    def __init__(
        self,
        session_id: str,
        invoice_id: str,
        status: str,
        total_items: int,
        matched_items: int,
        auto_approved_items: int,
        unmatched_items: int,
        overall_score: float,
        processing_time_seconds: float,
        auto_approved_for_posting: bool = False,
        requires_manual_review: bool = False,
        error_messages: Optional[List[str]] = None,
        summary: Optional[Dict[str, Any]] = None,
    ):
        self.session_id = session_id
        self.invoice_id = invoice_id
        self.status = status
        self.total_items = total_items
        self.matched_items = matched_items
        self.auto_approved_items = auto_approved_items
        self.unmatched_items = unmatched_items
        self.overall_score = overall_score
        self.processing_time_seconds = processing_time_seconds
        self.auto_approved_for_posting = auto_approved_for_posting
        self.requires_manual_review = requires_manual_review
        self.error_messages = error_messages or []
        self.summary = summary or {}

    @property
    def success_rate(self) -> float:
        return (
            (self.matched_items / self.total_items * 100)
            if self.total_items > 0
            else 0.0
        )

    @property
    def auto_approval_rate(self) -> float:
        return (
            (self.auto_approved_items / self.matched_items * 100)
            if self.matched_items > 0
            else 0.0
        )


# ==================== MAIN SERVICE ====================


class MatchingService:
    """
    High-level matching service (Refactored)

    Handles:
    - Session lifecycle management
    - ORM ↔ Dict conversion for engine
    - Database persistence of results
    - Auto-approval workflows
    - External integrations (posting queue)
    - Audit trails and notifications
    """

    def __init__(
        self,
        db_session: Session,
        config: Optional[MatchingServiceConfig] = None,
        engine_config: Optional[MatchingEngineConfig] = None,
    ):
        self.db_session = db_session
        self.config = config or MatchingServiceConfig()

        # ERP Integration Client
        self.erp_client: ERPIntegrationServiceClient = (
            get_erp_integration_service_client()
        )

        # Initialize engine components
        self._initialize_engine_components(engine_config)

        # Initialize repositories
        self._initialize_repositories()

        # Initialize services
        self._initialize_services()

        # Track active sessions
        self._active_sessions: Dict[str, datetime] = {}

        self._current_batch_context: Optional[MatchingProcessContext] = None

        self._service_stats = {
            "total_sessions_created": 0,
            "total_sessions_completed": 0,
            "total_items_auto_approved": 0,
            "average_session_duration": 0.0,
            "success_rate": 0.0,
        }

        logger.info("MatchingService initialized with refactored engine")

    def _initialize_engine_components(
        self, engine_config: Optional[MatchingEngineConfig]
    ):
        """Initialize matching engine and its components"""
        from app.core.mapping.vendor_mapper import create_vendor_mapper
        from app.core.matching.candidate.filters.company_filter import CompanyFilter
        from app.core.matching.candidate.filters.currency_filter import CurrencyFilter
        from app.core.matching.candidate.filters.vendor_filter import (
            VendorMandatoryFilter,
        )
        from app.core.matching.candidate.scorers.amount_scorer import (
            create_amount_scorer,
        )
        from app.core.matching.candidate.scorers.composite_scorer import (
            create_composite_scorer,
        )
        from app.core.matching.candidate.scorers.date_scorer import create_date_scorer

        # Create candidate finder with filters
        # DONGLM - Xem lại tham số khởi tạo VendorMandatoryFilter có lấy từ rule config không
        vendor_mapper = create_vendor_mapper(db_session=self.db_session)

        self.vendor_mapper = vendor_mapper

        filters = [
            VendorMandatoryFilter(vendor_mapper=vendor_mapper),
            CompanyFilter(),
            CurrencyFilter(),
        ]

        self.candidate_finder = CandidateFinder(
            erp_client=self.erp_client,
            filters=filters,
            stop_on_mandatory_fail=True,
        )

        # Create candidate ranker
        default_scorers = [
            create_date_scorer(),
            create_amount_scorer(),
            # Add futher if need (Example: status_scorer)
        ]
        scorer = create_composite_scorer(scorers=default_scorers)
        self.candidate_ranker = CandidateRanker(
            scorer=scorer,
            save_to_db=True,
        )

        # Create line matcher
        self.line_matcher = LineMatcher()

        # Create tolerance checker
        self.tolerance_checker = create_tolerance_checker(db=self.db_session)

        # Create matching engine
        self.matching_engine = create_matching_engine(
            erp_client=self.erp_client,
            candidate_finder=self.candidate_finder,
            candidate_ranker=self.candidate_ranker,
            line_matcher=self.line_matcher,
            tolerance_checker=self.tolerance_checker,
            config=engine_config or MatchingEngineConfig(),
            db_session=self.db_session,
        )

    def _initialize_repositories(self):
        """Initialize database repositories"""
        self.rule_repo = MatchRuleRepository(self.db_session)
        self.session_repo = MatchSessionRepository(self.db_session)
        self.result_repo = MatchResultRepository(self.db_session)
        self.po_link_repo = MatchPOLinkRepository(self.db_session)
        self.gr_link_repo = MatchGRLinkRepository(self.db_session)
        self.candidate_repo = MatchCandidateRepository(self.db_session)
        self.audit_repo = MatchAuditLogRepository(self.db_session)
        self.result_creator = MatchResultCreator(self.db_session)

    def _initialize_services(self):
        """Initialize supporting services"""
        self.audit_service = AuditService(self.db_session)

        match_config_repo = MatchConfigRepository(self.db_session)
        self.auto_approver = AutoApprover(
            match_config_repository=match_config_repo,
            match_rule_repository=self.rule_repo,
            audit_service=self.audit_service,
            match_result_repository=self.result_repo,
        )

        self.notification_service = (
            NotificationService(db=self.db_session, audit_service=self.audit_service)
            if self.config.enable_notifications
            else None
        )

    # ==================== PUBLIC API ====================

    async def process_invoice_matching(
        self,
        invoice_id: str,
        user_id: Optional[str] = None,
        rule_override: Optional[str] = None,
        matching_type_override: Optional[str] = None,
        force_reprocess: bool = False,
        context: Optional[MatchingProcessContext] = None,
    ) -> MatchingSessionResult:
        """
        Main entry point for invoice matching

        ✅ Create session ONLY after all validations pass
        """
        session_start_time = datetime.now(timezone.utc)
        session_id = str(uuid4())
        session = None  # Track session for cleanup

        try:
            await self._check_concurrent_session_limit()

            if context:
                logger.info(
                    f"Starting invoice matching session {session_id} for invoice {invoice_id} "
                    f"[BATCH MODE - using shared context]"
                )
            else:
                logger.info(
                    f"Starting invoice matching session {session_id} for invoice {invoice_id} "
                    f"[SINGLE MODE - direct API calls]"
                )

            # ✅ Step 1-3: Fetch and validate via API
            invoice_header_dict, invoice_items_list = (
                await self._prepare_and_validate_invoice(
                    invoice_id, force_reprocess, context
                )
            )

            rule = await self._select_and_validate_rule(
                invoice_header_dict, rule_override, context=context
            )

            matching_type = self._determine_matching_type(rule, matching_type_override)

            # ✅ Step 4: Create session with dict data
            session = await self._create_matching_session_validated(
                session_id=session_id,
                invoice_header_dict=invoice_header_dict,
                invoice_items_list=invoice_items_list,
                rule=rule,
                matching_type=matching_type,
                user_id=user_id,
            )
            self._active_sessions[session_id] = session_start_time

            # Step 5: Vendor mapping (using dict)
            mapping_result = await self._map_vendor_with_context(
                invoice_header_dict=invoice_header_dict,
                context=context,
            )

            # Prepare invoice data for engine
            invoice_data = self._prepare_invoice_data_for_engine(invoice_header_dict)

            if mapping_result.vendor_code:
                invoice_data["vendor_code"] = mapping_result.vendor_code
                logger.info(
                    f"Vendor mapped successfully: {mapping_result.match_method} -> {mapping_result.vendor_code}"
                )
            else:
                logger.warning(
                    f"Vendor mapping failed for invoice {invoice_id}. Details: {mapping_result.match_details}"
                )
                raise NoCandidatesFoundError(
                    invoice_id=UUID(invoice_id),
                    reason=f"Vendor mapping failed: {mapping_result.match_details}",
                )

            # Prepare items data for engine
            invoice_items_data = self._prepare_invoice_items_for_engine(
                invoice_items_list
            )
            rule_data = self._convert_rule_to_dict(rule)

            # Step 6: Execute core matching WITH validation
            core_result = await self._execute_core_matching(
                invoice_data=invoice_data,
                invoice_items_data=invoice_items_data,
                rule_data=rule_data,
                matching_type_override=matching_type_override,
                session_id=UUID(session_id),
                user_id=user_id,
                invoice_id=invoice_id,
                context=context,
            )

            # Steps 7: Save results to database
            await self._save_core_results_to_db(
                session_id=UUID(session_id), core_result=core_result, context=context
            )

            # Step 8: Apply business logic and auto-approval
            await self._apply_auto_approval_logic(
                session=session,
                result=core_result,
                rule=rule,
                invoice_data=invoice_data,
                context=context,
            )

            # Step 9: Post-matching workflows
            await self._execute_post_matching_workflows(
                session=session, result=core_result, context=context
            )

            # Step 10: Finalize session
            session_result = await self._finalize_matching_session(
                session, core_result, session_start_time
            )

            logger.info(
                f"✅ Invoice matching completed for {invoice_id}: "
                f"{session_result.success_rate:.1f}% success rate, "
                f"{session_result.matched_items}/{session_result.total_items} items matched"
            )

            return session_result

        except NoCandidatesFoundError as e:
            # ✅ Handle no candidates gracefully
            logger.warning(f"No candidates found: {e}")
            if session:
                await self._handle_no_candidates_found(
                    session=session,
                    invoice_id=invoice_id,
                    reason=e.reason,
                    user_id=user_id,
                )
            # Return early result
            return await self._create_no_candidates_result(
                session_id=session_id,
                invoice_id=invoice_id,
                reason=e.reason,
                processing_time=datetime.now(timezone.utc) - session_start_time,
            )

        except NoMatchesFoundError as e:
            # ✅ Handle no matches gracefully
            logger.warning(f"No matches found: {e}")
            if session:
                await self._handle_no_matches_found(
                    session=session,
                    invoice_id=invoice_id,
                    reason=e.reason,
                    user_id=user_id,
                )
            # Return early result
            return await self._create_no_matches_result(
                session_id=session_id,
                invoice_id=invoice_id,
                reason=e.reason,
                processing_time=datetime.now(timezone.utc) - session_start_time,
            )

        except Exception as e:
            logger.error(f"Invoice matching failed: {e}", exc_info=True)
            if session:
                await self._handle_matching_failure(session_id, invoice_id, e, user_id)
            raise MatchingEngineError(f"Invoice matching failed: {e}") from e

        finally:
            self._active_sessions.pop(session_id, None)

    # ==================== CORE MATCHING ====================

    async def _execute_core_matching(
        self,
        invoice_data: Dict[str, Any],
        invoice_items_data: List[Dict[str, Any]],
        rule_data: Dict[str, Any],
        matching_type_override: Optional[str],
        session_id: UUID,
        user_id: Optional[str],
        invoice_id: str,
        context: Optional[MatchingProcessContext] = None,
    ) -> InvoiceMatchingResult:
        """
        Execute core matching through the engine WITH validation

        ✅ Validates:
        1. Candidates were found
        2. At least some items matched

        Raises:
            NoCandidatesFoundError: If no PO candidates found
            NoMatchesFoundError: If no items could be matched
        """
        try:
            # Convert matching type
            matching_type = None
            if matching_type_override:
                matching_type = MatchingType(matching_type_override)

            logger.info(
                f"Executing core matching for invoice {invoice_id} with "
                f"{len(invoice_items_data)} items"
            )

            # Call engine
            core_result = await self.matching_engine.match_invoice(
                invoice_data=invoice_data,
                invoice_items=invoice_items_data,
                rule=rule_data,
                matching_type=matching_type,
                session_id=session_id,
                user_id=user_id,
                context=context,
            )

            # ✅ Validation 1: Check if any candidates were found
            if not self._has_candidates_in_result(core_result):
                reason = self._determine_no_candidates_reason(core_result)
                logger.warning(
                    f"No PO candidates found for invoice {invoice_id}. Reason: {reason}"
                )
                raise NoCandidatesFoundError(invoice_id=UUID(invoice_id), reason=reason)

            # ✅ Validation 2: Check if any items matched
            if core_result.matched_lines == 0:
                reason = self._determine_no_matches_reason(core_result)
                logger.warning(
                    f"No items matched for invoice {invoice_id}. "
                    f"Total items: {core_result.total_lines}, Reason: {reason}"
                )
                raise NoMatchesFoundError(
                    session_id=session_id,
                    invoice_id=UUID(invoice_id),
                    reason=reason,
                )

            # ✅ Log success metrics
            logger.info(
                f"Core matching completed successfully: "
                f"{core_result.matched_lines}/{core_result.total_lines} items matched, "
                f"overall score: {core_result.overall_score:.2f}"
            )

            return core_result

        except (NoCandidatesFoundError, NoMatchesFoundError):
            # Re-raise business exceptions
            raise
        except Exception as e:
            logger.error(f"Core matching execution failed: {e}", exc_info=True)
            raise

    # ==================== VALIDATION HELPERS ====================

    def _has_candidates_in_result(self, result: InvoiceMatchingResult) -> bool:
        """
        Check if any candidates were found during matching

        Returns:
            True if at least one candidate was found for any item
        """
        # Check if any line result has candidates
        for line_result in result.line_results:
            # If match_result is MATCHED or REVIEW_REQUIRED, candidates were found
            if line_result.matching_status in [
                ItemMatchingStatusEnum.MATCHED,
                ItemMatchingStatusEnum.REVIEW_REQUIRED,
            ]:
                return True

            # Check if best_match_score > 0 (indicates candidates were scored)
            if line_result.best_match_score and line_result.best_match_score > 0:
                return True

        return False

    def _determine_no_candidates_reason(self, result: InvoiceMatchingResult) -> str:
        """
        Determine specific reason why no candidates were found
        """
        reasons = []

        # Check line results for patterns
        unmatched_count = result.unmatched_lines
        error_count = sum(
            1
            for line in result.line_results
            if line.matching_status == ItemMatchingStatusEnum.PROCESSING_ERROR
        )

        if error_count > 0:
            reasons.append(f"{error_count} items had processing errors")

        if unmatched_count == result.total_lines:
            reasons.append("No PO candidates found for any invoice items")

        # Check for common issues
        if not result.line_results:
            reasons.append("No line results generated")

        # Check candidate finder logs (if available)
        # This would require engine to expose candidate finding stats

        return "; ".join(reasons) if reasons else "Unknown reason"

    def _determine_no_matches_reason(self, result: InvoiceMatchingResult) -> str:
        """
        Determine specific reason why no items matched
        """
        reasons = []

        # Analyze line results
        review_required_count = sum(
            1
            for line in result.line_results
            if line.matching_status == ItemMatchingStatusEnum.REVIEW_REQUIRED
        )

        error_count = sum(
            1
            for line in result.line_results
            if line.matching_status == ItemMatchingStatusEnum.PROCESSING_ERROR
        )

        if review_required_count > 0:
            reasons.append(
                f"{review_required_count} items found candidates but "
                f"didn't meet matching threshold"
            )

        if error_count > 0:
            reasons.append(f"{error_count} items had processing errors")

        # Check scores
        if result.overall_score < 0.5:
            reasons.append(f"Overall score too low: {result.overall_score:.2f}")

        return "; ".join(reasons) if reasons else "Unknown reason"

    # ==================== EARLY EXIT HANDLERS ====================

    async def _handle_no_candidates_found(
        self,
        session: ModelMatchSession,
        invoice_id: str,
        reason: str,
        user_id: Optional[str],
    ):
        """
        Handle case when no PO candidates are found

        Actions:
        1. Update session status to FAILED
        2. Update invoice status to NO_CANDIDATES
        3. Send notification
        4. Log audit event
        """
        try:
            logger.info(f"Handling no candidates for session {session.session_id}")

            # 1. Update session
            session_update = MatchSessionUpdate(
                session_status=SessionStatusEnum.FAILED,
                completed_at=datetime.now(timezone.utc),
                matched_lines=0,
                unmatched_lines=session.total_invoice_lines,
                overall_matching_score=Decimal("0.0"),
            )
            self.session_repo.update(session.session_id, session_update, "system")

            # 2. Update invoice status
            update_data = {
                "matching_status": HeaderMatchingStatusEnum.NO_CANDIDATES_FOUND.value,
                "updated_by": user_id or "system",
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }

            await self.erp_client.update_invoice_header(
                invoice_id=invoice_id,
                update_data=update_data,
            )

            # 3. Send notification
            if self.notification_service:
                await self.notification_service.send_no_candidates_notification(
                    invoice_id=UUID(invoice_id),
                    session_id=session.session_id,
                    reason=reason,
                )

            # 4. Log audit
            self.audit_service.log_system_event(
                event_type=AuditEventType.MATCHING_NO_CANDIDATES,
                severity=AuditSeverity.MEDIUM,
                description=f"No PO candidates found for invoice {invoice_id}",
                details={
                    "session_id": str(session.session_id),
                    "invoice_id": invoice_id,
                    "reason": reason,
                    "action": "early_exit_no_candidates",
                },
            )

            logger.info(
                f"✅ No candidates handling completed for session {session.session_id}"
            )

        except Exception as e:
            logger.error(f"Failed to handle no candidates: {e}", exc_info=True)

    async def _handle_no_matches_found(
        self,
        session: ModelMatchSession,
        invoice_id: str,
        reason: str,
        user_id: Optional[str],
    ):
        """
        Handle case when candidates found but no items matched

        Actions:
        1. Update session status to COMPLETED (but with 0 matches)
        2. Update invoice status to UNMATCHED
        3. Send notification
        4. Log audit event
        """
        try:
            logger.info(f"Handling no matches for session {session.session_id}")

            # 1. Update session
            session_update = MatchSessionUpdate(
                session_status=SessionStatusEnum.COMPLETED,
                completed_at=datetime.now(timezone.utc),
                matched_lines=0,
                unmatched_lines=session.total_invoice_lines,
                overall_matching_score=Decimal("0.0"),
            )
            self.session_repo.update(session.session_id, session_update, "system")

            # 2. Update invoice status
            update_data = {
                "matching_status": HeaderMatchingStatusEnum.UNMATCHED.value,
                "updated_by": user_id or "system",
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }

            await self.erp_client.update_invoice_header(
                invoice_id=invoice_id,
                update_data=update_data,
            )

            # 3. Send notification
            if self.notification_service:
                await self.notification_service.send_no_matches_notification(
                    invoice_id=UUID(invoice_id),
                    session_id=session.session_id,
                    reason=reason,
                )

            # 4. Log audit
            self.audit_service.log_system_event(
                event_type=AuditEventType.MATCHING_NO_MATCHES,
                severity=AuditSeverity.MEDIUM,
                description=f"No items matched for invoice {invoice_id}",
                details={
                    "session_id": str(session.session_id),
                    "invoice_id": invoice_id,
                    "reason": reason,
                    "action": "early_exit_no_matches",
                },
            )

            logger.info(
                f"✅ No matches handling completed for session {session.session_id}"
            )

        except Exception as e:
            logger.error(f"Failed to handle no matches: {e}", exc_info=True)

    # ==================== EARLY EXIT RESULT BUILDERS ====================

    async def _create_no_candidates_result(
        self,
        session_id: str,
        invoice_id: str,
        reason: str,
        processing_time: timedelta,
    ) -> MatchingSessionResult:
        """Create result object for no candidates case"""
        return MatchingSessionResult(
            session_id=session_id,
            invoice_id=invoice_id,
            status="failed",
            total_items=0,
            matched_items=0,
            auto_approved_items=0,
            unmatched_items=0,
            overall_score=0.0,
            processing_time_seconds=processing_time.total_seconds(),
            auto_approved_for_posting=False,
            requires_manual_review=True,
            error_messages=[f"No PO candidates found: {reason}"],
            summary={
                "early_exit": "no_candidates_found",
                "reason": reason,
                "action_required": "Check vendor mapping and PO data availability",
            },
        )

    async def _create_no_matches_result(
        self,
        session_id: str,
        invoice_id: str,
        reason: str,
        processing_time: timedelta,
    ) -> MatchingSessionResult:
        """Create result object for no matches case"""
        return MatchingSessionResult(
            session_id=session_id,
            invoice_id=invoice_id,
            status="completed",
            total_items=0,  # Would need to get from session
            matched_items=0,
            auto_approved_items=0,
            unmatched_items=0,  # Would need to get from session
            overall_score=0.0,
            processing_time_seconds=processing_time.total_seconds(),
            auto_approved_for_posting=False,
            requires_manual_review=True,
            error_messages=[f"No items matched: {reason}"],
            summary={
                "early_exit": "no_matches_found",
                "reason": reason,
                "action_required": "Review matching rules and thresholds",
            },
        )

    # ==================== DATABASE PERSISTENCE ====================

    async def _save_core_results_to_db(
        self,
        session_id: UUID,
        core_result: InvoiceMatchingResult,
        context: Optional["MatchingProcessContext"] = None,
    ):
        """
        Save core matching results to database using MatchResultCreator

        ✅ REFACTORED: Uses service layer instead of direct repo calls

        Handles:
        - ModelMatchResult (main result table)
        - MatchPOLink (invoice-PO links) - 1 to N
        - MatchGRLink (invoice- PO -GR links) - 1 to N to N
        - Updates invoice item status
        - Updates invoice header status
        """
        try:
            logger.info(
                f"Saving {len(core_result.line_results)} line results to database "
                f"(using MatchResultCreator service)"
            )

            item_statuses = {}

            for line_result in core_result.line_results:
                try:
                    # ============================================================
                    # ✅ Use MatchResultCreator service
                    # ============================================================
                    created_result = self.result_creator.create_result_with_links(
                        session_id=session_id,
                        invoice_item_id=line_result.invoice_item_id,
                        line_result=line_result,
                        tolerance_check_result=line_result.tolerance_check_result,
                        created_by="system",
                        context=context,
                    )

                    logger.debug(
                        f"Created match result {created_result.result_id} "
                        f"with {len(line_result.allocated_matches) if line_result.allocated_matches else 0} PO links "
                        f"for invoice item {line_result.invoice_item_id}"
                    )

                    # ============================================================
                    # Update invoice item status
                    # ============================================================
                    item_status = line_result.matching_status

                    await self._update_invoice_item_status(
                        invoice_item_id=line_result.invoice_item_id,
                        status=item_status,
                        session_id=session_id,
                        context=context,
                    )

                    item_statuses[line_result.invoice_item_id] = item_status

                except Exception as e:
                    logger.error(
                        f"Failed to save result for invoice item {line_result.invoice_item_id}: {e}",
                        exc_info=True,
                    )
                    # Continue with other items
                    continue

            # ============================================================
            # Update invoice header status
            # ============================================================
            await self._update_invoice_header_status(
                invoice_id=core_result.invoice_id,
                item_statuses=item_statuses,
                context=context,
            )

            logger.info(
                "✅ Successfully saved all results to database using service layer"
            )

        except Exception as e:
            logger.error(f"Failed to save results to database: {e}", exc_info=True)
            raise

    async def _create_po_link(
        self,
        session_id: UUID,
        line_result: InvoiceLineMatchResult,
        result_id: UUID,
        context: Optional["MatchingProcessContext"] = None,
    ) -> Optional[UUID]:
        """Create PO link record"""
        try:
            # Fetch PO item data from API
            if line_result.po_item_id is None:
                raise

            # ============================================================
            # Try to get PO item from context cache first
            # ============================================================
            po_item_data = None

            if context:
                # ✅ Check cache first
                po_item_data = context.get_po_item(str(line_result.po_item_id))

                if po_item_data:
                    logger.debug(
                        f"✅ PO item cache HIT for link creation: {line_result.po_item_id}"
                    )
                else:
                    logger.debug(
                        f"❌ PO item cache MISS for link creation: {line_result.po_item_id}"
                    )

            # ============================================================
            # Fallback to API if not in cache
            # ============================================================
            if not po_item_data:
                logger.debug(
                    f"Fetching PO item from API for link creation: {line_result.po_item_id}"
                )
                po_item_data = await self.erp_client.get_po_item(
                    str(line_result.po_item_id)
                )

            if not po_item_data:
                logger.warning(
                    f"PO item not found (cache + API): {line_result.po_item_id}"
                )
                return None

            # ============================================================
            # Extract PO header ID
            # ============================================================
            po_id = po_item_data.get("po_id")
            if not po_id:
                logger.error(f"PO item missing po_id: {po_item_data}")
                return None

            # Convert to UUID if needed
            if isinstance(po_id, str):
                po_id = UUID(po_id)

            # Create PO link
            po_link_data = MatchPOLinkCreate(
                session_id=session_id,
                invoice_item_id=line_result.invoice_item_id,
                po_id=po_id,
                po_item_id=line_result.po_item_id,
                result_id=result_id,
                match_score=Decimal(str(line_result.best_match_score)),
                match_type=MatchTypeEnum.AUTO,
                allocated_quantity=(
                    Decimal(str(line_result.allocated_quantity))
                    if line_result.allocated_quantity
                    else None
                ),
                allocated_amount=(
                    Decimal(str(line_result.allocated_amount))
                    if line_result.allocated_amount
                    else None
                ),
            )

            created_po_link = self.po_link_repo.create(po_link_data, "system")
            logger.info(f"Created PO link: {created_po_link.match_id}")

            return created_po_link.match_id

        except Exception as e:
            logger.error(
                f"Error creating PO link for invoice item {line_result.invoice_item_id}: {e}",
                exc_info=True,
            )
            return None

    async def _create_gr_link(
        self,
        session_id: UUID,
        line_result: InvoiceLineMatchResult,
        result_id: UUID,
        po_match_id: Optional[UUID] = None,
        context: Optional["MatchingProcessContext"] = None,
    ) -> Optional[UUID]:
        """Create GR link record"""
        try:
            # Fetch GR item data from API
            if line_result.gr_item_id is None:
                raise

            # ============================================================
            # Try to get GR item from context cache first
            # ============================================================
            gr_item_data = None

            if context:
                # ✅ Check cache first
                gr_item_data = context.get_gr_item(str(line_result.gr_item_id))

                if gr_item_data:
                    logger.debug(
                        f"✅ GR item cache HIT for link creation: {line_result.gr_item_id}"
                    )
                else:
                    logger.debug(
                        f"❌ GR item cache MISS for link creation: {line_result.gr_item_id}"
                    )

            # ============================================================
            # Fallback to API if not in cache
            # ============================================================
            if not gr_item_data:
                logger.debug(
                    f"Fetching GR item from API for link creation: {line_result.gr_item_id}"
                )
                gr_item_data = await self.erp_client.get_gr_item(
                    str(line_result.gr_item_id)
                )

            if not gr_item_data:
                logger.warning(
                    f"GR item not found (cache + API): {line_result.gr_item_id}"
                )
                return None

            # ============================================================
            # Extract GR header ID
            # ============================================================
            gr_id = gr_item_data.get("gr_id")
            if not gr_id:
                logger.error(f"GR item missing gr_id: {gr_item_data}")
                return None

            # Convert to UUID if needed
            if isinstance(gr_id, str):
                gr_id = UUID(gr_id)

            # Create GR link
            gr_link_data = MatchGRLinkCreate(
                session_id=session_id,
                invoice_item_id=line_result.invoice_item_id,
                gr_id=gr_id,
                gr_item_id=line_result.gr_item_id,
                result_id=result_id,
                po_match_id=po_match_id,
                match_score=Decimal(str(line_result.best_match_score)),
                match_type=MatchTypeEnum.AUTO,
                allocated_quantity=(
                    Decimal(str(line_result.allocated_quantity))
                    if line_result.allocated_quantity
                    else None
                ),
                allocated_amount=(
                    Decimal(str(line_result.allocated_amount))
                    if line_result.allocated_amount
                    else None
                ),
            )

            created_gr_link = self.gr_link_repo.create(gr_link_data, "system")
            logger.info(f"Created GR link: {created_gr_link.match_id}")

            return created_gr_link.match_id

        except Exception as e:
            logger.error(
                f"Error creating GR link for invoice item {line_result.invoice_item_id}: {e}",
                exc_info=True,
            )
            return None

    async def _update_invoice_item_status(
        self,
        invoice_item_id: UUID,
        status: ItemMatchingStatusEnum,
        session_id: UUID,
        context: Optional[MatchingProcessContext] = None,
    ):
        """
        Update invoice item matching status via API

        Args:
            invoice_item_id: Invoice item identifier
            status: New matching status
            session_id: Matching session ID

        Raises:
            Exception: If API call fails
        """
        try:
            # Prepare update data
            update_data = {
                "matching_status": status.value,
                "auto_matching_session_id": str(session_id),
                "auto_matched_at": datetime.now(timezone.utc).isoformat(),
                "auto_matched_by": "system",
                "updated_at": datetime.now(timezone.utc).isoformat(),
                "updated_by": "system",
            }

            logger.debug(
                f"Updating invoice item {invoice_item_id} status to {status.value} "
                f"via API"
            )

            # ✅ STEP 1: Update DB via API
            try:
                result = await self.erp_client.update_invoice_item(
                    invoice_item_id=str(invoice_item_id),
                    update_data=update_data,
                )

                if not result:
                    logger.warning(
                        f"API returned None when updating invoice item {invoice_item_id}"
                    )
                    # Don't raise - allow matching to continue
                    return
            except Exception as api_error:
                logger.error(
                    f"Failed to update invoice item {invoice_item_id} via API: {api_error}",
                    exc_info=True,
                )
                # Don't update cache if API failed
                return

            # ✅ STEP 2: Update Cache (Write-Through)
            if context:
                try:
                    # Update multiple fields at once
                    cache_updated = context.update_invoice_item_fields(
                        invoice_item_id=str(invoice_item_id),
                        updates={
                            "matching_status": status.value,
                            "auto_matched_at": update_data["auto_matched_at"],
                            "auto_matched_by": "system",
                        },
                    )

                    if cache_updated:
                        logger.debug(
                            f"✅ Cache write-through: item={invoice_item_id}, "
                            f"matching_status={status.value}"
                        )
                    else:
                        logger.debug(
                            f"Cache write-through skipped: item={invoice_item_id} not cached"
                        )

                except Exception as cache_error:
                    # Non-critical: log warning but don't raise
                    logger.warning(
                        f"⚠️ Cache write-through failed for item {invoice_item_id}: {cache_error}"
                    )

            logger.debug(
                f"Successfully updated invoice item {invoice_item_id} status to {status.value}"
            )

        except Exception as e:
            logger.error(
                f"Failed to update invoice item {invoice_item_id} via API: {e}",
                exc_info=True,
            )
            # Don't re-raise - allow matching to continue even if update fails
            # The main matching results are already saved in match tables

    async def _update_invoice_header_status(
        self,
        invoice_id: UUID,
        item_statuses: Dict[UUID, ItemMatchingStatusEnum],
        context: Optional[MatchingProcessContext] = None,
    ):
        """
        Calculate and update invoice header status based on item statuses via API

        Args:
            invoice_id: Invoice header identifier
            item_statuses: Dict mapping item_id to its matching status

        Raises:
            Exception: If API call fails
        """
        try:
            statuses = set(item_statuses.values())

            # Determine header status based on item statuses
            if all(s == ItemMatchingStatusEnum.MATCHED for s in statuses):
                header_status = HeaderMatchingStatusEnum.FULLY_MATCHED
            elif (
                ItemMatchingStatusEnum.MATCHED in statuses
                and ItemMatchingStatusEnum.UNMATCHED in statuses
            ):
                header_status = HeaderMatchingStatusEnum.PARTIALLY_MATCHED
            elif all(s == ItemMatchingStatusEnum.UNMATCHED for s in statuses):
                header_status = HeaderMatchingStatusEnum.UNMATCHED
            elif ItemMatchingStatusEnum.PENDING in statuses:
                header_status = HeaderMatchingStatusEnum.IN_PROGRESS
            else:
                header_status = HeaderMatchingStatusEnum.IN_PROGRESS

            # Prepare update data
            update_data = {
                "matching_status": header_status.value,  # Convert enum to string
                "updated_by": "system",
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }

            logger.info(
                f"Updating invoice header {invoice_id} status to {header_status.value} "
                f"via API (based on {len(item_statuses)} items)"
            )

            # ✅ STEP 1: Update DB via API (existing code - no change)
            try:
                result = await self.erp_client.update_invoice_header(
                    invoice_id=str(invoice_id),
                    update_data=update_data,
                )

                if not result:
                    logger.warning(
                        f"API returned None when updating invoice header {invoice_id}"
                    )
                    return  # Don't update cache if API failed

            except Exception as api_error:
                logger.error(
                    f"Failed to update invoice header {invoice_id} via API: {api_error}",
                    exc_info=True,
                )
                # Don't update cache if API failed
                return

            # ✅ STEP 2: Update Cache (Write-Through) - NEW LOGIC
            if context:
                try:
                    cache_updated = context.update_invoice_header_fields(
                        invoice_id=str(invoice_id),
                        updates=update_data,
                    )

                    if cache_updated:
                        logger.debug(
                            f"✅ Cache write-through: invoice={invoice_id}, "
                            f"matching_status={header_status.value}"
                        )
                    else:
                        logger.debug(
                            f"Cache write-through skipped: invoice={invoice_id} not cached"
                        )

                except Exception as cache_error:
                    # Non-critical: log warning but don't raise
                    logger.warning(
                        f"⚠️ Cache write-through failed for invoice {invoice_id}: {cache_error}"
                    )

            logger.info(
                f"Successfully updated invoice header {invoice_id} status to {header_status.value}"
            )

        except Exception as e:
            logger.error(
                f"Failed to update invoice header {invoice_id} via API: {e}",
                exc_info=True,
            )
            # Don't re-raise - allow matching to continue

    # ==================== CONVERSION HELPERS ====================

    def _convert_rule_to_dict(self, rule: ModelMatchRule) -> Dict[str, Any]:
        """Convert ORM rule to Dict for engine"""
        return {
            "rule_id": str(rule.rule_id),
            "rule_name": rule.rule_name,
            "matching_type": rule.matching_type,
            "company_code": rule.company_code,
            "invoice_type": getattr(rule, "invoice_type", None),
            # Candidate config (filters, scorers)
            "candidate_config": rule.candidate_config or {},
            # Line matching config (scoring weights)
            "line_matching_config": rule.line_matching_config or {},
            # Tolerances
            "tolerances": {
                "quantity_tolerance_percent": getattr(
                    rule, "quantity_tolerance_percent", 5.0
                ),
                "price_tolerance_percent": getattr(
                    rule, "price_tolerance_percent", 2.0
                ),
                "amount_tolerance_percent": getattr(
                    rule, "amount_tolerance_percent", 5.0
                ),
            },
        }    

    async def _map_vendor_with_context(
        self,
        invoice_header_dict: Dict[str, Any],
        context: Optional[MatchingProcessContext] = None,
    ) -> "VendorMappingResult":
        """
        Map vendor with context awareness (Step 2)

        NEW in Step 2:
        - Passes context to vendor_mapper
        - Vendor mapper checks context cache first
        - Logs cache source (context vs internal vs API)

        Args:
            invoice_header_dict: Invoice header data
            context: Optional context with vendor mappings

        Returns:
            VendorMappingResult with vendor_code and match details

        Raises:
            VendorMappingError: If mapping fails critically
        """
        try:
            vendor_tax_code = invoice_header_dict.get("vendor_tax_code")
            vendor_name = invoice_header_dict.get("vendor_name")

            # Log what we're mapping
            logger.debug(
                f"Mapping vendor: tax_code={vendor_tax_code}, "
                f"name={vendor_name[:30] if vendor_name else 'N/A'}, "
                f"context_available={context is not None}"
            )

            # ============================================================
            # MODIFIED: Pass context to vendor mapper
            # ============================================================
            mapping_result = await self.vendor_mapper.map_invoice_vendor(
                vendor_tax_code=vendor_tax_code,
                vendor_name=vendor_name,
                context=context,
            )

            # ============================================================
            # Enhanced logging based on match method
            # ============================================================
            if mapping_result.vendor_code:
                match_source = "❓ Unknown"
                if mapping_result.match_method == "CONTEXT_CACHE":
                    match_source = "🎯 Context Cache"
                elif mapping_result.match_method == "TAX_CODE":
                    match_source = "🔑 Tax Code (API)"
                elif mapping_result.match_method == "NAME_FUZZY":
                    match_source = "🔍 Fuzzy Name (API)"

                logger.info(
                    f"{match_source}: "
                    f"{vendor_tax_code} -> {mapping_result.vendor_code} "
                    f"(confidence: {mapping_result.confidence_score:.1f}%)"
                )
            else:
                logger.warning(
                    f"❌ No vendor mapping found: "
                    f"tax_code={vendor_tax_code}, name={vendor_name[:30] if vendor_name else 'N/A'}"
                )

            return mapping_result

        except Exception as e:
            logger.error(f"Vendor mapping error: {e}", exc_info=True)
            raise VendorMappingError(f"Failed to map vendor: {e}") from e

    # ==================== SESSION MANAGEMENT ====================

    async def _check_concurrent_session_limit(self):
        """Check if we're within concurrent session limits"""
        active_count = len(self._active_sessions)
        if active_count >= self.config.max_concurrent_sessions:
            raise BusinessLogicError(
                f"Maximum concurrent sessions ({self.config.max_concurrent_sessions}) reached"
            )

    async def _prepare_and_validate_invoice(
        self,
        invoice_id: str,
        force_reprocess: bool,
        context: Optional[MatchingProcessContext] = None,
    ) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
        """
        Prepare and validate invoice for matching (Refactored to use API)

        Fetches invoice data from ERP Integration Service API instead of DB query

        Args:
            invoice_id: Invoice header ID
            force_reprocess: Force reprocessing even if already matched

        Returns:
            Tuple of (invoice_header_dict, invoice_items_list)

        Raises:
            ValidationError: If invoice not found or validation fails
            BusinessLogicError: If invoice already processed (without force_reprocess)
        """
        try:
            if context:
                logger.debug(f"🔍 Checking context cache for invoice {invoice_id}...")
                invoice_header = context.get_invoice_header(invoice_id)
                invoice_items = context.get_invoice_items_for_invoice(invoice_id)

                if invoice_header:
                    logger.info(f"✅ Cache HIT: Invoice {invoice_id} found in context")
                    if not invoice_items:
                        raise ValidationError(
                            f"Invoice {invoice_id} items is missing in cache"
                        )

                    invoice_header_dict: Dict[str, Any] = invoice_header
                    invoice_items_list: List[Dict[str, Any]] = invoice_items

                    logger.info(
                        f"Loaded from cache: invoice {invoice_id}, "
                        f"number={invoice_header_dict.get('invoice_number')}, "
                        f"items={len(invoice_items_list)}"
                    )
                else:
                    logger.warning(
                        f"❌ Cache MISS: Invoice {invoice_id} not in context cache, "
                        f"falling back to API"
                    )
                    # Fall through to API fetch below
                    invoice_data = await self.erp_client.get_invoice_by_header_id(
                        invoice_id
                    )
                    if not invoice_data:
                        raise ValidationError(
                            f"Invoice {invoice_id} not found in ERP system"
                        )

                    invoice_header_dict = invoice_data
                    invoice_items_list = invoice_data.get("items", [])
            else:
                # Step 1: Fetch invoice data from API
                logger.info(f"Fetching invoice {invoice_id} from API")

                invoice_data = await self.erp_client.get_invoice_by_header_id(
                    invoice_id
                )

                if not invoice_data:
                    raise ValidationError(
                        f"Invoice {invoice_id} not found in ERP system"
                    )

                # Step 2: Unpack response tuple
                invoice_header_dict = invoice_data
                invoice_items_list = invoice_data.get("items", [])

                logger.info(
                    f"Fetched invoice {invoice_id}: "
                    f"number={invoice_header_dict.get('invoice_number')}, "
                    f"items={len(invoice_items_list)}"
                )

            # Step 3: Validate invoice header
            await self._validate_invoice_header(invoice_header_dict, force_reprocess)

            # Step 4: Validate and filter invoice items
            matchable_items = self._validate_and_filter_invoice_items(
                invoice_items_list, invoice_id
            )

            logger.info(
                f"Invoice {invoice_id} validated successfully: "
                f"{len(matchable_items)}/{len(invoice_items_list)} matchable items"
            )

            return invoice_header_dict, matchable_items

        except ValidationError:
            # Re-raise validation errors
            raise
        except BusinessLogicError:
            # Re-raise business logic errors
            raise
        except Exception as e:
            logger.error(f"Failed to prepare invoice {invoice_id}: {e}", exc_info=True)
            raise ValidationError(
                f"Failed to fetch/validate invoice {invoice_id}: {str(e)}"
            ) from e

    async def _validate_invoice_header(
        self, invoice_header_dict: Dict[str, Any], force_reprocess: bool
    ) -> None:
        """
        Validate invoice header data

        Args:
            invoice_header_dict: Invoice header data from API
            force_reprocess: Whether to allow reprocessing

        Raises:
            ValidationError: If validation fails
            BusinessLogicError: If already processed without force flag
        """
        # Validate required fields
        invoice_number = invoice_header_dict.get("invoice_number")
        if not invoice_number:
            raise ValidationError(
                f"Invoice {invoice_header_dict.get('invoice_id')} missing invoice_number"
            )

        # Validate vendor tax code
        vendor_tax_code = invoice_header_dict.get("vendor_tax_code")
        if not vendor_tax_code:
            raise ValidationError(f"Invoice {invoice_number} missing vendor_tax_code")

        # Validate company code
        company_code = invoice_header_dict.get("company_code")
        if not company_code:
            raise ValidationError(f"Invoice {invoice_number} missing company_code")

        # Check if already processed
        if not force_reprocess:
            matching_status = invoice_header_dict.get("matching_status")

            # Check for various "already processed" statuses
            processed_statuses = [
                "FULLY_MATCHED",
                "fully_matched",
                "matched",
                "MATCHED",
            ]

            if matching_status in processed_statuses:
                raise BusinessLogicError(
                    f"Invoice {invoice_number} already processed "
                    f"(status: {matching_status}) - use force_reprocess=True to override"
                )

        # Validate amounts (optional but recommended)
        total_amount = invoice_header_dict.get("total_amount_after_vat")
        if total_amount is not None:
            try:
                amount_value = float(total_amount)
                if amount_value <= 0:
                    logger.warning(
                        f"Invoice {invoice_number} has non-positive amount: {amount_value}"
                    )
            except (ValueError, TypeError):
                logger.warning(
                    f"Invoice {invoice_number} has invalid amount format: {total_amount}"
                )

        # Validate issued date
        issued_date = invoice_header_dict.get("issued_date")
        if issued_date:
            try:
                # If string, try parsing
                if isinstance(issued_date, str):
                    datetime.fromisoformat(issued_date.replace("Z", "+00:00"))
            except (ValueError, AttributeError):
                logger.warning(
                    f"Invoice {invoice_number} has invalid issued_date format: {issued_date}"
                )

        logger.debug(f"Invoice header validation passed for {invoice_number}")

    def _validate_and_filter_invoice_items(
        self, invoice_items_list: List[Dict[str, Any]], invoice_id: str
    ) -> List[Dict[str, Any]]:
        """
        Validate and filter invoice items for matching

        Args:
            invoice_items_list: List of invoice items from API
            invoice_id: Parent invoice ID for error messages

        Returns:
            List of matchable items (quantity > 0)

        Raises:
            ValidationError: If no items or no matchable items found
        """
        # Validate items exist
        if not invoice_items_list:
            raise ValidationError(f"Invoice {invoice_id} has no line items")

        # Filter matchable items
        matchable_items = []

        for item in invoice_items_list:
            # Validate required fields
            if not self._is_item_valid(item, invoice_id):
                continue

            # Filter by quantity
            quantity = item.get("quantity")
            if quantity is None:
                logger.warning(
                    f"Invoice {invoice_id} item {item.get('invoice_item_id')} "
                    f"missing quantity, skipping"
                )
                continue

            try:
                quantity_value = float(quantity)
                if quantity_value > 0:
                    matchable_items.append(item)
                else:
                    logger.debug(
                        f"Invoice {invoice_id} item {item.get('line_number')} "
                        f"has zero/negative quantity: {quantity_value}, skipping"
                    )
            except (ValueError, TypeError):
                logger.warning(
                    f"Invoice {invoice_id} item {item.get('line_number')} "
                    f"has invalid quantity format: {quantity}, skipping"
                )

        # Validate we have matchable items
        if not matchable_items:
            raise ValidationError(
                f"Invoice {invoice_id} has no matchable items "
                f"(items with quantity > 0). Total items: {len(invoice_items_list)}"
            )

        logger.info(
            f"Filtered {len(matchable_items)}/{len(invoice_items_list)} matchable items "
            f"for invoice {invoice_id}"
        )

        return matchable_items

    def _is_item_valid(self, item: Dict[str, Any], invoice_id: str) -> bool:
        """
        Validate individual invoice item has required fields

        Args:
            item: Invoice item dict
            invoice_id: Parent invoice ID for logging

        Returns:
            True if item is valid, False otherwise
        """
        # Check invoice_item_id
        if not item.get("invoice_item_id"):
            logger.warning(
                f"Invoice {invoice_id} has item without invoice_item_id, skipping"
            )
            return False

        # Check product name (required for matching)
        if not item.get("product_name"):
            logger.warning(
                f"Invoice {invoice_id} item {item.get('invoice_item_id')} "
                f"missing product_name, skipping"
            )
            return False

        # Check unit price
        unit_price = item.get("unit_price")
        if unit_price is None:
            logger.warning(
                f"Invoice {invoice_id} item {item.get('invoice_item_id')} "
                f"missing unit_price, skipping"
            )
            return False

        try:
            price_value = float(unit_price)
            if price_value < 0:
                logger.warning(
                    f"Invoice {invoice_id} item {item.get('invoice_item_id')} "
                    f"has negative unit_price: {price_value}, skipping"
                )
                return False
        except (ValueError, TypeError):
            logger.warning(
                f"Invoice {invoice_id} item {item.get('invoice_item_id')} "
                f"has invalid unit_price format: {unit_price}, skipping"
            )
            return False

        return True

    async def _select_and_validate_rule(
        self,
        invoice_header_dict: Dict[str, Any],
        rule_override: Optional[str],
        context: Optional[MatchingProcessContext] = None,  # NEW parameter
    ) -> ModelMatchRule:
        """
        Select and validate matching rule

        NEW in Step 2:
        - Checks context.rule_cache first (if invoice already processed in batch)
        - Falls back to DB query if not in context
        - Caches selected rule in context for future use

        Args:
            invoice_header_dict: Invoice header data
            rule_override: Optional rule ID override
            context: Optional context with rule cache

        Returns:
            Selected and validated ModelMatchRule

        Raises:
            ValidationError: If rule not found
            BusinessLogicError: If rule incompatible
        """
        invoice_id = invoice_header_dict.get("invoice_id")

        # ============================================================
        # NEW: Check context cache first
        # ============================================================
        if context and invoice_id:
            try:

                cached_rule = context.get_rule_for_invoice(invoice_id=invoice_id)

                if cached_rule:
                    logger.info(
                        f"🎯 Rule cache HIT: Invoice {invoice_id} -> "
                        f"Rule {cached_rule.rule_id} ({cached_rule.rule_name})"
                    )
                    return cached_rule
                else:
                    logger.debug(f"Rule cache MISS: Invoice {invoice_id}")
            except Exception as e:
                logger.warning(f"Error checking rule cache: {e}")
                # Fall through to normal selection

        # ============================================================
        # EXISTING LOGIC: Rule selection from DB
        # ============================================================
        if rule_override:
            rule = self.rule_repo.get_by_id(UUID(rule_override))
            if not rule:
                raise ValidationError(f"Rule override {rule_override} not found")
            if not self._is_rule_compatible_with_dict(rule, invoice_header_dict):
                raise BusinessLogicError(
                    f"Specified rule {rule_override} is not compatible with invoice"
                )
            logger.info(f"Using rule override: {rule.rule_id} ({rule.rule_name})")
        else:
            # Get applicable rules
            rules = self.rule_repo.get_applicable_rules(
                company_code=invoice_header_dict.get("company_code"),
                branch_code=invoice_header_dict.get("branch_code"),
                department_code=invoice_header_dict.get("department_code"),
                team_code=invoice_header_dict.get("team_code"),
                invoice_type=invoice_header_dict.get("invoice_type"),
            )

            if not rules:
                raise BusinessLogicError("No suitable matching rule found")

            rule = rules[0]  # Take first (highest priority) rule
            logger.info(
                f"Selected rule: {rule.rule_id} ({rule.rule_name}) "
                f"for company={invoice_header_dict.get('company_code')}"
            )

        # ============================================================
        # NEW: Cache selected rule in context (if available)
        # ============================================================
        if context and invoice_id:
            self._cache_rule_in_context(
                context=context,
                invoice_id=invoice_id,
                rule=rule,
            )

        return rule

    def _cache_rule_in_context(
        self,
        context: MatchingProcessContext,
        invoice_id: str,
        rule: ModelMatchRule,
    ) -> None:
        """
        Cache selected rule in context for reuse (Step 2)

        Caches both:
        - Rule object (for rule details)
        - Matching type (for quick access)

        Args:
            context: MatchingProcessContext to cache in
            invoice_id: Invoice identifier
            rule: Selected ModelMatchRule
        """
        try:

            # Determine matching type from rule
            matching_type_str = rule.matching_type or "2way"

            # Cache in context
            context.cache_rule_for_invoice(
                invoice_id=invoice_id,
                rule=rule,
                matching_type=matching_type_str,
            )

            logger.debug(
                f"Cached rule in context: Invoice {invoice_id} -> "
                f"Rule {rule.rule_id}, Type {matching_type_str}"
            )

        except Exception as e:
            # Non-critical error, just log warning
            logger.warning(f"Failed to cache rule in context: {e}")

    def _is_rule_compatible_with_dict(
        self, rule: ModelMatchRule, invoice_header_dict: Dict[str, Any]
    ) -> bool:
        """Check if rule is compatible with invoice (Dict version)"""
        # Check company code
        if rule.company_code and invoice_header_dict.get("company_code"):
            if rule.company_code != invoice_header_dict.get("company_code"):
                return False

        # Check invoice type
        if rule.invoice_type and invoice_header_dict.get("invoice_type"):
            if rule.invoice_type != invoice_header_dict.get("invoice_type"):
                return False

        return True

    async def _create_matching_session_validated(
        self,
        session_id: str,
        invoice_header_dict: Dict[str, Any],  # Changed from ModelInvoiceHeader
        invoice_items_list: List[Dict[str, Any]],  # Changed from List[ModelInvoiceItem]
        rule: ModelMatchRule,
        matching_type: MatchingTypeEnum,
        user_id: Optional[str],
    ) -> ModelMatchSession:
        """
        ✅ Create session with all info already validated and prepared

        This method assumes:
        - invoice_header_dict is valid dict from API
        - invoice_items_list are valid dicts from API
        - rule is selected and compatible
        - matching_type is determined
        """
        try:
            # Count matchable items from dict list
            total_lines = len(
                [
                    item
                    for item in invoice_items_list
                    if safe_float(item.get("quantity") or 0) > 0
                ]
            )

            # Extract invoice_id from dict (handle both string and UUID)
            invoice_id_raw = invoice_header_dict.get("invoice_id")
            if isinstance(invoice_id_raw, str):
                invoice_id = UUID(invoice_id_raw)
            elif isinstance(invoice_id_raw, UUID):
                invoice_id = invoice_id_raw
            else:
                raise ValueError(f"Invalid invoice_id type: {type(invoice_id_raw)}")

            # Create session data
            session_data = MatchSessionCreate(
                session_id=UUID(session_id),
                invoice_id=invoice_id,
                rule_id=rule.rule_id,
                matching_type=matching_type,
                total_invoice_lines=total_lines,
            )

            # Create session in database
            session = self.session_repo.create(session_data, user_id or "system")

            # Track active session
            self._active_sessions[session_id] = datetime.now(timezone.utc)

            # Update statistics
            self._service_stats["total_sessions_created"] += 1

            logger.info(
                f"✅ Created validated session {session_id}: "
                f"invoice={invoice_header_dict.get('invoice_number')}, "
                f"rule={rule.rule_id}, type={matching_type}, lines={total_lines}"
            )

            return session

        except Exception as e:
            logger.error(
                f"Failed to create validated session {session_id}: {e}",
                exc_info=True,
            )
            raise

    def _determine_matching_type(
        self,
        rule: ModelMatchRule,
        matching_type_override: Optional[str] = None,
    ) -> MatchingTypeEnum:
        """
        Determine matching type with clear priority:
        1. Override (if provided and valid)
        2. Rule's matching_type
        3. Default fallback

        ✅ Returns validated MatchingTypeEnum
        """
        # Priority 1: Override
        if matching_type_override:
            try:
                override_type = MatchingTypeEnum(matching_type_override)
                logger.info(
                    f"Using matching_type override: {override_type} "
                    f"(rule has: {rule.matching_type})"
                )
                return override_type
            except ValueError:
                logger.warning(
                    f"Invalid matching_type_override: {matching_type_override}, "
                    f"falling back to rule's type"
                )

        # Priority 2: Rule's matching_type
        if rule.matching_type:
            try:
                rule_type = MatchingTypeEnum(rule.matching_type)
                logger.info(f"Using matching_type from rule: {rule_type}")
                return rule_type
            except ValueError:
                logger.warning(
                    f"Invalid rule.matching_type: {rule.matching_type}, "
                    f"using default"
                )

        # Priority 3: Default
        default_type = MatchingTypeEnum.TWO_WAY
        logger.warning(
            f"No valid matching_type from override or rule, using default: {default_type}"
        )
        return default_type

    # ✅ Bonus: Validation helper
    def _validate_matching_type_compatibility(
        self,
        rule: ModelMatchRule,
        requested_type: Optional[str] = None,
    ) -> None:
        """
        ✅ Optional: Validate if requested matching_type is compatible with rule

        Raises:
            ValidationError: If requested type conflicts with rule constraints
        """
        if not requested_type:
            return

        try:
            requested_enum = MatchingTypeEnum(requested_type)
        except ValueError:
            raise ValidationError(f"Invalid matching_type: {requested_type}")

        # Example business rule: Can't use 3-way if rule is 2-way only
        if (
            rule.matching_type == "TWO_WAY"
            and requested_enum == MatchingTypeEnum.THREE_WAY
        ):
            raise ValidationError(
                f"Rule {rule.rule_id} only supports 2-way matching, "
                f"but 3-way was requested"
            )

        logger.info(
            f"Matching type {requested_enum} is compatible with rule {rule.rule_id}"
        )

    # ==================== AUTO-APPROVAL ====================

    async def _apply_auto_approval_logic(
        self,
        session: ModelMatchSession,
        result: InvoiceMatchingResult,
        rule: ModelMatchRule,
        invoice_data: Dict[str, Any],
        context: Optional[MatchingProcessContext] = None,
    ):
        """
        Apply auto-approval business logic
        """
        if not self.config.enable_auto_approval:
            return

        try:
            # Evaluate for auto-approval with invoice data
            auto_approval_result, reason, details = (
                await self.auto_approver.evaluate_session_for_auto_approval(
                    session=session,
                    invoice_data=invoice_data,
                    user_id="system",
                )
            )

            session.auto_approved = auto_approval_result
            session.requires_manual_review = not auto_approval_result
            session.manual_review_reason = reason if not auto_approval_result else None

            # Update session
            session_update_data = MatchSessionUpdate(
                auto_approved=auto_approval_result,
            )
            self.session_repo.update(session.session_id, session_update_data, "system")

            # ============================================================
            # ✅ MODIFIED SECTION: DB Update + Cache Write-Through
            # ============================================================
            invoice_id = invoice_data.get("invoice_id")
            if invoice_id is None:
                return

            # Determine new approval status
            new_approval_status = (
                ApprovalStatusEnum.APPROVED.value
                if auto_approval_result
                else ApprovalStatusEnum.REVIEW_REQUIRED.value
            )

            # Prepare update data
            update_data = {
                "approval_status": new_approval_status,
                "updated_by": "system",
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }

            # ✅ STEP 1: Update DB via API (existing logic - no change)
            try:
                await self.erp_client.update_invoice_header(
                    invoice_id=invoice_id,
                    update_data=update_data,
                )

                logger.debug(
                    f"✅ DB updated: invoice={invoice_id}, "
                    f"approval_status={new_approval_status}"
                )

            except Exception as db_error:
                logger.error(
                    f"Failed to update invoice header in DB: {db_error}", exc_info=True
                )
                # ✅ IMPORTANT: Don't update cache if DB update failed
                raise

            # ✅ STEP 2: Update Cache (Write-Through) - NEW LOGIC
            if context:
                try:
                    cache_updated = context.update_invoice_header_fields(
                        invoice_id=str(invoice_id),
                        updates=update_data,
                    )

                    if cache_updated:
                        logger.debug(
                            f"✅ Cache write-through: invoice={invoice_id}, "
                            f"approval_status={new_approval_status}"
                        )
                    else:
                        # Invoice not in cache (e.g., cold vendor group)
                        logger.debug(
                            f"Cache write-through skipped: invoice={invoice_id} not cached"
                        )

                except Exception as cache_error:
                    # ✅ IMPORTANT: Cache update failure is NON-CRITICAL
                    # DB is consistent, cache may be stale but acceptable
                    logger.warning(
                        f"⚠️ Cache write-through failed for invoice {invoice_id}: {cache_error}. "
                        f"DB is consistent, but cache may be stale until next prefetch."
                    )
                    # Don't raise - allow workflow to continue

            if auto_approval_result:
                self._service_stats["total_items_auto_approved"] += result.matched_lines

            # Log audit
            self.audit_service.log_user_action(
                user_id="system",
                action_type=AuditEventType.AUTO_APPROVAL,
                entity_type="auto_approval",
                entity_id=str(session.session_id),
                description="Auto-approval evaluation completed",
                details={
                    "session_id": str(session.session_id),
                    "invoice_id": str(session.invoice_id),
                    "invoice_number": invoice_data.get("invoice_number"),
                    "vendor_tax_code": invoice_data.get("vendor_tax_code"),
                    "auto_approved": auto_approval_result,
                    "reason": reason,
                    "approval_score": details.get("approval_score", 0),
                    "total_checks": len(details.get("checks_performed", [])),
                    "passed_checks": sum(
                        1
                        for c in details.get("checks_performed", [])
                        if c.get("passed", False)
                    ),
                    "risk_factors": len(details.get("risk_factors", [])),
                },
            )

            logger.info(
                f"Auto-approval {'approved' if auto_approval_result else 'rejected'} "
                f"for session {session.session_id} (Invoice: {invoice_data.get('invoice_number')}) "
                f"- Score: {details.get('approval_score', 0):.2f}"
            )

        except Exception as e:
            logger.error(f"Auto-approval logic failed: {e}", exc_info=True)
            session.auto_approved = False
            session.requires_manual_review = True
            session.manual_review_reason = f"Auto-approval failed: {str(e)}"

            # Try to update session even on error
            try:
                session_update_data = MatchSessionUpdate(
                    auto_approved=False,
                )
                self.session_repo.update(
                    session.session_id, session_update_data, "system"
                )
            except Exception as update_error:
                logger.error(
                    f"Failed to update session after auto-approval error: {update_error}"
                )

    # ==================== POST-MATCHING WORKFLOWS ====================

    async def _execute_post_matching_workflows(
        self,
        session: ModelMatchSession,
        result: InvoiceMatchingResult,
        context: Optional["MatchingProcessContext"] = None,
    ):
        """Execute post-matching business workflows"""
        # Send notifications
        if self.config.enable_notifications and self.notification_service:
            await self._send_matching_notifications(session, result)

        # Add to posting queue if auto-approved
        if self.config.enable_posting_queue and session.auto_approved:
            try:
                # Fetch invoice via API instead of repo
                invoice_header_dict = await self._get_invoice_for_posting(
                    session.invoice_id, context=context
                )

                if not invoice_header_dict:
                    logger.warning(
                        f"Cannot fetch invoice {session.invoice_id} for posting"
                    )
                    return

                # Check approval status
                approval_status = invoice_header_dict.get("approval_status")
                if (
                    approval_status == ApprovalStatusEnum.APPROVED.value
                    or approval_status == "APPROVED"
                ):
                    queue_id = await self._add_to_posting_queue(
                        session, result, invoice_header_dict, context=context
                    )
                    logger.info(
                        f"Session {session.session_id} added to posting queue: {queue_id}"
                    )
                else:
                    logger.info(
                        f"Session {session.session_id} not added to posting queue - "
                        f"approval_status: {approval_status}"
                    )

            except Exception as e:
                logger.error(
                    f"Failed to add session {session.session_id} to posting queue: {e}",
                    exc_info=True,
                )

    async def _send_matching_notifications(
        self, session: ModelMatchSession, result: InvoiceMatchingResult
    ):
        """Send appropriate notifications based on results"""
        if not self.notification_service:
            return

        try:
            if (
                session.requires_manual_review
                and result.overall_score
                < self.config.manual_review_notification_threshold
            ):
                await self.notification_service.send_matching_completed_notification(
                    session_id=session.session_id,
                    overall_score=result.overall_score,
                    summary={
                        "total_items": result.total_lines,
                        "matched_items": result.matched_lines,
                        "unmatched_items": result.unmatched_lines,
                    },
                )
        except Exception as e:
            logger.error(f"Failed to send notifications: {e}", exc_info=True)

    # ==================== POSTING QUEUE ====================

    async def _get_invoice_for_posting(
        self,
        invoice_id: UUID,
        context: Optional["MatchingProcessContext"] = None,
    ) -> Optional[Dict[str, Any]]:
        """
        Get invoice header for posting validation via API

        Args:
            invoice_id: Invoice header identifier

        Returns:
            Invoice header dict or None if not found
        """
        try:
            logger.debug(f"Getting invoice {invoice_id} for posting...")

            # ============================================================
            # Try to get from context cache first
            # ============================================================
            invoice_header_dict = None

            if context:
                invoice_header = context.get_invoice_header(str(invoice_id))
                if invoice_header:
                    invoice_header_dict = invoice_header
                    logger.debug(f"✅ Invoice cache HIT for posting: {invoice_id}")
                else:
                    logger.debug(f"❌ Invoice cache MISS for posting: {invoice_id}")

            logger.debug(f"Fetching invoice {invoice_id} for posting via API")

            # ============================================================
            # Fallback to API if not in cache
            # ============================================================
            if not invoice_header_dict:
                invoice_data = await self.erp_client.get_invoice_by_header_id(
                    str(invoice_id)
                )

                if not invoice_data:
                    logger.warning(f"Invoice {invoice_id} not found via API")
                    return None

                # Unpack tuple response
                invoice_header_dict = invoice_data

            logger.debug(
                f"Fetched invoice {invoice_id} for posting: "
                f"number={invoice_header_dict.get('invoice_number')}, "
                f"approval_status={invoice_header_dict.get('approval_status')}"
            )

            return invoice_header_dict

        except Exception as e:
            logger.error(
                f"Failed to get invoice {invoice_id} for posting via API: {e}",
                exc_info=True,
            )
            return None

    async def _add_to_posting_queue(
        self,
        session: ModelMatchSession,
        result: InvoiceMatchingResult,
        invoice_header_dict: Dict[str, Any],
        context: Optional["MatchingProcessContext"] = None,
    ) -> str:
        """
        Add approved invoice to posting queue

        Args:
            session: Matching session
            result: Matching result
            invoice_header_dict: Invoice header dict from API (not ORM)

        Returns:
            Queue ID
        """
        try:
            # Create posting queue data
            queue_data = await self._create_posting_queue_data(
                session, result, invoice_header_dict, context=context
            )

            # Save to posting service via API
            queue_id = await self._save_posting_queue_to_api(
                queue_data, session.session_id
            )

            logger.info(f"Posting queue created: {queue_id}")
            return queue_id

        except Exception as e:
            logger.error(f"Failed to add to posting queue: {e}", exc_info=True)
            raise

    async def _create_posting_queue_data(
        self,
        session: ModelMatchSession,
        result: InvoiceMatchingResult,
        invoice_header_dict: Dict[str, Any],
        context: Optional["MatchingProcessContext"] = None,
    ) -> Dict[str, Any]:
        """
        Create posting queue data structure (REFACTORED for 1-N matching)

        ✅ Handles:
        - 1 Invoice Line → N PO Lines
        - 1 PO Line → N GR Lines (split delivery)
        - gr_based_invoice_verification logic
        - Allocated quantities/amounts from links

        Queue Item Logic:
        - If PO Item has gr_based_invoice_verification=True:
        → Create 1 queue item per GR Item (with sap_ref_doc)
        → Use allocated_quantity/amount from match_gr_links
        - If PO Item has gr_based_invoice_verification=False:
        → Create 1 queue item per PO Item (no sap_ref_doc)
        → Use allocated_quantity/amount from match_po_links

        Args:
            session: Matching session
            result: Matching result
            invoice_header_dict: Invoice header dict from API
            context: Optional context for caching

        Returns:
            Dict with header and items for posting queue
        """

        from app.utils.tracer import trace_logger
        trace_logger.info("===== START _create_posting_queue_data =====")
        trace_logger.info("Invoice Header:" + str(invoice_header_dict))
        try:
            # Get matched line items with PO/GR links
            matched_items = await self._get_matched_items_for_posting(
                session.session_id, context=context
            )

            # Determine posting type
            posting_type = self._determine_posting_type(
                result.matching_type, matched_items
            )

            # Get vendor code from first PO
            sap_vendor_code = "UNKNOWN"
            if matched_items:
                first_item = matched_items[0]
                po_links = first_item.get("po_links") or []
                if po_links:
                    po_id = str(po_links[0].po_id)

                    if po_id:
                        # Try cache first
                        po_header_data = None
                        if context:
                            po_header_data = context.get_po_header(po_id)
                            if po_header_data:
                                logger.debug(
                                    f"✅ PO header cache HIT for vendor: {po_id}"
                                )
                            else:
                                logger.debug(
                                    f"❌ PO header cache MISS for vendor: {po_id}"
                                )

                        # Fallback to API
                        if not po_header_data:
                            po_header_data = (
                                await self.erp_client.get_purchase_order_by_id(po_id)
                            )

                        if po_header_data:
                            sap_vendor_code = po_header_data.get(
                                "vendor_code", "UNKNOWN"
                            )

            # ============================================================
            # Create queue header (unchanged)
            # ============================================================
            queue_header = {
                "invoice_id": session.invoice_id,
                "session_id": session.session_id,
                "posting_type": posting_type,
                "posting_priority": self._calculate_posting_priority(
                    invoice_header_dict
                ),
                "sap_company_code": invoice_header_dict.get("company_code"),
                "sap_document_type": self._get_sap_document_type(posting_type),
                "sap_posting_date": datetime.now(timezone.utc).date(),
                "sap_reference": invoice_header_dict.get("invoice_number"),
                "sap_vendor_code": sap_vendor_code,

                "sap_net_amount": invoice_header_dict.get("total_amount_before_vat"),
                "sap_tax_amount": invoice_header_dict.get("total_vat_amount"),
                "sap_gross_amount": invoice_header_dict.get("total_amount_after_vat"),
            }

            # ============================================================
            # ✅ NEW: Create queue items with 1-N expansion logic
            # ============================================================
            queue_items = []
            line_number = 1  # Sequential line number across all items

            for item_data in matched_items:
                # Expand invoice item into queue items based on PO/GR structure
                expanded_items = await self._expand_invoice_item_to_queue_items(
                    item_data=item_data,
                    starting_line_number=line_number,
                    context=context,
                )

                queue_items.extend(expanded_items)
                line_number += len(expanded_items)

            logger.info(
                f"Created posting queue: {len(matched_items)} invoice items → "
                f"{len(queue_items)} queue items"
            )

            return {"header": queue_header, "items": queue_items}

        except Exception as e:
            logger.error(f"Failed to create posting queue data: {e}", exc_info=True)
            raise

    async def _get_matched_items_for_posting(
        self,
        session_id: UUID,
        context: Optional["MatchingProcessContext"] = None,
    ) -> List[Dict[str, Any]]:
        """Get matched invoice items with PO/GR links for posting"""
        try:
            match_results = self.result_repo.get_by_session_id(session_id)
            matched_items = []

            for result in match_results:
                if result.matching_status != ItemMatchingStatusEnum.MATCHED:
                    continue

                # ============================================================
                # Try to get invoice item from context cache first
                # ============================================================
                invoice_item_dict = None

                if context:
                    # Get invoice from cache
                    invoice_item = context.get_invoice_item(str(result.invoice_item_id))

                    if invoice_item:
                        invoice_item_dict = invoice_item
                        logger.debug(
                            f"✅ Invoice item cache HIT: {result.invoice_item_id}"
                        )
                    else:
                        logger.debug(
                            f"❌ Invoice item cache MISS: {result.invoice_item_id}"
                        )

                # ============================================================
                # Fallback to API if not in cache
                # ============================================================
                if not invoice_item_dict:
                    invoice_item_dict = (
                        await self.erp_client.get_invoice_item_by_item_id(
                            str(result.invoice_item_id)
                        )
                    )

                if not invoice_item_dict:
                    logger.warning(
                        f"Invoice item {result.invoice_item_id} not found "
                        f"(cache + API), skipping"
                    )
                    continue

                po_links = self.po_link_repo.get_by_result_id(result_id=result.result_id)
                gr_links = self.gr_link_repo.get_by_result_id(
                    result_id=result.result_id
                )

                item_data = {
                    "match_result": result,
                    "invoice_item": invoice_item_dict,
                    "po_links": po_links,
                    "gr_links": gr_links,
                }
                matched_items.append(item_data)

            return matched_items

        except Exception as e:
            logger.error(
                f"Failed to get matched items for session {session_id}: {e}",
                exc_info=True,
            )
            raise

    # ============================================================
    # ✅ NEW: Core expansion logic
    # ============================================================
    async def _expand_invoice_item_to_queue_items(
        self,
        item_data: Dict[str, Any],
        starting_line_number: int,
        context: Optional["MatchingProcessContext"] = None,
    ) -> List[Dict[str, Any]]:
        """
        Expand 1 invoice item into N queue items based on PO/GR structure

        Expansion Logic:
        - For each PO link:
        - If gr_based_invoice_verification=True → 1 queue item per GR link
        - If gr_based_invoice_verification=False → 1 queue item per PO link

        Args:
            item_data: Dict with invoice_item, po_links, gr_links
            starting_line_number: Starting line number for queue items
            context: Optional context for caching

        Returns:
            List of queue item dicts
        """
        try:
            invoice_item_dict = item_data["invoice_item"]
            po_links = item_data["po_links"]  # List[ModelMatchPOLink]
            gr_links = item_data["gr_links"]  # List[ModelMatchGRLink]
            match_result = item_data["match_result"]

            from app.utils.helpers import json_dumps_pretty
            from app.utils.tracer import trace_logger

            trace_logger.info(
                f"DONGLM-Check po_links\n{'='*80}\n{json_dumps_pretty(po_links)}\n{'='*80}"
            )

            queue_items: list[dict[str, Any]] = []
            current_line_number = starting_line_number

            # ============================================================
            # Process each PO link
            # ============================================================
            for po_link in po_links:
                # Fetch PO item to check gr_based_invoice_verification
                po_item_data = await self._fetch_po_item_with_cache(
                    po_item_id=str(po_link.po_item_id),
                    context=context,
                )

                if not po_item_data:
                    logger.warning(f"PO item not found: {po_link.po_item_id}, skipping")
                    continue

                gr_based = bool(po_item_data.get("gr_based_invoice_verification"))

                # ============================================================
                # Case 1: GR-based → Create 1 queue item per GR link
                # ============================================================
                if gr_based:
                    # Get GR links for this PO link
                    po_gr_links = [
                        gr for gr in gr_links if gr.po_match_id == po_link.match_id
                    ]

                    if not po_gr_links:
                        logger.warning(
                            f"PO item {po_link.po_item_id} is GR-based but has no GR links"
                        )
                        continue

                    result = await self._create_queue_item_from_gr_link(
                        invoice_item_dict=invoice_item_dict,
                        po_link=po_link,
                        gr_links=po_gr_links,
                        po_item_data=po_item_data,
                        match_result=match_result,
                        line_number=current_line_number,
                    )

                    # Xử lý cả 2 trường hợp
                    if isinstance(result, list):
                        queue_items.extend(result)
                        current_line_number += len(result)
                    else:
                        queue_items.append(result)
                        current_line_number += 1

                # ============================================================
                # Case 2: Non-GR-based → Create 1 queue item per PO link
                # ============================================================
                else:
                    queue_item = await self._create_queue_item_from_po_link(
                        invoice_item_dict=invoice_item_dict,
                        po_link=po_link,
                        po_item_data=po_item_data,
                        match_result=match_result,
                        line_number=current_line_number,
                        context=context,
                    )

                    queue_items.append(queue_item)
                    current_line_number += 1

            logger.debug(
                f"Expanded invoice item {invoice_item_dict.get('invoice_item_id')}: "
                f"{len(po_links)} PO links → {len(queue_items)} queue items"
            )

            return queue_items

        except Exception as e:
            logger.error(f"Failed to expand invoice item: {e}", exc_info=True)
            return []

    # ============================================================
    # ✅ NEW: Create queue item from GR link (gr_based=True)
    # ============================================================
    async def _create_queue_item_from_gr_link(
        self,
        invoice_item_dict: Dict[str, Any],
        po_link: "ModelMatchPOLink",
        gr_links: List["ModelMatchGRLink"],
        po_item_data: Dict[str, Any],
        match_result: "ModelMatchResult",
        line_number: int,
    ) -> List[Dict[str, Any]]:
        """
        Create posting queue items from GR links with reference grouping

        ✅ NEW BUSINESS LOGIC (refactored):
        - Groups gr_links by (reference_document_number, reference_item)
        - Aggregates quantities/amounts per reference group
        - Returns N queue items (1 per unique reference)
        - No longer needs context or GR item fetching (data in gr_links)

        Example Flow:
            Input: 7 GR links for 1 PO
            Grouping:
            - ref_doc=5000000257, ref_item=1 → 2 GR links (10 + -10 = 0)
            - ref_doc=5000000268, ref_item=1 → 2 GR links (10 + -10 = 0)
            - ref_doc=5000000270, ref_item=1 → 3 GR links (10 + -4 + 4 = 10)
            Output: 3 queue items (but 2 with qty=0 may be filtered)

        Args:
            invoice_item_dict: Invoice item data
            po_link: PO link for this invoice item
            gr_links: ALL GR links for this invoice item (will filter by PO)
            po_item_data: PO item master data
            match_result: Match result record
            line_number: Starting line number for queue items

        Returns:
            List of queue item dicts (1 per unique reference)
        """
        try:
            # ============================================================
            # Step 1: Filter GR links for this specific PO link
            # ============================================================
            po_gr_links = [gr for gr in gr_links if gr.po_match_id == po_link.match_id]

            if not po_gr_links:
                logger.warning(
                    f"No GR links found for PO link {po_link.match_id}, "
                    f"cannot create queue items"
                )
                return []

            logger.debug(
                f"Processing {len(po_gr_links)} GR links for PO link {po_link.match_id}"
            )

            # ============================================================
            # Step 2: Group by (reference_document_number, reference_item)
            # ============================================================
            # Key: (ref_doc, ref_item), Value: ReferenceGroup
            reference_groups: Dict[tuple[str, str], ReferenceGroup] = defaultdict(
                lambda: ReferenceGroup(
                    links=[],
                    total_quantity=Decimal("0"),
                    total_amount=Decimal("0"),
                )
            )

            for gr_link in po_gr_links:
                # Extract reference fields from GR link model
                ref_doc = getattr(gr_link, "reference_document_number", None)
                ref_item = getattr(gr_link, "reference_item", None)

                # Validate reference data
                if not ref_doc or not ref_item:
                    logger.warning(
                        f"⚠️ GR link {gr_link.match_id} missing reference fields "
                        f"(ref_doc={ref_doc}, ref_item={ref_item}), "
                        f"gr_item_id={gr_link.gr_item_id} - SKIPPING"
                    )
                    continue

                # Create composite key (normalize ref_item to string)
                group_key = (str(ref_doc), str(ref_item))

                # Add to group
                reference_groups[group_key]["links"].append(gr_link)

                # Aggregate quantities/amounts - Convert to Decimal first
                qty_value = gr_link.allocated_quantity
                amt_value = gr_link.allocated_amount

                # Convert to Decimal, handling None and float/int types
                qty = Decimal(str(qty_value)) if qty_value is not None else Decimal("0")
                amt = Decimal(str(amt_value)) if amt_value is not None else Decimal("0")

                reference_groups[group_key]["total_quantity"] += qty
                reference_groups[group_key]["total_amount"] += amt

            if not reference_groups:
                logger.warning(
                    f"❌ No valid reference groups found from {len(po_gr_links)} GR links "
                    f"(all missing reference_document_number or reference_item)"
                )
                return []

            logger.info(
                f"📊 Grouped {len(po_gr_links)} GR links into "
                f"{len(reference_groups)} unique reference(s)"
            )

            # ============================================================
            # Step 3: Create 1 queue item per unique reference
            # ============================================================
            queue_items: List[Dict[str, Any]] = []
            current_line_number = line_number

            for (ref_doc, ref_item), group_data in reference_groups.items():
                try:
                    group_links = group_data["links"]
                    total_quantity = group_data["total_quantity"]
                    total_amount = group_data["total_amount"]

                    # Optional: Skip if net quantity is zero (all movements cancel out)
                    # Uncomment if you want to filter zero-net-movement groups:
                    if total_quantity == 0:
                        logger.debug(
                            f"Skipping reference ({ref_doc}, {ref_item}) with zero net quantity "
                            f"(aggregated from {len(group_links)} GR links)"
                        )
                        continue

                    # ============================================================
                    # Build queue item for this reference group
                    # ============================================================
                    queue_item = {
                        # Basic identifiers
                        "invoice_item_id": invoice_item_dict.get("invoice_item_id"),
                        "result_id": match_result.result_id,
                        "line_number": current_line_number,
                        "line_posting_status": "pending",
                        # ✅ Aggregated quantities/amounts (SUM from group)
                        "sap_quantity": total_quantity,
                        "sap_item_amount": total_amount,
                        # PO references (same for all items in group)
                        "sap_po_number": po_item_data.get("po_number"),
                        "sap_po_item": po_item_data.get("item_number"),
                        # Material/plant info from PO
                        "sap_material_code": po_item_data.get("material_number"),
                        "sap_plant": po_item_data.get("plant"),
                        "sap_po_unit": po_item_data.get("order_unit"),
                        "sap_tax_code": po_item_data.get("tax_code"),
                        # ✅ GR references (from grouping key)
                        "sap_ref_doc": ref_doc,
                        "sap_ref_doc_item": ref_item,
                        # Storage location (use first link's value as representative)
                        "sap_storage_location": "",
                        # GL account fields (null for GR-based posting)
                        "sap_gl_account": po_item_data.get("sap_gl_account"),
                        "sap_cost_center": po_item_data.get("sap_cost_center"),
                        "sap_internal_order": po_item_data.get("sap_internal_order"),
                    }

                    queue_items.append(queue_item)
                    current_line_number += 1

                    logger.debug(
                        f"✅ Created queue item #{current_line_number - 1}: "
                        f"ref_doc={ref_doc}, ref_item={ref_item}, "
                        f"qty={total_quantity}, amt={total_amount} "
                        f"(aggregated from {len(group_links)} GR link(s))"
                    )

                except Exception as item_error:
                    logger.error(
                        f"❌ Failed to create queue item for reference "
                        f"({ref_doc}, {ref_item}): {item_error}",
                        exc_info=True,
                    )
                    # Continue with other groups
                    continue

            # ============================================================
            # Summary log
            # ============================================================
            logger.info(
                f"🎯 Created {len(queue_items)} queue item(s) from "
                f"{len(po_gr_links)} GR link(s) (grouped by reference)"
            )

            return queue_items

        except Exception as e:
            logger.error(
                f"❌ Failed to create queue items from GR links: {e}", exc_info=True
            )
            return []

    # ============================================================
    # ✅ NEW: Create queue item from PO link (gr_based=False)
    # ============================================================
    async def _create_queue_item_from_po_link(
        self,
        invoice_item_dict: Dict[str, Any],
        po_link: "ModelMatchPOLink",
        po_item_data: Dict[str, Any],
        match_result: "ModelMatchResult",
        line_number: int,
        context: Optional["MatchingProcessContext"] = None,
    ) -> Dict[str, Any]:
        """
        Create posting queue item from PO link (for gr_based_invoice_verification=False)

        Uses:
        - Quantities/amounts from match_po_links (allocated_quantity/amount)
        - No GR references (sap_ref_doc null)
        """
        try:
            # ============================================================
            # Build queue item with PO-based data
            # ============================================================
            queue_item = {
                "invoice_item_id": invoice_item_dict.get("invoice_item_id"),
                "result_id": match_result.result_id,
                "line_number": line_number,
                "line_posting_status": "pending",
                # ✅ Use allocated_quantity/amount from PO link
                "sap_quantity": po_link.allocated_quantity,
                "sap_item_amount": po_link.allocated_amount,
                # PO references
                "sap_po_number": po_item_data.get("po_number"),
                "sap_po_item": po_item_data.get("item_number"),
                # Material/plant info from PO
                "sap_material_code": po_item_data.get("material_number"),
                "sap_plant": po_item_data.get("plant"),
                "sap_po_unit": po_item_data.get("order_unit"),
                "sap_tax_code": po_item_data.get("tax_code"),
                # ✅ No GR references (gr_based=False)
                "sap_ref_doc": "",
                "sap_ref_doc_item": "",
                "sap_storage_location": None,
                # GL account fields (null for PO-based)
                "sap_gl_account": None,
                "sap_cost_center": None,
                "sap_internal_order": None,
            }

            return queue_item

        except Exception as e:
            logger.error(
                f"Failed to create queue item from PO link: {e}", exc_info=True
            )
            raise

    # ============================================================
    # ✅ NEW: Cache-aware fetch helpers
    # ============================================================
    async def _fetch_po_item_with_cache(
        self,
        po_item_id: str,
        context: Optional["MatchingProcessContext"] = None,
    ) -> Optional[Dict[str, Any]]:
        """Fetch PO item with context cache check"""
        try:
            # Try cache first
            if context:
                po_item = context.get_po_item(po_item_id)
                if po_item:
                    logger.debug(f"✅ PO item cache HIT: {po_item_id}")
                    return po_item
                else:
                    logger.debug(f"❌ PO item cache MISS: {po_item_id}")

            # Fallback to API
            logger.debug(f"Fetching PO item from API: {po_item_id}")
            return await self.erp_client.get_po_item(po_item_id)

        except Exception as e:
            logger.error(f"Failed to fetch PO item {po_item_id}: {e}")
            return None

    async def _fetch_gr_item_with_cache(
        self,
        gr_item_id: str,
        context: Optional["MatchingProcessContext"] = None,
    ) -> Optional[Dict[str, Any]]:
        """Fetch GR item with context cache check"""
        try:
            # Try cache first
            if context:
                gr_item = context.get_gr_item(gr_item_id)
                if gr_item:
                    logger.debug(f"✅ GR item cache HIT: {gr_item_id}")
                    return gr_item
                else:
                    logger.debug(f"❌ GR item cache MISS: {gr_item_id}")

            # Fallback to API
            logger.debug(f"Fetching GR item from API: {gr_item_id}")
            return await self.erp_client.get_gr_item(gr_item_id)

        except Exception as e:
            logger.error(f"Failed to fetch GR item {gr_item_id}: {e}")
            return None

    async def _create_posting_queue_item(
        self,
        item_data: Dict[str, Any],
        line_number: int,
        context: Optional["MatchingProcessContext"] = None,
    ) -> Dict[str, Any]:
        """
        Create posting queue item from matched data (Updated for dict)

        Args:
            item_data: Dict containing match_result, invoice_item (dict), po_links, gr_links
            line_number: Line number in posting queue

        Returns:
            Dict with posting queue item data
        """
        try:
            invoice_item_dict = item_data["invoice_item"]  # Now a dict
            po_links = item_data["po_links"]
            gr_links = item_data["gr_links"]
            match_result = item_data["match_result"]

            # Base item data - using dict access
            queue_item = {
                "invoice_item_id": invoice_item_dict.get("invoice_item_id"),
                "result_id": match_result.result_id,
                "line_number": line_number,
                "line_posting_status": "pending",
                "sap_item_amount": invoice_item_dict.get("amount_before_vat"),
                "sap_quantity": invoice_item_dict.get("quantity"),
            }

            gr_based_invoice_verification = True

            # Add PO data if available
            if po_links:
                po_link = po_links[0]
                po_item_data = None

                # ⭐ TRY CACHE FIRST
                if context:
                    po_item_data = context.get_po_item(str(po_link.po_item_id))
                    if po_item_data:
                        logger.debug(
                            f"✅ PO item cache HIT for queue: {po_link.po_item_id}"
                        )
                    else:
                        logger.debug(
                            f"❌ PO item cache MISS for queue: {po_link.po_item_id}"
                        )

                # Fallback to API
                if not po_item_data:
                    po_item_data = await self.erp_client.get_po_item(po_link.po_item_id)

                if po_item_data:
                    queue_item.update(
                        {
                            "sap_po_number": po_item_data.get("po_number"),
                            "sap_po_item": po_item_data.get("item_number"),
                            "sap_material_code": po_item_data.get("material_number"),
                            "sap_plant": po_item_data.get("plant"),
                            "sap_po_unit": po_item_data.get("order_unit"),
                            "sap_tax_code": po_item_data.get("tax_code"),
                        }
                    )

                    gr_based_invoice_verification = bool(
                        po_item_data.get("gr_based_invoice_verification")
                    )

            # Add GR data if available
            if gr_links:
                gr_link = gr_links[0]
                gr_item_data = None

                # ⭐ TRY CACHE FIRST
                if context:
                    gr_item_data = context.get_gr_item(str(gr_link.gr_item_id))
                    if gr_item_data:
                        logger.debug(
                            f"✅ GR item cache HIT for queue: {gr_link.gr_item_id}"
                        )
                    else:
                        logger.debug(
                            f"❌ GR item cache MISS for queue: {gr_link.gr_item_id}"
                        )

                # Fallback to API
                if not gr_item_data:
                    gr_item_data = await self.erp_client.get_gr_item(gr_link.gr_item_id)

                if gr_item_data:
                    queue_item.update(
                        {
                            "sap_ref_doc": (
                                gr_item_data.get("material_document_number")
                                if gr_based_invoice_verification
                                else ""
                            ),
                            "sap_ref_doc_item": (
                                str(gr_item_data.get("item_number"))
                                if gr_based_invoice_verification
                                else ""
                            ),
                            "sap_storage_location": gr_item_data.get(
                                "storage_location"
                            ),
                        }
                    )

            # Add GL account for non-PO items
            if not po_links:
                queue_item.update(
                    {
                        "sap_gl_account": None,
                        "sap_cost_center": None,
                        "sap_internal_order": None,
                    }
                )

            return queue_item

        except Exception as e:
            logger.error(f"Failed to create posting queue item: {e}", exc_info=True)
            raise

    def _determine_posting_type(
        self, matching_type: MatchingType, matched_items: List[Dict]
    ) -> str:
        """Determine SAP posting type based on matching results"""
        has_po_matches = any(item["po_links"] for item in matched_items)
        if has_po_matches:
            return "MIRO"  # Material document (MM invoice)
        elif matching_type == MatchingType.TWO_WAY:
            return "FB60"  # Vendor invoice (FI)
        else:
            return "FB01"  # General document (FI)

    def _calculate_posting_priority(
        self, invoice_header_dict: Dict[str, Any]  # Changed from ModelInvoiceHeader
    ) -> int:
        """
        Calculate posting priority (1-10, 1=highest)

        Args:
            invoice_header_dict: Invoice header dict from API

        Returns:
            Priority value (1-10)
        """
        total_amount = invoice_header_dict.get("total_amount_after_vat")

        if total_amount is None:
            return 5  # Default priority

        try:
            amount_value = float(total_amount)

            if amount_value > 100000:
                return 2
            elif amount_value > 50000:
                return 3
            elif amount_value > 10000:
                return 4
            else:
                return 5

        except (ValueError, TypeError):
            logger.warning(
                f"Invalid amount format for priority calculation: {total_amount}"
            )
            return 5  # Default priority

    def _get_sap_document_type(self, posting_type: str) -> str:
        """Get SAP document type based on posting type"""
        type_mapping = {
            "MIRO": "RE",  # Invoice receipt
            "FB60": "KR",  # Vendor invoice
            "FB01": "SA",  # General document
        }
        return type_mapping.get(posting_type, "SA")

    async def _save_posting_queue_to_api(
        self, queue_data: Dict[str, Any], session_id: UUID
    ) -> str:
        """Save posting queue via API call to Posting Service"""
        try:
            header = queue_data["header"]
            queue_create_data = {
                "invoice_id": header["invoice_id"],
                "session_id": str(session_id),
                "posting_type": header["posting_type"],
                "posting_priority": header["posting_priority"],
                "sap_company_code": header["sap_company_code"],
                "sap_document_type": header["sap_document_type"],
                "sap_posting_date": header["sap_posting_date"],
                "sap_reference": header["sap_reference"],
                "sap_vendor_code": header["sap_vendor_code"],
                "sap_net_amount": header["sap_net_amount"],
                "sap_tax_amount": header["sap_tax_amount"],
                "sap_gross_amount": header["sap_gross_amount"],
                "posting_status": "queued",
            }

            items_create_data = []
            for item_data in queue_data["items"]:
                item_create = {
                    "invoice_item_id": item_data["invoice_item_id"],
                    "result_id": item_data["result_id"],
                    "line_number": item_data["line_number"],
                    "line_posting_status": item_data["line_posting_status"],
                    "sap_item_amount": item_data.get("sap_item_amount"),
                    "sap_quantity": item_data.get("sap_quantity"),
                    "sap_po_number": item_data.get("sap_po_number"),
                    "sap_po_item": item_data.get("sap_po_item"),
                    "sap_material_code": item_data.get("sap_material_code"),
                    "sap_plant": item_data.get("sap_plant"),
                    "sap_po_unit": item_data.get("sap_po_unit"),
                    "sap_tax_code": item_data.get("sap_tax_code"),
                    "sap_ref_doc": item_data.get("sap_ref_doc"),
                    "sap_ref_doc_item": item_data.get("sap_ref_doc_item"),
                    "sap_storage_location": item_data.get("sap_storage_location"),
                    "sap_gl_account": item_data.get("sap_gl_account"),
                    "sap_cost_center": item_data.get("sap_cost_center"),
                    "sap_internal_order": item_data.get("sap_internal_order"),
                }
                items_create_data.append(item_create)

            # Serialize with custom encoder
            queue_create_data_request = json.loads(
                json.dumps(queue_create_data, default=json_encoder)
            )
            items_create_data_request = json.loads(
                json.dumps(items_create_data, default=json_encoder)
            )

            # Call Posting Service API
            response = await self.erp_client.create_post_queue(
                queue_data=queue_create_data_request,
                items_data=items_create_data_request,
            )

            queue_id = response.get("queue_id")
            if not queue_id:
                raise RuntimeError("No queue_id returned from Posting Service")

            logger.info(
                f"Created posting queue {queue_id} with {len(items_create_data)} items via API"
            )

            return str(queue_id)

        except Exception as e:
            logger.error(f"Failed to save posting queue via API: {e}", exc_info=True)
            raise

    # ==================== SESSION FINALIZATION ====================

    async def _finalize_matching_session(
        self,
        session: ModelMatchSession,
        result: InvoiceMatchingResult,
        start_time: datetime,
    ) -> MatchingSessionResult:
        """Finalize session with complete business metrics"""
        processing_time = (datetime.now(timezone.utc) - start_time).total_seconds()

        # Update session with final results
        update_data = MatchSessionUpdate(
            session_status=SessionStatusEnum.COMPLETED,
            completed_at=datetime.now(timezone.utc),
            matched_lines=result.matched_lines,
            unmatched_lines=result.unmatched_lines,
            overall_matching_score=Decimal(str(result.overall_score)),
        )
        self.session_repo.update(session.session_id, update_data, "system")

        # Update statistics
        self._service_stats["total_sessions_completed"] += 1

        # Get auto-approved count
        auto_approved_count = await self._count_auto_approved_items(
            str(session.session_id)
        )

        return MatchingSessionResult(
            session_id=str(session.session_id),
            invoice_id=str(session.invoice_id),
            status=session.session_status,
            total_items=result.total_lines,
            matched_items=result.matched_lines,
            auto_approved_items=auto_approved_count,
            unmatched_items=result.unmatched_lines,
            overall_score=result.overall_score,
            processing_time_seconds=processing_time,
            auto_approved_for_posting=session.auto_approved or False,
            requires_manual_review=session.requires_manual_review or False,
        )

    async def _handle_matching_failure(
        self, session_id: str, invoice_id: str, error: Exception, user_id: Optional[str]
    ):
        """Handle matching failures with proper cleanup"""
        try:
            session = self.session_repo.get_by_id(UUID(session_id))
            if session:
                update_data = MatchSessionUpdate(
                    session_status=SessionStatusEnum.FAILED,
                    completed_at=datetime.now(timezone.utc),
                )
                self.session_repo.update(UUID(session_id), update_data, "system")

            # Log error audit
            self.audit_service.log_system_event(
                event_type=AuditEventType.SYSTEM_ERROR,
                severity=AuditSeverity.HIGH,
                description=f"Matching session {session_id} failed",
                details={
                    "error_type": type(error).__name__,
                    "error_message": str(error),
                    "invoice_id": invoice_id,
                    "action": "matching_failed",
                },
            )

        except Exception as audit_error:
            logger.error(f"Failed to log matching failure: {audit_error}")

    async def _count_auto_approved_items(self, session_id: str) -> int:
        """Count auto-approved items in session"""
        try:
            results = self.result_repo.get_by_session_id(UUID(session_id))
            return sum(1 for r in results if getattr(r, "manual_approved", False))
        except Exception:
            return 0

    # ==================== UTILITY METHODS ====================

    def get_service_statistics(self) -> Dict[str, Any]:
        """Get comprehensive service statistics"""
        engine_stats = self.matching_engine.get_performance_stats()
        return {
            "service_stats": self._service_stats.copy(),
            "engine_stats": engine_stats,
            "active_sessions": len(self._active_sessions),
            "configuration": {
                "enable_auto_approval": self.config.enable_auto_approval,
                "enable_notifications": self.config.enable_notifications,
                "enable_posting_queue": self.config.enable_posting_queue,
                "max_concurrent_sessions": self.config.max_concurrent_sessions,
            },
        }

    # ==================== BATCH MATCHING METHOD ====================

    async def process_batch_matching(
        self,
        invoice_ids: List[str],
        user_id: Optional[str] = None,
        rule_override: Optional[str] = None,
        matching_type_override: Optional[str] = None,
        force_reprocess: bool = False,
        max_concurrent: Optional[int] = None,
        enable_context_prefetch: bool = True,
        prefetch_config: Optional[PrefetchConfig] = None,
    ) -> BatchMatchingResult:
        """
        Process multiple invoices in batch with controlled concurrency

        Args:
            invoice_ids: List of invoice IDs to match
            user_id: User initiating the batch
            rule_override: Override matching rule for all invoices
            matching_type_override: Override matching type for all invoices
            force_reprocess: Force reprocessing for already processed invoices
            max_concurrent: Maximum concurrent processing (default: from config)

        Returns:
            BatchMatchingResult with aggregate statistics and individual results
        """
        batch_start_time = datetime.now(timezone.utc)
        context = None  # Track for cleanup

        try:
            # Validate batch request
            if not invoice_ids:
                raise ValidationError("invoice_ids cannot be empty")

            if len(invoice_ids) > self.config.max_batch_size:
                raise ValidationError(
                    f"Batch size {len(invoice_ids)} exceeds maximum {self.config.max_batch_size}"
                )

            if not self.config.batch_processing_enabled:
                raise BusinessLogicError("Batch processing is disabled")

            # Determine concurrency limit
            max_concurrent = max_concurrent or self.config.max_concurrent_sessions
            max_concurrent = min(max_concurrent, 10)  # Hard limit

            logger.info(
                f"Starting batch matching for {len(invoice_ids)} invoices "
                f"with max_concurrent={max_concurrent}"
            )

            # Check if we can start batch (respect concurrent session limit)
            await self._check_batch_can_start(len(invoice_ids), max_concurrent)

            if enable_context_prefetch:
                logger.info("🚀 Creating MatchingProcessContext for batch...")
                context = await self._create_and_prefetch_context(
                    invoice_ids=invoice_ids,
                    prefetch_config=prefetch_config,
                )
                self._current_batch_context = context
                logger.info("✅ Context created and prefetched successfully")
            else:
                logger.info("⚠️ Context prefetch disabled, using direct API calls")

            # Process batch with context
            individual_results = await self._execute_batch_with_context(
                invoice_ids=invoice_ids,
                context=context,
                user_id=user_id,
                rule_override=rule_override,
                matching_type_override=matching_type_override,
                force_reprocess=force_reprocess,
                max_concurrent=max_concurrent,
            )

            # Calculate total processing time
            batch_end_time = datetime.now(timezone.utc)
            total_processing_time = (batch_end_time - batch_start_time).total_seconds()

            if context:
                stats = context.get_statistics_summary()
                logger.info("=" * 70)
                logger.info("📊 BATCH CONTEXT STATISTICS")
                logger.info("=" * 70)
                logger.info(f"Total Invoices: {stats['total_invoices']}")
                logger.info(f"API Calls Made: {stats['api_calls']['total']}")
                logger.info(f"API Calls Saved: {stats['api_calls']['saved']}")
                logger.info(f"Efficiency Gain: {stats['api_calls']['efficiency']}")
                logger.info(
                    f"Overall Cache Hit Rate: {stats['cache_performance']['overall_hit_rate']}"
                )
                logger.info("=" * 70)
                logger.info("Cache Performance Details:")
                logger.info(
                    f"  📥 Invoices: {stats['cache_performance']['invoice_headers']['size']}"
                )
                logger.info(
                    f"  🏢 Vendors: {stats['cache_performance']['vendors']['hit_rate']}"
                )
                logger.info(
                    f"  📋 Rules: {stats['cache_performance']['rules']['hit_rate']}"
                )
                logger.info(
                    f"  📦 PO Headers: {stats['cache_performance']['po_headers']['size']} cached"
                )
                logger.info(
                    f"  📦 PO Items: {stats['cache_performance']['po_items']['size']} cached"
                )
                logger.info("-" * 70)
                logger.info(f"Rules Cached: {stats['prefetch_stats']['rules_cached']}")
                logger.info("=" * 70)

                # Get vendor mapper stats
                vendor_stats = self.vendor_mapper.get_statistics()
                if vendor_stats.get("context_cache_hits", 0) > 0:
                    logger.info(
                        f"🎯 Vendor Mapper - Context Cache Hits: "
                        f"{vendor_stats['context_cache_hits']} "
                        f"({vendor_stats.get('context_cache_hit_rate', 0):.1f}%)"
                    )

            # Aggregate results
            successful_count = sum(
                1 for r in individual_results if r.status in ["completed", "approved"]
            )
            failed_count = len(individual_results) - successful_count

            # Group errors by type
            error_summary = self._aggregate_batch_errors(individual_results)

            # Create batch result
            batch_result = BatchMatchingResult(
                total_invoices=len(invoice_ids),
                successful_invoices=successful_count,
                failed_invoices=failed_count,
                individual_results=individual_results,
                total_processing_time=total_processing_time,
                error_summary=error_summary,
            )

            # Log batch completion
            logger.info(
                f"✅ Batch matching completed: {successful_count}/{len(invoice_ids)} successful, "
                f"total time: {total_processing_time:.2f}s"
            )

            # Log audit event
            self.audit_service.log_user_action(
                user_id=user_id or "system",
                action_type=AuditEventType.MATCHING_COMPLETED,
                entity_type="batch_matching",
                entity_id="batch",
                description=f"Batch matching completed for {len(invoice_ids)} invoices",
                details={
                    "total_invoices": len(invoice_ids),
                    "successful": successful_count,
                    "failed": failed_count,
                    "processing_time": total_processing_time,
                },
            )

            if context:
                stats = context.get_statistics_summary()
                logger.info("=" * 70)
                logger.info("📊 BATCH CONTEXT STATISTICS")
                logger.info("=" * 70)
                # ... existing stats logging ...

                # ✅ ADD: Write-through statistics logging
                wt_stats = stats.get("write_through_stats", {})
                if wt_stats.get("total_operations", 0) > 0:
                    logger.info("-" * 70)
                    logger.info("💾 CACHE WRITE-THROUGH STATISTICS")
                    logger.info("-" * 70)
                    logger.info(
                        f"  Header Updates: {wt_stats['headers']['success']} success, "
                        f"{wt_stats['headers']['failed']} failed, "
                        f"{wt_stats['headers']['skipped']} skipped "
                        f"(Success rate: {wt_stats['headers']['success_rate']:.1f}%)"
                    )
                    logger.info(
                        f"  Item Updates: {wt_stats['items']['success']} success, "
                        f"{wt_stats['items']['failed']} failed, "
                        f"{wt_stats['items']['skipped']} skipped "
                        f"(Success rate: {wt_stats['items']['success_rate']:.1f}%)"
                    )
                    logger.info(f"  Total Operations: {wt_stats['total_operations']}")

                    # ✅ ADD: Alert if high failure rate
                    if (
                        wt_stats["headers"]["success_rate"] < 95.0
                        and wt_stats["headers"]["success"]
                        + wt_stats["headers"]["failed"]
                        > 10
                    ):
                        logger.warning(
                            f"⚠️ High cache write-through failure rate detected: "
                            f"{wt_stats['headers']['success_rate']:.1f}%"
                        )

                logger.info("=" * 70)

            return batch_result

        except Exception as e:
            logger.error(f"Batch matching failed: {e}", exc_info=True)
            raise

        finally:
            # ============================================================
            # CLEANUP CONTEXT
            # ============================================================
            if context:
                logger.info("🧹 Cleaning up batch context...")
                context.cleanup()
                self._current_batch_context = None
                logger.info("✅ Context cleanup completed")

    async def _check_batch_can_start(self, batch_size: int, max_concurrent: int):
        """
        Check if batch can start without exceeding limits

        Raises:
            BusinessLogicError: If batch would exceed concurrent session limit
        """
        active_count = len(self._active_sessions)
        potential_concurrent = min(batch_size, max_concurrent)

        if active_count + potential_concurrent > self.config.max_concurrent_sessions:
            raise BusinessLogicError(
                f"Cannot start batch: would exceed max concurrent sessions "
                f"(active: {active_count}, batch needs: {potential_concurrent}, "
                f"limit: {self.config.max_concurrent_sessions})"
            )

    async def _create_and_prefetch_context(
        self,
        invoice_ids: List[str],
        prefetch_config: Optional[PrefetchConfig] = None,
    ) -> MatchingProcessContext:
        """
        Create context and execute Phase 1-3 prefetching

        Phase 1: Prefetch all invoices in batch
        Phase 2: Batch map all unique vendors
        Phase 3: Prefetch PO headers for hot vendor groups

        Args:
            invoice_ids: List of invoice ID strings
            prefetch_config: Optional prefetch configuration

        Returns:
            Initialized MatchingProcessContext with cached data

        Raises:
            DataAccessError: If prefetch fails critically
        """
        try:
            logger.info(
                f"📦 Creating MatchingProcessContext for {len(invoice_ids)} invoices"
            )

            # Create context with config
            context = MatchingProcessContext(
                invoice_ids=invoice_ids,
                erp_client=self.erp_client,
                vendor_mapper=self.vendor_mapper,
                prefetch_config=prefetch_config
                or PrefetchConfig(
                    enabled=True,
                    min_invoice_count=0,
                    date_range_before_days=180,
                    date_range_after_days=30,
                ),
            )

            # ============================================================
            # PHASE 1: Prefetch Invoices
            # ============================================================
            logger.info("📥 Phase 1: Prefetching all invoices...")
            success = await context.prefetch_all_data()
            if not success:
                logger.warning("⚠️ Phase 1 completed with warnings, but continuing...")
            else:
                logger.info(
                    f"✅ Phase 1 complete: "
                    f"headers={context.invoice_cache.total_headers}, items={context.invoice_cache.total_items} invoices cached"
                )

            # ============================================================
            # PHASE 2: Batch Map Vendors
            # ============================================================
            logger.info("🏢 Phase 2: Batch mapping vendors...")
            mapping_results = await context.batch_map_vendors()
            successful_mappings = sum(
                1 for v in mapping_results.values() if v is not None
            )
            logger.info(
                f"✅ Phase 2 complete: "
                f"{successful_mappings}/{len(mapping_results)} vendors mapped"
            )

            logger.info("📋 Phase 2.5: Caching rules for all invoices...")
            rules_cached = await self._batch_cache_rules(context, invoice_ids)
            logger.info(
                f"✅ Phase 2.5 complete: "
                f"{rules_cached}/{len(invoice_ids)} rules cached"
            )

            # ============================================================
            # PHASE 3: Prefetch PO Headers
            # ============================================================
            logger.info("📋 Phase 3: Prefetching PO headers for hot vendors...")
            prefetch_stats = await context.prefetch_common_po_headers()
            logger.info(
                f"✅ Phase 3 complete: "
                f"{prefetch_stats.get('po_headers_prefetched', 0)} PO headers cached "
                f"for {prefetch_stats.get('groups_prefetched', 0)} vendor groups"
            )

            logger.info("🎉 All prefetch phases completed successfully")
            return context

        except Exception as e:
            logger.error(f"❌ Failed to create/prefetch context: {e}", exc_info=True)
            raise DataAccessError(
                message=f"Context creation failed: {e}",
                error_code="CONTEXT_CREATION_FAILED",
                retryable=True,
            )

    async def _batch_cache_rules(
        self,
        context: MatchingProcessContext,
        invoice_ids: List[str],
    ) -> int:
        """
        Cache rules for all invoices in batch (Step 2 - Phase 2.5)

        Strategy:
        1. For each invoice, select applicable rule
        2. Cache rule + matching_type in context
        3. Group by rule to minimize DB queries

        Args:
            context: MatchingProcessContext to cache rules in
            invoice_ids: List of invoice IDs to process

        Returns:
            Number of rules successfully cached

        Note: Non-critical - failures logged but don't stop processing
        """
        cached_count = 0

        try:
            for invoice_id in invoice_ids:
                try:
                    # Get invoice from context
                    invoice_header = context.get_invoice_header(invoice_id)
                    if not invoice_header:
                        logger.debug(
                            f"Skip rule caching for {invoice_id}: no invoice data"
                        )
                        continue

                    # Select rule (without context to avoid recursion)
                    rule = await self._select_and_validate_rule(
                        invoice_header_dict=invoice_header,
                        rule_override=None,
                        context=None,  # Important: Don't pass context here
                    )

                    # Determine matching type
                    matching_type_str = rule.matching_type or "2way"

                    # Cache in context
                    context.cache_rule_for_invoice(
                        invoice_id=invoice_id,
                        rule=rule,
                        matching_type=matching_type_str,
                    )

                    cached_count += 1
                    logger.debug(
                        f"Cached rule for invoice {invoice_id}: "
                        f"{rule.rule_id} ({rule.rule_name})"
                    )

                except BusinessLogicError as e:
                    # Rule selection failed - log but continue
                    logger.warning(
                        f"⚠️ Could not select rule for invoice {invoice_id}: {e}"
                    )
                    continue

                except Exception as e:
                    # Other error - log but continue
                    logger.error(
                        f"❌ Error caching rule for invoice {invoice_id}: {e}",
                        exc_info=True,
                    )
                    continue

            logger.info(
                f"Rule caching complete: {cached_count}/{len(invoice_ids)} cached"
            )
            return cached_count

        except Exception as e:
            logger.error(f"Batch rule caching failed: {e}", exc_info=True)
            # Return whatever we cached so far
            return cached_count

    async def _execute_batch_with_context(
        self,
        invoice_ids: List[str],
        context: Optional[MatchingProcessContext],
        user_id: Optional[str],
        rule_override: Optional[str],
        matching_type_override: Optional[str],
        force_reprocess: bool,
        max_concurrent: int,
    ) -> List[MatchingSessionResult]:
        """
        Execute batch matching with controlled concurrency and optional context

        NEW in Step 1:
        - Accepts optional context parameter
        - Passes context down to process_invoice_matching()
        - Context enables cache hits for invoice/vendor data

        Args:
            invoice_ids: List of invoice IDs to process
            context: Optional shared context with prefetched data
            (other params unchanged)

        Returns:
            List of MatchingSessionResult for each invoice
        """
        semaphore = asyncio.Semaphore(max_concurrent)

        async def _process_single_with_context(
            invoice_id: str,
        ) -> MatchingSessionResult:
            """Process single invoice with semaphore control and context"""
            async with semaphore:
                try:
                    logger.info(f"[Batch] Processing invoice {invoice_id}")

                    # ============================================================
                    # MODIFIED: Pass context to single invoice processing
                    # ============================================================
                    result = await self.process_invoice_matching(
                        invoice_id=invoice_id,
                        user_id=user_id,
                        rule_override=rule_override,
                        matching_type_override=matching_type_override,
                        force_reprocess=force_reprocess,
                        context=context,
                    )

                    logger.info(
                        f"[Batch] ✅ Completed invoice {invoice_id}: "
                        f"{result.success_rate:.1f}% success rate"
                    )

                    return result

                except ValidationError as e:
                    logger.warning(f"[Batch] Validation error for {invoice_id}: {e}")
                    return self._create_error_result(
                        invoice_id=invoice_id,
                        error_type="validation_error",
                        error_message=str(e),
                    )

                except BusinessLogicError as e:
                    logger.warning(f"[Batch] Business error for {invoice_id}: {e}")
                    return self._create_error_result(
                        invoice_id=invoice_id,
                        error_type="business_error",
                        error_message=str(e),
                    )

                except MatchingEngineError as e:
                    logger.error(f"[Batch] Engine error for {invoice_id}: {e}")
                    return self._create_error_result(
                        invoice_id=invoice_id,
                        error_type="engine_error",
                        error_message=str(e),
                    )

                except Exception as e:
                    logger.error(
                        f"[Batch] Unexpected error for {invoice_id}: {e}",
                        exc_info=True,
                    )
                    return self._create_error_result(
                        invoice_id=invoice_id,
                        error_type="unexpected_error",
                        error_message=str(e),
                    )

        # Create tasks for all invoices
        tasks = [_process_single_with_context(invoice_id) for invoice_id in invoice_ids]

        # Execute all tasks concurrently (semaphore controls actual concurrency)
        results = await asyncio.gather(*tasks, return_exceptions=False)

        return results

    def _create_error_result(
        self,
        invoice_id: str,
        error_type: str,
        error_message: str,
    ) -> MatchingSessionResult:
        """
        Create error result for failed invoice processing

        Returns a MatchingSessionResult with error information
        """
        return MatchingSessionResult(
            session_id="",  # No session created
            invoice_id=invoice_id,
            status="failed",
            total_items=0,
            matched_items=0,
            auto_approved_items=0,
            unmatched_items=0,
            overall_score=0.0,
            processing_time_seconds=0.0,
            auto_approved_for_posting=False,
            requires_manual_review=True,
            error_messages=[f"{error_type}: {error_message}"],
            summary={
                "error_type": error_type,
                "error_message": error_message,
                "batch_processing": True,
            },
        )

    def _aggregate_batch_errors(
        self,
        results: List[MatchingSessionResult],
    ) -> Dict[str, List[Dict[str, str]]]:
        """
        Aggregate errors from batch results by error type

        Returns:
            Dictionary mapping error types to list of invoices with that error
        """
        error_summary: Dict[str, Any] = {}

        for result in results:
            if result.error_messages:
                # Extract error type from first error message
                first_error = result.error_messages[0]
                error_type = "unknown_error"

                if "validation_error" in first_error.lower():
                    error_type = "validation_error"
                elif "business_error" in first_error.lower():
                    error_type = "business_error"
                elif "engine_error" in first_error.lower():
                    error_type = "engine_error"
                elif "no candidates" in first_error.lower():
                    error_type = "no_candidates"
                elif "no matches" in first_error.lower():
                    error_type = "no_matches"

                if error_type not in error_summary:
                    error_summary[error_type] = []

                error_summary[error_type].append(
                    {
                        "invoice_id": result.invoice_id,
                        "session_id": result.session_id,
                        "error": first_error,
                    }
                )

        return error_summary

    # ==================== UPDATED HELPER METHODS ====================

    def _prepare_invoice_data_for_engine(
        self, invoice_header_dict: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Prepare invoice header data for matching engine

        Ensures data types are correct and adds any derived fields

        Args:
            invoice_header_dict: Raw invoice header from API

        Returns:
            Formatted dict for engine consumption
        """
        # Convert invoice_id to string (engine expects string)
        invoice_id = invoice_header_dict.get("invoice_id")
        if isinstance(invoice_id, UUID):
            invoice_id = str(invoice_id)
        elif invoice_id is None:
            raise ValidationError("invoice_id is required")

        # Prepare base data
        engine_data = {
            "invoice_id": invoice_id,
            "invoice_number": invoice_header_dict["invoice_number"],
            "vendor_tax_code": invoice_header_dict["vendor_tax_code"],
            "company_code": invoice_header_dict["company_code"],
            "currency_code": invoice_header_dict.get("currency_code", "VND"),
            "signature_valid": invoice_header_dict.get("signature_valid", False),
            "verified_by_gdt": invoice_header_dict.get("verified_by_gdt", False),
        }

        # Add optional fields
        if "vendor_name" in invoice_header_dict:
            engine_data["vendor_name"] = invoice_header_dict["vendor_name"]

        if "branch_code" in invoice_header_dict:
            engine_data["branch_code"] = invoice_header_dict["branch_code"]

        # Convert amounts to float if present
        if "total_amount_after_vat" in invoice_header_dict:
            total_amount = invoice_header_dict["total_amount_after_vat"]
            if total_amount is not None:
                try:
                    engine_data["total_amount_after_vat"] = float(total_amount)
                except (ValueError, TypeError):
                    logger.warning(f"Invalid total_amount format: {total_amount}")

        # Convert issued_date to isoformat string
        if "issued_date" in invoice_header_dict:
            issued_date = invoice_header_dict["issued_date"]
            if issued_date:
                if isinstance(issued_date, datetime):
                    engine_data["issued_date"] = issued_date.isoformat()
                elif isinstance(issued_date, str):
                    engine_data["issued_date"] = issued_date

        return engine_data

    def _prepare_invoice_items_for_engine(
        self, invoice_items_list: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """
        Prepare invoice items data for matching engine

        Args:
            invoice_items_list: Raw invoice items from API

        Returns:
            Formatted list of dicts for engine consumption
        """
        engine_items = []

        for item in invoice_items_list:
            # Convert IDs to strings
            invoice_item_id = item.get("invoice_item_id")
            if isinstance(invoice_item_id, UUID):
                invoice_item_id = str(invoice_item_id)

            invoice_id = item.get("invoice_id")
            if isinstance(invoice_id, UUID):
                invoice_id = str(invoice_id)

            # Prepare base item data
            engine_item = {
                "invoice_item_id": invoice_item_id,
                "invoice_id": invoice_id,
                "line_number": item.get("line_number"),
                "product_name": item["product_name"],
            }

            # Add optional fields
            if "product_code" in item:
                engine_item["product_code"] = item["product_code"]

            if "unit_name" in item:
                engine_item["unit_name"] = item["unit_name"]

            # Convert numeric fields to float
            numeric_fields = [
                "quantity",
                "unit_price",
                "amount_before_vat",
                "amount_after_vat",
            ]

            for field in numeric_fields:
                if field in item and item[field] is not None:
                    try:
                        engine_item[field] = float(item[field])
                    except (ValueError, TypeError):
                        logger.warning(
                            f"Invalid {field} format for item {invoice_item_id}: {item[field]}"
                        )

            engine_items.append(engine_item)

        return engine_items


# ==================== FACTORY FUNCTIONS ====================


def create_matching_service(
    db_session: Session,
    service_config: Optional[MatchingServiceConfig] = None,
    engine_config: Optional[MatchingEngineConfig] = None,
) -> MatchingService:
    """Create MatchingService with specified configurations"""
    return MatchingService(db_session, service_config, engine_config)


def create_production_matching_service(db_session: Session) -> MatchingService:
    """Create production-ready MatchingService"""
    service_config = MatchingServiceConfig(
        enable_auto_approval=True,
        enable_notifications=True,
        enable_posting_queue=True,
        session_timeout_minutes=180,
        max_concurrent_sessions=15,
        cleanup_completed_sessions_days=45,
        auto_approval_confidence_threshold=0.92,
        manual_review_notification_threshold=0.65,
        batch_processing_enabled=True,
        max_batch_size=100,
    )

    engine_config = MatchingEngineConfig(
        default_score_threshold=0.80,
        perfect_match_threshold=0.95,
        batch_size=50,
        enable_parallel_processing=True,
        max_candidates_per_item=8,
        enable_tolerance_check=True,
        tolerance_strict_mode=True,
    )

    return MatchingService(db_session, service_config, engine_config)


def create_development_matching_service(db_session: Session) -> MatchingService:
    """Create development-friendly MatchingService"""
    service_config = MatchingServiceConfig(
        enable_auto_approval=False,  # Disable for debugging
        enable_notifications=False,  # Reduce noise in dev
        enable_posting_queue=False,  # Don't post in development
        session_timeout_minutes=60,
        max_concurrent_sessions=3,
        cleanup_completed_sessions_days=7,
        auto_approval_confidence_threshold=0.95,
        manual_review_notification_threshold=0.5,
        batch_processing_enabled=False,
        max_batch_size=10,
    )

    engine_config = MatchingEngineConfig(
        default_score_threshold=0.65,
        perfect_match_threshold=0.90,
        batch_size=5,
        enable_parallel_processing=False,  # Easier debugging
        max_candidates_per_item=20,
        enable_tolerance_check=True,
        tolerance_strict_mode=False,
    )

    return MatchingService(db_session, service_config, engine_config)
