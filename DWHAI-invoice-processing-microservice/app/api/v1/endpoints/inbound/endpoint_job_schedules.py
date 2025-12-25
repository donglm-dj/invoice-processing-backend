"""
Job Schedule API Endpoints
===========================
RESTful API endpoints for managing job schedules.
CRUD operations, activation/deactivation, and schedule statistics.
"""

from typing import Any, Dict, List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_database
from app.domain.enums import JobType
from app.services.jobs.service_job_schedule import JobScheduleService
from app.utils.logging import get_logger

logger = get_logger(__name__)

router = APIRouter(prefix="/jobs/schedules", tags=["Job Schedules"])


# Request Models
class CreateScheduleRequest(BaseModel):
    """Request to create a new job schedule"""

    job_type: str = Field(..., description="Type of job to schedule")
    cron_schedule: str = Field(
        ..., description="Cron expression (e.g., '0 */2 * * *' for every 2 hours)"
    )
    description: Optional[str] = Field(None, description="Schedule description")
    job_params: Optional[Dict[str, Any]] = Field(
        default_factory=lambda: {}, description="Job parameters"
    )
    timezone: str = Field(default="UTC", description="Timezone for schedule")

    class Config:
        schema_extra = {
            "example": {
                "job_type": "auto_matching",
                "cron_schedule": "0 */2 * * *",
                "description": "Auto-match invoices every 2 hours",
                "job_params": {"batch_size": 100, "vendor_filter": "all"},
                "timezone": "Asia/Ho_Chi_Minh",
            }
        }


class UpdateScheduleRequest(BaseModel):
    """Request to update a job schedule"""

    cron_schedule: Optional[str] = Field(None, description="New cron expression")
    description: Optional[str] = Field(None, description="New description")
    job_params: Optional[Dict[str, Any]] = Field(None, description="New job parameters")
    timezone: Optional[str] = Field(None, description="New timezone")
    is_active: Optional[str] = Field(None, description="Active status (Y/N)")

    class Config:
        schema_extra = {
            "example": {
                "cron_schedule": "0 */4 * * *",
                "description": "Updated: Run every 4 hours",
                "job_params": {"batch_size": 200},
            }
        }


class UpdateParamsRequest(BaseModel):
    """Request to update job parameters"""

    job_params: Dict[str, Any] = Field(..., description="New job parameters")

    class Config:
        schema_extra = {
            "example": {"job_params": {"batch_size": 150, "enable_notifications": True}}
        }


class BulkUpdateParamsRequest(BaseModel):
    """Request to bulk update job parameters"""

    schedule_ids: List[str] = Field(..., description="List of schedule IDs")
    job_params: Dict[str, Any] = Field(..., description="Parameters to update")

    class Config:
        schema_extra = {
            "example": {
                "schedule_ids": [
                    "123e4567-e89b-12d3-a456-426614174000",
                    "123e4567-e89b-12d3-a456-426614174001",
                ],
                "job_params": {"enable_notifications": False},
            }
        }


class ScheduleResponse(BaseModel):
    """Standard schedule response"""

    success: bool
    message: str
    data: Optional[Dict[str, Any]] = None


# Dependencies
def get_schedule_service(db: Session = Depends(get_database)) -> JobScheduleService:
    """Get job schedule service instance"""
    return JobScheduleService(db)


# CRUD Endpoints
@router.post("", response_model=ScheduleResponse, status_code=status.HTTP_201_CREATED)
async def create_schedule(
    request: CreateScheduleRequest,
    schedule_service: JobScheduleService = Depends(get_schedule_service),
    current_user: Optional[Dict[str, Any]] = Depends(get_current_user),
):
    """
    Create a new job schedule

    Creates a new scheduled job with the specified cron expression and parameters.
    The schedule is created in active state by default.
    """
    try:
        # Validate job type
        if request.job_type not in JobType.list_values():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid job type. Valid types: {JobType.list_values()}",
            )

        user_id = current_user.get("user_id") if current_user else None

        schedule = schedule_service.create_schedule(
            job_type=request.job_type,
            cron_schedule=request.cron_schedule,
            description=request.description,
            job_params=request.job_params,
            timezone=request.timezone,
            created_by=user_id,
        )

        logger.info(
            f"Schedule created: {schedule.id} by user {user_id}",
            extra={"schedule_id": str(schedule.id), "job_type": request.job_type},
        )

        return ScheduleResponse(
            success=True,
            message="Schedule created successfully",
            data=schedule.model_dump(),
        )

    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        logger.error(f"Error creating schedule: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to create schedule",
        )


