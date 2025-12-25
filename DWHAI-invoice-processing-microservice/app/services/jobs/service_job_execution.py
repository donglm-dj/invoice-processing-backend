"""
Job Execution Service
=====================
Service layer cho tracking và managing job execution history.
Delegates to repository layer cho data access.
"""

import logging
from datetime import datetime
from typing import Any, Dict, List, Optional
from uuid import UUID

from sqlalchemy.orm import Session

from app.database.models.model_job_executions import ModelJobExecution
from app.database.repositories.repository_job_executions import JobExecutionRepository
from app.database.schemas.schema_job_executions import (
    JobExecutionCreate,
    JobExecutionDetailResponse,
    JobExecutionResponse,
    JobExecutionUpdate,
)
from app.domain.enums import JobStatus, JobType

logger = logging.getLogger(__name__)


class JobExecutionService:
    """Service để quản lý job execution history"""

    def __init__(self, db: Session):
        """
        Khởi tạo service

        Args:
            db: Database session
        """
        self.db = db
        self.repo = JobExecutionRepository(db)

    def create_execution(
        self,
        job_type: JobType | str,
        job_schedule_id: Optional[UUID] = None,
        celery_task_id: Optional[str] = None,
        job_params: Optional[Dict[str, Any]] = None,
    ) -> ModelJobExecution:
        """
        Tạo mới execution record

        Args:
            job_type: Type của job
            job_schedule_id: Schedule ID (optional)
            celery_task_id: Celery task ID (optional)
            job_params: Input parameters

        Returns:
            Created ModelJobExecution
        """
        job_type_value = job_type.value if isinstance(job_type, JobType) else job_type

        execution_create = JobExecutionCreate(
            job_type=job_type_value,
            status=JobStatus.PENDING,
            job_schedule_id=job_schedule_id,
            celery_task_id=celery_task_id,
            input_params=job_params or {},
        )

        execution = self.repo.create(execution_create)
        logger.info(f"Created execution: {execution.id} for job type: {job_type_value}")

        return execution

    def get_execution(self, execution_id: UUID) -> Optional[JobExecutionResponse]:
        """
        Lấy execution record

        Args:
            execution_id: Execution ID

        Returns:
            JobExecutionResponse or None
        """
        execution = self.repo.get_by_id(execution_id)
        if not execution:
            return None

        return JobExecutionResponse.model_validate(execution)

    def get_execution_detail(
        self,
        execution_id: UUID,
    ) -> Optional[JobExecutionDetailResponse]:
        """
        Lấy chi tiết execution record

        Args:
            execution_id: Execution ID

        Returns:
            JobExecutionDetailResponse or None
        """
        execution = self.repo.get_by_id(execution_id)
        if not execution:
            return None

        return JobExecutionDetailResponse.model_validate(execution)

    def get_executions(
        self,
        skip: int = 0,
        limit: int = 100,
        job_type: Optional[str] = None,
        status: Optional[JobStatus] = None,
        job_schedule_id: Optional[UUID] = None,
        days: int = 7,
    ) -> tuple[List[JobExecutionResponse], int]:
        """
        Lấy danh sách executions

        Args:
            skip: Offset
            limit: Limit
            job_type: Filter theo job type
            status: Filter theo status
            job_schedule_id: Filter theo schedule ID
            days: Lấy data từ N ngày gần nhất

        Returns:
            Tuple (list of JobExecutionResponse, total count)
        """
        executions, total = self.repo.get_all(
            skip=skip,
            limit=limit,
            job_type=job_type,
            status=status,
            job_schedule_id=job_schedule_id,
            days=days,
        )

        responses = [JobExecutionResponse.model_validate(e) for e in executions]
        return responses, total

    def get_schedule_executions(
        self,
        schedule_id: UUID,
        limit: int = 50,
    ) -> List[JobExecutionResponse]:
        """
        Lấy execution history của một schedule

        Args:
            schedule_id: Schedule ID
            limit: Limit

        Returns:
            List of JobExecutionResponse
        """
        executions = self.repo.get_by_schedule_id(schedule_id, limit=limit)
        return [JobExecutionResponse.model_validate(e) for e in executions]

    def get_recent_executions(
        self,
        job_type: JobType | str,
        limit: int = 10,
    ) -> List[JobExecutionResponse]:
        """
        Lấy recent executions cho job type

        Args:
            job_type: Job type
            limit: Limit

        Returns:
            List of JobExecutionResponse
        """
        job_type_value = job_type.value if isinstance(job_type, JobType) else job_type

        executions = self.repo.get_recent_executions(job_type_value, limit=limit)
        return [JobExecutionResponse.model_validate(e) for e in executions]

    def get_failed_executions(
        self,
        limit: int = 100,
    ) -> List[JobExecutionResponse]:
        """
        Lấy failed executions

        Args:
            limit: Limit

        Returns:
            List of JobExecutionResponse
        """
        executions = self.repo.get_failed_executions(limit=limit)
        return [JobExecutionResponse.model_validate(e) for e in executions]

    def update_execution(
        self,
        execution_id: UUID,
        status: Optional[JobStatus] = None,
        result: Optional[Dict[str, Any]] = None,
        error_message: Optional[str] = None,
        error_traceback: Optional[str] = None,
    ) -> Optional[ModelJobExecution]:
        """
        Update execution record

        Args:
            execution_id: Execution ID
            status: New status
            result: Result data
            error_message: Error message
            error_traceback: Full traceback

        Returns:
            Updated ModelJobExecution or None
        """
        update_data = JobExecutionUpdate(
            status=status,
            result=result,
            error_message=error_message,
            error_traceback=error_traceback,
        )

        execution = self.repo.update(execution_id, update_data)

        if execution:
            logger.debug(f"Updated execution: {execution_id} with status: {status}")

        return execution

    def mark_success(
        self,
        execution_id: UUID,
        result: Optional[Dict[str, Any]] = None,
    ) -> Optional[ModelJobExecution]:
        """
        Mark execution as success

        Args:
            execution_id: Execution ID
            result: Result data

        Returns:
            Updated ModelJobExecution or None
        """
        execution = self.repo.mark_as_success(execution_id, result)

        if execution:
            logger.info(f"Execution {execution_id} marked as success")

        return execution

    def mark_failed(
        self,
        execution_id: UUID,
        error_message: str,
        error_traceback: Optional[str] = None,
    ) -> Optional[ModelJobExecution]:
        """
        Mark execution as failed

        Args:
            execution_id: Execution ID
            error_message: Error message
            error_traceback: Full traceback

        Returns:
            Updated ModelJobExecution or None
        """
        execution = self.repo.mark_as_failed(
            execution_id,
            error_message,
            error_traceback,
        )

        if execution:
            logger.error(f"Execution {execution_id} marked as failed: {error_message}")

        return execution

    def mark_running(self, execution_id: UUID) -> Optional[ModelJobExecution]:
        """
        Mark execution as running

        Args:
            execution_id: Execution ID

        Returns:
            Updated ModelJobExecution or None
        """
        execution = self.repo.mark_as_running(execution_id)

        if execution:
            logger.info(f"Execution {execution_id} marked as running")

        return execution

    def add_logs(
        self, execution_id: UUID, log_content: str
    ) -> Optional[ModelJobExecution]:
        """
        Add logs to execution

        Args:
            execution_id: Execution ID
            log_content: Log content

        Returns:
            Updated ModelJobExecution or None
        """
        execution = self.repo.add_logs(execution_id, log_content)

        if execution:
            logger.debug(f"Added logs to execution: {execution_id}")

        return execution

    def get_execution_statistics(
        self,
        job_type: Optional[str] = None,
        days: int = 7,
    ) -> Dict[str, Any]:
        """
        Lấy thống kê về job executions

        Args:
            job_type: Job type (optional)
            days: Số ngày để tính toán

        Returns:
            Dictionary với thống kê
        """
        total_executions = self.repo.get_execution_count_by_status(
            JobStatus.COMPLETED, days=days
        ) + self.repo.get_execution_count_by_status(JobStatus.FAILED, days=days)

        successful = self.repo.get_execution_count_by_status(
            JobStatus.COMPLETED, days=days
        )
        failed = self.repo.get_execution_count_by_status(JobStatus.FAILED, days=days)
        running = self.repo.get_execution_count_by_status(JobStatus.RUNNING, days=days)
        pending = self.repo.get_execution_count_by_status(JobStatus.PENDING, days=days)

        success_rate = (
            (successful / total_executions * 100) if total_executions > 0 else 0
        )

        return {
            "total_executions": total_executions,
            "successful": successful,
            "failed": failed,
            "running": running,
            "pending": pending,
            "success_rate": round(success_rate, 2),
            "period_days": days,
        }

    def get_performance_metrics(
        self,
        job_type: Optional[str] = None,
        days: int = 7,
    ) -> Dict[str, Any]:
        """
        Lấy performance metrics cho executions

        Args:
            job_type: Job type (optional)
            days: Số ngày để tính toán

        Returns:
            Dictionary với metrics
        """
        avg_duration = self.repo.get_average_duration(job_type=job_type, days=days)

        # Lấy successful executions để tính min/max
        executions = self.repo.get_all(
            job_type=job_type,
            status=JobStatus.COMPLETED,
            days=days,
            limit=1000,
        )[0]

        durations = [e.duration_seconds for e in executions if e.duration_seconds]

        if not durations:
            return {
                "average_duration_seconds": 0,
                "min_duration_seconds": 0,
                "max_duration_seconds": 0,
                "count": 0,
            }

        return {
            "average_duration_seconds": round(avg_duration, 2) if avg_duration else 0,
            "min_duration_seconds": min(durations),
            "max_duration_seconds": max(durations),
            "count": len(durations),
        }

    def cleanup_old_executions(self, days: int = 90) -> int:
        """
        Delete old execution records (older than N days)

        Args:
            days: Age threshold in days

        Returns:
            Number of records deleted
        """
        count = self.repo.delete_old_executions(days=days)

        if count > 0:
            logger.info(
                f"Cleaned up {count} old execution records (older than {days} days)"
            )

        return count

    def get_pending_executions(self) -> List[JobExecutionResponse]:
        """
        Lấy tất cả pending executions

        Returns:
            List of JobExecutionResponse
        """
        executions = self.repo.get_pending_or_running()
        return [JobExecutionResponse.model_validate(e) for e in executions]

    def retry_execution(
        self,
        execution_id: UUID,
        next_retry_at: Optional[datetime] = None,
    ) -> Optional[ModelJobExecution]:
        """
        Retry a failed execution

        Args:
            execution_id: Execution ID
            next_retry_at: Scheduled time for next retry

        Returns:
            Updated ModelJobExecution or None
        """
        execution = self.repo.get_by_id(execution_id)
        if not execution:
            return None

        if execution.retry_count >= execution.max_retries:
            logger.warning(
                f"Execution {execution_id} has reached max retries ({execution.max_retries})"
            )
            return None

        execution = self.repo.increment_retry(execution_id, next_retry_at)

        if execution:
            logger.info(
                f"Execution {execution_id} queued for retry (attempt {execution.retry_count}/{execution.max_retries})"
            )

        return execution

    def get_execution_by_celery_task_id(
        self,
        celery_task_id: str,
    ) -> Optional[JobExecutionResponse]:
        """
        Lấy execution bằng Celery task ID

        Args:
            celery_task_id: Celery task ID

        Returns:
            JobExecutionResponse or None
        """
        execution = self.repo.get_by_celery_task_id(celery_task_id)
        if not execution:
            return None

        return JobExecutionResponse.model_validate(execution)
