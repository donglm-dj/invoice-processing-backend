"""
Logging Configuration Module

Centralized logging configuration for the invoice processing service
"""

import json
import logging
import logging.handlers
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional
from uuid import UUID

# Remove pythonjsonlogger dependency - use built-in json
# from pythonjsonlogger import jsonlogger
from app.config.settings import get_settings

settings = get_settings()


class CustomJSONFormatter(logging.Formatter):
    """Custom JSON formatter for structured logging"""
    
    def format(self, record: logging.LogRecord) -> str:
        """Format log record as JSON"""
        # Create log record dict
        log_record = {
            'timestamp': datetime.utcnow().isoformat(),
            'level': record.levelname,
            'logger': record.name,
            'message': record.getMessage(),
            'service': 'invoice-processing-service',
            'environment': getattr(settings, 'ENVIRONMENT', 'development'),
            'thread_id': record.thread,
            'thread_name': record.threadName,
            'process_id': record.process,
            'module': record.module,
            'function': record.funcName,
            'line': record.lineno,
        }
        
        # Add extra fields from record
        for key, value in record.__dict__.items():
            if key not in ['name', 'msg', 'args', 'levelname', 'levelno', 'pathname', 
                          'filename', 'module', 'exc_info', 'exc_text', 'stack_info',
                          'lineno', 'funcName', 'created', 'msecs', 'relativeCreated',
                          'thread', 'threadName', 'processName', 'process', 'getMessage']:
                log_record[key] = value
        
        # Clean up None values
        log_record = {k: v for k, v in log_record.items() if v is not None}
        
        return json.dumps(log_record, default=str)


class ContextFilter(logging.Filter):
    """Filter to add context information to log records"""
    
    def __init__(self):
        super().__init__()
        self.context = {}
    
    def set_context(self, **kwargs):
        """Set context variables"""
        self.context.update(kwargs)
    
    def clear_context(self):
        """Clear all context"""
        self.context.clear()
    
    def filter(self, record: logging.LogRecord) -> bool:
        for key, value in self.context.items():
            setattr(record, key, value)
        return True


class AuditLogger:
    """Special logger for audit events"""
    
    def __init__(self):
        self.logger = logging.getLogger("audit")
    
    def log_matching_event(
        self,
        event_type: str,
        invoice_id: UUID,
        session_id: Optional[UUID] = None,
        user_id: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None
    ):
        """Log matching-related events"""
        self.logger.info(
            "Matching event",
            extra={
                "event_type": event_type,
                "invoice_id": str(invoice_id),
                "session_id": str(session_id) if session_id else None,
                "user_id": user_id,
                "details": details or {},
                "category": "matching"
            }
        )
    
    def log_posting_event(
        self,
        event_type: str,
        queue_id: UUID,
        invoice_id: UUID,
        posting_status: str,
        sap_response: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None
    ):
        """Log posting-related events"""
        self.logger.info(
            "Posting event",
            extra={
                "event_type": event_type,
                "queue_id": str(queue_id),
                "invoice_id": str(invoice_id),
                "posting_status": posting_status,
                "sap_response": sap_response,
                "details": details or {},
                "category": "posting"
            }
        )
    
    def log_rule_event(
        self,
        event_type: str,
        rule_id: UUID,
        rule_name: str,
        user_id: str,
        changes: Optional[Dict[str, Any]] = None
    ):
        """Log rule management events"""
        self.logger.info(
            "Rule management event",
            extra={
                "event_type": event_type,
                "rule_id": str(rule_id),
                "rule_name": rule_name,
                "user_id": user_id,
                "changes": changes or {},
                "category": "rule_management"
            }
        )
    
    def log_data_event(
        self,
        event_type: str,
        entity_type: str,
        entity_id: UUID,
        operation: str,
        user_id: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None
    ):
        """Log data manipulation events"""
        self.logger.info(
            "Data event",
            extra={
                "event_type": event_type,
                "entity_type": entity_type,
                "entity_id": str(entity_id),
                "operation": operation,
                "user_id": user_id,
                "details": details or {},
                "category": "data"
            }
        )


