import uuid
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Dict, Optional

from fastapi import APIRouter, BackgroundTasks, HTTPException

from app.core.config import settings
from app.core.logger import get_logger
from app.domain.enums import JobExecutionType, JobType
from app.services.inbound.service_transform import TransformService
from app.utils.helpers import build_pipeline_config

logger = get_logger(__name__)
router = APIRouter(prefix="/transform", tags=["Data Transform"])

# Initialize service
transform_service = TransformService()


# ------------------------------
# Helper functions
# ------------------------------
async def run_transform(
    service_method: Callable[[Dict[str, Any]], Awaitable[Dict[str, Any]]],
    entity_name: str,
    pipeline_config: Dict[str, Any],
    run_in_background: bool = True,
    background_tasks: BackgroundTasks | None = None,
) -> Dict[str, Any]:
    """
    Run a transform job (online or background)

    Args:
        service_method: Service method to execute (e.g., execute_po_transform)
        entity_name: Entity name (e.g., "Purchase Orders")
        pipeline_config: Pipeline configuration with job_info, job_parameters, execution_id
        run_in_background: If True, run in background; False for sync execution
        background_tasks: FastAPI BackgroundTasks injector

    Returns:
        Dict containing job execution result
    """
    job_id = pipeline_config["job_info"]["job_id"]
    execution_id = pipeline_config["execution_id"]

    if run_in_background and background_tasks is not None:
        background_tasks.add_task(service_method, pipeline_config)
        return {
            "message": f"{entity_name} transform started in background",
            "job_id": job_id,
            "execution_id": execution_id,
            "status": "running",
            "started_at": datetime.now(timezone.utc).isoformat(),
        }

    # Fallback: run synchronously
    start_time = datetime.now(timezone.utc)
    result = await service_method(pipeline_config)
    end_time = datetime.now(timezone.utc)

    return {
        "message": f"{entity_name} transform completed",
        "job_id": job_id,
        "execution_id": execution_id,
        "status": result.get("status"),
        "stats": result.get("stats"),
        "error": result.get("error"),
        "started_at": start_time.isoformat(),
        "completed_at": end_time.isoformat(),
        "duration_seconds": (end_time - start_time).total_seconds(),
    }


# =============================================================================
# PURCHASE ORDER (PO) TRANSFORM ENDPOINTS
# =============================================================================


@router.post("/purchase-orders")
async def transform_purchase_orders(
    background_tasks: BackgroundTasks,
    batch_id: Optional[str] = None,
    limit: int = 1000,
    merge_strategy: str = "overwrite",
    run_in_background: bool = True,
):
    """
    Transform Purchase Orders from Staging to Main tables

    Args:
        batch_id: Process specific batch_id or all unprocessed (optional)
        limit: Maximum number of records to process (default: 1000)
        merge_strategy: Strategy for merging data - 'overwrite' or 'merge' (default: 'overwrite')
        run_in_background: Run in background (default: True)
    """
    try:
        # Generate unique transform job ID
        job_id = f"transform_po_{uuid.uuid4().hex[:8]}"

        # Prepare job parameters
        job_parameters = {
            "batch_id": batch_id,
            "limit": limit,
            "merge_strategy": merge_strategy,
        }

        # Build pipeline config
        pipeline_config = build_pipeline_config(
            job_id=job_id,
            job_name="Purchase Order Transform",
            job_type=JobType.PIPELINE,
            execution_type=JobExecutionType.MANUAL,
            run_as_user=settings.USER_SERVICE_TRANSFORM,
            job_parameters=job_parameters,
        )

        return await run_transform(
            service_method=transform_service.execute_po_transform,
            entity_name="Purchase Orders",
            pipeline_config=pipeline_config,
            run_in_background=run_in_background,
            background_tasks=background_tasks,
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error starting PO transform: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=500, detail=f"Failed to start PO transform: {str(e)}"
        )


