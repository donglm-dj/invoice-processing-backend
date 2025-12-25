"""
Job Schedule Service
====================
Service layer cho quản lý job schedules - CRUD operations và scheduling logic.
Delegates to repository layer cho data access.
"""

import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, cast
from uuid import UUID

from sqlalchemy.orm import Session

from app.database.repositories.repository_job_schedule import JobScheduleRepository
from app.database.schemas.schema_job_schedules import (
    JobScheduleCreate,
    JobScheduleResponse,
    JobScheduleUpdate,
)
from app.domain.enums import JobType

logger = logging.getLogger(__name__)


class JobScheduleService:
    """Service để quản lý job schedules"""

    def __init__(self, db: Session):
        """
        Khởi tạo service

        Args:
            db: Database session
        """
        self.db = db
        self.repo = JobScheduleRepository(db)

    def create_schedule(
        self,
        job_type: JobType | str,
        cron_schedule: str,
        description: Optional[str] = None,
        job_params: Optional[Dict[str, Any]] = None,
        timezone: str = "UTC",
        created_by: Optional[str] = None,
    ) -> JobScheduleResponse:
        """
        Tạo mới job schedule

        Args:
            job_type: Type của job
            cron_schedule: Cron schedule string (e.g., "0 */2 * * *")
            description: Mô tả schedule
            job_params: Parameters cho job
            timezone: Timezone cho schedule
            created_by: User tạo schedule

        Returns:
            JobScheduleResponse
        """
        job_type_value = job_type.value if isinstance(job_type, JobType) else job_type

        schedule_create = JobScheduleCreate(
            job_type=job_type_value,
            cron_schedule=cron_schedule,
            description=description,
            is_active="Y",
            job_params=job_params or {},
            timezone=timezone,
            created_by=created_by,
        )

        schedule = self.repo.create(schedule_create)
        logger.info(
            f"Created schedule: {schedule.id} for job type: {job_type_value} with cron: {cron_schedule}"
        )

        return JobScheduleResponse.model_validate(schedule)

    def get_schedule(self, schedule_id: UUID) -> Optional[JobScheduleResponse]:
        """
        Lấy schedule theo ID

        Args:
            schedule_id: Schedule ID

        Returns:
            JobScheduleResponse or None
        """
        schedule = self.repo.get_by_id(schedule_id)
        if not schedule:
            return None

        return JobScheduleResponse.model_validate(schedule)

    def get_all_schedules(
        self,
        skip: int = 0,
        limit: int = 100,
        job_type: Optional[str] = None,
        is_active: Optional[str] = None,
    ) -> tuple[List[JobScheduleResponse], int]:
        """
        Lấy danh sách schedules

        Args:
            skip: Offset
            limit: Limit
            job_type: Filter theo job type
            is_active: Filter theo active status ("Y" or "N")

        Returns:
            Tuple (list of JobScheduleResponse, total count)
        """
        schedules, total = self.repo.get_all(
            skip=skip,
            limit=limit,
            job_type=job_type,
            is_active=is_active,
        )

        responses = [JobScheduleResponse.model_validate(s) for s in schedules]
        return responses, total

    def get_active_schedules(self) -> List[JobScheduleResponse]:
        """
        Lấy tất cả active schedules (dùng cho Celery Beat)

        Returns:
            List of JobScheduleResponse
        """
        schedules = self.repo.get_active_schedules()
        return [JobScheduleResponse.model_validate(s) for s in schedules]

    def get_schedules_by_type(
        self, job_type: JobType | str
    ) -> List[JobScheduleResponse]:
        """
        Lấy schedules theo job type

        Args:
            job_type: Job type

        Returns:
            List of JobScheduleResponse
        """
        job_type_value = job_type.value if isinstance(job_type, JobType) else job_type

        schedules = self.repo.get_by_job_type(job_type_value)
        return [JobScheduleResponse.model_validate(s) for s in schedules]

    def update_schedule(
        self,
        schedule_id: UUID,
        cron_schedule: Optional[str] = None,
        description: Optional[str] = None,
        job_params: Optional[Dict[str, Any]] = None,
        timezone: Optional[str] = None,
        is_active: Optional[str] = None,
    ) -> Optional[JobScheduleResponse]:
        """
        Update schedule

        Args:
            schedule_id: Schedule ID
            cron_schedule: New cron schedule
            description: New description
            job_params: New parameters
            timezone: New timezone
            is_active: New active status

        Returns:
            Updated JobScheduleResponse or None
        """
        schedule_update = JobScheduleUpdate(
            cron_schedule=cron_schedule,
            description=description,
            job_params=job_params,
            timezone=timezone,
            is_active=is_active,
        )

        schedule = self.repo.update(schedule_id, schedule_update)

        if schedule:
            logger.info(f"Updated schedule: {schedule_id}")
            return JobScheduleResponse.model_validate(schedule)

        return None

    def delete_schedule(self, schedule_id: UUID) -> bool:
        """
        Delete schedule

        Args:
            schedule_id: Schedule ID

        Returns:
            True if deleted, False if not found
        """
        success = self.repo.delete(schedule_id)

        if success:
            logger.info(f"Deleted schedule: {schedule_id}")
        else:
            logger.warning(f"Schedule not found: {schedule_id}")

        return success

    def toggle_schedule_status(
        self, schedule_id: UUID
    ) -> Optional[JobScheduleResponse]:
        """
        Toggle schedule active status (Y <-> N)

        Args:
            schedule_id: Schedule ID

        Returns:
            Updated JobScheduleResponse or None
        """
        schedule = self.repo.toggle_active(schedule_id)

        if schedule:
            status = "activated" if schedule.is_active == "Y" else "deactivated"
            logger.info(f"Schedule {schedule_id} {status}")
            return JobScheduleResponse.model_validate(schedule)

        return None

    def activate_schedule(self, schedule_id: UUID) -> Optional[JobScheduleResponse]:
        """
        Activate schedule

        Args:
            schedule_id: Schedule ID

        Returns:
            Updated JobScheduleResponse or None
        """
        schedule = self.repo.get_by_id(schedule_id)
        if not schedule:
            return None

        if schedule.is_active == "Y":
            logger.warning(f"Schedule {schedule_id} is already active")
            return JobScheduleResponse.model_validate(schedule)

        return self.toggle_schedule_status(schedule_id)

    def deactivate_schedule(self, schedule_id: UUID) -> Optional[JobScheduleResponse]:
        """
        Deactivate schedule

        Args:
            schedule_id: Schedule ID

        Returns:
            Updated JobScheduleResponse or None
        """
        schedule = self.repo.get_by_id(schedule_id)
        if not schedule:
            return None

        if schedule.is_active == "N":
            logger.warning(f"Schedule {schedule_id} is already inactive")
            return JobScheduleResponse.model_validate(schedule)

        return self.toggle_schedule_status(schedule_id)

    def update_next_run_time(
        self,
        schedule_id: UUID,
        next_run_at: datetime,
    ) -> Optional[JobScheduleResponse]:
        """
        Update next run time (called by scheduler after job execution)

        Args:
            schedule_id: Schedule ID
            next_run_at: Scheduled time for next execution

        Returns:
            Updated JobScheduleResponse or None
        """
        schedule = self.repo.update_next_run(schedule_id, next_run_at)

        if schedule:
            logger.debug(
                f"Updated next run time for schedule {schedule_id}: {next_run_at}"
            )
            return JobScheduleResponse.model_validate(schedule)

        return None

    def update_last_run_time(
        self,
        schedule_id: UUID,
        last_run_at: datetime,
        next_run_at: Optional[datetime] = None,
    ) -> Optional[JobScheduleResponse]:
        """
        Update last run time và increment total_runs
        (Called after job completes)

        Args:
            schedule_id: Schedule ID
            last_run_at: Time when job last ran
            next_run_at: Scheduled time for next execution

        Returns:
            Updated JobScheduleResponse or None
        """
        schedule = self.repo.update_last_run(schedule_id, last_run_at, next_run_at)

        if schedule:
            logger.info(
                f"Updated last run time for schedule {schedule_id}: {last_run_at} "
                f"(Total runs: {schedule.total_runs})"
            )
            return JobScheduleResponse.model_validate(schedule)

        return None

    def update_job_parameters(
        self,
        schedule_id: UUID,
        new_params: Dict[str, Any],
    ) -> Optional[JobScheduleResponse]:
        """
        Update job parameters

        Args:
            schedule_id: Schedule ID
            new_params: New parameters

        Returns:
            Updated JobScheduleResponse or None
        """
        schedule = self.repo.get_by_id(schedule_id)
        if not schedule:
            return None

        # Merge với existing params
        existing_params = schedule.job_params or {}
        existing_params.update(new_params)

        return self.update_schedule(
            schedule_id,
            job_params=existing_params,
        )

    def bulk_update_job_parameters(
        self,
        schedule_ids: List[UUID],
        new_params: Dict[str, Any],
    ) -> int:
        """
        Bulk update job parameters for multiple schedules

        Args:
            schedule_ids: List of schedule IDs
            new_params: New parameters

        Returns:
            Number of schedules updated
        """
        count = self.repo.bulk_update_params(schedule_ids, new_params)

        if count > 0:
            logger.info(f"Bulk updated parameters for {count} schedules")

        return count

    def get_schedule_statistics(self) -> Dict[str, Any]:
        """
        Lấy thống kê về schedules

        Returns:
            Dictionary với thống kê
        """
        # Delegate to repo to get all active schedules
        all_schedules = self.repo.get_all(limit=10000)[0]  # Get all without limit
        active_schedules = self.repo.get_active_schedules()

        total_runs = sum(s.total_runs for s in all_schedules)

        return {
            "total_schedules": len(all_schedules),
            "active_schedules": len(active_schedules),
            "inactive_schedules": len(all_schedules) - len(active_schedules),
            "total_runs": total_runs,
            "average_runs_per_schedule": (
                total_runs / len(all_schedules) if all_schedules else 0
            ),
        }

    def validate_schedule_exists(self, schedule_id: UUID) -> bool:
        """
        Check if schedule exists

        Args:
            schedule_id: Schedule ID

        Returns:
            True if exists, False otherwise
        """
        schedule = self.repo.get_by_id(schedule_id)
        return schedule is not None

    def get_next_scheduled_job(self) -> Optional[JobScheduleResponse]:
        """
        Lấy job scheduled chạy tiếp theo (dựa trên next_run_at)

        Returns:
            Next scheduled JobScheduleResponse or None
        """
        # Get all active schedules and find the one with earliest next_run_at
        schedules = self.repo.get_active_schedules()

        # Filter schedules with next_run_at not null, sorted by next_run_at
        scheduled = [s for s in schedules if s.next_run_at is not None]

        if not scheduled:
            return None

        next_schedule = min(scheduled, key=lambda s: cast(datetime, s.next_run_at))
        return JobScheduleResponse.model_validate(next_schedule)

    def get_overdue_schedules(self) -> List[JobScheduleResponse]:
        """
        Lấy schedules có next_run_at đã qua hiện tại
        (Schedules missed execution)

        Returns:
            List of JobScheduleResponse
        """
        now = datetime.now(timezone.utc)

        # Get all active schedules
        schedules = self.repo.get_active_schedules()

        # Filter schedules with next_run_at in the past
        overdue = [s for s in schedules if s.next_run_at and s.next_run_at < now]

        return [JobScheduleResponse.model_validate(s) for s in overdue]
