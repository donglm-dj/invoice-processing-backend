from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.database.models.audit.pipeline_log import DataQualityLog, PipelineLog

router = APIRouter(prefix="/pipeline-logs", tags=["Pipeline Logs"])


# =========================================================
# Helpers
# =========================================================
def safe_isoformat(value: Any) -> str | None:
    """Convert datetime to isoformat safely (ignore Column objects)."""
    if isinstance(value, datetime):
        return value.isoformat()
    return None


# =========================================================
# APIs Endpoint
# =========================================================
@router.get("/executions")
def get_pipeline_execution_logs(db: Session = Depends(get_db)):
    logs = db.query(PipelineLog).all()
    return [
        {            
            "execution_id": getattr(log, "execution_id", None),
            "execution_type": getattr(log, "execution_type", None),
            "job_id": getattr(log, "job_id", None),
            "job_type": getattr(log, "job_type", None),
            "pipeline_name": getattr(log, "pipeline_name", None),
            "status": getattr(log, "status", None),
            "start_time": safe_isoformat(getattr(log, "start_time", None)),
            "end_time": safe_isoformat(getattr(log, "end_time", None)),
            "created_at": safe_isoformat(getattr(log, "created_at", None)),
            "error_details": getattr(log, "error_details", None),
        }
        for log in logs
    ]


@router.get("/executions/{execution_id}")
def get_pipeline_execution_log(execution_id: str, db: Session = Depends(get_db)):
    log = db.query(PipelineLog).filter(PipelineLog.execution_id == execution_id).first()
    if not log:
        raise HTTPException(status_code=404, detail="Execution log not found")

    return {        
        "execution_id": getattr(log, "execution_id", None),
        "execution_type": getattr(log, "execution_type", None),
        "job_id": getattr(log, "job_id", None),
        "job_type": getattr(log, "job_type", None),
        "pipeline_name": getattr(log, "pipeline_name", None),
        "status": getattr(log, "status", None),
        "start_time": safe_isoformat(getattr(log, "start_time", None)),
        "end_time": safe_isoformat(getattr(log, "end_time", None)),
        "created_at": safe_isoformat(getattr(log, "created_at", None)),
        "error_details": getattr(log, "error_details", None),
    }


@router.get("/data-quality")
def get_data_quality_logs(db: Session = Depends(get_db)):
    logs = db.query(DataQualityLog).all()
    return [
        {
            "id": log.id,
            "pipeline_execution_id": getattr(log, "pipeline_execution_id", None),
            "check_name": getattr(log, "check_name", None),
            "status": getattr(log, "status", None),
            "details": getattr(log, "details", None),
            "created_at": safe_isoformat(getattr(log, "created_at", None)),
        }
        for log in logs
    ]


@router.delete("/cleanup")
def cleanup_old_logs(days_to_keep: int = 30, db: Session = Depends(get_db)):
    cutoff_date = datetime.now(timezone.utc) - timedelta(days=days_to_keep)

    # Xóa data quality logs trước (do FK constraint)
    dq_deleted = (
        db.query(DataQualityLog)
        .filter(DataQualityLog.created_at < cutoff_date)
        .delete(synchronize_session=False)
    )

    # Xóa pipeline logs
    pl_deleted = (
        db.query(PipelineLog)
        .filter(PipelineLog.created_at < cutoff_date)
        .delete(synchronize_session=False)
    )

    db.commit()

    return {
        "deleted_data_quality_logs": dq_deleted,
        "deleted_pipeline_logs": pl_deleted,
    }
