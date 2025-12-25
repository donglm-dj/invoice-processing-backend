"""
Custom exceptions for Invoice Processing Service
Enhanced with better error handling and additional exception types
"""

import uuid
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional, Union


# ==========================================
# Error Severity Levels
# ==========================================
class ErrorSeverity(str, Enum):
    """Error severity levels for better error handling"""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class ErrorCategory(str, Enum):
    """Error categories for better organization"""

    CONFIGURATION = "configuration"
    DATABASE = "database"
    EXTERNAL_SERVICE = "external_service"
    BUSINESS_LOGIC = "business_logic"
    VALIDATION = "validation"
    AUTHENTICATION = "authentication"
    AUTHORIZATION = "authorization"
    RATE_LIMIT = "rate_limit"


# ==========================================
# Base Exception Class
# ==========================================
class BaseInvoiceProcessingError(Exception):
    """
    Base exception for all invoice processing errors
    Enhanced with severity levels and better error tracking
    """

    def __init__(
        self,
        message: str,
        error_code: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
        invoice_id: Optional[uuid.UUID] = None,
        session_id: Optional[uuid.UUID] = None,
        severity: ErrorSeverity = ErrorSeverity.MEDIUM,
        category: Optional[ErrorCategory] = None,
        retryable: bool = False,
        user_message: Optional[str] = None,
        field_errors: Optional[Dict[str, Union[str, List[str]]]] = None,
    ):
        super().__init__(message)
        self.message = message
        self.error_code = error_code
        self.details = details or {}
        self.invoice_id = invoice_id
        self.session_id = session_id
        self.severity = severity
        self.category = category
        self.retryable = retryable
        self.user_message = user_message or message
        self.field_errors = field_errors or {}
        self.timestamp: Optional[datetime] = None  # Will be set by error handler

    def to_dict(self) -> Dict[str, Any]:
        """Convert exception to dictionary for logging/API responses"""
        return {
            "error_type": self.__class__.__name__,
            "message": self.message,
            "user_message": self.user_message,
            "error_code": self.error_code,
            "severity": self.severity.value if self.severity else None,
            "category": self.category.value if self.category else None,
            "retryable": self.retryable,
            "details": self.details,
            "invoice_id": str(self.invoice_id) if self.invoice_id else None,
            "session_id": str(self.session_id) if self.session_id else None,
            "timestamp": self.timestamp.isoformat() if self.timestamp else None,
        }

    def with_context(self, **context) -> "BaseInvoiceProcessingError":
        """Add context information to the exception"""
        self.details.update(context)
        return self


class ValidationError(BaseInvoiceProcessingError):
    """Raised when input validation fails"""

    def __init__(
        self,
        message: str,
        validation_field: Optional[str] = None,
        validation_value: Optional[Any] = None,
        **kwargs,
    ):
        super().__init__(
            message,
            error_code="VALIDATION_ERROR",
            category=ErrorCategory.VALIDATION,
            severity=ErrorSeverity.MEDIUM,
            retryable=False,
            user_message="Input validation failed. Please check your data.",
            **kwargs,
        )
        self.validation_field = validation_field
        self.validation_value = validation_value

        if validation_field:
            self.details["validation_field"] = validation_field
        if validation_value is not None:
            self.details["validation_value"] = str(validation_value)


class DataIntegrityError(BaseInvoiceProcessingError):
    """
    Exception raised when data integrity constraints are violated.

    This exception is typically used when:
    - Duplicate keys/codes are found
    - Foreign key constraints are violated
    - Data consistency rules are broken
    - Database integrity constraints fail
    """

    def __init__(
        self,
        message: str,
        constraint_name: Optional[str] = None,
        constraint_value: Optional[str] = None,
        **kwargs,
    ):
        super().__init__(
            message,
            error_code="DATA_INTEGRITY_ERROR",
            category=ErrorCategory.DATABASE,
            severity=ErrorSeverity.HIGH,
            retryable=False,
            user_message="Data integrity constraint violation occurred.",
            **kwargs,
        )
        self.constraint_name = constraint_name
        self.constraint_value = constraint_value

        if constraint_name:
            self.details["constraint_name"] = constraint_name
        if constraint_value:
            self.details["constraint_value"] = constraint_value


# ==========================================
# Configuration and Setup Errors
# ==========================================
class ConfigurationError(BaseInvoiceProcessingError):
    """Raised when there are configuration issues"""

    def __init__(self, message: str, config_key: Optional[str] = None, **kwargs):
        super().__init__(
            message,
            error_code="CONFIG_ERROR",
            category=ErrorCategory.CONFIGURATION,
            severity=ErrorSeverity.CRITICAL,
            **kwargs,
        )
        if config_key:
            self.details["config_key"] = config_key


