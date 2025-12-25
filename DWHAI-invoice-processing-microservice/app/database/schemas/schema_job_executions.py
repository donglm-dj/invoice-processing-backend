# Pydantic schemas cho API validation (v2)
from datetime import datetime
from typing import Any, Optional
from uuid import UUID

from pydantic import BaseModel, Field

from app.domain.enums import JobStatus


class JobExecutionBase(BaseModel):
    """Base schema cho JobExecutionHistory"""

    job_type: str = Field(..., min_length=1, max_length=50)
    status: JobStatus = JobStatus.PENDING
    job_schedule_id: Optional[UUID] = None
    celery_task_id: Optional[str] = None
    input_params: Optional[dict[str, Any]] = None


class JobExecutionCreate(JobExecutionBase):
    """Schema cho creating new JobExecution"""

    pass


class JobExecutionUpdate(BaseModel):
    """Schema cho updating JobExecution"""

    status: Optional[JobStatus] = None
    started_at: Optional[datetime] = None
    ended_at: Optional[datetime] = None
    duration_seconds: Optional[float] = None
    result: Optional[dict[str, Any]] = None
    error_message: Optional[str] = None
    error_traceback: Optional[str] = None
    logs: Optional[str] = None
    retry_count: Optional[int] = None
    next_retry_at: Optional[datetime] = None


class JobExecutionResponse(JobExecutionBase):
    """Schema cho API response"""

    id: UUID
    started_at: Optional[datetime] = None
    ended_at: Optional[datetime] = None
    duration_seconds: Optional[float] = None
    result: Optional[dict[str, Any]] = None
    error_message: Optional[str] = None
    retry_count: int
    max_retries: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class JobExecutionDetailResponse(JobExecutionResponse):
    """Schema chi tiết cho viewing execution details"""

    error_traceback: Optional[str] = None
    logs: Optional[str] = None
    input_params: Optional[dict[str, Any]] = None
    next_retry_at: Optional[datetime] = None

    model_config = {"from_attributes": True}
