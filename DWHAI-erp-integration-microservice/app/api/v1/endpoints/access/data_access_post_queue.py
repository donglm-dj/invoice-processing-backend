# app/api/v1/endpoints/access/data_access_post_queue.py

from uuid import UUID

from fastapi import (
    APIRouter,
    Body,
    Depends,
    HTTPException,
    Path,
    Query,
)
from pydantic import BaseModel

from app.core.logger import get_logger
from app.schemas.main.schema_post_queue import (
    CreatePostQueueRequest,
    PostQueueFilter,
    PostQueueResponse,
    PostQueueSummary,
)
from app.services.outbound.service_posting_queue import PostingQueueService

router = APIRouter(prefix="/post-queue", tags=["Data Access"])
logger = get_logger("API.Post Queue")


class QueueStatusUpdateRequest(BaseModel):
    status: str
    sap_document_number: str | None = None
    error_message: str | None = None
    updated_by: str = "api"


# Dependencies
async def get_posting_service() -> PostingQueueService:
    return PostingQueueService()


# Queue Management Endpoints
@router.post("/queues", response_model=PostQueueResponse)
async def create_post_queue(
    request: CreatePostQueueRequest,
    user_id: str = Query(..., description="User ID creating the queue"),
    service: PostingQueueService = Depends(get_posting_service),
):
    """Create a new posting queue with items"""
    try:
        # Validate data first
        is_valid, errors = await service.validate_queue_data(
            request.queue_data, request.items_data
        )
        if not is_valid:
            raise HTTPException(
                status_code=400, detail=f"Validation failed: {'; '.join(errors)}"
            )

        result = await service.create_post_queue(
            request.queue_data, request.items_data, user_id=user_id
        )
        return result

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error creating post queue: {e!s}")
        raise HTTPException(status_code=500, detail="Internal server error")


@router.get("/queues/{queue_id}", response_model=PostQueueResponse)
async def get_queue_by_id(
    queue_id: UUID = Path(..., description="Queue ID"),
    service: PostingQueueService = Depends(get_posting_service),
):
    """Get queue details by ID"""
    try:
        result = await service.get_queue_by_id(queue_id)
        if not result:
            raise HTTPException(status_code=404, detail=f"Queue {queue_id} not found")
        return result

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting queue {queue_id}: {e!s}")
        raise HTTPException(status_code=500, detail="Internal server error")


@router.get("/queues/invoice/{invoice_id}", response_model=list[PostQueueSummary])
async def get_queues_by_invoice(
    invoice_id: UUID = Path(..., description="Invoice ID"),
    service: PostingQueueService = Depends(get_posting_service),
):
    """Get all queues for a specific invoice"""
    try:
        result = await service.get_queues_by_invoice(invoice_id)
        return result

    except Exception as e:
        logger.error(f"Error getting queues for invoice {invoice_id}: {e!s}")
        raise HTTPException(status_code=500, detail="Internal server error")


@router.get("/queues", response_model=list[PostQueueSummary])
async def get_queues_by_filter(
    posting_status: str | None = Query(None, description="Filter by posting status"),
    posting_type: str | None = Query(None, description="Filter by posting type"),
    invoice_id: UUID | None = Query(None, description="Filter by invoice ID"),
    company_code: str | None = Query(None, description="Filter by company code"),
    priority_min: int | None = Query(None, ge=1, le=10, description="Minimum priority"),
    priority_max: int | None = Query(None, ge=1, le=10, description="Maximum priority"),
    skip: int = Query(0, ge=0, description="Skip records"),
    limit: int = Query(100, ge=1, le=1000, description="Limit records"),
    service: PostingQueueService = Depends(get_posting_service),
):
    """Get queues by filter criteria"""
    try:
        filter_params = PostQueueFilter(
            posting_status=posting_status,
            posting_type=posting_type,
            invoice_id=invoice_id,
            sap_company_code=company_code,
            priority_min=priority_min,
            priority_max=priority_max,
            skip=skip,
            limit=limit,
            is_active=True,
        )

        result = await service.get_queues_by_filter(filter_params)
        return result

    except Exception as e:
        logger.error(f"Error getting queues by filter: {e!s}")
        raise HTTPException(status_code=500, detail="Internal server error")


@router.put("/queues/{queue_id}/status", response_model=PostQueueResponse)
async def update_queue_status(
    queue_id: UUID = Path(..., description="Queue ID"),
    request: QueueStatusUpdateRequest = Body(...),
    service: PostingQueueService = Depends(get_posting_service),
):
    """Update queue posting status"""
    try:
        result = await service.update_queue_status(
            queue_id=queue_id,
            status=request.status,
            sap_document_number=request.sap_document_number,
            error_message=request.error_message,
            updated_by=request.updated_by,
        )
        return result

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error updating queue status: {e!s}")
        raise HTTPException(status_code=500, detail="Internal server error")


@router.delete("/queues/{queue_id}")
async def cancel_queue(
    queue_id: UUID = Path(..., description="Queue ID"),
    cancelled_by: str = Query("api", description="Who cancelled the queue"),
    service: PostingQueueService = Depends(get_posting_service),
):
    """Cancel a queued posting"""
    try:
        success = await service.cancel_queue(queue_id, cancelled_by)
        if success:
            return {"message": f"Queue {queue_id} cancelled successfully"}
        raise HTTPException(status_code=400, detail="Failed to cancel queue")

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error cancelling queue: {e!s}")
        raise HTTPException(status_code=500, detail="Internal server error")
