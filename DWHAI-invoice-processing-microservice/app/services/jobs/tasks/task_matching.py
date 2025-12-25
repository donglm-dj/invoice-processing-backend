"""
Matching Celery Tasks
=====================
Celery tasks for automatic invoice matching jobs.

Tasks:
- task_auto_matching: Main auto matching job
- task_retry_failed_matching: Retry failed matching sessions
- task_cleanup_old_executions: Cleanup old execution history
"""

import asyncio
from datetime import datetime, timezone
from typing import Any, Dict, Optional
from uuid import UUID

import celery  # type: ignore
from celery import Task  # type: ignore
from celery.result import AsyncResult  # type: ignore
from sqlalchemy.orm import Session

from app.config.database import get_db
from app.core.celery_app import celery_app
from app.domain.enums import JobStatus, JobType
from app.services.jobs.handlers.handler_auto_matching import AutoMatchingHandler
from app.services.jobs.service_job_execution import JobExecutionService
from app.utils.logging import get_logger

logger = get_logger(__name__)


class JobTask(Task):
    """
    Base task class với job execution tracking

    Features:
    - Automatic execution tracking
    - Error handling with traceback
    - Status updates (PENDING -> RUNNING -> COMPLETED/FAILED)
    - Retry logic với exponential backoff
    """

    def __init__(self) -> None:
        super().__init__()
        self._db: Optional[Session] = None
        self._execution_service: Optional[JobExecutionService] = None

    def before_start(self, task_id: str, args: tuple, kwargs: dict) -> None:
        """Called before task execution starts"""
        logger.info(
            f"[{self.name}] Task {task_id} starting with args={args}, kwargs={kwargs}"
        )

    def on_success(self, retval: Any, task_id: str, args: tuple, kwargs: dict) -> None:
        """Called when task succeeds"""
        logger.info(f"[{self.name}] Task {task_id} completed successfully")

    def on_failure(
        self,
        exc: Exception,
        task_id: str,
        args: tuple,
        kwargs: dict,
        einfo: Any,
    ) -> None:
        """Called when task fails"""
        logger.error(
            f"[{self.name}] Task {task_id} failed: {exc}",
            exc_info=True,
        )

    def on_retry(
        self,
        exc: Exception,
        task_id: str,
        args: tuple,
        kwargs: dict,
        einfo: Any,
    ) -> None:
        """Called when task is retried"""
        logger.warning(f"[{self.name}] Task {task_id} retrying due to: {exc}")


@celery_app.task(
    bind=True,
    base=JobTask,
    name="jobs.auto_matching",
    max_retries=3,
    default_retry_delay=300,  # 5 minutes
    acks_late=True,
    reject_on_worker_lost=True,
)
def task_auto_matching(
    self,
    schedule_id: Optional[str] = None,
    job_config: Optional[Dict[str, Any]] = None,
    triggered_by: str = "system",
) -> Dict[str, Any]:
    """
    Auto matching Celery task

    Args:
        schedule_id: Job schedule ID (if triggered by schedule)
        job_config: Job configuration override
        triggered_by: Who/what triggered this job (user_id or 'system')

    Returns:
        Execution result dict

    Example:
        # Trigger manually
        task_auto_matching.delay(
            job_config={
                "company_codes": ["C001"],
                "max_invoices_per_run": 50,
                "batch_size": 5,
            },
            triggered_by="user_123",
        )

        # Trigger from schedule
        task_auto_matching.delay(
            schedule_id="uuid-xxx",
            triggered_by="schedule",
        )
    """
    db: Optional[Session] = None
    execution_id: Optional[UUID] = None
    execution_service: Optional[JobExecutionService] = None

    try:
        # Get database session
        db = next(get_db())
        execution_service = JobExecutionService(db)

        # Create execution record
        execution = execution_service.create_execution(
            job_type=JobType.AUTO_MATCHING,
            job_schedule_id=UUID(schedule_id) if schedule_id else None,
            celery_task_id=self.request.id,
            job_params=job_config or {},
        )
        execution_id = execution.id

        logger.info(
            f"[AutoMatching] Created execution {execution_id} "
            f"(celery_task_id={self.request.id})"
        )

        # Mark as running
        execution_service.mark_running(execution_id)

        # Initialize handler with config
        handler = AutoMatchingHandler(
            db_session=db,
            job_config=job_config,
        )

        # Validate configuration
        is_valid, error_msg = asyncio.run(handler.validate_config())
        if not is_valid:
            raise ValueError(f"Invalid job configuration: {error_msg}")

        # Execute job (run async code in sync context)
        result = asyncio.run(
            handler.execute(
                execution_id=execution_id,
                triggered_by=triggered_by,
            )
        )

        # Update execution with result
        if result.get("status") == JobStatus.FAILED.value:
            execution_service.mark_failed(
                execution_id=execution_id,
                error_message=result.get("message", "Unknown error"),
            )
        else:
            execution_service.mark_success(
                execution_id=execution_id,
                result=result,
            )

        logger.info(
            f"[AutoMatching] Execution {execution_id} completed with status: {result.get('status')}"
        )

        return {
            "execution_id": str(execution_id),
            "celery_task_id": self.request.id,
            **result,
        }

    except Exception as exc:
        logger.error(
            f"[AutoMatching] Task failed: {exc}",
            exc_info=True,
        )

        # Mark execution as failed
        if execution_id and execution_service:
            try:
                execution_service.mark_failed(
                    execution_id=execution_id,
                    error_message=str(exc),
                    error_traceback=(
                        self.request.traceback
                        if hasattr(self.request, "traceback")
                        else None
                    ),
                )
            except Exception as e:
                logger.error(f"Failed to mark execution as failed: {e}")

        # Retry logic
        if self.request.retries < self.max_retries:
            # Exponential backoff: 5m, 10m, 20m
            retry_delay = 300 * (2**self.request.retries)

            logger.info(
                f"[AutoMatching] Retrying in {retry_delay}s "
                f"(attempt {self.request.retries + 1}/{self.max_retries})"
            )

            raise self.retry(exc=exc, countdown=retry_delay)

        # Max retries reached
        return {
            "execution_id": str(execution_id) if execution_id else None,
            "celery_task_id": self.request.id,
            "status": JobStatus.FAILED.value,
            "message": f"Task failed after {self.max_retries} retries: {str(exc)}",
            "error": {
                "type": type(exc).__name__,
                "message": str(exc),
            },
        }

    finally:
        # Close database session
        if db:
            db.close()