class DatabaseConnectionError(BaseInvoiceProcessingError):
    """Raised when database connection fails"""

    def __init__(self, message: str, **kwargs):
        super().__init__(
            message,
            error_code="DB_CONNECTION_ERROR",
            category=ErrorCategory.DATABASE,
            severity=ErrorSeverity.CRITICAL,
            retryable=True,
            user_message="Database connection issue. Please try again later.",
            **kwargs,
        )


class DatabaseError(BaseInvoiceProcessingError):
    """Raised for general database operation errors"""

    def __init__(self, message: str, operation: Optional[str] = None, **kwargs):
        super().__init__(
            message,
            error_code="DATABASE_ERROR",
            category=ErrorCategory.DATABASE,
            severity=ErrorSeverity.HIGH,
            retryable=True,
            user_message="Database operation failed. Please try again.",
            **kwargs,
        )
        if operation:
            self.details["operation"] = operation


class RedisConnectionError(BaseInvoiceProcessingError):
    """Raised when Redis connection fails"""

    def __init__(self, message: str, **kwargs):
        super().__init__(
            message,
            error_code="REDIS_CONNECTION_ERROR",
            category=ErrorCategory.EXTERNAL_SERVICE,
            severity=ErrorSeverity.HIGH,
            retryable=True,
            user_message="Cache service unavailable. Some features may be slower.",
            **kwargs,
        )


# ==========================================
# Matching Engine Errors
# ==========================================
class MatchingEngineError(BaseInvoiceProcessingError):
    """Base exception for matching engine errors"""

    def __init__(self, message: str, **kwargs):
        kwargs.setdefault("category", ErrorCategory.BUSINESS_LOGIC)
        super().__init__(message, **kwargs)


class MatchingValidationError(MatchingEngineError):
    """Raised when invoice validation fails before matching"""

    def __init__(
        self,
        message: str,
        validation_failures: Optional[List[Dict[str, Any]]] = None,
        **kwargs,
    ):
        super().__init__(
            message,
            error_code="MATCHING_VALIDATION_ERROR",
            category=ErrorCategory.VALIDATION,
            **kwargs,
        )
        self.validation_failures = validation_failures or []
        self.details = dict(self.details)
        self.details["validation_failures"] = self.validation_failures


class RuleSelectionError(MatchingEngineError):
    """Raised when matching rule selection fails"""

    def __init__(
        self, message: str, criteria: Optional[Dict[str, Any]] = None, **kwargs
    ):
        super().__init__(message, error_code="RULE_SELECTION_ERROR", **kwargs)
        self.criteria = criteria or {}
        self.details = dict(self.details)
        self.details["selection_criteria"] = self.criteria


class CandidateFinderError(MatchingEngineError):
    """Raised when PO candidate finding fails"""

    def __init__(
        self, message: str, search_criteria: Optional[Dict[str, Any]] = None, **kwargs
    ):
        super().__init__(message, error_code="CANDIDATE_FINDER_ERROR", **kwargs)
        self.search_criteria = search_criteria or {}
        self.details = dict(self.details)
        self.details["search_criteria"] = self.search_criteria


class MatchingExecutionError(MatchingEngineError):
    """Raised when matching execution fails"""

    def __init__(
        self,
        message: str,
        line_item_id: Optional[uuid.UUID] = None,
        matching_type: Optional[str] = None,
        **kwargs,
    ):
        super().__init__(message, error_code="MATCHING_EXECUTION_ERROR", **kwargs)
        self.line_item_id = line_item_id
        self.matching_type = matching_type
        self.details.update(
            {
                "line_item_id": str(line_item_id) if line_item_id else None,
                "matching_type": matching_type,
            }
        )


class ToleranceCheckError(MatchingEngineError):
    """Raised when tolerance checking fails"""

    def __init__(
        self,
        message: str,
        tolerance_violations: Optional[List[Dict[str, Any]]] = None,
        **kwargs,
    ):
        super().__init__(message, error_code="TOLERANCE_CHECK_ERROR", **kwargs)
        self.tolerance_violations = tolerance_violations or []
        self.details = dict(self.details)
        self.details["tolerance_violations"] = self.tolerance_violations


class ScoringError(MatchingEngineError):
    """Raised when matching scoring fails"""

    def __init__(self, message: str, scoring_method: Optional[str] = None, **kwargs):
        super().__init__(message, error_code="SCORING_ERROR", **kwargs)
        self.scoring_method = scoring_method
        self.details = dict(self.details)
        self.details["scoring_method"] = scoring_method