@router.get("", response_model=ScheduleResponse)
async def list_schedules(
    skip: int = Query(0, ge=0, description="Offset for pagination"),
    limit: int = Query(100, ge=1, le=1000, description="Limit for pagination"),
    job_type: Optional[str] = Query(None, description="Filter by job type"),
    is_active: Optional[str] = Query(None, description="Filter by active status (Y/N)"),
    schedule_service: JobScheduleService = Depends(get_schedule_service),
):
    """
    List all job schedules

    Returns a paginated list of job schedules with optional filters.
    """
    try:
        schedules, total = schedule_service.get_all_schedules(
            skip=skip, limit=limit, job_type=job_type, is_active=is_active
        )

        return ScheduleResponse(
            success=True,
            message=f"Retrieved {len(schedules)} schedules",
            data={
                "schedules": [s.model_dump() for s in schedules],
                "pagination": {
                    "total": total,
                    "skip": skip,
                    "limit": limit,
                    "returned": len(schedules),
                },
            },
        )

    except Exception as e:
        logger.error(f"Error listing schedules: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve schedules",
        )


@router.get("/active", response_model=ScheduleResponse)
async def list_active_schedules(
    schedule_service: JobScheduleService = Depends(get_schedule_service),
):
    """
    List all active schedules

    Returns all schedules that are currently active (is_active = 'Y').
    Used by Celery Beat to load dynamic schedules.
    """
    try:
        schedules = schedule_service.get_active_schedules()

        return ScheduleResponse(
            success=True,
            message=f"Retrieved {len(schedules)} active schedules",
            data={"schedules": [s.model_dump() for s in schedules]},
        )

    except Exception as e:
        logger.error(f"Error listing active schedules: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve active schedules",
        )


@router.get("/by-type/{job_type}", response_model=ScheduleResponse)
async def list_schedules_by_type(
    job_type: str,
    schedule_service: JobScheduleService = Depends(get_schedule_service),
):
    """
    List schedules by job type

    Returns all schedules for a specific job type.
    """
    try:
        if job_type not in JobType.list_values():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid job type. Valid types: {JobType.list_values()}",
            )

        schedules = schedule_service.get_schedules_by_type(job_type)

        return ScheduleResponse(
            success=True,
            message=f"Retrieved {len(schedules)} schedules for {job_type}",
            data={"schedules": [s.model_dump() for s in schedules]},
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error listing schedules by type: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve schedules",
        )


@router.get("/{schedule_id}", response_model=ScheduleResponse)
async def get_schedule(
    schedule_id: UUID,
    schedule_service: JobScheduleService = Depends(get_schedule_service),
):
    """
    Get schedule by ID

    Returns detailed information about a specific schedule.
    """
    try:
        schedule = schedule_service.get_schedule(schedule_id)

        if not schedule:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Schedule not found"
            )

        return ScheduleResponse(
            success=True,
            message="Schedule retrieved successfully",
            data=schedule.model_dump(),
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting schedule: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve schedule",
        )