@router.get("/purchase-orders/staging-status")
async def get_po_staging_status():
    """Get status of PO data in staging tables"""
    try:
        result = transform_service.get_po_staging_status()
        return result

    except Exception as e:
        logger.error(f"Error getting PO staging status: {str(e)}")
        raise HTTPException(
            status_code=500, detail=f"Failed to get PO staging status: {str(e)}"
        )


@router.get("/purchase-orders/available-batches")
async def get_po_available_batches():
    """Get list of PO batch IDs available for transformation"""
    try:
        result = transform_service.get_po_available_batches()
        return result

    except Exception as e:
        logger.error(f"Error getting available PO batches: {str(e)}")
        raise HTTPException(
            status_code=500, detail=f"Failed to get available PO batches: {str(e)}"
        )


@router.delete("/purchase-orders/cleanup-failed")
async def cleanup_failed_po_transforms():
    """Cleanup failed PO transform attempts (reset processed flags)"""
    try:
        result = transform_service.cleanup_failed_po_transforms()
        return result

    except Exception as e:
        logger.error(f"Error cleaning up failed PO transforms: {str(e)}")
        raise HTTPException(
            status_code=500, detail=f"Failed to cleanup failed PO transforms: {str(e)}"
        )


# =============================================================================
# GOODS RECEIPT (GR) TRANSFORM ENDPOINTS
# =============================================================================


@router.post("/goods-receipts")
async def transform_goods_receipts(
    background_tasks: BackgroundTasks,
    batch_id: Optional[str] = None,
    limit: int = 1000,
    material_doc: Optional[str] = None,
    purchase_order: Optional[str] = None,
    merge_strategy: str = "overwrite",
    run_in_background: bool = True,
):
    """
    Transform Goods Receipts from Staging to Main tables

    Args:
        batch_id: Process specific batch_id or all unprocessed (optional)
        limit: Maximum number of records to process (default: 1000)
        material_doc: Filter by material document (optional)
        purchase_order: Filter by purchase order (optional)
        merge_strategy: Strategy for merging data - 'overwrite' or 'merge' (default: 'overwrite')
        run_in_background: Run in background (default: True)
    """
    try:
        # Generate unique transform job ID
        job_id = f"transform_gr_{uuid.uuid4().hex[:8]}"

        # Prepare job parameters
        job_parameters = {
            "batch_id": batch_id,
            "limit": limit,
            "material_doc": material_doc,
            "purchase_order": purchase_order,
            "merge_strategy": merge_strategy,
        }

        # Build pipeline config
        pipeline_config = build_pipeline_config(
            job_id=job_id,
            job_name="Goods Receipt Transform",
            job_type=JobType.PIPELINE,
            execution_type=JobExecutionType.MANUAL,
            run_as_user=settings.USER_SERVICE_TRANSFORM,
            job_parameters=job_parameters,
        )

        return await run_transform(
            service_method=transform_service.execute_gr_transform,
            entity_name="Goods Receipts",
            pipeline_config=pipeline_config,
            run_in_background=run_in_background,
            background_tasks=background_tasks,
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error starting GR transform: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=500, detail=f"Failed to start GR transform: {str(e)}"
        )


@router.get("/goods-receipts/staging-status")
async def get_gr_staging_status():
    """Get status of GR data in staging tables"""
    try:
        result = transform_service.get_gr_staging_status()
        return result

    except Exception as e:
        logger.error(f"Error getting GR staging status: {str(e)}")
        raise HTTPException(
            status_code=500, detail=f"Failed to get GR staging status: {str(e)}"
        )


@router.get("/goods-receipts/available-batches")
async def get_gr_available_batches():
    """Get list of GR batch IDs available for transformation"""
    try:
        result = transform_service.get_gr_available_batches()
        return result

    except Exception as e:
        logger.error(f"Error getting available GR batches: {str(e)}")
        raise HTTPException(
            status_code=500, detail=f"Failed to get available GR batches: {str(e)}"
        )


