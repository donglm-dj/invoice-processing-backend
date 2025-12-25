# api/v1/endpoints/inbound/endpoint_matching_execution.py

"""
Matching API endpoints for testing core matching functionality

Simple endpoints to test the matching service and engine integration.
"""

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_database
from app.core.matching.engine import MatchingEngineConfig
from app.services.inbound.service_matching_execution import (
    MatchingService,
    MatchingServiceConfig,
    create_matching_service,
    create_production_matching_service,
)
from app.utils.exceptions import (
    BusinessLogicError,
    MatchingEngineError,
    ValidationError,
)
from app.utils.logging import get_logger

logger = get_logger(__name__)

router = APIRouter(prefix="/matching/execution", tags=["Matching Execution"])


# Request/Response Models
class MatchInvoiceRequest(BaseModel):
    """Request to match an invoice"""

    invoice_id: str = Field(..., description="ID of invoice to match")
    rule_override: Optional[str] = Field(None, description="Override matching rule ID")
    matching_type_override: Optional[str] = Field(
        None, description="Override matching type"
    )
    force_reprocess: bool = Field(
        False, description="Force reprocessing if already processed"
    )

    class Config:
        schema_extra = {
            "example": {
                "invoice_id": "123e4567-e89b-12d3-a456-426614174000",
                "rule_override": None,
                "matching_type_override": None,
                "force_reprocess": False,
            }
        }


class BatchMatchRequest(BaseModel):
    """Request to match multiple invoices in batch"""

    invoice_ids: List[str] = Field(..., description="List of invoice IDs to match")
    rule_override: Optional[str] = Field(None, description="Override matching rule ID")
    matching_type_override: Optional[str] = Field(
        None, description="Override matching type"
    )
    force_reprocess: bool = Field(
        False, description="Force reprocessing if already processed"
    )
    max_concurrent: Optional[int] = Field(None, description="Max concurrent processing")

    class Config:
        schema_extra = {
            "example": {
                "invoice_ids": [
                    "123e4567-e89b-12d3-a456-426614174000",
                    "123e4567-e89b-12d3-a456-426614174001",
                ],
                "rule_override": None,
                "matching_type_override": None,
                "force_reprocess": False,
                "max_concurrent": 3,
            }
        }


class RematchItemRequest(BaseModel):
    """Request to rematch a specific invoice item"""

    invoice_item_id: str = Field(..., description="ID of invoice item to rematch")
    matching_options: Optional[Dict[str, Any]] = Field(
        None, description="Custom matching options"
    )

    class Config:
        schema_extra = {
            "example": {
                "invoice_item_id": "123e4567-e89b-12d3-a456-426614174002",
                "matching_options": {
                    "tolerance_percentage": 5.0,
                    "enable_fuzzy_matching": True,
                },
            }
        }


class MatchingResponse(BaseModel):
    """Standard matching response"""

    success: bool
    message: str
    data: Dict[str, Any]


class SessionStatusResponse(BaseModel):
    """Session status response"""

    session_id: str
    status: str
    invoice_id: str
    total_items: int
    matched_items: int
    auto_approved_items: int
    unmatched_items: int
    overall_score: float
    success_rate: float
    auto_approval_rate: float
    processing_time_seconds: float
    auto_approved_for_posting: bool


# Dependencies
def get_matching_service(
    db: Session = Depends(get_database),
    environment: str = Query(
        "development", description="Environment: development/production"
    ),
) -> MatchingService:
    """Get matching service instance based on environment"""
    try:
        if environment == "production":
            return create_production_matching_service(db)
        else:
            # Development configuration
            service_config = MatchingServiceConfig(
                enable_auto_approval=True,
                enable_notifications=False,
                enable_posting_queue=True,
                session_timeout_minutes=60,
                max_concurrent_sessions=3,
                auto_approval_confidence_threshold=0.95,
                manual_review_notification_threshold=0.5,
                batch_processing_enabled=True,
                max_batch_size=10,
            )

            engine_config = MatchingEngineConfig(
                default_score_threshold=0.65,
                perfect_match_threshold=0.90,
                batch_size=5,
                enable_parallel_processing=False,
                max_candidates_per_item=20,
                tolerance_strict_mode=False,
            )

            return create_matching_service(db, service_config, engine_config)
    except Exception as e:
        logger.error(f"Failed to create matching service: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to initialize matching service",
        )


# Core Endpoints


