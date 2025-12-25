# app/api/v1/endpoints/jobs.py
from typing import Any, Dict, List

from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import get_current_job_manager
from app.core.logger import get_logger
from app.scheduler.job_manager import JobManager

router = APIRouter(prefix="/jobs-monitor", tags=["Jobs Monitor"])
logger = get_logger(__name__)


@router.get("/jobs")
async def list_jobs(job_manager: JobManager = Depends(get_current_job_manager)):
    """List all scheduled jobs"""
    try:
        jobs = job_manager.get_jobs()
        return {"jobs": jobs, "total": len(jobs)}
    except Exception as e:
        logger.error(f"Error listing jobs: {str(e)}")
        raise HTTPException(status_code=500, detail="Failed to retrieve jobs")


@router.get("/jobs/{job_id}")
async def get_job_status(
    job_id: str, job_manager: JobManager = Depends(get_current_job_manager)
):
    """Get status of a specific job"""
    try:
        job_status = job_manager.get_job_status(job_id)
        if not job_status:
            raise HTTPException(status_code=404, detail=f"Job {job_id} not found")
        return job_status
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting job status for {job_id}: {str(e)}")
        raise HTTPException(status_code=500, detail="Failed to get job status")


@router.post("/jobs/{job_id}/run")
async def run_job_now(
    job_id: str, job_manager: JobManager = Depends(get_current_job_manager)
):
    """Run a job immediately"""
    try:
        success = await job_manager.run_job_now(job_id)
        if not success:
            raise HTTPException(
                status_code=404,
                detail=f"Job {job_id} not found or could not be scheduled",
            )
        return {
            "message": f"Job {job_id} scheduled to run immediately",
            "job_id": job_id,
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error running job {job_id}: {str(e)}")
        raise HTTPException(status_code=500, detail="Failed to run job")


@router.post("/jobs/{job_id}/pause")
async def pause_job(
    job_id: str, job_manager: JobManager = Depends(get_current_job_manager)
):
    """Pause a scheduled job"""
    try:
        success = job_manager.pause_job(job_id)
        if not success:
            raise HTTPException(
                status_code=404, detail=f"Job {job_id} not found or could not be paused"
            )
        return {"message": f"Job {job_id} paused successfully", "job_id": job_id}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error pausing job {job_id}: {str(e)}")
        raise HTTPException(status_code=500, detail="Failed to pause job")


@router.post("/jobs/{job_id}/resume")
async def resume_job(
    job_id: str, job_manager: JobManager = Depends(get_current_job_manager)
):
    """Resume a paused job"""
    try:
        success = job_manager.resume_job(job_id)
        if not success:
            raise HTTPException(
                status_code=404,
                detail=f"Job {job_id} not found or could not be resumed",
            )
        return {"message": f"Job {job_id} resumed successfully", "job_id": job_id}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error resuming job {job_id}: {str(e)}")
        raise HTTPException(status_code=500, detail="Failed to resume job")


@router.delete("/jobs/{job_id}")
async def remove_job(
    job_id: str, job_manager: JobManager = Depends(get_current_job_manager)
):
    """Remove a scheduled job"""
    try:
        success = job_manager.remove_job(job_id)
        if not success:
            raise HTTPException(
                status_code=404,
                detail=f"Job {job_id} not found or could not be removed",
            )
        return {"message": f"Job {job_id} removed successfully", "job_id": job_id}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error removing job {job_id}: {str(e)}")
        raise HTTPException(status_code=500, detail="Failed to remove job")


@router.get("/scheduler/stats")
async def get_scheduler_stats(
    job_manager: JobManager = Depends(get_current_job_manager),
) -> Dict[str, Any]:
    """Get scheduler statistics + detailed job info"""
    try:
        jobs: List[Dict[str, Any]] = job_manager.get_jobs()

        job_details: List[Dict[str, Any]] = []
        stats: Dict[str, Any] = {
            "total_jobs": len(jobs),
            "running_jobs": sum(1 for job in jobs if job.get("next_run_time")),
            "scheduler_running": job_manager.is_running(),
            "job_types": {},
            "jobs": job_details,
        }

        for job in jobs:
            func_name = job.get("func") or "unknown"
            stats["job_types"][func_name] = stats["job_types"].get(func_name, 0) + 1

            job_details.append(
                {
                    "id": job.get("id"),
                    "name": job.get("name"),
                    "func": func_name,
                    "trigger": str(job.get("trigger")),
                    "next_run_time": str(job.get("next_run_time"))
                    if job.get("next_run_time")
                    else None,
                }
            )
        return stats

    except Exception as e:
        logger.error(f"Error getting scheduler stats: {str(e)}")
        raise HTTPException(
            status_code=500, detail="Failed to get scheduler statistics"
        )
