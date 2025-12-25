"""
Job Schedule Model - Định nghĩa cấu hình schedule cho các jobs
"""

from datetime import datetime
from typing import Any, Dict, Optional

from sqlalchemy import DateTime, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSON
from sqlalchemy.orm import Mapped, mapped_column

from app.config.settings import settings
from app.database.models.base import BaseORM


class ModelJobSchedule(BaseORM):
    """
    Model lưu trữ cấu hình schedule cho các jobs
    """

    __tablename__ = "job_schedules"
    __table_args__ = ({"schema": settings.database_schema},)

    job_type: Mapped[str] = mapped_column(
        String(50), nullable=False, index=True
    )  # auto_matching, retry_failed, cleanup

    cron_schedule: Mapped[str] = mapped_column(
        String(100), nullable=False
    )  # VD: "0 */2 * * *" -> mỗi 2 giờ

    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    job_params: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        JSON, nullable=True, default=dict
    )  # VD: {"batch_size": 100, "timeout": 3600}

    timezone: Mapped[str] = mapped_column(
        String(50), default="UTC"
    )  # VD: "Asia/Ho_Chi_Minh", "UTC"

    last_run_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    next_run_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    total_runs: Mapped[int] = mapped_column(Integer, default=0)

    def __repr__(self) -> str:
        return f"<JobSchedule(id={self.id}, job_type={self.job_type}, is_active={self.is_active})>"
