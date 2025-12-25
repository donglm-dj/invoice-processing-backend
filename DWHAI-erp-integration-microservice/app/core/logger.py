import logging
import sys
from typing import Optional

import structlog

from app.core.config import settings


class LoggerManager:
    """Singleton logger manager"""
    _instance = None
    _configured = False
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(LoggerManager, cls).__new__(cls)
        return cls._instance
    
    def configure_logging(self):
        """Configure structured logging with structlog"""
        if self._configured:
            return
            
        # Configure standard library logging
        logging.basicConfig(
            format="%(message)s",
            stream=sys.stdout,
            level=getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO),
        )
        
        # Configure structlog
        structlog.configure(
            processors=[
                structlog.contextvars.merge_contextvars,
                structlog.processors.add_log_level,
                structlog.processors.StackInfoRenderer(),
                structlog.dev.set_exc_info,
                structlog.processors.TimeStamper(fmt="ISO"),
                structlog.dev.ConsoleRenderer() if settings.DEBUG else structlog.processors.JSONRenderer()
            ],
            wrapper_class=structlog.make_filtering_bound_logger(
                getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO)
            ),
            logger_factory=structlog.WriteLoggerFactory(),
            cache_logger_on_first_use=True,
        )
        
        self._configured = True

# Global logger manager instance
_logger_manager = LoggerManager()

def get_logger(name: Optional[str] = None) -> structlog.BoundLogger:
    """Get a structured logger instance"""
    _logger_manager.configure_logging()
    return structlog.get_logger(name or __name__)

# Create a default logger instance
logger = get_logger(__name__)