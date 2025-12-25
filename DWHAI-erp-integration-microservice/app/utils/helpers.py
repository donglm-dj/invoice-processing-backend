"""
Helper Functions Module

Common utility functions for the invoice processing service
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict

from app.domain.enums import JobExecutionType, JobType


def json_encoder(obj):
    if isinstance(obj, uuid.UUID):
        return str(obj)
    if isinstance(obj, (date, datetime)):
        return obj.isoformat()
    if isinstance(obj, Decimal):
        return float(obj)
    raise TypeError(f"Type {obj.__class__.__name__} not serializable")


def build_pipeline_config(
    job_id: str,
    job_name: str,
    job_type: JobType,
    execution_type: JobExecutionType,
    run_as_user: str,
    job_parameters: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Build standardized pipeline configuration structure

    Args:
        job_id: Unique job identifier
        job_name: Human-readable job name
        job_type: Type of job (PIPELINE, EXTRACT, etc.)
        execution_type: Execution type (MANUAL, SCHEDULED, etc.)
        job_parameters: Job-specific parameters

    Returns:
        Standardized pipeline configuration dict
    """
    return {
        "job_info": {
            "job_id": job_id,
            "job_name": job_name,
            "job_type": job_type.value,
            "execution_type": execution_type.value,
            "run_as_user": run_as_user,
        },
        "job_parameters": job_parameters,
        "execution_id": str(uuid.uuid4()),
    }