@celery_app.task(
    bind=True,
    base=JobTask,
    name="jobs.retry_failed_matching",
    max_retries=2,
    default_retry_delay=600,  # 10 minutes
    acks_late=True,
)
def task_retry_failed_matching(
    self,
    schedule_id: Optional[str] = None,
    job_config: Optional[Dict[str, Any]] = None,
    triggered_by: str = "system",
) -> Dict[str, Any]:
    """
    Retry failed matching sessions

    Tìm các matching sessions failed trong X ngày gần đây và retry.

    Args:
        schedule_id: Job schedule ID
        job_config: Configuration with:
            - max_age_days: Max age of failed sessions to retry (default: 7)
            - max_retry_count: Max retry count (default: 3)
            - batch_size: Batch size (default: 10)
        triggered_by: Trigger source

    Returns:
        Execution result dict
    """
    db: Optional[Session] = None
    execution_id: Optional[UUID] = None
    execution_service: Optional[JobExecutionService] = None

    try:
        # Get database session
        db = next(get_db())
        execution_service = JobExecutionService(db)

        # Create execution record
        execution = execution_service.create_execution(
            job_type=JobType.RETRY_FAILED,
            job_schedule_id=UUID(schedule_id) if schedule_id else None,
            celery_task_id=self.request.id,
            job_params=job_config or {},
        )
        execution_id = execution.id

        # Mark as running
        execution_service.mark_running(execution_id)

        # Parse config
        config = job_config or {}
        max_age_days = config.get("max_age_days", 7)
        max_retry_count = config.get("max_retry_count", 3)
        batch_size = config.get("batch_size", 10)

        logger.info(
            f"[RetryFailedMatching] Starting execution {execution_id} "
            f"(max_age_days={max_age_days}, max_retry={max_retry_count})"
        )

        # TODO: Implement retry logic
        # 1. Query failed matching sessions from MatchingService
        # 2. Filter by max_age_days and max_retry_count
        # 3. Retry in batches
        # 4. Collect results

        # Placeholder result
        result = {
            "status": JobStatus.COMPLETED.value,
            "message": "Retry completed",
            "metrics": {
                "failed_sessions_found": 0,
                "sessions_retried": 0,
                "sessions_successful": 0,
                "sessions_failed": 0,
            },
        }

        execution_service.mark_success(execution_id, result)

        return {
            "execution_id": str(execution_id),
            "celery_task_id": self.request.id,
            **result,
        }

    except Exception as exc:
        logger.error(f"[RetryFailedMatching] Task failed: {exc}", exc_info=True)

        if execution_id and execution_service:
            execution_service.mark_failed(
                execution_id=execution_id,
                error_message=str(exc),
            )

        if self.request.retries < self.max_retries:
            raise self.retry(exc=exc)

        return {
            "execution_id": str(execution_id) if execution_id else None,
            "celery_task_id": self.request.id,
            "status": JobStatus.FAILED.value,
            "message": str(exc),
        }

    finally:
        if db:
            db.close()


