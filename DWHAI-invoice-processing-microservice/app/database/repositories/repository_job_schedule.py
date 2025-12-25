"""
Job Schedule Repository - Data access layer cho job schedules
"""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from app.database.models.model_job_schedules import (
    ModelJobSchedule,
)
from app.database.schemas.schema_job_schedules import (
    JobScheduleCreate,
    JobScheduleUpdate,
)


class JobScheduleRepository:
    """Repository để quản lý JobSchedule model"""

    def __init__(self, db: Session):
        self.db = db

    def create(self, job_schedule: JobScheduleCreate) -> ModelJobSchedule:
        """
        Tạo mới job schedule

        Args:
            job_schedule: JobScheduleCreate instance

        Returns:
            ModelJobSchedule instance
        """
        db_schedule = ModelJobSchedule(
            id=uuid4(),
            job_type=job_schedule.job_type,
            cron_schedule=job_schedule.cron_schedule,
            description=job_schedule.description,
            is_active=job_schedule.is_active,
            job_params=job_schedule.job_params or {},
            timezone=job_schedule.timezone,
            created_by=job_schedule.created_by,
        )
        self.db.add(db_schedule)
        self.db.commit()
        self.db.refresh(db_schedule)
        return db_schedule

    def get_by_id(self, schedule_id: UUID) -> Optional[ModelJobSchedule]:
        """
        Lấy job schedule theo ID

        Args:
            schedule_id: Schedule ID

        Returns:
            ModelJobSchedule or None
        """
        return (
            self.db.query(ModelJobSchedule)
            .filter(ModelJobSchedule.id == schedule_id)
            .first()
        )

    def get_all(
        self,
        skip: int = 0,
        limit: int = 100,
        job_type: Optional[str] = None,
        is_active: Optional[bool] = None,
    ) -> tuple[List[ModelJobSchedule], int]:
        """
        Lấy danh sách job schedules

        Args:
            skip: Offset
            limit: Limit
            job_type: Filter theo job_type
            is_active: Filter theo is_active status

        Returns:
            Tuple (list of ModelJobSchedule, total count)
        """
        query = self.db.query(ModelJobSchedule)

        if job_type:
            query = query.filter(ModelJobSchedule.job_type == job_type)

        if is_active is not None:
            query = query.filter(ModelJobSchedule.is_active == is_active)

        total = query.count()
        schedules = query.offset(skip).limit(limit).all()

        return schedules, total

    def get_active_schedules(self) -> List[ModelJobSchedule]:
        """
        Lấy tất cả active schedules (dùng cho Celery Beat)

        Returns:
            List của active ModelJobSchedule
        """
        return (
            self.db.query(ModelJobSchedule)
            .filter(ModelJobSchedule.is_active.is_(True))
            .all()
        )

    def get_by_job_type(self, job_type: str) -> List[ModelJobSchedule]:
        """
        Lấy schedules theo job_type

        Args:
            job_type: Type của job

        Returns:
            List của ModelJobSchedule
        """
        return (
            self.db.query(ModelJobSchedule)
            .filter(ModelJobSchedule.job_type == job_type)
            .all()
        )

    def update(
        self, schedule_id: UUID, job_schedule: JobScheduleUpdate
    ) -> Optional[ModelJobSchedule]:
        """
        Update job schedule

        Args:
            schedule_id: Schedule ID
            job_schedule: JobScheduleUpdate instance

        Returns:
            Updated ModelJobSchedule or None
        """
        db_schedule = self.get_by_id(schedule_id)
        if not db_schedule:
            return None

        update_data = job_schedule.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            setattr(db_schedule, field, value)

        db_schedule.updated_at = datetime.now(timezone.utc)
        self.db.commit()
        self.db.refresh(db_schedule)
        return db_schedule

    def delete(self, schedule_id: UUID) -> bool:
        """
        Delete job schedule

        Args:
            schedule_id: Schedule ID

        Returns:
            True nếu xóa thành công, False nếu không tìm thấy
        """
        db_schedule = self.get_by_id(schedule_id)
        if not db_schedule:
            return False

        self.db.delete(db_schedule)
        self.db.commit()
        return True

    def update_next_run(
        self, schedule_id: UUID, next_run_at: datetime
    ) -> Optional[ModelJobSchedule]:
        """
        Update next_run_at (dùng cho scheduler)

        Args:
            schedule_id: Schedule ID
            next_run_at: Thời gian chạy tiếp theo

        Returns:
            Updated ModelJobSchedule or None
        """
        db_schedule = self.get_by_id(schedule_id)
        if not db_schedule:
            return None

        db_schedule.next_run_at = next_run_at
        db_schedule.updated_at = datetime.now(timezone.utc)
        self.db.commit()
        self.db.refresh(db_schedule)
        return db_schedule

    def update_last_run(
        self,
        schedule_id: UUID,
        last_run_at: datetime,
        next_run_at: Optional[datetime] = None,
    ) -> Optional[ModelJobSchedule]:
        """
        Update last_run_at và increment total_runs

        Args:
            schedule_id: Schedule ID
            last_run_at: Thời gian chạy lần cuối
            next_run_at: Thời gian chạy tiếp theo (optional)

        Returns:
            Updated ModelJobSchedule or None
        """
        db_schedule = self.get_by_id(schedule_id)
        if not db_schedule:
            return None

        db_schedule.last_run_at = last_run_at
        db_schedule.total_runs += 1

        if next_run_at:
            db_schedule.next_run_at = next_run_at

        db_schedule.updated_at = datetime.now(timezone.utc)
        self.db.commit()
        self.db.refresh(db_schedule)
        return db_schedule

    def toggle_active(self, schedule_id: UUID) -> Optional[ModelJobSchedule]:
        """
        Toggle is_active status

        Args:
            schedule_id: Schedule ID

        Returns:
            Updated ModelJobSchedule or None
        """
        db_schedule = self.get_by_id(schedule_id)
        if not db_schedule:
            return None

        db_schedule.is_active = False if db_schedule.is_active else True
        db_schedule.updated_at = datetime.now(timezone.utc)
        self.db.commit()
        self.db.refresh(db_schedule)
        return db_schedule

    def bulk_update_params(
        self, schedule_ids: List[UUID], new_params: Dict[str, Any]
    ) -> int:
        """
        Bulk update job_params cho multiple schedules

        Args:
            schedule_ids: List của schedule IDs
            new_params: Các params mới

        Returns:
            Số schedules được update
        """
        count = (
            self.db.query(ModelJobSchedule)
            .filter(ModelJobSchedule.id.in_(schedule_ids))
            .update(
                {
                    ModelJobSchedule.job_params: new_params,
                    ModelJobSchedule.updated_at: datetime.now(timezone.utc),
                },
                synchronize_session=False,
            )
        )
        self.db.commit()
        return count