@router.put("/{schedule_id}", response_model=ScheduleResponse)
async def update_schedule(
    schedule_id: UUID,
    request: UpdateScheduleRequest,
    schedule_service: JobScheduleService = Depends(get_schedule_service),
    current_user: Optional[Dict[str, Any]] = Depends(get_current_user),
):
    """
    Update a job schedule

    Updates schedule configuration including cron expression, parameters, and status.
    """
    try:
        schedule = schedule_service.update_schedule(
            schedule_id=schedule_id,
            cron_schedule=request.cron_schedule,
            description=request.description,
            job_params=request.job_params,
            timezone=request.timezone,
            is_active=request.is_active,
        )

        if not schedule:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Schedule not found"
            )

        user_id = current_user.get("user_id") if current_user else None
        logger.info(
            f"Schedule updated: {schedule_id} by user {user_id}",
            extra={"schedule_id": str(schedule_id)},
        )

        return ScheduleResponse(
            success=True,
            message="Schedule updated successfully",
            data=schedule.model_dump(),
        )

    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error updating schedule: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to update schedule",
        )


@router.delete("/{schedule_id}", response_model=ScheduleResponse)
async def delete_schedule(
    schedule_id: UUID,
    schedule_service: JobScheduleService = Depends(get_schedule_service),
    current_user: Optional[Dict[str, Any]] = Depends(get_current_user),
):
    """
    Delete a job schedule

    Permanently removes a schedule. Use deactivate endpoint to temporarily disable.
    """
    try:
        success = schedule_service.delete_schedule(schedule_id)

        if not success:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Schedule not found"
            )

        user_id = current_user.get("user_id") if current_user else None
        logger.info(
            f"Schedule deleted: {schedule_id} by user {user_id}",
            extra={"schedule_id": str(schedule_id)},
        )

        return ScheduleResponse(
            success=True, message="Schedule deleted successfully", data=None
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error deleting schedule: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to delete schedule",
        )


# Status Management Endpoints


@router.post("/{schedule_id}/toggle", response_model=ScheduleResponse)
async def toggle_schedule_status(
    schedule_id: UUID,
    schedule_service: JobScheduleService = Depends(get_schedule_service),
    current_user: Optional[Dict[str, Any]] = Depends(get_current_user),
):
    """
    Toggle schedule active status

    Switches schedule between active (Y) and inactive (N) state.
    """
    try:
        schedule = schedule_service.toggle_schedule_status(schedule_id)

        if not schedule:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Schedule not found"
            )

        status_text = "activated" if schedule.is_active == "Y" else "deactivated"
        user_id = current_user.get("user_id") if current_user else None

        logger.info(
            f"Schedule {status_text}: {schedule_id} by user {user_id}",
            extra={"schedule_id": str(schedule_id), "status": schedule.is_active},
        )

        return ScheduleResponse(
            success=True,
            message=f"Schedule {status_text} successfully",
            data=schedule.model_dump(),
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error toggling schedule status: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to toggle schedule status",
        )


@router.post("/{schedule_id}/activate", response_model=ScheduleResponse)
async def activate_schedule(
    schedule_id: UUID,
    schedule_service: JobScheduleService = Depends(get_schedule_service),
    current_user: Optional[Dict[str, Any]] = Depends(get_current_user),
):
    """
    Activate a schedule

    Sets schedule to active state (is_active = 'Y').
    """
    try:
        schedule = schedule_service.activate_schedule(schedule_id)

        if not schedule:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Schedule not found"
            )

        return ScheduleResponse(
            success=True,
            message="Schedule activated successfully",
            data=schedule.model_dump(),
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error activating schedule: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to activate schedule",
        )


@router.post("/{schedule_id}/deactivate", response_model=ScheduleResponse)
async def deactivate_schedule(
    schedule_id: UUID,
    schedule_service: JobScheduleService = Depends(get_schedule_service),
    current_user: Optional[Dict[str, Any]] = Depends(get_current_user),
):
    """
    Deactivate a schedule

    Sets schedule to inactive state (is_active = 'N').
    """
    try:
        schedule = schedule_service.deactivate_schedule(schedule_id)

        if not schedule:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Schedule not found"
            )

        return ScheduleResponse(
            success=True,
            message="Schedule deactivated successfully",
            data=schedule.model_dump(),
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error deactivating schedule: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to deactivate schedule",
        )


# Parameter Management Endpoints