@router.post("/invoice", response_model=MatchingResponse)
async def match_invoice(
    request: MatchInvoiceRequest,
    matching_service: MatchingService = Depends(get_matching_service),
    current_user: Optional[Dict[str, Any]] = Depends(get_current_user),
):
    """
    Match a single invoice

    This endpoint triggers the core matching process for a single invoice.
    It's the main entry point for testing the matching engine.
    """
    try:
        user_id = current_user.get("user_id") if current_user else None

        logger.info(f"Starting invoice matching for {request.invoice_id}")

        # Execute matching
        result = await matching_service.process_invoice_matching(
            invoice_id=request.invoice_id,
            user_id=user_id,
            rule_override=request.rule_override,
            matching_type_override=request.matching_type_override,
            force_reprocess=request.force_reprocess,
        )

        return MatchingResponse(
            success=True,
            message="Invoice matching completed successfully",
            data={
                "session_id": result.session_id,
                "invoice_id": result.invoice_id,
                "status": result.status,
                "metrics": {
                    "total_items": result.total_items,
                    "matched_items": result.matched_items,
                    "auto_approved_items": result.auto_approved_items,
                    "unmatched_items": result.unmatched_items,
                    "overall_score": result.overall_score,
                    "success_rate": result.success_rate,
                    "auto_approval_rate": result.auto_approval_rate,
                    "processing_time_seconds": result.processing_time_seconds,
                },
                "flags": {
                    "auto_approved_for_posting": result.auto_approved_for_posting,
                    "requires_manual_review": result.requires_manual_review,
                },
                "errors": result.error_messages,
                "summary": result.summary,
            },
        )

    except ValidationError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Validation error: {str(e)}",
        )
    except BusinessLogicError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Business logic error: {str(e)}",
        )
    except MatchingEngineError as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Matching engine error: {str(e)}",
        )
    except Exception as e:
        logger.error(f"Unexpected error in invoice matching: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error during matching",
        )


@router.post("/batch", response_model=MatchingResponse)
async def match_batch(
    request: BatchMatchRequest,
    matching_service: MatchingService = Depends(get_matching_service),
    current_user: Optional[Dict[str, Any]] = Depends(get_current_user),
):
    """
    Match multiple invoices in batch

    Process multiple invoices with controlled concurrency.
    Each invoice is matched independently with proper error isolation.

    Features:
    - Concurrent processing (configurable max_concurrent)
    - Individual error handling per invoice
    - Aggregate batch statistics
    - Detailed per-invoice results
    """
    try:
        user_id = current_user.get("user_id") if current_user else None

        logger.info(
            f"Batch matching request received: {len(request.invoice_ids)} invoices"
        )

        # Execute batch matching via service layer
        batch_result = await matching_service.process_batch_matching(
            invoice_ids=request.invoice_ids,
            user_id=user_id,
            rule_override=request.rule_override,
            matching_type_override=request.matching_type_override,
            force_reprocess=request.force_reprocess,
            max_concurrent=request.max_concurrent,
        )

        # Build response
        return MatchingResponse(
            success=True,
            message=(
                f"Batch matching completed: "
                f"{batch_result.successful_invoices}/{batch_result.total_invoices} successful"
            ),
            data={
                "batch_summary": {
                    "total_invoices": batch_result.total_invoices,
                    "successful_invoices": batch_result.successful_invoices,
                    "failed_invoices": batch_result.failed_invoices,
                    "total_items_processed": batch_result.total_items_processed,
                    "total_items_matched": batch_result.total_items_matched,
                    "overall_success_rate": batch_result.overall_success_rate,
                    "average_processing_time": batch_result.average_processing_time,
                    "total_processing_time": batch_result.total_processing_time,
                },
                "error_summary": batch_result.error_summary,
                "individual_results": [
                    {
                        "session_id": r.session_id,
                        "invoice_id": r.invoice_id,
                        "status": r.status,
                        "success_rate": r.success_rate,
                        "matched_items": r.matched_items,
                        "total_items": r.total_items,
                        "processing_time": r.processing_time_seconds,
                        "errors": r.error_messages,
                    }
                    for r in batch_result.individual_results
                ],
            },
        )

    except ValidationError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Validation error: {str(e)}",
        )
    except BusinessLogicError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Business logic error: {str(e)}",
        )
    except Exception as e:
        logger.error(f"Unexpected error in batch matching: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error during batch matching",
        )


# Utility Endpoints
@router.get("/stats")
async def get_service_stats(
    matching_service: MatchingService = Depends(get_matching_service),
):
    """
    Get matching service statistics

    Useful for monitoring and debugging the matching service performance.
    """
    try:
        stats = matching_service.get_service_statistics()

        return MatchingResponse(
            success=True, message="Service statistics retrieved", data=stats
        )

    except Exception as e:
        logger.error(f"Error getting service statistics: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error retrieving service statistics",
        )


# Health Check Endpoint


@router.get("/health")
async def health_check(
    matching_service: MatchingService = Depends(get_matching_service),
):
    """
    Health check endpoint for matching service

    Quick way to verify the matching service is operational.
    """
    try:
        # Basic health check - verify service can be initialized
        stats = matching_service.get_service_statistics()

        return {
            "status": "healthy",
            "service": "matching",
            "active_sessions": stats["active_sessions"],
            "configuration": stats["configuration"],
        }

    except Exception as e:
        logger.error(f"Health check failed: {e}")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Matching service is not healthy",
        )
