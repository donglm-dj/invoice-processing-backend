"""
Enhanced Audit Service Module

This module handles audit logging for all important business operations
including matching activities, user actions, and system events.
Integrates with both general audit logging and match-specific audit logging.
"""

import json
import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional, Union
from uuid import UUID

from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.config.settings import get_settings
from app.database.models.model_audit_log import (
    ModelAuditLog,
)
from app.database.models.model_match_audit_log import ModelMatchAuditLog
from app.utils.exceptions import (
    BaseInvoiceProcessingError,
    ErrorCategory,
    ErrorSeverity,
)

logger = logging.getLogger(__name__)
settings = get_settings()


class AuditError(BaseInvoiceProcessingError):
    """Raised when audit operations fail"""

    def __init__(self, message: str, **kwargs):
        super().__init__(
            message,
            error_code="AUDIT_ERROR",
            category=ErrorCategory.DATABASE,
            severity=ErrorSeverity.HIGH,
            **kwargs,
        )


class AuditEventType(Enum):
    """Types of audit events"""

    # Matching Events
    MATCHING_STARTED = "matching_started"
    MATCHING_COMPLETED = "matching_completed"
    MATCHING_FAILED = "matching_failed"
    MATCHING_NO_CANDIDATES = "matching_no_candidates"
    MATCHING_NO_MATCHES = "matching_no_matches"
    VENDOR_MAPPING_FAILED = "vendor_mapping_failed"
    RULE_APPLIED = "rule_applied"
    AUTO_APPROVAL = "auto_approval"

    # User Actions
    USER_LOGIN = "user_login"
    USER_LOGOUT = "user_logout"
    MANUAL_REVIEW = "manual_review"
    MANUAL_APPROVAL = "manual_approval"
    MANUAL_REJECTION = "manual_rejection"

    # Data Operations
    DATA_CREATED = "data_created"
    DATA_UPDATED = "data_updated"
    DATA_DELETED = "data_deleted"
    DATA_EXPORTED = "data_exported"
    DATA_IMPORTED = "data_imported"

    # System Events
    SYSTEM_ERROR = "system_error"
    SYSTEM_WARNING = "system_warning"
    SYSTEM_INFO = "system_info"

    # Configuration Changes
    RULE_CREATED = "rule_created"
    RULE_UPDATED = "rule_updated"
    RULE_DELETED = "rule_deleted"
    TOLERANCE_UPDATED = "tolerance_updated"


class AuditSeverity(Enum):
    """Audit event severity levels"""

    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"


@dataclass
class AuditEvent:
    """Audit event data structure"""

    event_type: AuditEventType
    severity: AuditSeverity
    entity_type: Optional[str] = None
    entity_id: Optional[str] = None
    user_id: Optional[str] = None
    session_id: Optional[uuid.UUID] = None
    description: Optional[str] = None
    details: Optional[Dict[str, Any]] = None
    timestamp: Optional[datetime] = None
    ip_address: Optional[str] = None
    user_agent: Optional[str] = None

    def __post_init__(self):
        if self.timestamp is None:
            self.timestamp = datetime.now(timezone.utc)


