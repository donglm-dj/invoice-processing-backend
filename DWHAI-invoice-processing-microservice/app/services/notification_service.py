"""
Notification Service Module

Enhanced business logic for managing notifications, alerts, and multi-channel delivery
with improved error handling, performance optimization, and extensibility.
"""

import asyncio
import json
import uuid
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any, Dict, List, Optional, Set
from uuid import UUID

from sqlalchemy.orm import Session

from app.clients.client_erp_integration_service import (
    ERPIntegrationServiceClient,
    get_erp_integration_service_client,
)
from app.database.repositories import (
    MatchResultRepository,
    MatchSessionRepository,
)
from app.services.audit_service import AuditEventType, AuditService, AuditSeverity
from app.utils.exceptions import (
    BusinessLogicError,
    ExceptionContext,
    ValidationError,
)
from app.utils.logging import get_logger, get_performance_logger
from app.utils.redis_client import CacheManager, RedisClient

logger = get_logger(__name__)
perf_logger = get_performance_logger()


class NotificationChannel(str, Enum):
    """Supported notification delivery channels with priority levels"""

    EMAIL = "email"
    SMS = "sms"
    SLACK = "slack"
    TEAMS = "teams"
    WEBHOOK = "webhook"
    IN_APP = "in_app"
    PUSH = "push"  # Mobile push notifications


class NotificationPriority(str, Enum):
    """Notification priority levels affecting delivery behavior"""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"
    URGENT = "urgent"  # Immediate delivery required


class NotificationType(str, Enum):
    """Comprehensive notification types for different business events"""

    # Matching notifications
    MATCHING_COMPLETED = "matching_completed"
    MATCHING_FAILED = "matching_failed"
    MATCHING_STARTED = "matching_started"
    MATCHING_PROGRESS = "matching_progress"

    # Review and approval
    REVIEW_REQUIRED = "review_required"
    REVIEW_COMPLETED = "review_completed"
    APPROVAL_REQUIRED = "approval_required"
    APPROVAL_COMPLETED = "approval_completed"

    # Posting notifications
    POSTING_SUCCESS = "posting_success"
    POSTING_FAILED = "posting_failed"
    POSTING_QUEUED = "posting_queued"
    POSTING_RETRY = "posting_retry"

    # System notifications
    QUEUE_STUCK = "queue_stuck"
    TOLERANCE_VIOLATION = "tolerance_violation"
    SYSTEM_ERROR = "system_error"
    SYSTEM_WARNING = "system_warning"
    BATCH_COMPLETED = "batch_completed"
    BATCH_FAILED = "batch_failed"

    # Business notifications
    INVOICE_RECEIVED = "invoice_received"
    INVOICE_EXPIRED = "invoice_expired"
    DUPLICATE_INVOICE = "duplicate_invoice"
    DATA_SYNC_COMPLETED = "data_sync_completed"

    # ✅ NEW - Early Exit Notifications
    NO_CANDIDATES_FOUND = "no_candidates_found"
    NO_MATCHES_FOUND = "no_matches_found"
    VENDOR_MAPPING_FAILED = "vendor_mapping_failed"


class NotificationTemplate:
    """Notification template with channel-specific formatting"""

    def __init__(
        self,
        title: str,
        message: str,
        email_template: Optional[str] = None,
        slack_template: Optional[str] = None,
        sms_template: Optional[str] = None,
    ):
        self.title = title
        self.message = message
        self.email_template = email_template
        self.slack_template = slack_template
        self.sms_template = sms_template

    def format_for_channel(
        self, channel: NotificationChannel, data: Dict[str, Any]
    ) -> str:
        """Format message for specific channel"""
        if channel == NotificationChannel.EMAIL and self.email_template:
            return self.email_template.format(**data)
        elif channel == NotificationChannel.SLACK and self.slack_template:
            return self.slack_template.format(**data)
        elif channel == NotificationChannel.SMS and self.sms_template:
            return self.sms_template.format(**data)
        else:
            return self.message.format(**data)


class NotificationConfig:
    """Configuration for notification behavior"""

    def __init__(
        self,
        max_retries: int = 3,
        retry_delay: int = 5,
        batch_size: int = 100,
        rate_limit_per_minute: int = 300,
        template_cache_ttl: int = 3600,
        recipient_cache_ttl: int = 1800,
        enable_deduplication: bool = True,
        deduplication_window: int = 300,  # 5 minutes
    ):
        self.max_retries = max_retries
        self.retry_delay = retry_delay
        self.batch_size = batch_size
        self.rate_limit_per_minute = rate_limit_per_minute
        self.template_cache_ttl = template_cache_ttl
        self.recipient_cache_ttl = recipient_cache_ttl
        self.enable_deduplication = enable_deduplication
        self.deduplication_window = deduplication_window


class NotificationMetrics:
    """Notification delivery metrics tracking"""

    def __init__(self) -> None:
        self.sent_count: int = 0
        self.failed_count: int = 0
        self.channel_stats: Dict[str, Dict[str, int]] = {}
        self.priority_stats: Dict[str, int] = {}
        self.type_stats: Dict[str, int] = {}
        self.response_times: List[float] = []

    def record_sent(
        self, channel: str, priority: str, notification_type: str, response_time: float
    ) -> None:
        """Record a successful notification send"""
        self.sent_count += 1
        self.response_times.append(response_time)

        # Update channel stats
        if channel not in self.channel_stats:
            self.channel_stats[channel] = {"sent": 0, "failed": 0}
        self.channel_stats[channel]["sent"] += 1

        # Update priority stats
        self.priority_stats[priority] = self.priority_stats.get(priority, 0) + 1

        # Update type stats
        self.type_stats[notification_type] = (
            self.type_stats.get(notification_type, 0) + 1
        )

    def record_failed(
        self, channel: str, priority: str, notification_type: str, error: str
    ) -> None:
        """Record a failed notification send"""
        self.failed_count += 1

        # Update channel stats
        if channel not in self.channel_stats:
            self.channel_stats[channel] = {"sent": 0, "failed": 0}
        self.channel_stats[channel]["failed"] += 1

    def get_success_rate(self) -> float:
        """Get overall success rate as percentage"""
        total = self.sent_count + self.failed_count
        if total == 0:
            return 0.0
        return (self.sent_count / total) * 100

    def get_average_response_time(self) -> float:
        """Get average response time in seconds"""
        if not self.response_times:
            return 0.0
        return sum(self.response_times) / len(self.response_times)

    def get_channel_success_rate(self, channel: str) -> float:
        """Get success rate for a specific channel"""
        if channel not in self.channel_stats:
            return 0.0

        stats = self.channel_stats[channel]
        total = stats["sent"] + stats["failed"]
        if total == 0:
            return 0.0
        return (stats["sent"] / total) * 100

    def reset(self) -> None:
        """Reset all metrics"""
        self.sent_count = 0
        self.failed_count = 0
        self.channel_stats.clear()
        self.priority_stats.clear()
        self.type_stats.clear()
        self.response_times.clear()

    def get_summary(self) -> Dict[str, Any]:
        """Get summary of notification metrics"""
        return {
            "total_sent": self.sent_count,
            "total_failed": self.failed_count,
            "success_rate": round(self.get_success_rate(), 2),
            "average_response_time": round(self.get_average_response_time(), 3),
            "channels": {
                channel: {
                    "sent": stats["sent"],
                    "failed": stats["failed"],
                    "success_rate": round(self.get_channel_success_rate(channel), 2),
                }
                for channel, stats in self.channel_stats.items()
            },
            "by_priority": dict(self.priority_stats),
            "by_type": dict(self.type_stats),
        }

    def to_dict(self) -> Dict[str, Any]:
        """Convert metrics to dictionary for serialization"""
        return {
            "sent_count": self.sent_count,
            "failed_count": self.failed_count,
            "success_rate": self.get_success_rate(),
            "average_response_time": self.get_average_response_time(),
            "channel_stats": self.channel_stats,
            "priority_stats": self.priority_stats,
            "type_stats": self.type_stats,
            "total_response_times": len(self.response_times),
        }