class MatchingError(MatchingEngineError):
    """Raised when matching operations fail"""

    def __init__(
        self,
        message: str,
        matching_stage: Optional[str] = None,
        item_id: Optional[str] = None,
        **kwargs,
    ):
        super().__init__(
            message,
            error_code="MATCHING_ERROR",
            severity=ErrorSeverity.HIGH,
            user_message="Matching operation failed. Please try again or contact support.",
            **kwargs,
        )
        self.matching_stage = matching_stage
        self.item_id = item_id

        if matching_stage:
            self.details["matching_stage"] = matching_stage
        if item_id:
            self.details["item_id"] = item_id


# ==========================================
# Data Access and Mapping Errors
# ==========================================
class DataAccessError(BaseInvoiceProcessingError):
    """Base exception for data access errors"""

    def __init__(self, message: str, **kwargs):
        kwargs.setdefault("category", ErrorCategory.DATABASE)
        kwargs.setdefault("retryable", True)
        super().__init__(message, **kwargs)


class NotFoundError(DataAccessError):
    """Base exception for not found errors"""

    def __init__(self, message: str, **kwargs):
        kwargs.setdefault("severity", ErrorSeverity.MEDIUM)
        kwargs.setdefault("retryable", False)
        super().__init__(message, **kwargs)


class InvoiceNotFoundError(NotFoundError):
    """Raised when invoice is not found"""

    def __init__(self, invoice_id: uuid.UUID, **kwargs):
        message = f"Invoice {invoice_id} not found"
        super().__init__(
            message,
            invoice_id=invoice_id,
            error_code="INVOICE_NOT_FOUND",
            user_message="The requested invoice could not be found.",
            **kwargs,
        )


class PurchaseOrderNotFoundError(NotFoundError):
    """Raised when purchase order is not found"""

    def __init__(self, po_number: str, **kwargs):
        message = f"Purchase Order {po_number} not found"
        super().__init__(
            message,
            error_code="PO_NOT_FOUND",
            user_message="The specified purchase order could not be found.",
            **kwargs,
        )
        self.po_number = po_number
        self.details = dict(self.details)
        self.details["po_number"] = po_number


class GoodsReceiptNotFoundError(NotFoundError):
    """Raised when goods receipt is not found"""

    def __init__(self, gr_number: str, **kwargs):
        message = f"Goods Receipt {gr_number} not found"
        super().__init__(
            message,
            error_code="GR_NOT_FOUND",
            user_message="The specified goods receipt could not be found.",
            **kwargs,
        )
        self.gr_number = gr_number
        self.details = dict(self.details)
        self.details["gr_number"] = gr_number


class MasterDataMappingError(DataAccessError):
    """Raised when master data mapping fails"""

    def __init__(self, message: str, mapping_type: str, source_value: str, **kwargs):
        super().__init__(
            message,
            error_code="MASTER_DATA_MAPPING_ERROR",
            category=ErrorCategory.BUSINESS_LOGIC,
            **kwargs,
        )
        self.mapping_type = mapping_type
        self.source_value = source_value
        self.details.update(
            {"mapping_type": mapping_type, "source_value": source_value}
        )


class MaterialMappingError(MasterDataMappingError):
    """Raised when material mapping fails"""

    def __init__(self, product_name: str, **kwargs):
        message = f"Cannot map product name '{product_name}' to material code"
        super().__init__(
            message=message,
            mapping_type="material",
            source_value=product_name,
            error_code="MATERIAL_MAPPING_FAILED",
            user_message="Product could not be identified in the system.",
            **kwargs,
        )


class VendorMappingError(MasterDataMappingError):
    """Raised when vendor mapping fails"""

    def __init__(self, vendor_name: str, **kwargs):
        message = f"Cannot map vendor name '{vendor_name}' to vendor code"
        super().__init__(
            message=message,
            mapping_type="vendor",
            source_value=vendor_name,
            error_code="VENDOR_MAPPING_FAILED",
            user_message="Vendor could not be identified in the system.",
            **kwargs,
        )


# ==========================================
# Business Logic Errors
# ==========================================
class BusinessLogicError(BaseInvoiceProcessingError):
    """Base exception for business logic errors"""

    def __init__(self, message: str, **kwargs):
        kwargs.setdefault("category", ErrorCategory.BUSINESS_LOGIC)
        super().__init__(message, **kwargs)


class InsufficientMatchQualityError(BusinessLogicError):
    """Raised when match quality is insufficient"""

    def __init__(
        self, message: str, actual_score: float, required_score: float, **kwargs
    ):
        super().__init__(
            message,
            error_code="INSUFFICIENT_MATCH_QUALITY",
            user_message="The matching quality is below the required threshold.",
            **kwargs,
        )
        self.actual_score = actual_score
        self.required_score = required_score
        self.details.update(
            {"actual_score": actual_score, "required_score": required_score}
        )