class AuditService:
    """Enhanced service for handling audit logging and querying"""

    def __init__(self, db_session: Session):
        self.db = db_session
        self.retention_days = settings.audit_retention_days or 365

    def log_event(self, event: AuditEvent) -> bool:
        """
        Log an audit event - routes to appropriate audit table based on event type

        Args:
            event: The audit event to log

        Returns:
            True if logged successfully, False otherwise
        """
        try:
            # Check if this is a matching-related event that should go to MatchAuditLog
            if self._should_use_match_audit_log(event):
                return self._log_to_match_audit_log(event)
            else:
                return self._log_to_general_audit_log(event)

        except Exception as e:
            logger.error(f"Failed to log audit event: {str(e)}")
            return False

    def log_system_event(
        self,
        event_type: AuditEventType,
        severity: AuditSeverity,
        description: str,
        details: Optional[Dict[str, Any]] = None,
        entity_type: Optional[str] = None,
        entity_id: Optional[str] = None,
    ):
        """Log system events"""
        event = AuditEvent(
            event_type=event_type,
            severity=severity,
            entity_type=entity_type,
            entity_id=entity_id,
            description=description,
            details=details,
        )
        self.log_event(event)

    def _should_use_match_audit_log(self, event: AuditEvent) -> bool:
        """Determine if event should be logged to MatchAuditLog"""
        # Return False if MatchAuditLog is not available
        if ModelMatchAuditLog is None:
            return False

        matching_events = {
            AuditEventType.MATCHING_STARTED,
            AuditEventType.MATCHING_COMPLETED,
            AuditEventType.MATCHING_FAILED,
            AuditEventType.RULE_APPLIED,
            AuditEventType.AUTO_APPROVAL,
            AuditEventType.MANUAL_APPROVAL,
            AuditEventType.MANUAL_REJECTION,
            AuditEventType.MANUAL_REVIEW,
        }

        return (
            event.event_type in matching_events
            and event.entity_type in ["invoice", "matching_session", "matching_rule"]
            and event.entity_id is not None
        )

    def _log_to_match_audit_log(self, event: AuditEvent) -> bool:
        """Log event to MatchAuditLog table"""
        try:
            # Map AuditEvent to MatchAuditLog fields
            invoice_id = None
            if event.entity_type == "invoice":
                invoice_id = uuid.UUID(event.entity_id) if event.entity_id else None
            elif event.details and "invoice_id" in event.details:
                invoice_id = uuid.UUID(event.details["invoice_id"])

            if not invoice_id:
                logger.warning(
                    f"Cannot log matching event without invoice_id: {event.event_type}"
                )
                return self._log_to_general_audit_log(event)

            match_audit = ModelMatchAuditLog(
                session_id=event.session_id,
                invoice_id=invoice_id,
                action_type=event.event_type.value,
                action_details=event.details or {},
                performed_by=event.user_id or "system",
                performed_at=event.timestamp or datetime.now(timezone.utc),
                source_system="matching_service",
                created_by=event.user_id or "system",
                updated_by=event.user_id or "system",
            )

            self.db.add(match_audit)
            self.db.commit()

            logger.debug(f"Match audit event logged: {event.event_type.value}")
            return True

        except Exception as e:
            logger.error(f"Failed to log to match audit log: {str(e)}")
            self.db.rollback()
            return False

    def _log_to_general_audit_log(self, event: AuditEvent) -> bool:
        """Log event to general AuditLog table"""
        try:
            # Create audit log entry using the original AuditLog model
            audit_log = ModelAuditLog(
                event_type=event.event_type.value,
                severity=event.severity.value,
                entity_type=event.entity_type,
                entity_id=event.entity_id,
                user_id=event.user_id,
                session_id=str(event.session_id) if event.session_id else None,
                description=event.description,
                details=json.dumps(event.details) if event.details else None,
                timestamp=event.timestamp,
                ip_address=event.ip_address,
                user_agent=event.user_agent,
            )

            self.db.add(audit_log)
            self.db.commit()

            logger.debug(f"General audit event logged: {event.event_type.value}")
            return True

        except Exception as e:
            logger.error(f"Failed to log to general audit log: {str(e)}")
            self.db.rollback()
            return False

    def log_matching_started(
        self,
        session_id: UUID,
        user_id: Optional[str] = None,
        invoice_count: int = 0,
        matching_rules: Optional[List[str]] = None,
        invoice_ids: Optional[List[UUID]] = None,
    ):
        """Log matching session start - enhanced to support match audit log"""
        event = AuditEvent(
            event_type=AuditEventType.MATCHING_STARTED,
            severity=AuditSeverity.INFO,
            entity_type="matching_session",
            entity_id=str(session_id),
            user_id=user_id,
            session_id=session_id,
            description=f"Matching session started with {invoice_count} invoices",
            details={
                "invoice_count": invoice_count,
                "matching_rules": matching_rules or [],
                "invoice_ids": [str(id) for id in (invoice_ids or [])],
            },
        )
        self.log_event(event)

        # Also log individual invoice matching start events
        if invoice_ids:
            for invoice_id in invoice_ids:
                invoice_event = AuditEvent(
                    event_type=AuditEventType.MATCHING_STARTED,
                    severity=AuditSeverity.INFO,
                    entity_type="invoice",
                    entity_id=str(invoice_id),
                    user_id=user_id,
                    session_id=session_id,
                    description="Invoice matching started",
                    details={"matching_rules": matching_rules or []},
                )
                self.log_event(invoice_event)

    def log_matching_completed(
        self,
        session_id: uuid.UUID,
        user_id: Optional[str] = None,
        results_summary: Optional[Dict[str, int]] = None,
        processing_time: Optional[float] = None,
        invoice_results: Optional[Dict[UUID, Dict[str, Any]]] = None,
    ):
        """Log matching session completion - enhanced to support match audit log"""
        event = AuditEvent(
            event_type=AuditEventType.MATCHING_COMPLETED,
            severity=AuditSeverity.INFO,
            entity_type="matching_session",
            entity_id=str(session_id),
            user_id=user_id,
            session_id=session_id,
            description="Matching session completed successfully",
            details={
                "results_summary": results_summary or {},
                "processing_time_seconds": processing_time,
            },
        )
        self.log_event(event)

        # Log individual invoice results
        if invoice_results:
            for invoice_id, result in invoice_results.items():
                invoice_event = AuditEvent(
                    event_type=AuditEventType.MATCHING_COMPLETED,
                    severity=AuditSeverity.INFO,
                    entity_type="invoice",
                    entity_id=str(invoice_id),
                    user_id=user_id,
                    session_id=session_id,
                    description="Invoice matching completed",
                    details=result,
                )
                self.log_event(invoice_event)

    def log_matching_failed(
        self,
        session_id: uuid.UUID,
        error_message: str,
        user_id: Optional[str] = None,
        error_details: Optional[Dict[str, Any]] = None,
    ):
        """Log matching session failure"""
        event = AuditEvent(
            event_type=AuditEventType.MATCHING_FAILED,
            severity=AuditSeverity.HIGH,
            entity_type="matching_session",
            entity_id=str(session_id),
            user_id=user_id,
            session_id=session_id,
            description=f"Matching session failed: {error_message}",
            details=error_details or {},
        )
        self.log_event(event)

    def log_rule_applied(
        self,
        rule_id: int,
        rule_name: str,
        invoice_id: Union[str, UUID],
        session_id: Optional[uuid.UUID] = None,
        match_score: Optional[float] = None,
        match_details: Optional[Dict[str, Any]] = None,
        user_id: Optional[str] = None,
    ):
        """Log rule application - will be routed to MatchAuditLog"""
        event = AuditEvent(
            event_type=AuditEventType.RULE_APPLIED,
            severity=AuditSeverity.INFO,
            entity_type="invoice",
            entity_id=str(invoice_id),
            user_id=user_id,
            session_id=session_id,
            description=f"Rule '{rule_name}' applied to invoice",
            details={
                "rule_id": rule_id,
                "rule_name": rule_name,
                "match_score": match_score,
                "match_details": match_details or {},
            },
        )
        self.log_event(event)

    def log_manual_action(
        self,
        action_type: AuditEventType,
        invoice_id: Union[str, UUID],
        user_id: str,
        session_id: Optional[UUID] = None,
        reason: Optional[str] = None,
        additional_details: Optional[Dict[str, Any]] = None,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ):
        """Log manual user actions on invoices"""
        action_descriptions = {
            AuditEventType.MANUAL_APPROVAL: "Invoice manually approved",
            AuditEventType.MANUAL_REJECTION: "Invoice manually rejected",
            AuditEventType.MANUAL_REVIEW: "Invoice marked for manual review",
        }

        details = additional_details or {}
        if reason:
            details["reason"] = reason

        event = AuditEvent(
            event_type=action_type,
            severity=AuditSeverity.HIGH,
            entity_type="invoice",
            entity_id=str(invoice_id),
            user_id=user_id,
            session_id=session_id,
            description=action_descriptions.get(
                action_type, f"Manual action: {action_type.value}"
            ),
            details=details,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        self.log_event(event)

    # Keep all existing methods from original AuditService...
    def log_user_action(
        self,
        action_type: AuditEventType,
        user_id: str,
        entity_type: str,
        entity_id: str,
        description: str,
        details: Optional[Dict[str, Any]] = None,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ):
        """Log user actions"""
        severity = AuditSeverity.MEDIUM
        if action_type in [
            AuditEventType.MANUAL_APPROVAL,
            AuditEventType.MANUAL_REJECTION,
        ]:
            severity = AuditSeverity.HIGH

        event = AuditEvent(
            event_type=action_type,
            severity=severity,
            entity_type=entity_type,
            entity_id=entity_id,
            user_id=user_id,
            description=description,
            details=details,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        self.log_event(event)

    def get_matching_audit_logs(
        self,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        session_id: Optional[UUID] = None,
        invoice_id: Optional[UUID] = None,
        action_types: Optional[List[str]] = None,
        limit: int = 1000,
        offset: int = 0,
    ) -> List[Dict[str, Any]]:
        """Get audit logs from MatchAuditLog table"""
        try:
            query = self.db.query(ModelMatchAuditLog)

            # Apply filters
            if start_date:
                query = query.filter(ModelMatchAuditLog.performed_at >= start_date)
            if end_date:
                query = query.filter(ModelMatchAuditLog.performed_at <= end_date)
            if session_id:
                query = query.filter(ModelMatchAuditLog.session_id == session_id)
            if invoice_id:
                query = query.filter(ModelMatchAuditLog.invoice_id == invoice_id)
            if action_types:
                query = query.filter(ModelMatchAuditLog.action_type.in_(action_types))

            # Order by timestamp and apply pagination
            logs = (
                query.filter(ModelMatchAuditLog.is_active == "Y")
                .order_by(desc(ModelMatchAuditLog.performed_at))
                .offset(offset)
                .limit(limit)
                .all()
            )

            # Convert to dict format
            result = []
            for log in logs:
                log_dict = {
                    "audit_id": str(log.audit_id),
                    "session_id": str(log.session_id) if log.session_id else None,
                    "invoice_id": str(log.invoice_id),
                    "action_type": log.action_type,
                    "action_details": log.action_details,
                    "performed_by": log.performed_by,
                    "performed_at": log.performed_at,
                    "source_system": log.source_system,
                    "created_at": log.created_at,
                }
                result.append(log_dict)

            return result

        except Exception as e:
            logger.error(f"Failed to query matching audit logs: {str(e)}")
            raise AuditError(f"Failed to query matching audit logs: {str(e)}")

    # Keep other existing methods unchanged...
    def get_audit_logs(
        self,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        event_types: Optional[List[AuditEventType]] = None,
        **kwargs,
    ) -> List[Dict[str, Any]]:
        """Get general audit logs - kept for backward compatibility"""
        # Implementation remains the same as original
        try:
            query = self.db.query(ModelAuditLog)

            if start_date:
                query = query.filter(ModelAuditLog.timestamp >= start_date)
            if end_date:
                query = query.filter(ModelAuditLog.timestamp <= end_date)
            if event_types:
                event_type_values = [et.value for et in event_types]
                query = query.filter(ModelAuditLog.event_type.in_(event_type_values))

            # Add other filters from kwargs
            for key, value in kwargs.items():
                if hasattr(ModelAuditLog, key) and value is not None:
                    query = query.filter(getattr(ModelAuditLog, key) == value)

            logs = (
                query.order_by(desc(ModelAuditLog.timestamp))
                .limit(kwargs.get("limit", 1000))
                .all()
            )

            result = []
            for log in logs:
                details = None
                if log.details:
                    try:
                        details = json.loads(log.details)
                    except (json.JSONDecodeError, TypeError):
                        details = {"raw_details": log.details}

                log_dict = {
                    "id": log.id,
                    "event_type": log.event_type,
                    "severity": log.severity,
                    "entity_type": log.entity_type,
                    "entity_id": log.entity_id,
                    "user_id": log.user_id,
                    "session_id": log.session_id,
                    "description": log.description,
                    "details": details,
                    "timestamp": log.timestamp,
                    "ip_address": log.ip_address,
                    "user_agent": log.user_agent,
                }
                result.append(log_dict)

            return result

        except Exception as e:
            logger.error(f"Failed to query audit logs: {str(e)}")
            raise AuditError(f"Failed to query audit logs: {str(e)}")

    def log_data_change(
        self,
        change_type: AuditEventType,
        entity_type: str,
        entity_id: str,
        user_id: Optional[str] = None,
        description: str = "",
        old_values: Optional[Dict[str, Any]] = None,
        new_values: Optional[Dict[str, Any]] = None,
        session_id: Optional[UUID] = None,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ):
        """
        Log data changes (create, update, delete operations)

        Args:
            change_type: Type of change (e.g., RULE_CREATED, RULE_UPDATED, RULE_DELETED)
            entity_type: Type of entity being changed (e.g., "match_rule", "invoice", etc.)
            entity_id: ID of the entity being changed
            user_id: ID of the user making the change
            description: Human-readable description of the change
            old_values: Previous values (for updates and deletes)
            new_values: New values (for creates and updates)
            session_id: Optional session ID
            ip_address: Optional IP address of the user
            user_agent: Optional user agent string
        """
        try:
            # Determine severity based on change type
            severity = AuditSeverity.MEDIUM
            if change_type in [
                AuditEventType.RULE_CREATED,
                AuditEventType.RULE_UPDATED,
                AuditEventType.RULE_DELETED,
            ]:
                severity = AuditSeverity.HIGH
            elif change_type in [
                AuditEventType.DATA_EXPORTED,
                AuditEventType.DATA_IMPORTED,
            ]:
                severity = AuditSeverity.MEDIUM

            # Prepare detailed information about the change
            details: Dict[str, Any] = {}

            if old_values:
                details["old_values"] = old_values
            if new_values:
                details["new_values"] = new_values

            # For updates, calculate what actually changed
            if old_values and new_values:
                changed_fields = {}
                for key in new_values:
                    if key in old_values and old_values[key] != new_values[key]:
                        changed_fields[key] = {
                            "from": old_values[key],
                            "to": new_values[key],
                        }
                    elif key not in old_values:
                        changed_fields[key] = {"from": None, "to": new_values[key]}
                details["changed_fields"] = changed_fields
                details["change_count"] = len(changed_fields)

            # Add metadata
            if old_values or new_values:
                details["timestamp"] = datetime.now(timezone.utc).isoformat()

            # Create the audit event
            event = AuditEvent(
                event_type=change_type,
                severity=severity,
                entity_type=entity_type,
                entity_id=entity_id,
                user_id=user_id,
                session_id=session_id,
                description=description or f"Data change: {change_type.value}",
                details=details,
                ip_address=ip_address,
                user_agent=user_agent,
            )

            # Log the event
            success = self.log_event(event)

            if success:
                logger.info(
                    f"Data change logged: {change_type.value} for {entity_type}:{entity_id} by user:{user_id}"
                )
            else:
                logger.error(
                    f"Failed to log data change: {change_type.value} for {entity_type}:{entity_id}"
                )

            return success

        except Exception as e:
            logger.error(f"Error in log_data_change: {str(e)}")
            return False


# Keep existing helper functions and context managers...
def create_audit_service(db_session: Session) -> AuditService:
    """Factory function to create audit service"""
    return AuditService(db_session)


def log_data_change(
    audit_service: AuditService,
    operation: str,
    entity_type: str,
    entity_id: str,
    user_id: Optional[str] = None,
    old_data: Optional[Dict[str, Any]] = None,
    new_data: Optional[Dict[str, Any]] = None,
    description: Optional[str] = None,
):
    """Helper function to log data changes"""
    event_type_map = {
        "create": AuditEventType.DATA_CREATED,
        "update": AuditEventType.DATA_UPDATED,
        "delete": AuditEventType.DATA_DELETED,
    }

    event_type = event_type_map.get(operation.lower(), AuditEventType.DATA_UPDATED)

    details = {}
    if old_data:
        details["old_data"] = old_data
    if new_data:
        details["new_data"] = new_data

    if not description:
        description = f"{operation.capitalize()} operation on {entity_type} {entity_id}"

    event = AuditEvent(
        event_type=event_type,
        severity=AuditSeverity.MEDIUM,
        entity_type=entity_type,
        entity_id=entity_id,
        user_id=user_id,
        description=description,
        details=details,
    )

    audit_service.log_event(event)


# Context manager for audit logging
class AuditContext:
    """Context manager for audit logging operations"""

    def __init__(
        self,
        audit_service: AuditService,
        session_id: Optional[uuid.UUID] = None,
        user_id: Optional[str] = None,
    ):
        self.audit_service = audit_service
        self.session_id = session_id
        self.user_id = user_id
        self.start_time = None

    def __enter__(self):
        self.start_time = datetime.now(timezone.utc)
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if exc_type is not None:
            # Log any exceptions that occurred
            self.audit_service.log_system_event(
                event_type=AuditEventType.SYSTEM_ERROR,
                severity=AuditSeverity.HIGH,
                description=f"Operation failed: {str(exc_val)}",
                details={
                    "exception_type": exc_type.__name__,
                    "exception_message": str(exc_val),
                    "session_id": str(self.session_id) if self.session_id else None,
                    "user_id": self.user_id,
                },
            )

    def log_operation(
        self,
        operation_type: AuditEventType,
        description: str,
        details: Optional[Dict[str, Any]] = None,
    ):
        """Log an operation within the context"""
        event_details = details or {}
        if self.start_time:
            event_details["operation_duration"] = (
                datetime.now(timezone.utc) - self.start_time
            ).total_seconds()

        event = AuditEvent(
            event_type=operation_type,
            severity=AuditSeverity.INFO,
            session_id=self.session_id,
            user_id=self.user_id,
            description=description,
            details=event_details,
        )
        self.audit_service.log_event(event)


# Decorator for automatic audit logging
def audit_operation(
    operation_type: AuditEventType,
    entity_type: Optional[str] = None,
    severity: AuditSeverity = AuditSeverity.INFO,
    log_args: bool = False,
    log_result: bool = False,
):
    """
    Decorator to automatically audit function operations

    Args:
        operation_type: Type of audit event
        entity_type: Entity type being operated on
        severity: Event severity level
        log_args: Whether to log function arguments
        log_result: Whether to log function result
    """

    def decorator(func):
        def wrapper(*args, **kwargs):
            # Try to get audit service from first argument (usually self)
            audit_service = None
            if args and hasattr(args[0], "audit_service"):
                audit_service = args[0].audit_service
            elif args and hasattr(args[0], "db") and len(args) > 1:
                # Try to create audit service from db session
                try:
                    audit_service = AuditService(args[0].db)
                except Exception:
                    pass

            if not audit_service:
                # If no audit service available, just execute function
                return func(*args, **kwargs)

            start_time = datetime.now(timezone.utc)

            try:
                result = func(*args, **kwargs)

                # Log successful operation
                details = {}
                if log_args:
                    details["arguments"] = {
                        "args": [str(arg) for arg in args[1:]],  # Skip self
                        "kwargs": {k: str(v) for k, v in kwargs.items()},
                    }
                if log_result and result is not None:
                    details["result"] = str(result)[:1000]  # Limit result size

                details["execution_time"] = (
                    datetime.now(timezone.utc) - start_time
                ).total_seconds()

                event = AuditEvent(
                    event_type=operation_type,
                    severity=severity,
                    entity_type=entity_type,
                    description=f"Operation {func.__name__} completed successfully",
                    details=details,
                )
                audit_service.log_event(event)

                return result

            except Exception as e:
                # Log failed operation
                details = {
                    "error_message": str(e),
                    "error_type": type(e).__name__,
                    "execution_time": (
                        datetime.now(timezone.utc) - start_time
                    ).total_seconds(),
                }

                if log_args:
                    details["arguments"] = {
                        "args": [str(arg) for arg in args[1:]],
                        "kwargs": {k: str(v) for k, v in kwargs.items()},
                    }

                event = AuditEvent(
                    event_type=AuditEventType.SYSTEM_ERROR,
                    severity=AuditSeverity.HIGH,
                    entity_type=entity_type,
                    description=f"Operation {func.__name__} failed",
                    details=details,
                )
                audit_service.log_event(event)

                raise

        return wrapper

    return decorator