class NotificationService:
    """
    Enhanced service for managing notifications and alerts with multi-channel delivery,
    rate limiting, deduplication, and comprehensive error handling.
    """

    def __init__(
        self,
        db: Session,
        redis_client: Optional[RedisClient] = None,
        audit_service: Optional[AuditService] = None,
        config: Optional[NotificationConfig] = None,
    ):
        self.db = db
        self.redis_client = redis_client or RedisClient()
        self.audit_service = audit_service or AuditService(db)
        self.config = config or NotificationConfig()

        # Repositories - using correct names
        self.session_repo = MatchSessionRepository(db)
        self.result_repo = MatchResultRepository(db)
         # ERP Integration Client
        self.erp_client: ERPIntegrationServiceClient = (
            get_erp_integration_service_client()
        )
        # Internal state
        self._metrics = NotificationMetrics()
        self._templates_cache: Dict[str, NotificationTemplate] = {}
        self._recipients_cache: Dict[str, List[str]] = {}
        self._rate_limits: Dict[str, List[datetime]] = {}
        self._deduplication_cache: Set[str] = set()

        # Initialize templates
        self._initialize_templates()

    def _initialize_templates(self):
        """Initialize notification templates"""
        self._templates_cache = {
            NotificationType.MATCHING_COMPLETED: NotificationTemplate(
                title="Invoice Matching Completed - {invoice_number}",
                message="Matching completed for invoice {invoice_number} with score {overall_score:.1f}%",
                email_template="""
                <h2>Invoice Matching Completed</h2>
                <p>Invoice <strong>{invoice_number}</strong> from <strong>{vendor_name}</strong> has been processed.</p>
                <ul>
                    <li>Overall Score: {overall_score:.1f}%</li>
                    <li>Total Amount: {total_amount} {currency}</li>
                    <li>Items Matched: {matched_items}/{total_items}</li>
                </ul>
                <p><a href="{action_links[view_results]}">View Results</a></p>
                """,
                slack_template="✅ *Invoice Matching Completed*\n*{invoice_number}* ({vendor_name})\nScore: {overall_score:.1f}% | Amount: {total_amount} {currency}",
            ),
            NotificationType.MATCHING_FAILED: NotificationTemplate(
                title="Invoice Matching Failed - {invoice_number}",
                message="Failed to match invoice {invoice_number}: {error_message}",
                email_template="""
                <h2>Invoice Matching Failed</h2>
                <p>Invoice <strong>{invoice_number}</strong> processing failed.</p>
                <p><strong>Error:</strong> {error_message}</p>
                <p><a href="{action_links[retry_matching]}">Retry Matching</a></p>
                """,
                slack_template="❌ *Invoice Matching Failed*\n*{invoice_number}*\nError: {error_message}",
            ),
            NotificationType.REVIEW_REQUIRED: NotificationTemplate(
                title="Manual Review Required - {results_count} Items",
                message="{results_count} matching results require manual review",
                email_template="""
                <h2>Manual Review Required</h2>
                <p>{results_count} invoice items need your review:</p>
                <ul>
                {review_items_html}
                </ul>
                <p><a href="{action_links[review_queue]}">Review Items</a></p>
                """,
                slack_template="🔍 *Manual Review Required*\n{results_count} items need review",
            ),
            NotificationType.SYSTEM_ERROR: NotificationTemplate(
                title="System Error - {error_type}",
                message="Critical system error: {error_message}",
                email_template="""
                <h2>🚨 System Error Alert</h2>
                <p><strong>Error Type:</strong> {error_type}</p>
                <p><strong>Message:</strong> {error_message}</p>
                <p><strong>Time:</strong> {occurred_at}</p>
                <p><a href="{action_links[system_health]}">Check System Health</a></p>
                """,
                slack_template="🚨 *CRITICAL: System Error*\n*{error_type}*: {error_message}",
                sms_template="CRITICAL: {error_type} - {error_message}",
            ),
        }

    # Fixed helper methods
    async def _get_session_with_validation(self, session_id: UUID):
        """Get session with validation"""
        session = self.session_repo.get_by_id(session_id)
        if not session:
            raise ValidationError(f"Session {session_id} not found")
        return session

    async def _get_invoice_with_validation(self, invoice_id: UUID):
        """Get invoice with validation"""
        invoice = self.erp_client.get_invoice_header_by_header_id(invoice_id)
        if not invoice:
            raise ValidationError(f"Invoice {invoice_id} not found")
        return invoice

    def _get_priority_by_score(self, score: float) -> NotificationPriority:
        """Get priority based on matching score"""
        if score >= 95.0:
            return NotificationPriority.LOW
        elif score >= 85.0:
            return NotificationPriority.MEDIUM
        elif score >= 70.0:
            return NotificationPriority.HIGH
        else:
            return NotificationPriority.CRITICAL

    def _get_default_channels(
        self, notification_type: NotificationType, priority: NotificationPriority
    ) -> List[NotificationChannel]:
        """Get default channels based on notification type and priority"""
        default_channels = [NotificationChannel.EMAIL, NotificationChannel.IN_APP]

        if priority in [
            NotificationPriority.HIGH,
            NotificationPriority.CRITICAL,
            NotificationPriority.URGENT,
        ]:
            default_channels.append(NotificationChannel.SLACK)

        if priority in [NotificationPriority.CRITICAL, NotificationPriority.URGENT]:
            default_channels.append(NotificationChannel.SMS)

        if (
            notification_type == NotificationType.SYSTEM_ERROR
            and priority == NotificationPriority.CRITICAL
        ):
            default_channels.append(NotificationChannel.PUSH)

        return default_channels

    async def _get_notification_recipients(
        self,
        notification_type: NotificationType,
        company_code: Optional[str] = None,
        branch_code: Optional[str] = None,
    ) -> List[str]:
        """Get notification recipients based on type and context"""
        cache_key = f"recipients:{notification_type}:{company_code or 'all'}:{branch_code or 'all'}"

        # Try cache first
        if cache_key in self._recipients_cache:
            return self._recipients_cache[cache_key]

        # Mock implementation - replace with actual user management
        recipients = []

        if notification_type in [
            NotificationType.MATCHING_COMPLETED,
            NotificationType.MATCHING_FAILED,
        ]:
            recipients = [
                "invoice.processor@company.com",
                "finance.manager@company.com",
            ]
        elif notification_type == NotificationType.REVIEW_REQUIRED:
            recipients = ["invoice.reviewer@company.com", "supervisor@company.com"]
        elif notification_type in [
            NotificationType.POSTING_SUCCESS,
            NotificationType.POSTING_FAILED,
        ]:
            recipients = ["finance.team@company.com", "accounting@company.com"]
        elif notification_type in [
            NotificationType.SYSTEM_ERROR,
            NotificationType.SYSTEM_WARNING,
        ]:
            recipients = ["admin@company.com", "devops@company.com"]
        else:
            recipients = ["admin@company.com"]

        # Cache for future use
        self._recipients_cache[cache_key] = recipients
        return recipients

    async def _build_matching_completed_data(
        self, session, invoice, overall_score: float, summary: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Build notification data for completed matching"""
        return {
            "type": NotificationType.MATCHING_COMPLETED,
            "title": f"Invoice Matching Completed - {invoice.invoice_number}",
            "message": f"Matching completed for invoice {invoice.invoice_number} with score {overall_score:.1f}%",
            "data": {
                "session_id": str(session.id),
                "invoice_id": str(invoice.id),
                "invoice_number": invoice.invoice_number,
                "vendor_name": getattr(invoice, "vendor_name", "Unknown"),
                "overall_score": overall_score,
                "total_amount": getattr(invoice, "total_amount", 0),
                "currency": getattr(invoice, "currency", "USD"),
                "matched_items": summary.get("matched_items", 0),
                "total_items": summary.get("total_items", 0),
                "completed_at": datetime.now(timezone.utc).isoformat(),
            },
            "action_links": {
                "view_results": f"/matching/sessions/{session.id}/results",
                "review_items": f"/matching/sessions/{session.id}/review",
            },
        }

    async def _build_matching_failed_data(
        self,
        session,
        invoice,
        error_message: str,
        error_details: Optional[Dict[str, Any]],
    ) -> Dict[str, Any]:
        """Build notification data for failed matching"""
        return {
            "type": NotificationType.MATCHING_FAILED,
            "title": f"Invoice Matching Failed - {invoice.invoice_number if invoice else 'Unknown'}",
            "message": f"Failed to match invoice: {error_message}",
            "data": {
                "session_id": str(session.id),
                "invoice_id": str(invoice.id) if invoice else None,
                "invoice_number": invoice.invoice_number if invoice else "Unknown",
                "error_message": error_message,
                "error_details": error_details or {},
                "failed_at": datetime.now(timezone.utc).isoformat(),
            },
            "action_links": {
                "retry_matching": f"/matching/sessions/{session.id}/retry",
                "view_logs": f"/matching/sessions/{session.id}/logs",
            },
        }

    async def _build_review_required_data(
        self, results_data: List[Dict], company_codes: Set[str]
    ) -> Dict[str, Any]:
        """Build notification data for review required"""
        return {
            "type": NotificationType.REVIEW_REQUIRED,
            "title": f"Manual Review Required - {len(results_data)} Items",
            "message": f"{len(results_data)} matching results require manual review",
            "data": {
                "results_count": len(results_data),
                "company_codes": list(company_codes),
                "review_items": results_data,
                "created_at": datetime.now(timezone.utc).isoformat(),
            },
            "action_links": {
                "review_queue": "/matching/review",
                "bulk_approve": "/matching/review/bulk-approve",
            },
        }

    async def _build_posting_success_data(
        self, queue, invoice, sap_document_number: str
    ) -> Dict[str, Any]:
        """Build notification data for posting success"""
        return {
            "type": NotificationType.POSTING_SUCCESS,
            "title": f"Posting Successful - {invoice.invoice_number}",
            "message": f"Invoice {invoice.invoice_number} posted successfully to SAP",
            "data": {
                "queue_id": str(queue.id),
                "invoice_id": str(invoice.id),
                "invoice_number": invoice.invoice_number,
                "sap_document_number": sap_document_number,
                "posted_at": datetime.now(timezone.utc).isoformat(),
            },
            "action_links": {
                "view_document": f"/sap/documents/{sap_document_number}",
            },
        }

    async def _build_posting_failure_data(
        self, queue, invoice, error_details: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Build notification data for posting failure"""
        return {
            "type": NotificationType.POSTING_FAILED,
            "title": f"Posting Failed - {invoice.invoice_number}",
            "message": f"Failed to post invoice {invoice.invoice_number} to SAP",
            "data": {
                "queue_id": str(queue.id),
                "invoice_id": str(invoice.id),
                "invoice_number": invoice.invoice_number,
                "error_details": error_details,
                "failed_at": datetime.now(timezone.utc).isoformat(),
            },
            "action_links": {
                "retry_posting": f"/posting/queue/{queue.id}/retry",
                "view_logs": f"/posting/queue/{queue.id}/logs",
            },
        }

    async def _build_no_candidates_data(
        self,
        session,
        invoice,
        reason: str,
        details: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Build notification data for no candidates scenario"""
        return {
            "type": NotificationType.NO_CANDIDATES_FOUND,
            "title": f"No PO Candidates - {invoice.get('invoice_number', 'N/A') if invoice else 'N/A'}",
            "message": f"Unable to find any Purchase Orders for invoice matching: {reason}",
            "data": {
                "session_id": str(session.session_id),
                "invoice_id": str(session.invoice_id),
                "invoice_number": (
                    invoice.get("invoice_number", "N/A") if invoice else "N/A"
                ),
                "vendor_tax_code": (
                    invoice.get("vendor_tax_code", "N/A") if invoice else "N/A"
                ),
                "vendor_name": invoice.get("vendor_name", "N/A") if invoice else "N/A",
                "company_code": (
                    invoice.get("company_code", "N/A") if invoice else "N/A"
                ),
                "total_amount": (
                    float(invoice.get("total_amount_after_vat", 0.0))
                    if invoice
                    else 0.0
                ),
                "currency": invoice.get("currency_code", "N/A") if invoice else "N/A",
                "reason": reason,
                "technical_details": details or {},
                "failed_at": datetime.now(timezone.utc).isoformat(),
            },
            "action_links": {
                "view_invoice": f"/invoices/{session.invoice_id}",
                "view_session": f"/matching/sessions/{session.session_id}",
                "vendor_mapping": "/admin/vendor-mapping",
                "retry_matching": f"/matching/retry/{session.invoice_id}",
            },
        }

    async def _build_no_matches_data(
        self,
        session,
        invoice,
        reason: str,
        details: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Build notification data for no matches scenario"""
        return {
            "type": NotificationType.NO_MATCHES_FOUND,
            "title": f"No Items Matched - {invoice.get('invoice_number', 'N/A') if invoice else 'N/A'}",
            "message": f"PO candidates found but no invoice items could be matched: {reason}",
            "data": {
                "session_id": str(session.session_id),
                "invoice_id": str(session.invoice_id),
                "invoice_number": (
                    invoice.get("invoice_number", "N/A") if invoice else "N/A"
                ),
                "vendor_tax_code": (
                    invoice.get("vendor_tax_code", "N/A") if invoice else "N/A"
                ),
                "company_code": (
                    invoice.get("company_code", "N/A") if invoice else "N/A"
                ),
                "total_amount": (
                    float(invoice.get("total_amount_after_vat", 0.0))
                    if invoice
                    else 0.0
                ),
                "currency": invoice.get("currency_code", "N/A") if invoice else "N/A",
                "total_items": (
                    session.total_invoice_lines if session.total_invoice_lines else 0
                ),
                "matched_items": 0,
                "unmatched_items": (
                    session.total_invoice_lines if session.total_invoice_lines else 0
                ),
                "matching_type": (
                    session.matching_type if session.matching_type else "N/A"
                ),
                "reason": reason,
                "technical_details": details or {},
                "failed_at": datetime.now(timezone.utc).isoformat(),
            },
            "action_links": {
                "view_invoice": f"/invoices/{session.invoice_id}",
                "view_session": f"/matching/sessions/{session.session_id}",
                "matching_rules": "/admin/matching-rules",
                "manual_matching": f"/matching/manual/{session.invoice_id}",
                "retry_matching": f"/matching/retry/{session.invoice_id}",
            },
        }

    async def _get_results_data_batch(
        self, result_ids: List[UUID]
    ) -> tuple[List[Dict], Set[str]]:
        """Get results data in batches"""
        results_data = []
        company_codes = set()

        # Process in batches to avoid memory issues
        batch_size = self.config.batch_size
        for i in range(0, len(result_ids), batch_size):
            batch_ids = result_ids[i : i + batch_size]
            # Get individual results
            batch_results = []
            for result_id in batch_ids:
                result = self.result_repo.get_by_result_id(result_id)
                if result:
                    batch_results.append(result)

            for result in batch_results:
                result_data = {
                    "result_id": str(result.result_id),
                    "invoice_item_id": getattr(result, "invoice_item_id", "Unknown"),
                    "vendor_name": getattr(result, "vendor_name", "Unknown"),
                    "amount": getattr(result, "amount", 0),
                    "matching_score": getattr(result, "matching_score", 0),
                }
                results_data.append(result_data)

                if hasattr(result, "company_code") and result.company_code:
                    company_codes.add(result.company_code)

        return results_data, company_codes

    async def _get_review_recipients(self, company_codes: Set[str]) -> List[str]:
        """Get recipients for review notifications"""
        return await self._get_notification_recipients(NotificationType.REVIEW_REQUIRED)

    def _analyze_violation_severity(
        self, violations: List[Dict[str, Any]]
    ) -> Dict[str, int]:
        """Analyze violation severity breakdown"""
        severity_count = {"low": 0, "medium": 0, "high": 0, "critical": 0}

        for violation in violations:
            severity = violation.get("severity", "medium").lower()
            if severity in severity_count:
                severity_count[severity] += 1
            else:
                severity_count["medium"] += 1

        return severity_count

    def _get_affected_vendors(self, violations: List[Dict[str, Any]]) -> List[str]:
        """Get list of affected vendors from violations"""
        vendors = set()
        for violation in violations:
            vendor = violation.get("vendor_name")
            if vendor:
                vendors.add(vendor)
        return list(vendors)

    async def _get_server_info(self) -> Dict[str, Any]:
        """Get server information"""
        return {
            "hostname": "app-server-01",
            "version": "1.0.0",
            "environment": "production",
            "uptime": "24h 15m",
        }

    async def _get_system_metrics(self) -> Dict[str, Any]:
        """Get system metrics"""
        return {
            "cpu_usage": 45.2,
            "memory_usage": 68.7,
            "disk_usage": 32.1,
            "active_connections": 156,
        }

    def _determine_batch_priority(
        self, summary: Dict[str, Any]
    ) -> NotificationPriority:
        """Determine batch notification priority based on results"""
        error_rate = summary.get("error_rate", 0)
        processing_time = summary.get("processing_time", 0)

        if error_rate > 0.2 or processing_time > 3600:  # > 20% errors or > 1 hour
            return NotificationPriority.HIGH
        elif error_rate > 0.1 or processing_time > 1800:  # > 10% errors or > 30 minutes
            return NotificationPriority.MEDIUM
        else:
            return NotificationPriority.LOW

    async def _send_notification_with_retry(
        self,
        notification_type: NotificationType,
        notification_data: Dict[str, Any],
        recipients: List[str],
        channels: List[NotificationChannel],
        priority: NotificationPriority,
    ) -> Dict[str, Any]:
        """Send notification with retry logic"""
        for attempt in range(self.config.max_retries + 1):
            try:
                # Check rate limits
                if not self._check_rate_limit(channels):
                    await asyncio.sleep(self.config.retry_delay)
                    continue

                # Check deduplication
                if self.config.enable_deduplication:
                    dedup_key = self._get_deduplication_key(
                        notification_data, recipients
                    )
                    if dedup_key in self._deduplication_cache:
                        logger.info(f"Skipping duplicate notification: {dedup_key}")
                        return {"status": "skipped", "reason": "duplicate"}
                    self._deduplication_cache.add(dedup_key)

                # Send notification
                result = await self._send_notification(
                    notification_data, recipients, channels
                )
                return result

            except Exception as e:
                logger.warning(
                    f"Notification send attempt {attempt + 1} failed: {str(e)}"
                )
                if attempt < self.config.max_retries:
                    await asyncio.sleep(self.config.retry_delay * (attempt + 1))
                else:
                    raise

        raise BusinessLogicError("Failed to send notification after all retries")

    async def _send_notification_immediate(
        self,
        notification_type: NotificationType,
        notification_data: Dict[str, Any],
        recipients: List[str],
        channels: List[NotificationChannel],
        priority: NotificationPriority,
    ) -> Dict[str, Any]:
        """Send notification immediately without rate limiting"""
        return await self._send_notification(notification_data, recipients, channels)

    async def _send_notification(
        self,
        notification_data: Dict[str, Any],
        recipients: List[str],
        channels: List[NotificationChannel],
    ) -> Dict[str, Any]:
        """Core notification sending logic"""
        notification_id = str(uuid.uuid4())
        results = {}

        # Get template
        notification_type = notification_data.get("type")
        if not isinstance(notification_type, str):
            raise ValidationError("Notification type must be a string")

        template = self._templates_cache.get(notification_type)
        if not template:
            raise ValidationError(
                f"No template found for notification type: {notification_type}"
            )

        # Send to each channel
        for channel in channels:
            try:
                # Format message for channel
                formatted_message = template.format_for_channel(
                    channel, notification_data.get("data", {})
                )

                # Send based on channel type
                if channel == NotificationChannel.EMAIL:
                    result = await self._send_email(
                        recipients, notification_data["title"], formatted_message
                    )
                elif channel == NotificationChannel.SLACK:
                    result = await self._send_slack(recipients, formatted_message)
                elif channel == NotificationChannel.SMS:
                    result = await self._send_sms(recipients, formatted_message)
                elif channel == NotificationChannel.IN_APP:
                    result = await self._send_in_app(
                        recipients, notification_data, notification_id
                    )
                elif channel == NotificationChannel.WEBHOOK:
                    result = await self._send_webhook(notification_data)
                else:
                    result = {"status": "not_implemented", "channel": str(channel)}

                results[str(channel)] = result

            except Exception as e:
                logger.error(f"Failed to send notification via {channel}: {str(e)}")
                results[str(channel)] = {"status": "failed", "error": str(e)}

        return {
            "notification_id": notification_id,
            "status": "sent",
            "results": results,
            "sent_at": datetime.now(timezone.utc).isoformat(),
        }

    # ==================== No Candidates Found Notification ====================

    async def send_no_candidates_notification(
        self,
        session_id: UUID,
        invoice_id: UUID,
        reason: str,
        details: Optional[Dict[str, Any]] = None,
        recipients: Optional[List[str]] = None,
        channels: Optional[List[NotificationChannel]] = None,
    ) -> Dict[str, Any]:
        """
        Send notification when no PO candidates are found

        Args:
            session_id: Matching session ID
            invoice_id: Invoice ID
            reason: Brief reason why no candidates found
            details: Additional details (vendor_code, filters applied, etc.)
            recipients: Optional recipient override
            channels: Optional channel override

        Returns:
            Dict with notification results per channel

        Raises:
            BusinessLogicError: If notification sending fails
        """
        with ExceptionContext(
            logger, f"send_no_candidates:{session_id}", auto_log=True
        ):
            try:
                # Get session and invoice data
                session = await self._get_session_with_validation(session_id)
                invoice = None
                try:
                    invoice = await self._get_invoice_with_validation(invoice_id)
                except ValidationError:
                    logger.warning(
                        f"Invoice {invoice_id} not found for session {session_id}"
                    )

                # Determine priority - HIGH because it blocks processing
                priority = NotificationPriority.HIGH
                channels = channels or self._get_default_channels(
                    NotificationType.NO_CANDIDATES_FOUND, priority
                )

                # Build notification data
                notification_data = await self._build_no_candidates_data(
                    session=session,
                    invoice=invoice,
                    reason=reason,
                    details=details,
                )

                # Get recipients if not provided
                if not recipients:
                    recipients = await self._get_notification_recipients(
                        NotificationType.NO_CANDIDATES_FOUND,
                        getattr(invoice, "company_code", None) if invoice else None,
                        getattr(invoice, "branch_code", None) if invoice else None,
                    )

                # Send notification immediately (high priority)
                start_time = datetime.now(timezone.utc)
                results = await self._send_notification_immediate(
                    NotificationType.NO_CANDIDATES_FOUND,
                    notification_data,
                    recipients,
                    channels,
                    priority,
                )
                duration = (datetime.now(timezone.utc) - start_time).total_seconds()

                # Update metrics
                for channel in channels:
                    self._metrics.record_sent(
                        channel,
                        priority,
                        NotificationType.NO_CANDIDATES_FOUND,
                        duration,
                    )

                # Log audit event
                self.audit_service.log_system_event(
                    event_type=AuditEventType.SYSTEM_WARNING,
                    severity=AuditSeverity.MEDIUM,
                    description=f"No candidates notification sent for session {session_id}",
                    details={
                        "session_id": str(session_id),
                        "invoice_id": str(invoice_id),
                        "notification_type": "no_candidates_found",
                        "channels": [c.value for c in channels],
                        "recipients_count": len(recipients),
                        "reason": reason,
                    },
                )

                logger.info(
                    f"✅ No candidates notification sent for session {session_id} "
                    f"via {len(channels)} channels to {len(recipients)} recipients"
                )

                return results

            except Exception as e:
                logger.error(
                    f"Failed to send no candidates notification: {str(e)}",
                    exc_info=True,
                )
                raise BusinessLogicError(
                    f"Failed to send no candidates notification: {str(e)}"
                )

    # ==================== No Matches Found Notification ====================

    async def send_no_matches_notification(
        self,
        session_id: UUID,
        invoice_id: UUID,
        reason: str,
        details: Optional[Dict[str, Any]] = None,
        recipients: Optional[List[str]] = None,
        channels: Optional[List[NotificationChannel]] = None,
    ) -> Dict[str, Any]:
        """
        Send notification when candidates found but no items matched

        Args:
            session_id: Matching session ID
            invoice_id: Invoice ID
            reason: Brief reason why no matches occurred
            details: Additional details (thresholds, scores, etc.)
            recipients: Optional recipient override
            channels: Optional channel override

        Returns:
            Dict with notification results per channel

        Raises:
            BusinessLogicError: If notification sending fails
        """
        with ExceptionContext(logger, f"send_no_matches:{session_id}", auto_log=True):
            try:
                # Get session and invoice data
                session = await self._get_session_with_validation(session_id)
                invoice = None
                try:
                    invoice = await self._get_invoice_with_validation(invoice_id)
                except ValidationError:
                    logger.warning(
                        f"Invoice {invoice_id} not found for session {session_id}"
                    )

                # Determine priority - MEDIUM (candidates found, just didn't match)
                priority = NotificationPriority.MEDIUM
                channels = channels or self._get_default_channels(
                    NotificationType.NO_MATCHES_FOUND, priority
                )

                # Build notification data
                notification_data = await self._build_no_matches_data(
                    session=session,
                    invoice=invoice,
                    reason=reason,
                    details=details,
                )

                # Get recipients if not provided
                if not recipients:
                    recipients = await self._get_notification_recipients(
                        NotificationType.NO_MATCHES_FOUND,
                        getattr(invoice, "company_code", None) if invoice else None,
                        getattr(invoice, "branch_code", None) if invoice else None,
                    )

                # Send notification immediately
                start_time = datetime.now(timezone.utc)
                results = await self._send_notification_immediate(
                    NotificationType.NO_MATCHES_FOUND,
                    notification_data,
                    recipients,
                    channels,
                    priority,
                )
                duration = (datetime.now(timezone.utc) - start_time).total_seconds()

                # Update metrics
                for channel in channels:
                    self._metrics.record_sent(
                        channel,
                        priority,
                        NotificationType.NO_MATCHES_FOUND,
                        duration,
                    )

                # Log audit event
                self.audit_service.log_system_event(
                    event_type=AuditEventType.SYSTEM_WARNING,
                    severity=AuditSeverity.MEDIUM,
                    description=f"No matches notification sent for session {session_id}",
                    details={
                        "session_id": str(session_id),
                        "invoice_id": str(invoice_id),
                        "notification_type": "no_matches_found",
                        "channels": [c.value for c in channels],
                        "recipients_count": len(recipients),
                        "reason": reason,
                    },
                )

                logger.info(
                    f"✅ No matches notification sent for session {session_id} "
                    f"via {len(channels)} channels to {len(recipients)} recipients"
                )

                return results

            except Exception as e:
                logger.error(
                    f"Failed to send no matches notification: {str(e)}",
                    exc_info=True,
                )
                raise BusinessLogicError(
                    f"Failed to send no matches notification: {str(e)}"
                )

    async def _send_email(
        self, recipients: List[str], subject: str, body: str
    ) -> Dict[str, Any]:
        """Send email notification (mock implementation)"""
        # Mock email sending - replace with actual email service
        logger.info(f"Sending email to {len(recipients)} recipients: {subject}")
        await asyncio.sleep(0.1)  # Simulate network delay
        return {"status": "sent", "recipients": len(recipients)}

    async def _send_slack(self, recipients: List[str], message: str) -> Dict[str, Any]:
        """Send Slack notification (mock implementation)"""
        # Mock Slack sending - replace with actual Slack API
        logger.info(f"Sending Slack message to {len(recipients)} recipients")
        await asyncio.sleep(0.05)
        return {"status": "sent", "recipients": len(recipients)}

    async def _send_sms(self, recipients: List[str], message: str) -> Dict[str, Any]:
        """Send SMS notification (mock implementation)"""
        # Mock SMS sending - replace with actual SMS service
        logger.info(f"Sending SMS to {len(recipients)} recipients")
        await asyncio.sleep(0.1)
        return {"status": "sent", "recipients": len(recipients)}

    async def _send_in_app(
        self,
        recipients: List[str],
        notification_data: Dict[str, Any],
        notification_id: str,
    ) -> Dict[str, Any]:
        """Send in-app notification"""
        # Store notification for each recipient
        for recipient in recipients:
            await self._add_to_user_notification_list(recipient, notification_id)

            # Store full notification data
            notification_key = f"notification:{notification_id}"
            await self._redis_set(
                notification_key,
                json.dumps(
                    {
                        "id": notification_id,
                        "recipient": recipient,
                        "created_at": datetime.now(timezone.utc).isoformat(),
                        **notification_data,
                    }
                ),
                ex=86400 * 30,  # 30 days
            )

        return {"status": "sent", "recipients": len(recipients)}

    async def _send_webhook(self, notification_data: Dict[str, Any]) -> Dict[str, Any]:
        """Send webhook notification (mock implementation)"""
        # Mock webhook sending - replace with actual HTTP client
        logger.info("Sending webhook notification")
        await asyncio.sleep(0.02)
        return {"status": "sent", "webhook_url": "configured_webhook_url"}

    def _check_rate_limit(self, channels: List[NotificationChannel]) -> bool:
        """Check if rate limit allows sending"""
        now = datetime.now(timezone.utc)
        window_start = now - timedelta(minutes=1)

        for channel in channels:
            channel_key = str(channel)
            if channel_key not in self._rate_limits:
                self._rate_limits[channel_key] = []

            # Clean old entries
            self._rate_limits[channel_key] = [
                ts for ts in self._rate_limits[channel_key] if ts > window_start
            ]

            # Check limit
            if len(self._rate_limits[channel_key]) >= self.config.rate_limit_per_minute:
                return False

            # Add current timestamp
            self._rate_limits[channel_key].append(now)

        return True

    def _get_deduplication_key(
        self, notification_data: Dict[str, Any], recipients: List[str]
    ) -> str:
        """Generate deduplication key"""
        content = f"{notification_data.get('type', '')}-{notification_data.get('title', '')}-{'-'.join(sorted(recipients))}"
        return f"notif_dedup_{hash(content)}"

    # Redis client methods with error handling
    async def _redis_set(self, key: str, value: str, ex: Optional[int] = None) -> bool:
        """Set value in Redis with error handling"""
        try:
            cache_manager = CacheManager(self.redis_client)
            return await cache_manager.set(key, value, ttl=ex)
        except Exception as e:
            logger.error(f"Redis set operation failed: {str(e)}")
            return False

    async def _redis_get(self, key: str) -> Optional[str]:
        """Get value from Redis with error handling"""
        try:
            cache_manager = CacheManager(self.redis_client)
            result = await cache_manager.get(key)
            return result if result is not None else None
        except Exception as e:
            logger.error(f"Redis get operation failed: {str(e)}")
            return None

    async def _add_to_user_notification_list(
        self, user_id: str, notification_id: str, max_notifications: int = 1000
    ):
        """Add notification to user's list with size limit"""
        try:
            key = f"user_notifications:{user_id}"

            # Use Redis client directly for list operations
            await self.redis_client.ensure_connection()
            client = self.redis_client.client

            # Try Redis list operations first
            try:
                # Run Redis operations in executor to handle sync/async
                loop = asyncio.get_event_loop()

                def redis_operations():
                    client.lpush(key, notification_id)
                    client.ltrim(key, 0, max_notifications - 1)
                    client.expire(key, 86400 * 30)  # 30 days

                await loop.run_in_executor(None, redis_operations)
                return

            except Exception as e:
                logger.warning(f"Redis list operations failed: {str(e)}")

            # Fallback: maintain as JSON array using cache manager
            cache_manager = CacheManager(self.redis_client)
            data = await cache_manager.get(key)
            if data:
                try:
                    ids = json.loads(data) if isinstance(data, str) else data
                except (json.JSONDecodeError, TypeError):
                    ids = []
            else:
                ids = []

            # Add to front and limit size
            if isinstance(ids, list):
                ids.insert(0, notification_id)
                if len(ids) > max_notifications:
                    ids = ids[:max_notifications]
            else:
                ids = [notification_id]

            # Store back
            await cache_manager.set(key, ids, ttl=86400 * 30)  # 30 days

        except Exception as e:
            logger.error(f"Failed to add notification to user list: {str(e)}")

    # Main notification methods
    async def send_matching_completed_notification(
        self,
        session_id: UUID,
        overall_score: float,
        summary: Dict[str, Any],
        recipients: Optional[List[str]] = None,
        channels: Optional[List[NotificationChannel]] = None,
    ) -> Dict[str, Any]:
        """Send notification when matching is completed"""
        with ExceptionContext(
            logger, f"send_matching_completed:{session_id}", auto_log=True
        ):
            try:
                # Get session and invoice data
                session = await self._get_session_with_validation(session_id)
                invoice = await self._get_invoice_with_validation(session.invoice_id)

                # Determine priority and channels
                priority = self._get_priority_by_score(overall_score)
                channels = channels or self._get_default_channels(
                    NotificationType.MATCHING_COMPLETED, priority
                )

                # Build notification data
                notification_data = await self._build_matching_completed_data(
                    session, invoice, overall_score, summary
                )

                # Get recipients if not provided
                if not recipients:
                    recipients = await self._get_notification_recipients(
                        NotificationType.MATCHING_COMPLETED,
                        getattr(invoice, "company_code", None),
                        getattr(invoice, "branch_code", None),
                    )

                # Send notifications with metrics tracking
                start_time = datetime.now(timezone.utc)
                results = await self._send_notification_with_retry(
                    NotificationType.MATCHING_COMPLETED,
                    notification_data,
                    recipients,
                    channels,
                    priority,
                )
                duration = (datetime.now(timezone.utc) - start_time).total_seconds()

                # Update metrics
                for channel in channels:
                    self._metrics.record_sent(
                        channel, priority, NotificationType.MATCHING_COMPLETED, duration
                    )

                # Audit log
                if self.audit_service:
                    try:
                        self.audit_service.log_system_event(
                            event_type=AuditEventType.SYSTEM_INFO,
                            severity=AuditSeverity.INFO,
                            description=f"Notification sent for matching completed: {session_id}",
                            details={
                                "type": str(NotificationType.MATCHING_COMPLETED),
                                "session_id": str(session_id),
                                "recipients_count": len(recipients),
                                "channels": [str(c) for c in channels],
                                "priority": str(priority),
                            },
                        )
                    except Exception as e:
                        logger.warning(f"Failed to log audit event: {str(e)}")

                return results

            except Exception as e:
                logger.error(
                    f"Failed to send matching completed notification: {str(e)}"
                )
                raise BusinessLogicError(f"Failed to send notification: {str(e)}")

    async def send_matching_failed_notification(
        self,
        session_id: UUID,
        error_message: str,
        error_details: Optional[Dict[str, Any]] = None,
        recipients: Optional[List[str]] = None,
        channels: Optional[List[NotificationChannel]] = None,
    ) -> Dict[str, Any]:
        """Send notification when matching fails"""
        with ExceptionContext(
            logger, f"send_matching_failed:{session_id}", auto_log=True
        ):
            try:
                # Get session and invoice data
                session = await self._get_session_with_validation(session_id)
                invoice = None
                try:
                    invoice = await self._get_invoice_with_validation(
                        session.invoice_id
                    )
                except ValidationError:
                    logger.warning(f"Invoice not found for session {session_id}")

                # Determine priority and channels
                priority = NotificationPriority.HIGH
                channels = channels or self._get_default_channels(
                    NotificationType.MATCHING_FAILED, priority
                )

                # Build notification data
                notification_data = await self._build_matching_failed_data(
                    session, invoice, error_message, error_details
                )

                # Get recipients if not provided
                if not recipients:
                    recipients = await self._get_notification_recipients(
                        NotificationType.MATCHING_FAILED,
                        getattr(invoice, "company_code", None) if invoice else None,
                        getattr(invoice, "branch_code", None) if invoice else None,
                    )

                # Send notification immediately for failures
                start_time = datetime.now(timezone.utc)
                results = await self._send_notification_immediate(
                    NotificationType.MATCHING_FAILED,
                    notification_data,
                    recipients,
                    channels,
                    priority,
                )
                duration = (datetime.now(timezone.utc) - start_time).total_seconds()

                # Update metrics
                for channel in channels:
                    self._metrics.record_sent(
                        channel, priority, NotificationType.MATCHING_FAILED, duration
                    )

                return results

            except Exception as e:
                logger.error(f"Failed to send matching failed notification: {str(e)}")
                raise BusinessLogicError(f"Failed to send notification: {str(e)}")

    async def send_review_required_notification(
        self,
        result_ids: List[UUID],
        recipients: Optional[List[str]] = None,
        channels: Optional[List[NotificationChannel]] = None,
    ) -> Dict[str, Any]:
        """Send notification when manual review is required"""
        with ExceptionContext(
            logger, f"send_review_required:{len(result_ids)}_items", auto_log=True
        ):
            try:
                if not result_ids:
                    raise ValidationError(
                        "No result IDs provided for review notification"
                    )

                # Get results data in batches
                results_data, company_codes = await self._get_results_data_batch(
                    result_ids
                )

                # Determine priority and channels
                priority = NotificationPriority.MEDIUM
                channels = channels or self._get_default_channels(
                    NotificationType.REVIEW_REQUIRED, priority
                )

                # Build notification data
                notification_data = await self._build_review_required_data(
                    results_data, company_codes
                )

                # Get recipients if not provided
                if not recipients:
                    recipients = await self._get_review_recipients(company_codes)

                # Send notifications
                start_time = datetime.now(timezone.utc)
                results = await self._send_notification_with_retry(
                    NotificationType.REVIEW_REQUIRED,
                    notification_data,
                    recipients,
                    channels,
                    priority,
                )
                duration = (datetime.now(timezone.utc) - start_time).total_seconds()

                # Update metrics
                for channel in channels:
                    self._metrics.record_sent(
                        channel, priority, NotificationType.REVIEW_REQUIRED, duration
                    )

                return results

            except Exception as e:
                logger.error(f"Failed to send review required notification: {str(e)}")
                raise BusinessLogicError(f"Failed to send notification: {str(e)}")

    async def send_system_error_notification(
        self,
        error_type: str,
        error_message: str,
        error_context: Optional[Dict[str, Any]] = None,
        recipients: Optional[List[str]] = None,
        channels: Optional[List[NotificationChannel]] = None,
    ) -> Dict[str, Any]:
        """Send notification for system errors"""
        with ExceptionContext(logger, f"send_system_error:{error_type}", auto_log=True):
            try:
                # Determine priority and channels
                priority = NotificationPriority.CRITICAL
                channels = channels or self._get_default_channels(
                    NotificationType.SYSTEM_ERROR, priority
                )

                # Get system info
                server_info = await self._get_server_info()
                system_metrics = await self._get_system_metrics()

                # Build notification data
                notification_data = {
                    "type": NotificationType.SYSTEM_ERROR,
                    "title": f"System Error - {error_type}",
                    "message": f"Critical system error: {error_message}",
                    "data": {
                        "error_type": error_type,
                        "error_message": error_message,
                        "error_context": error_context or {},
                        "occurred_at": datetime.now(timezone.utc).isoformat(),
                        "server_info": server_info,
                        "system_metrics": system_metrics,
                    },
                    "action_links": {
                        "system_health": "/admin/system-health",
                        "error_logs": "/admin/logs/errors",
                    },
                }

                # Get recipients if not provided
                if not recipients:
                    recipients = await self._get_notification_recipients(
                        NotificationType.SYSTEM_ERROR
                    )

                # Send notification immediately for critical errors
                start_time = datetime.now(timezone.utc)
                results = await self._send_notification_immediate(
                    NotificationType.SYSTEM_ERROR,
                    notification_data,
                    recipients,
                    channels,
                    priority,
                )
                duration = (datetime.now(timezone.utc) - start_time).total_seconds()

                # Update metrics
                for channel in channels:
                    self._metrics.record_sent(
                        channel, priority, NotificationType.SYSTEM_ERROR, duration
                    )

                return results

            except Exception as e:
                logger.error(f"Failed to send system error notification: {str(e)}")
                # Don't raise here to avoid recursive errors
                return {"status": "failed", "error": str(e)}

    async def send_tolerance_violation_notification(
        self,
        violations: List[Dict[str, Any]],
        recipients: Optional[List[str]] = None,
        channels: Optional[List[NotificationChannel]] = None,
    ) -> Dict[str, Any]:
        """Send notification for tolerance violations"""
        with ExceptionContext(
            logger,
            f"send_tolerance_violation:{len(violations)}_violations",
            auto_log=True,
        ):
            try:
                if not violations:
                    raise ValidationError("No violations provided")

                # Analyze violations
                severity_breakdown = self._analyze_violation_severity(violations)
                affected_vendors = self._get_affected_vendors(violations)

                # Determine priority based on severity
                if severity_breakdown["critical"] > 0:
                    priority = NotificationPriority.CRITICAL
                elif severity_breakdown["high"] > 0:
                    priority = NotificationPriority.HIGH
                else:
                    priority = NotificationPriority.MEDIUM

                channels = channels or self._get_default_channels(
                    NotificationType.TOLERANCE_VIOLATION, priority
                )

                # Build notification data
                notification_data = {
                    "type": NotificationType.TOLERANCE_VIOLATION,
                    "title": f"Tolerance Violations Detected - {len(violations)} Items",
                    "message": f"{len(violations)} tolerance violations require attention",
                    "data": {
                        "violations_count": len(violations),
                        "severity_breakdown": severity_breakdown,
                        "affected_vendors": affected_vendors,
                        "violations": violations[
                            :10
                        ],  # Limit to first 10 for notification
                        "detected_at": datetime.now(timezone.utc).isoformat(),
                    },
                    "action_links": {
                        "review_violations": "/tolerance/violations",
                        "adjust_rules": "/tolerance/rules",
                    },
                }

                # Get recipients if not provided
                if not recipients:
                    recipients = await self._get_notification_recipients(
                        NotificationType.TOLERANCE_VIOLATION
                    )

                # Send notifications
                start_time = datetime.now(timezone.utc)
                results = await self._send_notification_with_retry(
                    NotificationType.TOLERANCE_VIOLATION,
                    notification_data,
                    recipients,
                    channels,
                    priority,
                )
                duration = (datetime.now(timezone.utc) - start_time).total_seconds()

                # Update metrics
                for channel in channels:
                    self._metrics.record_sent(
                        channel,
                        priority,
                        NotificationType.TOLERANCE_VIOLATION,
                        duration,
                    )

                return results

            except Exception as e:
                logger.error(
                    f"Failed to send tolerance violation notification: {str(e)}"
                )
                raise BusinessLogicError(f"Failed to send notification: {str(e)}")

    async def send_batch_completion_notification(
        self,
        batch_id: str,
        summary: Dict[str, Any],
        recipients: Optional[List[str]] = None,
        channels: Optional[List[NotificationChannel]] = None,
    ) -> Dict[str, Any]:
        """Send notification when batch processing is completed"""
        with ExceptionContext(
            logger, f"send_batch_completion:{batch_id}", auto_log=True
        ):
            try:
                # Determine if this is success or failure based on summary
                is_success = summary.get("success", True)
                notification_type = (
                    NotificationType.BATCH_COMPLETED
                    if is_success
                    else NotificationType.BATCH_FAILED
                )

                # Determine priority
                priority = self._determine_batch_priority(summary)
                channels = channels or self._get_default_channels(
                    notification_type, priority
                )

                # Build notification data
                notification_data = {
                    "type": notification_type,
                    "title": f"Batch {'Completed' if is_success else 'Failed'} - {batch_id}",
                    "message": f"Batch processing {'completed successfully' if is_success else 'failed'}: {batch_id}",
                    "data": {
                        "batch_id": batch_id,
                        "success": is_success,
                        "summary": summary,
                        "completed_at": datetime.now(timezone.utc).isoformat(),
                    },
                    "action_links": {
                        "view_batch": f"/batches/{batch_id}",
                        "download_report": f"/batches/{batch_id}/report",
                    },
                }

                # Get recipients if not provided
                if not recipients:
                    recipients = await self._get_notification_recipients(
                        notification_type
                    )

                # Send notifications
                start_time = datetime.now(timezone.utc)
                results = await self._send_notification_with_retry(
                    notification_type,
                    notification_data,
                    recipients,
                    channels,
                    priority,
                )
                duration = (datetime.now(timezone.utc) - start_time).total_seconds()

                # Update metrics
                for channel in channels:
                    self._metrics.record_sent(
                        channel, priority, notification_type, duration
                    )

                return results

            except Exception as e:
                logger.error(f"Failed to send batch completion notification: {str(e)}")
                raise BusinessLogicError(f"Failed to send notification: {str(e)}")

    # Utility methods
    async def get_user_notifications(
        self,
        user_id: str,
        limit: int = 50,
        offset: int = 0,
        unread_only: bool = False,
    ) -> List[Dict[str, Any]]:
        """Get notifications for a specific user"""
        try:
            key = f"user_notifications:{user_id}"
            cache_manager = CacheManager(self.redis_client)
            data = await cache_manager.get(key)

            if not data:
                return []

            try:
                notification_ids = data if isinstance(data, list) else json.loads(data)
            except (json.JSONDecodeError, TypeError):
                return []

            # Apply pagination
            paginated_ids = notification_ids[offset : offset + limit]

            # Get notification details
            notifications = []
            for notification_id in paginated_ids:
                notification_key = f"notification:{notification_id}"
                notification_data = await cache_manager.get(notification_key)

                if notification_data:
                    try:
                        if isinstance(notification_data, dict):
                            notification = notification_data
                        else:
                            notification = json.loads(notification_data)
                        if not unread_only or not notification.get("read", False):
                            notifications.append(notification)
                    except (json.JSONDecodeError, TypeError):
                        continue

            return notifications

        except Exception as e:
            logger.error(f"Failed to get user notifications: {str(e)}")
            return []

    async def mark_notification_read(self, user_id: str, notification_id: str) -> bool:
        """Mark a notification as read"""
        try:
            notification_key = f"notification:{notification_id}"
            cache_manager = CacheManager(self.redis_client)
            data = await cache_manager.get(notification_key)

            if not data:
                return False

            try:
                if isinstance(data, dict):
                    notification = data
                else:
                    notification = json.loads(data)

                # Only allow user to mark their own notifications
                if notification.get("recipient") != user_id:
                    return False

                notification["read"] = True
                notification["read_at"] = datetime.now(timezone.utc).isoformat()

                await cache_manager.set(notification_key, notification, ttl=86400 * 30)
                return True

            except (json.JSONDecodeError, TypeError):
                return False

        except Exception as e:
            logger.error(f"Failed to mark notification read: {str(e)}")
            return False

    async def get_notification_metrics(self) -> Dict[str, Any]:
        """Get notification delivery metrics"""
        return self._metrics.get_summary()

    async def cleanup_old_notifications(self, days: int = 30):
        """Cleanup old notifications (should be run as scheduled task)"""
        try:
            cutoff_date = datetime.now(timezone.utc) - timedelta(days=days)
            logger.info(f"Cleaning up notifications older than {cutoff_date}")

            # This would need to be implemented based on your Redis patterns
            # For now, Redis TTL handles most cleanup automatically

            # Clean deduplication cache
            self._deduplication_cache.clear()

            # Clean rate limit cache
            now = datetime.now(timezone.utc)
            window_start = now - timedelta(minutes=1)
            for channel_key in self._rate_limits:
                self._rate_limits[channel_key] = [
                    ts for ts in self._rate_limits[channel_key] if ts > window_start
                ]

            logger.info("Notification cleanup completed")

        except Exception as e:
            logger.error(f"Failed to cleanup notifications: {str(e)}")

    def get_health_status(self) -> Dict[str, Any]:
        """Get service health status"""
        try:
            return {
                "status": "healthy",
                "metrics": self._metrics.get_summary(),
                "cache_size": {
                    "templates": len(self._templates_cache),
                    "recipients": len(self._recipients_cache),
                    "deduplication": len(self._deduplication_cache),
                },
                "rate_limits": {
                    channel: len(timestamps)
                    for channel, timestamps in self._rate_limits.items()
                },
                "config": {
                    "max_retries": self.config.max_retries,
                    "batch_size": self.config.batch_size,
                    "rate_limit_per_minute": self.config.rate_limit_per_minute,
                    "deduplication_enabled": self.config.enable_deduplication,
                },
            }
        except Exception as e:
            return {
                "status": "unhealthy",
                "error": str(e),
            }
