# app/api/v1/endpoints/integration/posting_invoice.py

from datetime import date, datetime, timezone
from typing import Any, Awaitable, Callable, Dict
from uuid import UUID

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    Path,
    Query,
)
from pydantic import BaseModel

from app.core.logger import get_logger
from app.schemas.main.schema_post_queue import (
    PostingStatistics,
)
from app.schemas.sap.schema_sap_invoice_posting import (
    SchemaBatchInvoicePostingRequest,
    SchemaInvoicePostingConfig,
    SchemaPostingMetrics,
)
from app.services.outbound.service_posting_queue import PostingQueueService

router = APIRouter(prefix="/posting", tags=["Invoice Posting"])
logger = get_logger("API.Posting")


# Request/Response Models
class ManualPostingRequest(BaseModel):
    invoice_ids: list[UUID]
    priority: int = 5
    sap_client: str = "120"


class RetryPostingRequest(BaseModel):
    max_items: int = 50
    hours_threshold: int = 1


class QueueStatusUpdateRequest(BaseModel):
    status: str
    sap_document_number: str | None = None
    error_message: str | None = None
    updated_by: str = "api"


class CleanupRequest(BaseModel):
    days_old: int = 30
    dry_run: bool = True


# Dependencies
async def get_posting_service() -> PostingQueueService:
    return PostingQueueService()


