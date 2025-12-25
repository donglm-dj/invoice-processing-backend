# app/utils/logger.py

"""
Structured logging configuration
"""

import json
import logging
import sys
from datetime import datetime
from logging import Formatter
from typing import Optional

from app.config.settings import settings


class JSONFormatter(logging.Formatter):
    """Custom JSON formatter for structured logging"""

    def format(self, record: logging.LogRecord) -> str:
        log_data = {
            "timestamp": datetime.utcnow().isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "module": record.module,
            "function": record.funcName,
            "line": record.lineno,
        }

        # Add extra fields if present
        if hasattr(record, "invoice_id"):
            log_data["invoice_id"] = getattr(record, "invoice_id")
        if hasattr(record, "vendor_tax_code"):
            log_data["vendor_tax_code"] = getattr(record, "vendor_tax_code")
        if hasattr(record, "duration_ms"):
            log_data["duration_ms"] = getattr(record, "duration_ms")

        # for attr in ["invoice_id", "vendor_tax_code", "duration_ms"]:
        #     if hasattr(record, attr):
        #         log_data[attr] = getattr(record, attr)

        # Add exception info if present
        if record.exc_info:
            log_data["exception"] = self.formatException(record.exc_info)

        return json.dumps(log_data, ensure_ascii=False)


class TextFormatter(logging.Formatter):
    """Standard text formatter"""

    def __init__(self):
        super().__init__(
            fmt="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )


def setup_logger(name: Optional[str] = None) -> logging.Logger:
    """
    Setup and configure logger

    Args:
        name: Logger name, defaults to root logger

    Returns:
        Configured logger instance
    """
    logger = logging.getLogger(name)

    # Avoid adding handlers multiple times
    if logger.handlers:
        return logger

    logger.setLevel(getattr(logging, settings.LOG_LEVEL.upper()))

    # Console handler
    handler = logging.StreamHandler(sys.stdout)

    # Choose formatter based on config
    formatter: Formatter
    if settings.LOG_FORMAT.lower() == "json":
        formatter = JSONFormatter()
    else:
        formatter = TextFormatter()

    handler.setFormatter(formatter)
    logger.addHandler(handler)

    return logger


def log_execution_time(logger: logging.Logger):
    """Decorator to log function execution time"""

    def decorator(func):
        def wrapper(*args, **kwargs):
            import time

            start = time.time()
            try:
                result = func(*args, **kwargs)
                duration_ms = (time.time() - start) * 1000
                logger.info(
                    f"{func.__name__} completed",
                    extra={"duration_ms": round(duration_ms, 2)},
                )
                return result
            except Exception as e:
                duration_ms = (time.time() - start) * 1000
                logger.error(
                    f"{func.__name__} failed after {round(duration_ms, 2)}ms: {str(e)}",
                    exc_info=True,
                )
                raise

        return wrapper

    return decorator


# Create default logger
default_logger = setup_logger("invoice_verification")