@router.patch("/{schedule_id}/params", response_model=ScheduleResponse)
async def update_schedule_params(
    schedule_id: UUID,
    request: UpdateParamsRequest,
    schedule_service: JobScheduleService = Depends(get_schedule_service),
    current_user: Optional[Dict[str, Any]] = Depends(get_current_user),
):
    """
    Update job parameters

    Updates or adds job parameters while preserving existing parameters.
    """
    try:
        schedule = schedule_service.update_job_parameters(
            schedule_id=schedule_id, new_params=request.job_params
        )

        if not schedule:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Schedule not found"
            )

        return ScheduleResponse(
            success=True,
            message="Parameters updated successfully",
            data=schedule.model_dump(),
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error updating schedule parameters: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to update parameters",
        )


@router.post("/bulk/update-params", response_model=ScheduleResponse)
async def bulk_update_params(
    request: BulkUpdateParamsRequest,
    schedule_service: JobScheduleService = Depends(get_schedule_service),
    current_user: Optional[Dict[str, Any]] = Depends(get_current_user),
):
    """
    Bulk update job parameters

    Updates parameters for multiple schedules at once.
    """
    try:
        schedule_ids = [UUID(sid) for sid in request.schedule_ids]
        count = schedule_service.bulk_update_job_parameters(
            schedule_ids=schedule_ids, new_params=request.job_params
        )

        return ScheduleResponse(
            success=True,
            message=f"Updated parameters for {count} schedules",
            data={"updated_count": count, "requested_count": len(schedule_ids)},
        )

    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=f"Invalid UUID: {str(e)}"
        )
    except Exception as e:
        logger.error(f"Error bulk updating parameters: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to bulk update parameters",
        )


# Statistics and Monitoring Endpoints


@router.get("/stats/summary", response_model=ScheduleResponse)
async def get_schedule_statistics(
    schedule_service: JobScheduleService = Depends(get_schedule_service),
):
    """
    Get schedule statistics

    Returns aggregate statistics about all schedules in the system.
    """
    try:
        stats = schedule_service.get_schedule_statistics()

        return ScheduleResponse(
            success=True, message="Statistics retrieved successfully", data=stats
        )

    except Exception as e:
        logger.error(f"Error getting schedule statistics: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve statistics",
        )


@router.get("/monitoring/next-job", response_model=ScheduleResponse)
async def get_next_scheduled_job(
    schedule_service: JobScheduleService = Depends(get_schedule_service),
):
    """
    Get next scheduled job

    Returns the schedule that will execute next based on next_run_at.
    """
    try:
        schedule = schedule_service.get_next_scheduled_job()

        if not schedule:
            return ScheduleResponse(
                success=True, message="No scheduled jobs found", data=None
            )

        return ScheduleResponse(
            success=True,
            message="Next scheduled job retrieved",
            data=schedule.model_dump(),
        )

    except Exception as e:
        logger.error(f"Error getting next scheduled job: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve next scheduled job",
        )


@router.get("/monitoring/overdue", response_model=ScheduleResponse)
async def get_overdue_schedules(
    schedule_service: JobScheduleService = Depends(get_schedule_service),
):
    """
    Get overdue schedules

    Returns schedules that have missed their execution time.
    """
    try:
        schedules = schedule_service.get_overdue_schedules()

        return ScheduleResponse(
            success=True,
            message=f"Found {len(schedules)} overdue schedules",
            data={"overdue_schedules": [s.model_dump() for s in schedules]},
        )

    except Exception as e:
        logger.error(f"Error getting overdue schedules: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve overdue schedules",
        )


# Health Check


@router.get("/health", response_model=ScheduleResponse)
async def health_check(
    schedule_service: JobScheduleService = Depends(get_schedule_service),
):
    """
    Health check endpoint

    Verifies the schedule service is operational.
    """
    try:
        stats = schedule_service.get_schedule_statistics()

        return ScheduleResponse(
            success=True,
            message="Schedule service is healthy",
            data={"status": "healthy", "stats": stats},
        )

    except Exception as e:
        logger.error(f"Health check failed: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Schedule service is not healthy",
        )