# ------------------------------
# Helper Function for Sync/Async Posting
# ------------------------------
async def run_posting_operation(
    service_method: Callable[..., Awaitable[Any]],
    operation_name: str,
    run_in_background: bool,
    background_tasks: BackgroundTasks | None,
    method_kwargs: Dict[str, Any],
    immediate_response_data: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Wrapper for posting operations where service builds config internally

    Args:
        service_method: Service method to call
        operation_name: Human-readable operation name
        run_in_background: True = async background, False = sync online
        background_tasks: FastAPI BackgroundTasks instance
        method_kwargs: Keyword arguments to pass to service method
        immediate_response_data: Additional data for immediate response (background mode)

    Returns:
        Dict with operation result
    """
    if run_in_background and background_tasks is not None:
        # Background mode - return immediately
        background_tasks.add_task(service_method, **method_kwargs)

        response = {
            "status": "initiated",
            "message": f"{operation_name} started in background",
            "operation": operation_name,
            "started_at": datetime.now(timezone.utc).isoformat(),
        }
        response.update(immediate_response_data)
        return response

    # Sync mode - wait for completion
    start_time = datetime.now(timezone.utc)

    try:
        result = await service_method(**method_kwargs)
        end_time = datetime.now(timezone.utc)

        # Handle different result types
        if hasattr(result, "model_dump"):  # Pydantic model
            result_dict = result.model_dump()
            result_status = "completed"
        elif isinstance(result, dict):
            result_dict = result
            result_status = result.get("status", "completed")
        else:
            result_dict = {"data": str(result)}
            result_status = "completed"

        return {
            "status": result_status,
            "message": f"{operation_name} completed",
            "operation": operation_name,
            "result": result_dict,
            "started_at": start_time.isoformat(),
            "completed_at": end_time.isoformat(),
            "duration_seconds": (end_time - start_time).total_seconds(),
        }

    except Exception as e:
        end_time = datetime.now(timezone.utc)
        logger.error(f"{operation_name} failed: {str(e)}", exc_info=True)

        return {
            "status": "failed",
            "message": f"{operation_name} failed",
            "operation": operation_name,
            "error": str(e),
            "started_at": start_time.isoformat(),
            "completed_at": end_time.isoformat(),
            "duration_seconds": (end_time - start_time).total_seconds(),
        }


# Posting Operations Endpoints


@router.post("/execute/batch")
async def execute_batch_posting(
    request: SchemaBatchInvoicePostingRequest,
    background_tasks: BackgroundTasks,
    run_in_background: bool = Query(
        True, description="True = async background processing, False = sync online"
    ),
    service: PostingQueueService = Depends(get_posting_service),
):
    """
    Execute batch posting for multiple invoices.

    Note: Service layer builds pipeline_config internally for this operation.
    """
    try:
        logger.info(
            f"Received batch posting request: batch_id={request.batch_id}, "
            f"invoices={len(request.invoices)}, background={run_in_background}"
        )

        return await run_posting_operation(
            service_method=service.process_batch_posting,
            operation_name="Batch Invoice Posting",
            run_in_background=run_in_background,
            background_tasks=background_tasks,
            method_kwargs={"request": request},
            immediate_response_data={
                "batch_id": request.batch_id,
                "total_invoices": len(request.invoices),
            },
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error in batch posting endpoint: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=500, detail=f"Failed to execute batch posting: {str(e)}"
        )


@router.post("/execute/single/{invoice_id}")
async def post_single_invoice(
    background_tasks: BackgroundTasks,
    invoice_id: UUID = Path(..., description="Invoice ID to post"),
    priority: int = Query(
        5, ge=1, le=10, description="Posting priority (1=lowest, 10=highest)"
    ),
    sap_client: str = Query("120", description="SAP client ID"),
    run_in_background: bool = Query(
        True, description="True = async background, False = sync online"
    ),
    service: PostingQueueService = Depends(get_posting_service),
):
    """
    Manually post a single invoice.

    Note: Service layer builds pipeline_config internally for this operation.
    """
    try:
        logger.info(
            f"Received single invoice posting request: invoice_id={invoice_id}, "
            f"priority={priority}, background={run_in_background}"
        )

        return await run_posting_operation(
            service_method=service.post_single_invoice,
            operation_name=f"Single Invoice Posting - {invoice_id}",
            run_in_background=run_in_background,
            background_tasks=background_tasks,
            method_kwargs={
                "invoice_id": invoice_id,
                "priority": priority,
                "sap_client": sap_client,
            },
            immediate_response_data={
                "invoice_id": str(invoice_id),
                "priority": priority,
            },
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(
            f"Error in single invoice posting endpoint: {str(e)}", exc_info=True
        )
        raise HTTPException(
            status_code=500, detail=f"Failed to post single invoice: {str(e)}"
        )


@router.post("/execute/retry")
async def retry_failed_postings(
    request: RetryPostingRequest,
    background_tasks: BackgroundTasks,
    run_in_background: bool = Query(
        True, description="True = async background (recommended), False = sync online"
    ),
    service: PostingQueueService = Depends(get_posting_service),
):
    """
    Retry failed postings that are eligible.

    Note: Service layer builds pipeline_config internally for this operation.
    Recommended to run in background for retry operations.
    """
    try:
        logger.info(
            f"Received retry request: max_items={request.max_items}, "
            f"hours_threshold={request.hours_threshold}, background={run_in_background}"
        )

        return await run_posting_operation(
            service_method=service.retry_failed_postings,
            operation_name="Retry Failed Postings",
            run_in_background=run_in_background,
            background_tasks=background_tasks,
            method_kwargs={
                "max_items": request.max_items,
                "hours_threshold": request.hours_threshold,
            },
            immediate_response_data={
                "max_items": request.max_items,
                "hours_threshold": request.hours_threshold,
            },
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error initiating retry process: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=500, detail=f"Failed to initiate retry process: {str(e)}"
        )


# Statistics and Monitoring Endpoints
@router.get("/statistics", response_model=PostingStatistics)
async def get_posting_statistics(
    hours_back: int = Query(24, ge=1, le=168, description="Hours to look back"),
    service: PostingQueueService = Depends(get_posting_service),
):
    """Get posting statistics for specified time period"""
    try:
        result = await service.get_posting_statistics(hours_back)
        return result

    except Exception as e:
        logger.error(f"Error getting posting statistics: {e!s}")
        raise HTTPException(status_code=500, detail="Internal server error")


@router.get("/health")
async def get_queue_health():
    """Get overall health status of posting queue"""
    try:
        service = PostingQueueService()
        result = await service.get_queue_health_status()
        return result

    except Exception as e:
        logger.error(f"Error getting queue health: {e!s}")
        raise HTTPException(status_code=500, detail="Internal server error")


@router.get("/metrics", response_model=SchemaPostingMetrics)
async def get_posting_metrics(
    start_date: date = Query(..., description="Start date for metrics"),
    end_date: date = Query(..., description="End date for metrics"),
    service: PostingQueueService = Depends(get_posting_service),
):
    """Get detailed posting metrics for date range"""
    try:
        start_datetime = datetime.combine(start_date, datetime.min.time())
        end_datetime = datetime.combine(end_date, datetime.max.time())

        result = await service.get_posting_metrics(start_datetime, end_datetime)
        return result

    except Exception as e:
        logger.error(f"Error getting posting metrics: {e!s}")
        raise HTTPException(status_code=500, detail="Internal server error")


@router.get("/estimate")
async def estimate_processing_time(
    queue_count: int = Query(..., ge=1, description="Number of queues to process"),
    batch_size: int = Query(10, ge=1, le=50, description="Batch size"),
    concurrent_limit: int = Query(5, ge=1, le=20, description="Concurrent limit"),
    service: PostingQueueService = Depends(get_posting_service),
):
    """Estimate processing time for given queue count"""
    try:
        result = await service.estimate_processing_time(
            queue_count, batch_size, concurrent_limit
        )
        return result

    except Exception as e:
        logger.error(f"Error estimating processing time: {e!s}")
        raise HTTPException(status_code=500, detail="Internal server error")


# Maintenance and Cleanup Endpoints
@router.post("/maintenance/cleanup")
async def cleanup_old_queues(
    request: CleanupRequest, service: PostingQueueService = Depends(get_posting_service)
):
    """Clean up old completed queues"""
    try:
        result = await service.cleanup_old_queues(
            days_old=request.days_old, dry_run=request.dry_run
        )
        return result

    except Exception as e:
        logger.error(f"Error during cleanup: {e!s}")
        raise HTTPException(status_code=500, detail="Internal server error")


@router.post("/maintenance/reset-stuck")
async def reset_stuck_queues(
    hours_threshold: int = Query(
        4, ge=1, le=24, description="Hours threshold for stuck queues"
    ),
    service: PostingQueueService = Depends(get_posting_service),
):
    """Reset queues stuck in processing status"""
    try:
        result = await service.reset_stuck_queues(hours_threshold)
        return result

    except Exception as e:
        logger.error(f"Error resetting stuck queues: {e!s}")
        raise HTTPException(status_code=500, detail="Internal server error")


# Configuration Endpoints
@router.put("/config", response_model=dict[str, Any])
async def update_posting_config(
    config: SchemaInvoicePostingConfig,
    service: PostingQueueService = Depends(get_posting_service),
):
    """Update posting configuration"""
    try:
        result = await service.update_posting_config(config)
        return result

    except Exception as e:
        logger.error(f"Error updating posting config: {e!s}")
        raise HTTPException(status_code=500, detail="Internal server error")


# Debug and Testing Endpoints (should be removed in production)
@router.post("/debug/test-connection")
async def test_sap_connection(
    sap_client: str = Query("120", description="SAP client to test"),
):
    """Test SAP connection for posting (debug endpoint)"""
    try:
        from app.services.sap.service_invoice_posting import InvoicePostingService

        service = InvoicePostingService()
        connection_ok = await service.check_sap_connection(sap_client)

        return {
            "status": "success" if connection_ok else "failed",
            "sap_client": sap_client,
            "connection_ok": connection_ok,
            "tested_at": datetime.now(timezone.utc).isoformat(),
        }

    except Exception as e:
        logger.error(f"Error testing SAP connection: {e!s}")
        raise HTTPException(status_code=500, detail="Internal server error")