@router.delete("/goods-receipts/cleanup-failed")
async def cleanup_failed_gr_transforms():
    """Cleanup failed GR transform attempts (reset processed flags)"""
    try:
        result = transform_service.cleanup_failed_gr_transforms()
        return result

    except Exception as e:
        logger.error(f"Error cleaning up failed GR transforms: {str(e)}")
        raise HTTPException(
            status_code=500, detail=f"Failed to cleanup failed GR transforms: {str(e)}"
        )


# =============================================================================
# VENDOR (DIM_VENDOR) TRANSFORM ENDPOINTS
# =============================================================================


@router.post("/vendor")
async def transform_vendors(
    background_tasks: BackgroundTasks,
    batch_id: Optional[str] = None,
    limit: int = 1000,
    run_in_background: bool = True,
):
    """
    Transform Vendors from Staging to Main tables

    Args:
        batch_id: Process specific batch_id or all unprocessed (optional)
        limit: Maximum number of records to process (default: 1000)
        run_in_background: Run in background (default: True)
    """
    try:
        # Generate unique transform job ID
        job_id = f"transform_vendor_{uuid.uuid4().hex[:8]}"

        # Prepare job parameters
        job_parameters = {
            "batch_id": batch_id,
            "limit": limit,
        }

        # Build pipeline config
        pipeline_config = build_pipeline_config(
            job_id=job_id,
            job_name="Vendor Transform",
            job_type=JobType.PIPELINE,
            execution_type=JobExecutionType.MANUAL,
            run_as_user=settings.USER_SERVICE_TRANSFORM,
            job_parameters=job_parameters,
        )

        return await run_transform(
            service_method=transform_service.execute_vendor_transform,
            entity_name="Vendors",
            pipeline_config=pipeline_config,
            run_in_background=run_in_background,
            background_tasks=background_tasks,
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error starting Vendor transform: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=500, detail=f"Failed to start Vendor transform: {str(e)}"
        )


# =============================================================================
# MATERIAL (DIM_MATERIAL) TRANSFORM ENDPOINTS
# =============================================================================


@router.post("/material")
async def transform_materials(
    background_tasks: BackgroundTasks,
    batch_id: Optional[str] = None,
    limit: int = 1000,
    run_in_background: bool = True,
):
    """
    Transform Materials from Staging to Main tables

    Args:
        batch_id: Process specific batch_id or all unprocessed (optional)
        limit: Maximum number of records to process (default: 1000)
        run_in_background: Run in background (default: True)
    """
    try:
        # Generate unique transform job ID
        job_id = f"transform_material_{uuid.uuid4().hex[:8]}"

        # Prepare job parameters
        job_parameters = {
            "batch_id": batch_id,
            "limit": limit,
        }

        # Build pipeline config
        pipeline_config = build_pipeline_config(
            job_id=job_id,
            job_name="Material Transform",
            job_type=JobType.PIPELINE,
            execution_type=JobExecutionType.MANUAL,
            run_as_user=settings.USER_SERVICE_TRANSFORM,
            job_parameters=job_parameters,
        )

        return await run_transform(
            service_method=transform_service.execute_material_transform,
            entity_name="Materials",
            pipeline_config=pipeline_config,
            run_in_background=run_in_background,
            background_tasks=background_tasks,
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error starting Material transform: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=500, detail=f"Failed to start Material transform: {str(e)}"
        )


# =============================================================================
# GENERAL TRANSFORM MONITORING ENDPOINTS
# =============================================================================


@router.get("/status")
async def get_transform_system_status():
    """Get overall transform system status"""
    try:
        result = transform_service.get_transform_system_status()
        return result

    except Exception as e:
        logger.error(f"Error getting transform system status: {str(e)}")
        raise HTTPException(
            status_code=500, detail=f"Failed to get transform system status: {str(e)}"
        )


@router.get("/metrics")
async def get_transform_metrics():
    """Get transform performance metrics"""
    try:
        result = transform_service.get_transform_metrics()
        return result

    except Exception as e:
        logger.error(f"Error getting transform metrics: {str(e)}")
        raise HTTPException(
            status_code=500, detail=f"Failed to get transform metrics: {str(e)}"
        )
