#  app/api/v1/endpoints/health.py

"""
Health check and monitoring endpoints
"""

from datetime import datetime

from fastapi import APIRouter, Depends

from app.api.dependencies import get_invoice_repository
from app.config.settings import settings
from app.core.database import db_manager
from app.repositories.repository_invoice import InvoiceRepository
from app.schemas.invoice import HealthCheckResponse
from app.services.captcha_solver import CaptchaSolverService
from app.utils.logger import setup_logger

logger = setup_logger(__name__)
router = APIRouter(prefix="/health", tags=["Health"])


@router.get("/", response_model=HealthCheckResponse)
async def health_check(repo: InvoiceRepository = Depends(get_invoice_repository)):
    """
    Comprehensive health check endpoint

    Checks:
    - API is running
    - Database connection
    - OpenAI API availability
    """
    logger.info("Health check requested")

    # Check database
    db_healthy = await db_manager.health_check()

    # Check OpenAI
    openai_healthy = False
    try:
        captcha_service = CaptchaSolverService()
        openai_healthy = await captcha_service.health_check()
    except Exception as e:
        logger.warning(f"OpenAI health check failed: {e}")

    overall_status = "healthy" if (db_healthy and openai_healthy) else "degraded"

    return HealthCheckResponse(
        status=overall_status,
        timestamp=datetime.utcnow(),
        version=settings.APP_VERSION,
        database_connected=db_healthy,
        openai_available=openai_healthy,
    )


@router.get("/stats")
async def get_statistics(repo: InvoiceRepository = Depends(get_invoice_repository)):
    """
    Get invoice verification statistics
    """
    try:
        stats = await repo.get_statistics()
        return {"status": "success", "data": stats, "timestamp": datetime.utcnow()}
    except Exception as e:
        logger.error(f"Failed to get statistics: {e}")
        return {"status": "error", "message": str(e), "timestamp": datetime.utcnow()}


@router.get("/ping")
async def ping():
    """Simple ping endpoint"""
    return {"status": "ok", "timestamp": datetime.utcnow()}