class PerformanceLogger:
    """Logger for performance metrics"""
    
    def __init__(self):
        self.logger = logging.getLogger("performance")
    
    def log_operation_time(
        self,
        operation: str,
        duration_ms: float,
        success: bool = True,
        details: Optional[Dict[str, Any]] = None
    ):
        """Log operation execution time"""
        self.logger.info(
            f"Operation completed: {operation}",
            extra={
                "operation": operation,
                "duration_ms": duration_ms,
                "success": success,
                "details": details or {},
                "category": "performance"
            }
        )
    
    def log_matching_performance(
        self,
        session_id: UUID,
        invoice_count: int,
        duration_ms: float,
        success_count: int,
        error_count: int
    ):
        """Log matching session performance"""
        self.logger.info(
            "Matching session completed",
            extra={
                "session_id": str(session_id),
                "invoice_count": invoice_count,
                "duration_ms": duration_ms,
                "success_count": success_count,
                "error_count": error_count,
                "success_rate": (success_count / invoice_count * 100) if invoice_count > 0 else 0,
                "category": "matching_performance"
            }
        )
    
    def log_database_performance(
        self,
        query_type: str,
        table_name: str,
        duration_ms: float,
        record_count: Optional[int] = None
    ):
        """Log database operation performance"""
        self.logger.debug(
            f"Database operation: {query_type} on {table_name}",
            extra={
                "query_type": query_type,
                "table_name": table_name,
                "duration_ms": duration_ms,
                "record_count": record_count,
                "category": "database_performance"
            }
        )


def setup_logging():
    """Setup logging configuration"""
    
    # Create logs directory if it doesn't exist
    log_dir = Path("logs")
    log_dir.mkdir(exist_ok=True)
    
    # Root logger configuration
    root_logger = logging.getLogger()
    log_level = getattr(settings, 'LOG_LEVEL', 'INFO')
    root_logger.setLevel(getattr(logging, log_level.upper()))
    
    # Remove existing handlers
    for handler in root_logger.handlers[:]:
        root_logger.removeHandler(handler)
    
    # Console handler
    console_handler = logging.StreamHandler(sys.stdout)
    
    log_format = getattr(settings, 'LOG_FORMAT', 'text')
    if log_format.lower() == "json":
        console_formatter = CustomJSONFormatter()
    else:
        console_formatter = logging.Formatter(
            '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
        )
    
    console_handler.setFormatter(console_formatter)
    console_handler.setLevel(getattr(logging, log_level.upper()))
    root_logger.addHandler(console_handler)
    
    # File handler for application logs
    log_to_file = getattr(settings, 'LOG_TO_FILE', True)
    if log_to_file:
        file_handler = logging.handlers.RotatingFileHandler(
            filename=log_dir / "app.log",
            maxBytes=10 * 1024 * 1024,  # 10MB
            backupCount=5,
            encoding='utf-8'
        )
        
        if log_format.lower() == "json":
            file_formatter = CustomJSONFormatter()
        else:
            file_formatter = logging.Formatter(
                '%(asctime)s - %(name)s - %(levelname)s - %(funcName)s:%(lineno)d - %(message)s'
            )
        
        file_handler.setFormatter(file_formatter)
        file_handler.setLevel(logging.DEBUG)
        root_logger.addHandler(file_handler)
    
    # Separate file handler for audit logs
    audit_logger = logging.getLogger("audit")
    audit_handler = logging.handlers.RotatingFileHandler(
        filename=log_dir / "audit.log",
        maxBytes=50 * 1024 * 1024,  # 50MB
        backupCount=10,
        encoding='utf-8'
    )
    
    audit_formatter = CustomJSONFormatter()
    audit_handler.setFormatter(audit_formatter)
    audit_logger.addHandler(audit_handler)
    audit_logger.setLevel(logging.INFO)
    audit_logger.propagate = False
    
    # Performance logs
    perf_logger = logging.getLogger("performance")
    perf_handler = logging.handlers.RotatingFileHandler(
        filename=log_dir / "performance.log",
        maxBytes=20 * 1024 * 1024,  # 20MB
        backupCount=5,
        encoding='utf-8'
    )
    
    perf_formatter = CustomJSONFormatter()
    perf_handler.setFormatter(perf_formatter)
    perf_logger.addHandler(perf_handler)
    perf_logger.setLevel(logging.INFO)
    perf_logger.propagate = False
    
    # Error logs
    error_logger = logging.getLogger("error")
    error_handler = logging.handlers.RotatingFileHandler(
        filename=log_dir / "error.log",
        maxBytes=20 * 1024 * 1024,  # 20MB
        backupCount=5,
        encoding='utf-8'
    )
    
    error_formatter = CustomJSONFormatter()
    error_handler.setFormatter(error_formatter)
    error_logger.addHandler(error_handler)
    error_logger.setLevel(logging.ERROR)
    error_logger.propagate = False
    
    # Configure third-party loggers
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
    logging.getLogger("sqlalchemy.pool").setLevel(logging.WARNING)
    logging.getLogger("alembic").setLevel(logging.INFO)
    logging.getLogger("uvicorn").setLevel(logging.INFO)
    logging.getLogger("fastapi").setLevel(logging.INFO)
    
    # Add context filter to root logger
    context_filter = ContextFilter()
    root_logger.addFilter(context_filter)
    
    return context_filter


