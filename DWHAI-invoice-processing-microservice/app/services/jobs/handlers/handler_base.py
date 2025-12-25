"""
Base Job Handler
Abstract base class for all job handlers
"""

from abc import ABC, abstractmethod
from typing import Any, Dict, Optional, Tuple
from uuid import UUID

from sqlalchemy.orm import Session

from app.utils.logging import get_logger

logger = get_logger(__name__)


class BaseJobHandler(ABC):
    """
    Abstract base class for job handlers

    All job handlers must implement:
    - execute(): Main job execution logic
    - validate_config(): Configuration validation
    - get_default_config(): Default configuration
    """

    def __init__(
        self, db_session: Session, job_config: Optional[Dict[str, Any]] = None
    ):
        """
        Initialize base handler

        Args:
            db_session: Database session
            job_config: Job-specific configuration
        """
        self.db_session = db_session
        self.config = job_config or {}

        # Merge with default config
        default_config = self.get_default_config()
        for key, value in default_config.items():
            if key not in self.config:
                self.config[key] = value

    @abstractmethod
    async def execute(self, execution_id: UUID, triggered_by: str) -> Dict[str, Any]:
        """
        Execute the job

        Args:
            execution_id: Unique execution ID for tracking
            triggered_by: Who/what triggered this execution

        Returns:
            Dict with execution result:
            {
                "status": "completed|failed|timeout",
                "message": "Human-readable message",
                "metrics": {...},  # Job-specific metrics
                "error": {...},    # Error details if failed
                "duration_seconds": float
            }
        """
        pass

    @abstractmethod
    async def validate_config(self) -> Tuple[bool, Optional[str]]:
        """
        Validate job configuration

        Returns:
            Tuple of (is_valid, error_message)
            - is_valid: True if config is valid
            - error_message: None if valid, error description if invalid
        """
        pass

    @abstractmethod
    def get_default_config(self) -> Dict[str, Any]:
        """
        Get default configuration for this job type

        Returns:
            Dict with default config values
        """
        pass

    def get_config_value(self, key: str, default: Any = None) -> Any:
        """
        Get configuration value with fallback

        Args:
            key: Config key
            default: Default value if key not found

        Returns:
            Config value or default
        """
        return self.config.get(key, default)

    def log_execution_start(self, execution_id: UUID, triggered_by: str):
        """Log execution start"""
        logger.info(
            f"[{self.__class__.__name__}] Starting execution {execution_id} "
            f"(triggered by: {triggered_by})"
        )

    def log_execution_complete(
        self, execution_id: UUID, status: str, metrics: Optional[Dict[str, Any]] = None
    ):
        """Log execution completion"""
        logger.info(
            f"[{self.__class__.__name__}] Execution {execution_id} {status}",
            extra={"metrics": metrics or {}},
        )

    def log_execution_error(self, execution_id: UUID, error: Exception):
        """Log execution error"""
        logger.error(
            f"[{self.__class__.__name__}] Execution {execution_id} failed: {error}",
            exc_info=True,
        )
