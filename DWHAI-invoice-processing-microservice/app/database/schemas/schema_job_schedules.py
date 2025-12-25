# app/database/schemas/schema_job_schedules.py
from datetime import datetime
from typing import Any, Optional
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class JobScheduleBase(BaseModel):
    """Base schema cho JobSchedule"""

    job_type: str = Field(..., min_length=1, max_length=50)
    cron_schedule: str = Field(..., min_length=5, max_length=100)
    description: Optional[str] = Field(None, max_length=500)
    is_active: bool = True
    job_params: dict[str, Any] = Field(default_factory=dict)
    timezone: str = "UTC"
    created_by: Optional[str] = Field(None, max_length=255)

    @field_validator("cron_schedule")
    @classmethod
    def validate_cron(cls, v: str) -> str:
        """Basic validation for cron format"""
        parts = v.strip().split()
        if len(parts) != 5 and len(parts) != 6:
            raise ValueError("Cron format should have 5 or 6 parts")
        return v.strip()

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, v: str) -> str:
        """Validate timezone"""
        import pytz

        try:
            pytz.timezone(v)
            return v
        except pytz.exceptions.UnknownTimeZoneError:
            raise ValueError(f"Unknown timezone: {v}")


class JobScheduleCreate(JobScheduleBase):
    """Schema cho creating new JobSchedule"""

    pass


class JobScheduleUpdate(BaseModel):
    """Schema cho updating JobSchedule"""

    cron_schedule: Optional[str] = Field(None, min_length=5, max_length=100)
    description: Optional[str] = Field(None, max_length=500)
    is_active: Optional[bool] = None
    job_params: Optional[dict[str, Any]] = None
    timezone: Optional[str] = None

    @field_validator("cron_schedule")
    @classmethod
    def validate_cron(cls, v: Optional[str]) -> Optional[str]:
        """Basic validation for cron format"""
        if v is None:
            return v
        parts = v.strip().split()
        if len(parts) != 5 and len(parts) != 6:
            raise ValueError("Cron format should have 5 or 6 parts")
        return v.strip()


class JobScheduleResponse(JobScheduleBase):
    """Schema cho API response"""

    id: UUID
    created_at: datetime
    updated_at: datetime
    last_run_at: Optional[datetime] = None
    next_run_at: Optional[datetime] = None
    total_runs: int

    model_config = {"from_attributes": True}