class ToleranceExceededError(BusinessLogicError):
    """Raised when tolerance thresholds are exceeded"""

    def __init__(
        self,
        message: str,
        field_name: str,
        actual_variance: float,
        tolerance_limit: float,
        variance_type: str = "percentage",
        **kwargs,
    ):
        super().__init__(
            message,
            error_code="TOLERANCE_EXCEEDED",
            user_message=f"The variance in {field_name} exceeds the allowed tolerance.",
            **kwargs,
        )
        self.field_name = field_name
        self.actual_variance = actual_variance
        self.tolerance_limit = tolerance_limit
        self.variance_type = variance_type
        self.details.update(
            {
                "field_name": field_name,
                "actual_variance": actual_variance,
                "tolerance_limit": tolerance_limit,
                "variance_type": variance_type,
            }
        )


class DuplicateMatchingError(BusinessLogicError):
    """Raised when duplicate matching is attempted"""

    def __init__(self, existing_session_id: uuid.UUID, **kwargs):
        message = f"Invoice already has active matching session {existing_session_id}"
        super().__init__(
            message,
            error_code="DUPLICATE_MATCHING",
            retryable=False,
            user_message="This invoice already has an active matching session.",
            **kwargs,
        )
        self.existing_session_id = existing_session_id
        self.details = dict(self.details)
        self.details["existing_session_id"] = str(existing_session_id)


class InvoiceStatusError(BusinessLogicError):
    """Raised when invoice is in wrong status for operation"""

    def __init__(
        self, message: str, current_status: str, required_status: str, **kwargs
    ):
        super().__init__(
            message,
            error_code="INVALID_INVOICE_STATUS",
            retryable=False,
            user_message=f"Invoice must be in '{required_status}' status for this operation.",
            **kwargs,
        )
        self.current_status = current_status
        self.required_status = required_status
        self.details.update(
            {"current_status": current_status, "required_status": required_status}
        )


# ==========================================
# Fuzzy Matching Errors
# ==========================================
class FuzzyMatchingError(BaseInvoiceProcessingError):
    """Raised when fuzzy matching operations fail"""

    def __init__(
        self,
        message: str,
        matching_operation: Optional[str] = None,
        query_text: Optional[str] = None,
        candidate_count: Optional[int] = None,
        algorithm_used: Optional[str] = None,
        **kwargs,
    ):
        super().__init__(
            message,
            error_code="FUZZY_MATCHING_ERROR",
            category=ErrorCategory.BUSINESS_LOGIC,
            severity=ErrorSeverity.MEDIUM,
            user_message="Text matching operation failed.",
            **kwargs,
        )
        self.matching_operation = matching_operation
        self.query_text = query_text
        self.candidate_count = candidate_count
        self.algorithm_used = algorithm_used

        self.details.update(
            {
                "matching_operation": matching_operation,
                "query_text": query_text,
                "candidate_count": candidate_count,
                "algorithm_used": algorithm_used,
            }
        )


# ==========================================
# Authentication and Authorization Errors
# ==========================================
class AuthenticationError(BaseInvoiceProcessingError):
    """Raised when authentication fails"""

    def __init__(self, message: str = "Authentication required", **kwargs):
        super().__init__(
            message,
            error_code="AUTHENTICATION_REQUIRED",
            category=ErrorCategory.AUTHENTICATION,
            severity=ErrorSeverity.HIGH,
            retryable=False,
            user_message="Please login to access this resource.",
            **kwargs,
        )


class AuthorizationError(BaseInvoiceProcessingError):
    """Raised when authorization fails"""

    def __init__(self, message: str = "Insufficient permissions", **kwargs):
        super().__init__(
            message,
            error_code="INSUFFICIENT_PERMISSIONS",
            category=ErrorCategory.AUTHORIZATION,
            severity=ErrorSeverity.HIGH,
            retryable=False,
            user_message="You don't have permission to perform this action.",
            **kwargs,
        )


class RateLimitError(BaseInvoiceProcessingError):
    """Raised when rate limit is exceeded"""

    def __init__(self, message: str, retry_after: Optional[int] = None, **kwargs):
        super().__init__(
            message,
            error_code="RATE_LIMIT_EXCEEDED",
            category=ErrorCategory.RATE_LIMIT,
            severity=ErrorSeverity.MEDIUM,
            retryable=True,
            user_message="Too many requests. Please try again later.",
            **kwargs,
        )
        if retry_after:
            self.details["retry_after"] = retry_after


