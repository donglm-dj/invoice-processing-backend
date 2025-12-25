import uuid
from datetime import date, datetime, timezone
from typing import Any, Awaitable, Callable, Dict, Optional

from fastapi import APIRouter, BackgroundTasks, HTTPException

from app.core.config import settings
from app.core.logger import get_logger
from app.domain.enums import JobExecutionType, JobType
from app.schemas.schema_ingestion_request import (
    schemaIngestionGoodsReceiptsRequest,
    schemaIngestionPurchaseOrdersRequest,
)
from app.services.inbound.service_ingestion import IngestionService
from app.utils.helpers import build_pipeline_config

logger = get_logger(__name__)
router = APIRouter(prefix="/ingestion", tags=["Data Ingestion"])

# Initialize service
ingestion_service = IngestionService()


# ------------------------------
# Helper functions
# ------------------------------
async def run_ingestion(
    service_method: Callable[[Dict[str, Any]], Awaitable[Dict[str, Any]]],
    entity_name: str,
    pipeline_config: Dict[str, Any],
    run_in_background: bool = True,
    background_tasks: BackgroundTasks | None = None,
) -> Dict[str, Any]:
    """
    Run an ingestion job (online or background)

    Args:
        service_method: Service method to execute (e.g., execute_po_ingestion)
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
            "message": f"{entity_name} ingestion started in background",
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
        "message": f"{entity_name} ingestion completed",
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
# PURCHASE ORDER (PO) INGESTION ENDPOINTS
# =============================================================================


@router.post("/purchase-orders")
async def sync_purchase_orders(
    request: schemaIngestionPurchaseOrdersRequest,
    background_tasks: BackgroundTasks,
):
    """
    Manually sync Purchase Orders from SAP

    Args:
        start_date: Start date for PO extraction (optional)
        end_date: End date for PO extraction (optional)
        company_code: SAP company code filter (optional)
        batch_size: Batch size for processing (default: 1000)
        run_in_background: Run in background (default: True)
    """
    try:
        # Validate inputs
        if (
            request.start_date
            and request.end_date
            and request.start_date > request.end_date
        ):
            raise HTTPException(
                status_code=400, detail="start_date cannot be greater than end_date"
            )

        # Generate unique job ID
        job_id = f"ingestion_po_{uuid.uuid4().hex[:8]}"

        # Prepare job parameters
        job_parameters = {
            "start_date": request.start_date.isoformat()
            if request.start_date
            else None,
            "end_date": request.end_date.isoformat() if request.end_date else None,
            "company_code": request.company_code,
            "batch_size": request.batch_size,
        }

        # Build pipeline config
        pipeline_config = build_pipeline_config(
            job_id=job_id,
            job_name="Purchase Order Ingestion",
            job_type=JobType.PIPELINE,
            execution_type=JobExecutionType.MANUAL,
            run_as_user=settings.USER_SERVICE_INGESTION,
            job_parameters=job_parameters,
        )

        return await run_ingestion(
            service_method=ingestion_service.execute_po_ingestion,
            entity_name="Purchase Orders",
            pipeline_config=pipeline_config,
            run_in_background=request.run_in_background,
            background_tasks=background_tasks,
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error starting PO ingestion: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=500, detail=f"Failed to start PO ingestion: {str(e)}"
        )


# =============================================================================
# GOODS RECEIPT (GR) INGESTION ENDPOINTS
# =============================================================================


@router.post("/goods-receipts")
async def sync_goods_receipts(
    request: schemaIngestionGoodsReceiptsRequest,
    background_tasks: BackgroundTasks,
):
    """
    Manually sync Goods Receipts from SAP

    Args:
        start_date: Start date for GR extraction (optional)
        end_date: End date for GR extraction (optional)
        company_code: SAP company code filter (optional)
        purchase_order: Filter by purchase order (optional)
        material_doc: Filter by material document (optional)
        batch_size: Batch size for processing (default: 1000)
        run_in_background: Run in background (default: True)
    """
    try:
        # Validate inputs
        if (
            request.start_date
            and request.end_date
            and request.start_date > request.end_date
        ):
            raise HTTPException(
                status_code=400, detail="start_date cannot be greater than end_date"
            )

        # Generate unique job ID
        job_id = f"ingestion_gr_{uuid.uuid4().hex[:8]}"

        # Prepare job parameters
        job_parameters = {
            "start_date": request.start_date.isoformat()
            if request.start_date
            else None,
            "end_date": request.end_date.isoformat() if request.end_date else None,
            "company_code": request.company_code,
            "purchase_order": request.purchase_order,
            "material_doc": request.material_doc,
            "batch_size": request.batch_size,
        }

        # Build pipeline config
        pipeline_config = build_pipeline_config(
            job_id=job_id,
            job_name="Goods Receipt Ingestion",
            job_type=JobType.PIPELINE,
            execution_type=JobExecutionType.MANUAL,
            run_as_user=settings.USER_SERVICE_INGESTION,
            job_parameters=job_parameters,
        )

        return await run_ingestion(
            service_method=ingestion_service.execute_gr_ingestion,
            entity_name="Goods Receipts",
            pipeline_config=pipeline_config,
            run_in_background=request.run_in_background,
            background_tasks=background_tasks,
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error starting GR ingestion: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=500, detail=f"Failed to start GR ingestion: {str(e)}"
        )


# =============================================================================
# VENDOR (DIM_VENDOR) INGESTION ENDPOINTS
# =============================================================================


@router.post("/vendor")
async def sync_vendors(
    background_tasks: BackgroundTasks,
    last_change_date: Optional[date] = None,
    batch_size: int = 1000,
    run_in_background: bool = True,
):
    """
    Manually sync Vendors (master data) from SAP

    Args:
        last_change_date: Filter vendors changed after this date (optional)
        batch_size: Batch size for processing (default: 1000)
        run_in_background: Run in background (default: True)
    """
    try:
        # Generate unique job ID
        job_id = f"ingestion_vendor_{uuid.uuid4().hex[:8]}"

        # Prepare job parameters
        job_parameters = {
            "last_change_date": last_change_date.isoformat()
            if last_change_date
            else None,
            "batch_size": batch_size,
        }

        # Build pipeline config
        pipeline_config = build_pipeline_config(
            job_id=job_id,
            job_name="Vendor Ingestion",
            job_type=JobType.PIPELINE,
            execution_type=JobExecutionType.MANUAL,
            run_as_user=settings.USER_SERVICE_INGESTION,
            job_parameters=job_parameters,
        )

        return await run_ingestion(
            service_method=ingestion_service.execute_vendor_ingestion,
            entity_name="Vendors",
            pipeline_config=pipeline_config,
            run_in_background=run_in_background,
            background_tasks=background_tasks,
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error starting Vendor ingestion: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=500, detail=f"Failed to start Vendor ingestion: {str(e)}"
        )


# =============================================================================
# MATERIAL (DIM_MATERIAL) INGESTION ENDPOINTS
# =============================================================================


@router.post("/material")
async def sync_materials(
    background_tasks: BackgroundTasks,
    created_date: Optional[date] = None,
    updated_date: Optional[date] = None,
    material_type: Optional[str] = None,
    material_group: Optional[str] = None,
    material_code: Optional[str] = None,
    batch_size: int = 1000,
    run_in_background: bool = True,
):
    """
    Manually sync Materials (master data) from SAP

    Args:
        created_date: Filter materials created after this date (optional)
        updated_date: Filter materials updated after this date (optional)
        material_type: Filter by material type (optional)
        material_group: Filter by material group (optional)
        material_code: Filter by specific material code (optional)
        batch_size: Batch size for processing (default: 1000)
        run_in_background: Run in background (default: True)
    """
    try:
        # Generate unique job ID
        job_id = f"ingestion_material_{uuid.uuid4().hex[:8]}"

        # Prepare job parameters
        job_parameters = {
            "created_date": created_date.isoformat() if created_date else None,
            "updated_date": updated_date.isoformat() if updated_date else None,
            "material_type": material_type,
            "material_group": material_group,
            "material_code": material_code,
            "batch_size": batch_size,
        }

        # Build pipeline config
        pipeline_config = build_pipeline_config(
            job_id=job_id,
            job_name="Material Ingestion",
            job_type=JobType.PIPELINE,
            execution_type=JobExecutionType.MANUAL,
            run_as_user=settings.USER_SERVICE_INGESTION,
            job_parameters=job_parameters,
        )

        return await run_ingestion(
            service_method=ingestion_service.execute_material_ingestion,
            entity_name="Materials",
            pipeline_config=pipeline_config,
            run_in_background=run_in_background,
            background_tasks=background_tasks,
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error starting Material ingestion: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=500, detail=f"Failed to start Material ingestion: {str(e)}"
        )
