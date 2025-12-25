"""
Job Execution Repository - Data access layer cho job execution history
"""

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from uuid import UUID, uuid4

from sqlalchemy import and_, desc
from sqlalchemy.orm import Session

from app.database.models.model_job_executions import (
    ModelJobExecution,
)
from app.database.schemas.schema_job_executions import (
    JobExecutionCreate,
    JobExecutionUpdate,
)
from app.domain.enums import JobStatus


class JobExecutionRepository:
    """Repository để quản lý JobExecutionHistory model"""

    def __init__(self, db: Session):
        self.db = db

    def create(self, execution: JobExecutionCreate) -> ModelJobExecution:
        """
        Tạo mới job execution record

        Args:
            execution: JobExecutionCreate instance

        Returns:
            ModelJobExecution instance
        """
        db_execution = ModelJobExecution(
            id=uuid4(),
            job_type=execution.job_type,
            status=(
                execution.status.value
                if isinstance(execution.status, JobStatus)
                else execution.status
            ),
            job_schedule_id=execution.job_schedule_id,
            celery_task_id=execution.celery_task_id,
            input_params=execution.input_params or {},
        )
        self.db.add(db_execution)
        self.db.commit()
        self.db.refresh(db_execution)
        return db_execution

    def get_by_id(self, execution_id: UUID) -> Optional[ModelJobExecution]:
        """
        Lấy job execution theo ID

        Args:
            execution_id: Execution ID

        Returns:
            ModelJobExecution or None
        """
        return (
            self.db.query(ModelJobExecution)
            .filter(ModelJobExecution.id == execution_id)
            .first()
        )

    def get_by_celery_task_id(self, task_id: str) -> Optional[ModelJobExecution]:
        """
        Lấy job execution theo Celery task ID

        Args:
            task_id: Celery task ID

        Returns:
            ModelJobExecution or None
        """
        return (
            self.db.query(ModelJobExecution)
            .filter(ModelJobExecution.celery_task_id == task_id)
            .first()
        )

    def get_all(
        self,
        skip: int = 0,
        limit: int = 100,
        job_type: Optional[str] = None,
        status: Optional[JobStatus] = None,
        job_schedule_id: Optional[UUID] = None,
        days: int = 7,
    ) -> tuple[List[ModelJobExecution], int]:
        """
        Lấy danh sách job executions (với phân trang và filter)

        Args:
            skip: Offset
            limit: Limit
            job_type: Filter theo job_type
            status: Filter theo status
            job_schedule_id: Filter theo job_schedule_id
            days: Lấy data từ N ngày gần nhất (default: 7)

        Returns:
            Tuple (list of ModelJobExecution, total count)
        """
        query = self.db.query(ModelJobExecution)

        # Filter theo ngày
        cutoff_date = datetime.now(timezone.utc) - timedelta(days=days)
        query = query.filter(ModelJobExecution.created_at >= cutoff_date)

        if job_type:
            query = query.filter(ModelJobExecution.job_type == job_type)

        if status:
            status_value = status.value if isinstance(status, JobStatus) else status
            query = query.filter(ModelJobExecution.status == status_value)

        if job_schedule_id:
            query = query.filter(ModelJobExecution.job_schedule_id == job_schedule_id)

        total = query.count()
        executions = (
            query.order_by(desc(ModelJobExecution.created_at))
            .offset(skip)
            .limit(limit)
            .all()
        )

        return executions, total

    def get_by_schedule_id(
        self,
        schedule_id: UUID,
        limit: int = 50,
    ) -> List[ModelJobExecution]:
        """
        Lấy execution history của một schedule

        Args:
            schedule_id: Schedule ID
            limit: Giới hạn số records

        Returns:
            List của ModelJobExecution
        """
        return (
            self.db.query(ModelJobExecution)
            .filter(ModelJobExecution.job_schedule_id == schedule_id)
            .order_by(desc(ModelJobExecution.created_at))
            .limit(limit)
            .all()
        )

    def get_recent_executions(
        self,
        job_type: str,
        limit: int = 10,
    ) -> List[ModelJobExecution]:
        """
        Lấy executions gần nhất của một job type

        Args:
            job_type: Type của job
            limit: Giới hạn số records

        Returns:
            List của ModelJobExecution
        """
        return (
            self.db.query(ModelJobExecution)
            .filter(ModelJobExecution.job_type == job_type)
            .order_by(desc(ModelJobExecution.created_at))
            .limit(limit)
            .all()
        )

    def get_pending_or_running(self) -> List[ModelJobExecution]:
        """
        Lấy tất cả executions đang pending hoặc running

        Returns:
            List của ModelJobExecution
        """
        return (
            self.db.query(ModelJobExecution)
            .filter(
                ModelJobExecution.status.in_(
                    [JobStatus.PENDING.value, JobStatus.RUNNING.value]
                )
            )
            .all()
        )

    def get_failed_executions(self, limit: int = 100) -> List[ModelJobExecution]:
        """
        Lấy executions failed

        Args:
            limit: Giới hạn số records

        Returns:
            List của ModelJobExecution
        """
        return (
            self.db.query(ModelJobExecution)
            .filter(ModelJobExecution.status == JobStatus.FAILED.value)
            .order_by(desc(ModelJobExecution.created_at))
            .limit(limit)
            .all()
        )

    def update(
        self,
        execution_id: UUID,
        execution: JobExecutionUpdate,
    ) -> Optional[ModelJobExecution]:
        """
        Update job execution

        Args:
            execution_id: Execution ID
            execution: JobExecutionUpdate instance

        Returns:
            Updated ModelJobExecution or None
        """
        db_execution = self.get_by_id(execution_id)
        if not db_execution:
            return None

        update_data = execution.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            if value is not None:
                setattr(db_execution, field, value)

        db_execution.updated_at = datetime.now(timezone.utc)
        self.db.commit()
        self.db.refresh(db_execution)
        return db_execution

    def mark_as_running(self, execution_id: UUID) -> Optional[ModelJobExecution]:
        """
        Mark execution as running

        Args:
            execution_id: Execution ID

        Returns:
            Updated ModelJobExecution or None
        """
        db_execution = self.get_by_id(execution_id)
        if not db_execution:
            return None

        db_execution.status = JobStatus.RUNNING.value
        db_execution.started_at = datetime.now(timezone.utc)
        db_execution.updated_at = datetime.now(timezone.utc)
        self.db.commit()
        self.db.refresh(db_execution)
        return db_execution

    def mark_as_success(
        self,
        execution_id: UUID,
        result: Optional[Dict[str, Any]] = None,
    ) -> Optional[ModelJobExecution]:
        """
        Mark execution as success

        Args:
            execution_id: Execution ID
            result: Kết quả execution

        Returns:
            Updated ModelJobExecution or None
        """
        db_execution = self.get_by_id(execution_id)
        if not db_execution:
            return None

        now = datetime.now(timezone.utc)
        db_execution.status = JobStatus.SUCCESS.value
        db_execution.ended_at = now
        db_execution.result = result or {}

        if db_execution.started_at:
            duration = (now - db_execution.started_at).total_seconds()
            db_execution.duration_seconds = duration

        db_execution.updated_at = now
        self.db.commit()
        self.db.refresh(db_execution)
        return db_execution

    def mark_as_failed(
        self,
        execution_id: UUID,
        error_message: str,
        error_traceback: Optional[str] = None,
    ) -> Optional[ModelJobExecution]:
        """
        Mark execution as failed

        Args:
            execution_id: Execution ID
            error_message: Thông báo lỗi
            error_traceback: Full traceback (optional)

        Returns:
            Updated ModelJobExecution or None
        """
        db_execution = self.get_by_id(execution_id)
        if not db_execution:
            return None

        now = datetime.now(timezone.utc)
        db_execution.status = JobStatus.FAILED.value
        db_execution.ended_at = now
        db_execution.error_message = error_message
        db_execution.error_traceback = error_traceback

        if db_execution.started_at:
            duration = (now - db_execution.started_at).total_seconds()
            db_execution.duration_seconds = duration

        db_execution.updated_at = now
        self.db.commit()
        self.db.refresh(db_execution)
        return db_execution

    def increment_retry(
        self,
        execution_id: UUID,
        next_retry_at: Optional[datetime] = None,
    ) -> Optional[ModelJobExecution]:
        """
        Increment retry count

        Args:
            execution_id: Execution ID
            next_retry_at: Thời gian retry tiếp theo

        Returns:
            Updated ModelJobExecution or None
        """
        db_execution = self.get_by_id(execution_id)
        if not db_execution:
            return None

        db_execution.retry_count += 1
        db_execution.status = JobStatus.RETRY.value

        if next_retry_at:
            db_execution.next_retry_at = next_retry_at

        db_execution.updated_at = datetime.now(timezone.utc)
        self.db.commit()
        self.db.refresh(db_execution)
        return db_execution

    def add_logs(
        self, execution_id: UUID, log_content: str
    ) -> Optional[ModelJobExecution]:
        """
        Add logs to execution

        Args:
            execution_id: Execution ID
            log_content: Log content to append

        Returns:
            Updated ModelJobExecution or None
        """
        db_execution = self.get_by_id(execution_id)
        if not db_execution:
            return None

        # Append logs (nếu có logs cũ, thêm vào)
        existing_logs = db_execution.logs or ""
        timestamp = datetime.now(timezone.utc).isoformat()
        new_logs = f"{existing_logs}\n[{timestamp}] {log_content}".strip()

        db_execution.logs = new_logs
        db_execution.updated_at = datetime.now(timezone.utc)
        self.db.commit()
        self.db.refresh(db_execution)
        return db_execution

    def delete_old_executions(self, days: int = 90) -> int:
        """
        Delete executions older than N days

        Args:
            days: Age threshold in days

        Returns:
            Number of records deleted
        """
        cutoff_date = datetime.now(timezone.utc) - timedelta(days=days)

        count = (
            self.db.query(ModelJobExecution)
            .filter(ModelJobExecution.created_at < cutoff_date)
            .delete(synchronize_session=False)
        )

        self.db.commit()
        return count

    def get_execution_count_by_status(
        self,
        status: JobStatus,
        days: int = 7,
    ) -> int:
        """
        Lấy số lượng executions theo status

        Args:
            status: Job status
            days: Số ngày để tính

        Returns:
            Số lượng executions
        """
        cutoff_date = datetime.now(timezone.utc) - timedelta(days=days)
        status_value = status.value if isinstance(status, JobStatus) else status

        return (
            self.db.query(ModelJobExecution)
            .filter(
                and_(
                    ModelJobExecution.status == status_value,
                    ModelJobExecution.created_at >= cutoff_date,
                )
            )
            .count()
        )

    def get_average_duration(
        self,
        job_type: Optional[str] = None,
        days: int = 7,
    ) -> Optional[float]:
        """
        Lấy average duration của successful executions

        Args:
            job_type: Job type (optional)
            days: Số ngày để tính

        Returns:
            Average duration in seconds or None
        """
        from sqlalchemy import func

        cutoff_date = datetime.now(timezone.utc) - timedelta(days=days)

        query = self.db.query(func.avg(ModelJobExecution.duration_seconds)).filter(
            and_(
                ModelJobExecution.status == JobStatus.SUCCESS.value,
                ModelJobExecution.created_at >= cutoff_date,
                ModelJobExecution.duration_seconds.isnot(None),
            )
        )

        if job_type:
            query = query.filter(ModelJobExecution.job_type == job_type)

        result = query.scalar()
        return float(result) if result else None