# ==========================================
# Queue and Job Errors
# ==========================================
class QueueError(BaseInvoiceProcessingError):
    """Base exception for queue-related errors"""

    def __init__(self, message: str, **kwargs):
        kwargs.setdefault("category", ErrorCategory.EXTERNAL_SERVICE)
        kwargs.setdefault("retryable", True)
        super().__init__(message, **kwargs)


class PostingQueueError(QueueError):
    """Raised when posting queue operations fail"""

    def __init__(self, message: str, queue_id: Optional[uuid.UUID] = None, **kwargs):
        super().__init__(message, error_code="POSTING_QUEUE_ERROR", **kwargs)
        self.queue_id = queue_id
        self.details = dict(self.details)
        self.details["queue_id"] = str(queue_id) if queue_id else None


class JobSchedulerError(QueueError):
    """Raised when job scheduler operations fail"""

    def __init__(self, message: str, job_id: Optional[str] = None, **kwargs):
        super().__init__(message, error_code="JOB_SCHEDULER_ERROR", **kwargs)
        self.job_id = job_id
        self.details = dict(self.details)
        self.details["job_id"] = job_id


# ==========================================
# SAP Integration Errors
# ==========================================
class SAPIntegrationError(BaseInvoiceProcessingError):
    """Base exception for SAP integration errors"""

    def __init__(self, message: str, **kwargs):
        kwargs.setdefault("category", ErrorCategory.EXTERNAL_SERVICE)
        super().__init__(message, **kwargs)


class SAPConnectionError(SAPIntegrationError):
    """Raised when SAP connection fails"""

    def __init__(self, message: str, sap_system: Optional[str] = None, **kwargs):
        super().__init__(
            message,
            error_code="SAP_CONNECTION_FAILED",
            severity=ErrorSeverity.CRITICAL,
            retryable=True,
            user_message="SAP system is currently unavailable.",
            **kwargs,
        )
        self.sap_system = sap_system
        self.details = dict(self.details)
        self.details["sap_system"] = sap_system


class SAPPostingError(SAPIntegrationError):
    """Raised when SAP posting fails"""

    def __init__(
        self,
        message: str,
        sap_error_code: Optional[str] = None,
        sap_error_message: Optional[str] = None,
        posting_type: Optional[str] = None,
        **kwargs,
    ):
        super().__init__(
            message,
            error_code="SAP_POSTING_ERROR",
            severity=ErrorSeverity.HIGH,
            user_message="Failed to post to SAP system.",
            **kwargs,
        )
        self.sap_error_code = sap_error_code
        self.sap_error_message = sap_error_message
        self.posting_type = posting_type
        self.details.update(
            {
                "sap_error_code": sap_error_code,
                "sap_error_message": sap_error_message,
                "posting_type": posting_type,
            }
        )


class SAPValidationError(SAPIntegrationError):
    """Raised when SAP data validation fails"""

    def __init__(
        self, message: str, validation_errors: Optional[List[str]] = None, **kwargs
    ):
        super().__init__(
            message,
            error_code="SAP_VALIDATION_ERROR",
            category=ErrorCategory.VALIDATION,
            user_message="Data validation failed for SAP system.",
            **kwargs,
        )
        self.validation_errors = validation_errors or []
        self.details = dict(self.details)
        self.details["validation_errors"] = self.validation_errors


# ==========================================
# API and External Service Errors
# ==========================================
class ExternalServiceError(BaseInvoiceProcessingError):
    """Base exception for external service errors"""

    def __init__(self, message: str, service_name: Optional[str] = None, **kwargs):
        kwargs.setdefault("category", ErrorCategory.EXTERNAL_SERVICE)
        kwargs.setdefault("retryable", True)
        super().__init__(message, **kwargs)
        if service_name:
            self.details["service_name"] = service_name


class NotificationServiceError(ExternalServiceError):
    """Raised when notification service fails"""

    def __init__(self, message: str, notification_type: str, **kwargs):
        super().__init__(
            message,
            service_name="notification",
            error_code="NOTIFICATION_SERVICE_ERROR",
            **kwargs,
        )
        self.notification_type = notification_type
        self.details = dict(self.details)
        self.details["notification_type"] = notification_type


class APIValidationError(BaseInvoiceProcessingError):
    """Raised when API request validation fails"""

    def __init__(
        self,
        message: str,
        field_errors: Optional[Dict[str, Union[str, List[str]]]] = None,
        **kwargs,
    ):
        super().__init__(
            message,
            error_code="API_VALIDATION_FAILED",
            category=ErrorCategory.VALIDATION,
            severity=ErrorSeverity.MEDIUM,
            retryable=False,
            user_message="Request validation failed. Please check your input.",
            **kwargs,
        )
        self.field_errors = field_errors or {}
        self.details = dict(self.details)
        self.details["field_errors"] = self.field_errors


