"""
Session Service Module

Business logic for managing matching sessions
"""

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Dict, List, Optional
from uuid import UUID

from sqlalchemy.orm import Session

from app.database.models import ModelMatchSession
from app.database.repositories import (
    MatchAuditLogRepository,
    MatchPOLinkRepository,
    MatchResultRepository,
    MatchSessionRepository,
)
from app.database.schemas import (
    MatchSessionCreate,
    MatchSessionUpdate,
)
from app.domain.enums import MatchingTypeEnum, SessionStatusEnum
from app.services.audit_service import AuditEventType, AuditService, AuditSeverity
from app.services.inbound.service_matching_execution import MatchingService
from app.utils.exceptions import (
    BusinessLogicError,
    NotFoundError,
)
from app.utils.logging import get_logger

logger = get_logger(__name__)


class SessionService:
    """Service for managing matching sessions"""

    def __init__(
        self,
        db: Session,
        audit_service: Optional[AuditService] = None,
        matching_service: Optional[MatchingService] = None,
    ):
        self.db = db
        self.session_repo = MatchSessionRepository(db)
        self.result_repo = MatchResultRepository(db)
        self.po_link_repo = MatchPOLinkRepository(db)       
        self.audit_repo = MatchAuditLogRepository(db)

        self.audit_service = audit_service or AuditService(db)
        self.matching_service = matching_service

    async def create_session(
        self,
        invoice_id: UUID,
        rule_id: UUID,
        matching_type: MatchingTypeEnum,
        total_invoice_lines: int,
        session_type: str = "auto",
        triggered_by: str = "system",
        additional_params: Optional[Dict[str, Any]] = None,
    ) -> ModelMatchSession:
        """Create a new matching session"""
        try:           
            # Check if there's already an active session for this invoice
            active_sessions = self.session_repo.get_by_invoice_id(
                invoice_id, active_only=True
            )

            for session in active_sessions:
                if session.session_status == "in_progress":
                    logger.warning(
                        f"Active session already exists for invoice {invoice_id}: {session.session_id}"
                    )
                    return session

            # Create session data with required parameters
            session_data = MatchSessionCreate(
                invoice_id=invoice_id,
                rule_id=rule_id,
                matching_type=matching_type,
                total_invoice_lines=total_invoice_lines,
                # Add any additional optional parameters based on your schema
            )

            # Create session
            session = self.session_repo.create(session_data, created_by=triggered_by)

            # Log audit trail using correct method signature
            self.audit_service.log_system_event(
                event_type=AuditEventType.DATA_CREATED,
                severity=AuditSeverity.INFO,
                description=f"Matching session created for invoice {invoice_id}",
                details={
                    "session_id": str(session.session_id),
                    "invoice_id": str(invoice_id),
                    "session_type": session_type,
                    "triggered_by": triggered_by,
                    "additional_params": additional_params,
                },
                entity_type="matching_session",
                entity_id=str(session.session_id),
            )

            logger.info(
                f"Created matching session {session.session_id} for invoice {invoice_id}"
            )
            return session

        except Exception as e:
            logger.error(f"Failed to create session for invoice {invoice_id}: {str(e)}")
            raise BusinessLogicError(f"Failed to create matching session: {str(e)}")

    async def start_session(
        self, session_id: UUID, user_id: str = "system"
    ) -> ModelMatchSession:
        """Start a matching session"""
        try:
            session = self.session_repo.get_by_id(session_id)
            if not session:
                raise NotFoundError(f"Session not found: {session_id}")

            if session.session_status not in ["initiated", "failed"]:
                raise BusinessLogicError(
                    f"Session {session_id} cannot be started. Current status: {session.session_status}"
                )

            # Update session status - use correct enum values
            update_data = MatchSessionUpdate(
                session_status=SessionStatusEnum.IN_PROGRESS,
            )

            updated_session = self.session_repo.update(
                session_id, update_data, updated_by=user_id
            )
            if not updated_session:
                raise BusinessLogicError(f"Failed to update session {session_id}")

            # Log audit trail using matching_started method
            self.audit_service.log_matching_started(
                session_id=session_id,
                user_id=user_id,
                invoice_count=1,  # Single invoice per session
            )

            logger.info(f"Started matching session {session_id}")
            return updated_session

        except Exception as e:
            logger.error(f"Failed to start session {session_id}: {str(e)}")
            raise BusinessLogicError(f"Failed to start session: {str(e)}")

    async def complete_session(
        self,
        session_id: UUID,
        overall_score: Optional[float] = None,
        summary: Optional[Dict[str, Any]] = None,
        user_id: str = "system",
    ) -> ModelMatchSession:
        """Complete a matching session"""
        try:
            session = self.session_repo.get_by_id(session_id)
            if not session:
                raise NotFoundError(f"Session not found: {session_id}")

            if session.session_status != "in_progress":
                raise BusinessLogicError(
                    f"Session {session_id} cannot be completed. Current status: {session.session_status}"
                )

            # Calculate summary if not provided
            if summary is None:
                summary = await self._calculate_session_summary(session_id)

            # Calculate overall score if not provided
            if overall_score is None:
                overall_score = await self._calculate_overall_score(session_id)          

            update_data = MatchSessionUpdate(
                session_status=SessionStatusEnum.COMPLETED,
                overall_matching_score=(
                    Decimal(str(overall_score)) if overall_score is not None else None
                ),
            )

            updated_session = self.session_repo.update(
                session_id, update_data, updated_by=user_id
            )
            if not updated_session:
                raise BusinessLogicError(f"Failed to update session {session_id}")

            # Log audit trail using matching_completed method
            self.audit_service.log_matching_completed(
                session_id=session_id,
                user_id=user_id,
                results_summary=summary,
            )

            logger.info(
                f"Completed matching session {session_id} with score {overall_score}"
            )
            return updated_session

        except Exception as e:
            logger.error(f"Failed to complete session {session_id}: {str(e)}")
            raise BusinessLogicError(f"Failed to complete session: {str(e)}")

    async def fail_session(
        self,
        session_id: UUID,
        error_message: str,
        error_details: Optional[Dict[str, Any]] = None,
        user_id: str = "system",
    ) -> ModelMatchSession:
        """Mark a session as failed"""
        try:
            session = self.session_repo.get_by_id(session_id)
            if not session:
                raise NotFoundError(f"Session not found: {session_id}")

          
            update_data = MatchSessionUpdate(
                session_status=SessionStatusEnum.FAILED,
            )

            updated_session = self.session_repo.update(
                session_id, update_data, updated_by=user_id
            )
            if not updated_session:
                raise BusinessLogicError(f"Failed to update session {session_id}")

            # Log audit trail using matching_failed method
            self.audit_service.log_matching_failed(
                session_id=session_id,
                error_message=error_message,
                user_id=user_id,
                error_details=error_details,
            )

            logger.error(f"Session {session_id} failed: {error_message}")
            return updated_session

        except Exception as e:
            logger.error(f"Failed to mark session as failed {session_id}: {str(e)}")
            raise BusinessLogicError(f"Failed to update session status: {str(e)}")

    async def cancel_session(
        self, session_id: UUID, reason: str, user_id: str
    ) -> ModelMatchSession:
        """Cancel a matching session"""
        try:
            session = self.session_repo.get_by_id(session_id)
            if not session:
                raise NotFoundError(f"Session not found: {session_id}")

            if session.session_status not in ["initiated", "in_progress"]:
                raise BusinessLogicError(
                    f"Session {session_id} cannot be cancelled. Current status: {session.session_status}"
                )

            # Update session
            update_data = MatchSessionUpdate(
                session_status=SessionStatusEnum.CANCELLED,
            )

            updated_session = self.session_repo.update(
                session_id, update_data, updated_by=user_id
            )
            if not updated_session:
                raise BusinessLogicError(f"Failed to update session {session_id}")

            # Log audit trail using system event
            self.audit_service.log_system_event(
                event_type=AuditEventType.DATA_UPDATED,
                severity=AuditSeverity.MEDIUM,
                description=f"Session cancelled by {user_id}: {reason}",
                details={"reason": reason, "cancelled_by": user_id},
                entity_type="matching_session",
                entity_id=str(session_id),
            )

            logger.info(f"Session {session_id} cancelled by {user_id}: {reason}")
            return updated_session

        except Exception as e:
            logger.error(f"Failed to cancel session {session_id}: {str(e)}")
            raise BusinessLogicError(f"Failed to cancel session: {str(e)}")

    async def retry_session(self, session_id: UUID, user_id: str) -> ModelMatchSession:
        """Retry a failed session"""
        try:
            session = self.session_repo.get_by_id(session_id)
            if not session:
                raise NotFoundError(f"Session not found: {session_id}")

            if session.session_status != "failed":
                raise BusinessLogicError(
                    f"Session {session_id} cannot be retried. Current status: {session.session_status}"
                )

            # Reset session for retry
            update_data = MatchSessionUpdate(
                session_status=SessionStatusEnum.INITIATED,
                overall_matching_score=None,
            )

            updated_session = self.session_repo.update(
                session_id, update_data, updated_by=user_id
            )
            if not updated_session:
                raise BusinessLogicError(f"Failed to update session {session_id}")

            # Log audit trail
            self.audit_service.log_system_event(
                event_type=AuditEventType.DATA_UPDATED,
                severity=AuditSeverity.INFO,
                description=f"Session queued for retry by {user_id}",
                details={"retried_by": user_id},
                entity_type="matching_session",
                entity_id=str(session_id),
            )

            logger.info(f"Session {session_id} queued for retry by {user_id}")
            return updated_session

        except Exception as e:
            logger.error(f"Failed to retry session {session_id}: {str(e)}")
            raise BusinessLogicError(f"Failed to retry session: {str(e)}")

    async def process_session(self, session_id: UUID) -> Dict[str, Any]:
        """Process a matching session end-to-end"""
        try:
            # Start the session
            session = await self.start_session(session_id)

            if not self.matching_service:
                raise BusinessLogicError("Matching service not available")

            try:
                # Run the matching process - use correct parameter types
                matching_result = await self.matching_service.process_invoice_matching(
                    str(session.invoice_id), str(session_id)
                )

                # Handle different result types
                overall_score = None
                summary = None

                if hasattr(matching_result, "overall_score"):
                    overall_score = matching_result.overall_score
                elif (
                    hasattr(matching_result, "__dict__")
                    and "overall_score" in matching_result.__dict__
                ):
                    overall_score = matching_result.__dict__["overall_score"]

                if hasattr(matching_result, "summary"):
                    summary = matching_result.summary
                elif (
                    hasattr(matching_result, "__dict__")
                    and "summary" in matching_result.__dict__
                ):
                    summary = matching_result.__dict__["summary"]

                # Complete the session with results
                session = await self.complete_session(
                    session_id,
                    overall_score=overall_score,
                    summary=summary,
                )

                return {
                    "session": session,
                    "matching_result": matching_result,
                    "status": "completed",
                }

            except Exception as matching_error:
                # Mark session as failed if matching fails
                await self.fail_session(
                    session_id,
                    f"Matching process failed: {str(matching_error)}",
                    {"matching_error": str(matching_error)},
                )
                raise

        except Exception as e:
            logger.error(f"Failed to process session {session_id}: {str(e)}")
            raise BusinessLogicError(f"Failed to process session: {str(e)}")    

    async def get_pending_sessions(self, limit: int = 100) -> List[ModelMatchSession]:
        """Get sessions pending processing"""
        try:
            return self.session_repo.get_pending_sessions(limit)
        except Exception as e:
            logger.error(f"Failed to get pending sessions: {str(e)}")
            raise BusinessLogicError(f"Failed to get pending sessions: {str(e)}")

    async def get_session_statistics(
        self, date_from: datetime, date_to: datetime
    ) -> Dict[str, Any]:
        """Get session statistics for a date range"""
        try:
            return self.session_repo.get_session_stats(date_from, date_to)
        except Exception as e:
            logger.error(f"Failed to get session statistics: {str(e)}")
            raise BusinessLogicError(f"Failed to get session statistics: {str(e)}")

    async def cleanup_old_sessions(
        self, days_old: int = 30, dry_run: bool = True
    ) -> Dict[str, Any]:
        """Cleanup old completed/failed sessions"""
        try:
            cutoff_date = datetime.utcnow() - timedelta(days=days_old)

            # Get sessions to cleanup
            sessions_query = self.db.query(ModelMatchSession).filter(
                ModelMatchSession.completed_at < cutoff_date,
                ModelMatchSession.session_status.in_(
                    ["completed", "failed", "cancelled"]
                ),
                ModelMatchSession.is_active == "Y",
            )

            sessions_to_cleanup = sessions_query.all()
            cleanup_count = len(sessions_to_cleanup)

            if not dry_run:
                # Mark sessions as inactive
                for session in sessions_to_cleanup:
                    session.is_active = False
                    session.updated_at = datetime.utcnow()

                self.db.commit()

                # Log cleanup action using correct method signature
                self.audit_service.log_system_event(
                    event_type=AuditEventType.SYSTEM_INFO,
                    severity=AuditSeverity.INFO,
                    description=f"Cleaned up {cleanup_count} old sessions",
                    details={
                        "cleaned_up_count": cleanup_count,
                        "cutoff_date": cutoff_date.isoformat(),
                        "days_old": days_old,
                    },
                    entity_type="matching_session",
                )

            return {
                "cleanup_count": cleanup_count,
                "cutoff_date": cutoff_date.isoformat(),
                "dry_run": dry_run,
                "sessions": (
                    [
                        {
                            "session_id": str(s.session_id),
                            "invoice_id": str(s.invoice_id),
                            "status": s.session_status,
                            "completed_at": (
                                s.completed_at.isoformat() if s.completed_at else None
                            ),
                        }
                        for s in sessions_to_cleanup
                    ]
                    if dry_run
                    else None
                ),
            }

        except Exception as e:
            logger.error(f"Failed to cleanup old sessions: {str(e)}")
            raise BusinessLogicError(f"Failed to cleanup sessions: {str(e)}")

    async def _calculate_session_summary(self, session_id: UUID) -> Dict[str, Any]:
        """Calculate session summary statistics"""
        try:
            results = self.result_repo.get_by_session_id(session_id)
            po_links = self.po_link_repo.get_by_session_id(session_id)

            # Count results by status with proper type annotation
            result_counts: Dict[str, int] = {}
            for result in results:
                status = result.matching_status
                result_counts[status] = result_counts.get(status, 0) + 1

            # Count PO links statistics
            po_stats = {
                "total_links": len(po_links),
                "within_tolerance": len(
                    [link for link in po_links if link.within_tolerance]
                ),
                "avg_score": (
                    sum(link.match_score or 0 for link in po_links) / len(po_links)
                    if po_links
                    else 0
                ),
            }

            return {
                "total_results": len(results),
                "result_breakdown": result_counts,
                "po_statistics": po_stats,
                "processing_summary": {
                    "results_processed": len(results),
                    "links_created": len(po_links),
                    "success_rate": (
                        (result_counts.get("matched", 0) / len(results) * 100)
                        if results
                        else 0
                    ),
                },
            }

        except Exception as e:
            logger.error(
                f"Failed to calculate session summary for {session_id}: {str(e)}"
            )
            return {"error": str(e)}

    async def _calculate_overall_score(self, session_id: UUID) -> float:
        """Calculate overall matching score for session"""
        try:
            results = self.result_repo.get_by_session_id(session_id)
            po_links = self.po_link_repo.get_by_session_id(session_id)

            if not results and not po_links:
                return 0.0

            total_score = 0.0
            total_weight = 0.0

            # Result scores (70% weight)
            if results:
                for r in results:
                    score = r.overall_line_score or r.best_match_score
                    if score is not None:
                        total_score += float(score) * 0.7
                        total_weight += 0.7

            # PO link scores (30% weight)
            if po_links:
                for link in po_links:
                    score = getattr(link, "match_score", None)
                    if score is not None:
                        total_score += float(score) * 0.3
                        total_weight += 0.3

            if total_weight == 0:
                return 0.0

            return total_score / total_weight

        except Exception as e:
            logger.error(f"Error calculating overall score: {e}", exc_info=True)
            return 0.0