@celery_app.task(
    bind=True,
    base=JobTask,
    name="jobs.cleanup_old_executions",
    max_retries=1,
    acks_late=True,
)
def task_cleanup_old_executions(
    self,
    schedule_id: Optional[str] = None,
    job_config: Optional[Dict[str, Any]] = None,
    triggered_by: str = "system",
) -> Dict[str, Any]:
    """
    Cleanup old job execution records

    Args:
        schedule_id: Job schedule ID
        job_config: Configuration with:
            - retention_days: Keep records for N days (default: 90)
        triggered_by: Trigger source

    Returns:
        Execution result dict
    """
    db: Optional[Session] = None
    execution_id: Optional[UUID] = None
    execution_service: Optional[JobExecutionService] = None

    try:
        # Get database session
        db = next(get_db())
        execution_service = JobExecutionService(db)

        # Create execution record
        execution = execution_service.create_execution(
            job_type=JobType.CLEANUP,
            job_schedule_id=UUID(schedule_id) if schedule_id else None,
            celery_task_id=self.request.id,
            job_params=job_config or {},
        )
        execution_id = execution.id

        # Mark as running
        execution_service.mark_running(execution_id)

        # Parse config
        config = job_config or {}
        retention_days = config.get("retention_days", 90)

        logger.info(
            f"[CleanupExecutions] Starting cleanup for records older than {retention_days} days"
        )

        # Cleanup old records
        deleted_count = execution_service.cleanup_old_executions(days=retention_days)

        result = {
            "status": JobStatus.COMPLETED.value,
            "message": f"Cleaned up {deleted_count} old execution records",
            "metrics": {
                "deleted_count": deleted_count,
                "retention_days": retention_days,
            },
        }

        execution_service.mark_success(execution_id, result)

        logger.info(f"[CleanupExecutions] Completed: deleted {deleted_count} records")

        return {
            "execution_id": str(execution_id),
            "celery_task_id": self.request.id,
            **result,
        }

    except Exception as exc:
        logger.error(f"[CleanupExecutions] Task failed: {exc}", exc_info=True)

        if execution_id and execution_service:
            execution_service.mark_failed(
                execution_id=execution_id,
                error_message=str(exc),
            )

        return {
            "execution_id": str(execution_id) if execution_id else None,
            "celery_task_id": self.request.id,
            "status": JobStatus.FAILED.value,
            "message": str(exc),
        }

    finally:
        if db:
            db.close()


@celery_app.task(
    bind=True,
    name="jobs.trigger_scheduled_job",
    max_retries=0,
    acks_late=True,
)
def task_trigger_scheduled_job(
    self,
    schedule_id: str,
    job_type: str,
    job_config: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Meta-task to trigger scheduled jobs

    Đây là task được gọi bởi Celery Beat để dispatch đúng job type.

    Args:
        schedule_id: Job schedule ID
        job_type: Job type to trigger
        job_config: Job configuration

    Returns:
        Task dispatch result
    """
    try:
        logger.info(
            f"[TriggerScheduledJob] Dispatching job type: {job_type} "
            f"for schedule: {schedule_id}"
        )

        # Map job type to task
        task_mapping = {
            JobType.AUTO_MATCHING.value: task_auto_matching,
            JobType.RETRY_FAILED.value: task_retry_failed_matching,
            JobType.CLEANUP.value: task_cleanup_old_executions,
        }

        task = task_mapping.get(job_type)
        if not task:
            raise ValueError(f"Unknown job type: {job_type}")

        # Dispatch task asynchronously
        task_result = task.delay(
            schedule_id=schedule_id,
            job_config=job_config,
            triggered_by="schedule",
        )

        logger.info(
            f"[TriggerScheduledJob] Dispatched task {task_result.id} "
            f"for job type: {job_type}"
        )

        return {
            "status": "dispatched",
            "job_type": job_type,
            "schedule_id": schedule_id,
            "celery_task_id": task_result.id,
        }

    except Exception as exc:
        logger.error(
            f"[TriggerScheduledJob] Failed to dispatch job: {exc}",
            exc_info=True,
        )

        return {
            "status": "failed",
            "job_type": job_type,
            "schedule_id": schedule_id,
            "error": str(exc),
        }


# ============================================================================
# UTILITY TASKS
# ============================================================================


@celery_app.task(name="jobs.health_check")
def task_health_check() -> Dict[str, Any]:
    """
    Health check task for monitoring

    Returns:
        Health status dict
    """
    return {
        "status": "healthy",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "celery_version": celery.__version__,
    }


@celery_app.task(name="jobs.get_task_status")
def task_get_status(task_id: str) -> Dict[str, Any]:
    """
    Get status of a Celery task

    Args:
        task_id: Celery task ID

    Returns:
        Task status dict
    """

    result = AsyncResult(task_id, app=celery_app)

    return {
        "task_id": task_id,
        "state": result.state,
        "ready": result.ready(),
        "successful": result.successful() if result.ready() else None,
        "result": result.result if result.ready() else None,
        "traceback": result.traceback if result.failed() else None,
    }


# ============================================================================
# TASK REGISTRATION
# ============================================================================

# Export tasks for Celery autodiscovery
__all__ = [
    "task_auto_matching",
    "task_retry_failed_matching",
    "task_cleanup_old_executions",
    "task_trigger_scheduled_job",
    "task_health_check",
    "task_get_status",
]