# ==========================================
# Utility Functions
# ==========================================
def create_error_response(
    exception: BaseInvoiceProcessingError,
    include_details: bool = True,
    include_stack_trace: bool = False,
) -> Dict[str, Any]:
    """
    Create standardized error response from exception

    Args:
        exception: The exception to convert
        include_details: Whether to include detailed error information
        include_stack_trace: Whether to include stack trace (dev mode only)

    Returns:
        Standardized error response dictionary
    """
    error_dict: Dict[str, Any] = {
        "type": exception.__class__.__name__,
        "message": exception.user_message or exception.message,
        "code": exception.error_code,
        "severity": exception.severity.value if exception.severity else None,
        "retryable": exception.retryable,
    }

    if include_details and getattr(exception, "details", None):
        error_dict["details"] = exception.details

    if getattr(exception, "invoice_id", None):
        error_dict["invoice_id"] = str(exception.invoice_id)

    if getattr(exception, "session_id", None):
        error_dict["session_id"] = str(exception.session_id)

    response = {
        "success": False,
        "error": error_dict,
    }

    # Include stack trace in development mode only
    if include_stack_trace:
        import traceback

        response["stack_trace"] = traceback.format_exc()

    return response


def log_exception(
    logger,
    exception: BaseInvoiceProcessingError,
    level: Optional[str] = None,
    include_context: bool = True,
) -> None:
    """
    Log exception with structured information

    Args:
        logger: Logger instance
        exception: Exception to log
        level: Log level (auto-determined from severity if not provided)
        include_context: Whether to include context information
    """
    from datetime import datetime, timezone

    # Set timestamp if not already set
    if not exception.timestamp:
        exception.timestamp = datetime.now(timezone.utc)

    # Auto-determine log level based on severity if not provided
    if level is None:
        severity_to_level = {
            ErrorSeverity.LOW: "info",
            ErrorSeverity.MEDIUM: "warning",
            ErrorSeverity.HIGH: "error",
            ErrorSeverity.CRITICAL: "critical",
        }
        level = severity_to_level.get(exception.severity, "error")

    log_data = exception.to_dict() if include_context else {}
    log_message = f"{exception.__class__.__name__}: {exception.message}"

    # Map log levels to logger methods
    log_methods = {
        "debug": logger.debug,
        "info": logger.info,
        "warning": logger.warning,
        "error": logger.error,
        "critical": logger.critical,
    }

    log_method = log_methods.get(level, logger.error)
    log_method(log_message, extra={"exception_data": log_data})


class ExceptionContext:
    """
    Context manager for handling exceptions with additional context
    Enhanced with better error handling and metrics
    """

    def __init__(
        self,
        logger,
        operation: str,
        invoice_id: Optional[uuid.UUID] = None,
        session_id: Optional[uuid.UUID] = None,
        metrics_client=None,
        auto_log: bool = True,
    ):
        self.logger = logger
        self.operation = operation
        self.invoice_id = invoice_id
        self.session_id = session_id
        self.metrics_client = metrics_client
        self.auto_log = auto_log
        self.start_time = None

    def __enter__(self):
        from datetime import datetime, timezone

        self.start_time = datetime.now(timezone.utc)
        if self.auto_log:
            self.logger.info(
                f"Starting operation: {self.operation}",
                extra={
                    "operation": self.operation,
                    "invoice_id": str(self.invoice_id) if self.invoice_id else None,
                    "session_id": str(self.session_id) if self.session_id else None,
                },
            )
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        from datetime import datetime, timezone

        duration = None
        if self.start_time:
            duration = (datetime.now(timezone.utc) - self.start_time).total_seconds()

        if exc_type is None:
            # Success case
            if self.auto_log:
                self.logger.info(
                    f"Operation completed successfully: {self.operation}",
                    extra={
                        "operation": self.operation,
                        "duration": duration,
                        "status": "success",
                    },
                )

            # Record success metrics
            if self.metrics_client:
                try:
                    self.metrics_client.increment(
                        "operation.success", tags={"operation": self.operation}
                    )
                    if duration:
                        self.metrics_client.histogram(
                            "operation.duration",
                            duration,
                            tags={"operation": self.operation},
                        )
                except Exception:
                    pass  # Don't let metrics failures affect the main flow

            return False

        # Error case
        if isinstance(exc_val, BaseInvoiceProcessingError):
            # Add context to the exception
            exc_val.details.update({"operation": self.operation, "duration": duration})
            if self.invoice_id and not exc_val.invoice_id:
                exc_val.invoice_id = self.invoice_id
            if self.session_id and not exc_val.session_id:
                exc_val.session_id = self.session_id

            if self.auto_log:
                log_exception(self.logger, exc_val)
        else:
            # Wrap non-custom exceptions
            wrapped_exception = BaseInvoiceProcessingError(
                message=f"Unexpected error in {self.operation}: {str(exc_val)}",
                error_code="UNEXPECTED_ERROR",
                details={
                    "operation": self.operation,
                    "original_error": str(exc_val),
                    "original_error_type": exc_type.__name__ if exc_type else "Unknown",
                    "duration": duration,
                },
                invoice_id=self.invoice_id,
                session_id=self.session_id,
                severity=ErrorSeverity.HIGH,
                category=ErrorCategory.BUSINESS_LOGIC,
            )

            if self.auto_log:
                log_exception(self.logger, wrapped_exception)

        # Record error metrics
        if self.metrics_client:
            try:
                error_type = exc_val.__class__.__name__ if exc_val else "Unknown"
                self.metrics_client.increment(
                    "operation.error",
                    tags={"operation": self.operation, "error_type": error_type},
                )
            except Exception:
                pass

        # Don't suppress the exception
        return False