def get_logger(name: str) -> logging.Logger:
    """Get logger instance"""
    return logging.getLogger(name)


def get_audit_logger() -> AuditLogger:
    """Get audit logger instance"""
    return AuditLogger()


def get_performance_logger() -> PerformanceLogger:
    """Get performance logger instance"""
    return PerformanceLogger()


# Global instances - Initialize after setup
context_filter = None
audit_logger = None
performance_logger = None


def initialize_loggers():
    """Initialize global logger instances"""
    global context_filter, audit_logger, performance_logger
    context_filter = setup_logging()
    audit_logger = get_audit_logger()
    performance_logger = get_performance_logger()


def set_request_context(
    request_id: Optional[str] = None,
    user_id: Optional[str] = None,
    session_id: Optional[str] = None,
    invoice_id: Optional[str] = None
):
    """Set request context for logging"""
    if context_filter:
        context_filter.set_context(
            request_id=request_id,
            user_id=user_id,
            session_id=session_id,
            invoice_id=invoice_id
        )


def clear_request_context():
    """Clear request context"""
    if context_filter:
        context_filter.clear_context()


def log_exception(logger: logging.Logger, exception: Exception, context: Optional[Dict[str, Any]] = None):
    """Log exception with context"""
    logger.error(
        f"Exception occurred: {type(exception).__name__}: {str(exception)}",
        extra={
            "exception_type": type(exception).__name__,
            "exception_message": str(exception),
            "context": context or {},
        },
        exc_info=True
    )


def log_sql_query(query: str, params: Optional[Dict[str, Any]] = None, duration_ms: Optional[float] = None):
    """Log SQL query execution"""
    sql_logger = logging.getLogger("sql")
    sql_logger.debug(
        "SQL Query executed",
        extra={
            "query": query,
            "params": params,
            "duration_ms": duration_ms,
            "category": "database"
        }
    )


class LoggingMiddleware:
    """Logging middleware for FastAPI requests"""
    
    def __init__(self):
        self.logger = logging.getLogger("api")
    
    async def log_request(self, request, call_next):
        """Log HTTP requests"""
        import time
        import uuid
        
        request_id = str(uuid.uuid4())
        start_time = time.time()
        
        # Set request context
        set_request_context(request_id=request_id)
        
        # Log request
        self.logger.info(
            f"Request started: {request.method} {request.url}",
            extra={
                "request_id": request_id,
                "method": request.method,
                "url": str(request.url),
                "user_agent": request.headers.get("user-agent"),
                "client_ip": request.client.host if hasattr(request, 'client') and request.client else None,
                "category": "http_request"
            }
        )
        
        # Process request
        response = await call_next(request)
        
        # Calculate duration
        duration_ms = (time.time() - start_time) * 1000
        
        # Log response
        self.logger.info(
            f"Request completed: {request.method} {request.url}",
            extra={
                "request_id": request_id,
                "method": request.method,
                "url": str(request.url),
                "status_code": response.status_code,
                "duration_ms": duration_ms,
                "category": "http_response"
            }
        )
        
        # Clear context
        clear_request_context()
        
        return response