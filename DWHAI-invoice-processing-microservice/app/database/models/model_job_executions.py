"""
Job Execution History Model - Lưu trữ lịch sử thực thi các jobs
"""

from datetime import datetime
from typing import Any, Dict, Optional

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSON, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.config.settings import settings
from app.database.models.base import BaseORM
from app.domain.enums import JobStatus


class ModelJobExecution(BaseORM):
    """
    Model lưu trữ lịch sử thực thi của từng job
    """

    __tablename__ = "job_executions"
    __table_args__ = ({"schema": settings.database_schema},)

    # Reference đến job schedule (có thể NULL nếu job trigger manually)
    job_schedule_id: Mapped[Optional[UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{settings.database_schema}.job_schedules.id"),
        nullable=True,
        index=True,
    )

    job_type: Mapped[str] = mapped_column(
        String(50), nullable=False, index=True
    )  # auto_matching, retry_failed, cleanup

    # Celery task info
    celery_task_id: Mapped[Optional[str]] = mapped_column(
        String(255), nullable=True, unique=True, index=True
    )

    # Trạng thái execution
    status: Mapped[str] = mapped_column(
        String(20), default=JobStatus.PENDING.value, index=True
    )

    # Thời gian thực thi
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    ended_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    # Duration (seconds)
    duration_seconds: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    # Kết quả execution
    result: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    error_traceback: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Log output (raw log hoặc summary)
    logs: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Retry info
    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    max_retries: Mapped[int] = mapped_column(Integer, default=3)
    next_retry_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    # Input parameters (JSON tracking)
    input_params: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)

    def __repr__(self) -> str:
        return (
            f"<JobExecutionHistory(id={self.id}, job_type={self.job_type}, "
            f"status={self.status})>"
        )