class ErrorCollector:
    """
    Utility class to collect multiple errors and raise them together
    Useful for validation scenarios where you want to collect all errors
    """

    def __init__(self, raise_immediately: bool = False):
        self.errors: List[BaseInvoiceProcessingError] = []
        self.raise_immediately = raise_immediately

    def add_error(self, error: BaseInvoiceProcessingError) -> None:
        """Add an error to the collection"""
        self.errors.append(error)
        if self.raise_immediately:
            raise error

    def add_validation_error(
        self, message: str, field: str, value: Any = None, **kwargs
    ) -> None:
        """Add a validation error"""
        error = APIValidationError(
            message,
            field_errors={field: message},
            details={"field": field, "value": value},
            **kwargs,
        )
        self.add_error(error)

    def has_errors(self) -> bool:
        """Check if there are any errors"""
        return len(self.errors) > 0

    def get_error_count(self) -> int:
        """Get the number of errors"""
        return len(self.errors)

    def get_errors_by_severity(
        self, severity: ErrorSeverity
    ) -> List[BaseInvoiceProcessingError]:
        """Get errors by severity level"""
        return [error for error in self.errors if error.severity == severity]

    def get_critical_errors(self) -> List[BaseInvoiceProcessingError]:
        """Get critical errors"""
        return self.get_errors_by_severity(ErrorSeverity.CRITICAL)

    def raise_if_errors(self, combined_message: Optional[str] = None) -> None:
        """Raise a combined exception if there are any errors"""
        if not self.has_errors():
            return

        if len(self.errors) == 1:
            raise self.errors[0]

        # Create a combined validation error for multiple errors
        message = (
            combined_message or f"Multiple errors occurred ({len(self.errors)} total)"
        )

        # Combine all field errors if they exist
        all_field_errors = {}
        all_details: Dict[str, List[Any]] = {"individual_errors": []}

        for error in self.errors:
            if hasattr(error, "field_errors") and error.field_errors:
                all_field_errors.update(error.field_errors)

            all_details["individual_errors"].append(
                {
                    "type": error.__class__.__name__,
                    "message": error.message,
                    "code": error.error_code,
                }
            )

        combined_error = APIValidationError(
            message,
            field_errors=all_field_errors,
            details=all_details,
            severity=ErrorSeverity.HIGH,
        )

        raise combined_error

    def clear(self) -> None:
        """Clear all collected errors"""
        self.errors.clear()


# ==========================================
# Exception Decorators
# ==========================================
def handle_exceptions(
    operation_name: str,
    default_return=None,
    reraise: bool = True,
    log_level: str = "error",
):
    """
    Decorator to handle exceptions consistently

    Args:
        operation_name: Name of the operation for logging
        default_return: Default return value on error (if not reraising)
        reraise: Whether to reraise the exception
        log_level: Log level for exceptions
    """

    def decorator(func):
        def wrapper(*args, **kwargs):
            from app.utils.logging import get_logger

            logger = get_logger(func.__module__)

            try:
                return func(*args, **kwargs)
            except BaseInvoiceProcessingError as e:
                # Log structured exception
                log_exception(logger, e, level=log_level)
                if reraise:
                    raise
                return default_return
            except Exception as e:
                # Wrap and log unexpected exceptions
                wrapped = BaseInvoiceProcessingError(
                    message=f"Unexpected error in {operation_name}: {str(e)}",
                    error_code="UNEXPECTED_ERROR",
                    details={
                        "operation": operation_name,
                        "function": func.__name__,
                        "original_error": str(e),
                    },
                    severity=ErrorSeverity.HIGH,
                )
                log_exception(logger, wrapped, level=log_level)
                if reraise:
                    raise wrapped
                return default_return

        return wrapper

    return decorator


def retry_on_error(
    max_retries: int = 3,
    delay: float = 1.0,
    backoff_factor: float = 2.0,
    retryable_errors: Optional[List[type]] = None,
):
    """
    Decorator to retry operations on specific errors

    Args:
        max_retries: Maximum number of retry attempts
        delay: Initial delay between retries in seconds
        backoff_factor: Multiplier for delay after each retry
        retryable_errors: List of exception types to retry on
    """
    import time

    if retryable_errors is None:
        retryable_errors = [
            DatabaseConnectionError,
            RedisConnectionError,
            SAPConnectionError,
        ]

    def decorator(func):
        def wrapper(*args, **kwargs):
            current_delay = delay
            last_exception = None

            for attempt in range(max_retries + 1):
                try:
                    return func(*args, **kwargs)
                except BaseInvoiceProcessingError as e:
                    last_exception = e

                    # Check if error is retryable
                    if not e.retryable or type(e) not in retryable_errors:
                        raise

                    if attempt == max_retries:
                        # Add retry information to the exception
                        e.details["max_retries_exceeded"] = True
                        e.details["total_attempts"] = attempt + 1
                        raise

                    time.sleep(current_delay)
                    current_delay *= backoff_factor

                except Exception as e:
                    # For non-custom exceptions, only retry if they're in the retryable list
                    if type(e) not in retryable_errors or attempt == max_retries:
                        raise

                    time.sleep(current_delay)
                    current_delay *= backoff_factor
                    last_exception = e

            # This should never be reached, but just in case
            if last_exception:
                raise last_exception

        return wrapper

    return decorator


# ==========================================
# Data Transformation Errors
# ==========================================


class TransformationError(BaseInvoiceProcessingError):
    """
    Exception raised when data transformation fails.

    This exception is typically used when:
    - Converting data between different formats fails
    - Field mapping errors occur
    - Data structure transformation issues
    - SAP document format conversion errors
    - Schema transformation failures
    """

    def __init__(
        self,
        message: str,
        transformation_type: Optional[str] = None,
        source_format: Optional[str] = None,
        target_format: Optional[str] = None,
        failed_field: Optional[str] = None,
        **kwargs,
    ):
        super().__init__(
            message,
            error_code="TRANSFORMATION_ERROR",
            category=ErrorCategory.BUSINESS_LOGIC,
            severity=ErrorSeverity.HIGH,
            retryable=False,
            user_message="Data transformation failed. Please check the input format.",
            **kwargs,
        )
        self.transformation_type = transformation_type
        self.source_format = source_format
        self.target_format = target_format
        self.failed_field = failed_field

        # Add transformation context to details
        if transformation_type:
            self.details["transformation_type"] = transformation_type
        if source_format:
            self.details["source_format"] = source_format
        if target_format:
            self.details["target_format"] = target_format
        if failed_field:
            self.details["failed_field"] = failed_field


class FieldMappingError(TransformationError):
    """
    Exception raised when field mapping fails during transformation.

    This is a specialized transformation error for field mapping issues.
    """

    def __init__(
        self,
        message: str,
        source_field: Optional[str] = None,
        target_field: Optional[str] = None,
        mapping_rule: Optional[str] = None,
        **kwargs,
    ):
        super().__init__(
            message,
            transformation_type="field_mapping",
            error_code="FIELD_MAPPING_ERROR",
            user_message="Field mapping failed during transformation.",
            **kwargs,
        )
        self.source_field = source_field
        self.target_field = target_field
        self.mapping_rule = mapping_rule

        # Add field mapping context
        if source_field:
            self.details["source_field"] = source_field
        if target_field:
            self.details["target_field"] = target_field
        if mapping_rule:
            self.details["mapping_rule"] = mapping_rule


class SAPDocumentFormatError(TransformationError):
    """
    Exception raised when SAP document format conversion fails.

    This is a specialized transformation error for SAP-specific formatting issues.
    """

    def __init__(
        self,
        message: str,
        document_type: Optional[str] = None,
        sap_field: Optional[str] = None,
        **kwargs,
    ):
        super().__init__(
            message,
            transformation_type="sap_document_format",
            target_format="SAP",
            error_code="SAP_FORMAT_ERROR",
            user_message="SAP document format conversion failed.",
            **kwargs,
        )
        self.document_type = document_type
        self.sap_field = sap_field

        # Add SAP-specific context
        if document_type:
            self.details["document_type"] = document_type
        if sap_field:
            self.details["sap_field"] = sap_field
