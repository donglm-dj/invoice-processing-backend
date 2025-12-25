# app/main.py
import signal
import sys
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Optional

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.deps import get_current_job_manager
from app.api.v1.routers import api_router
from app.core.config import settings
from app.core.logger import get_logger
from app.database.connection import engine
from app.database.models.base import Base
from app.scheduler.job_manager import JobManager, get_job_manager

# Global instances
job_manager: Optional[JobManager] = None
logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage application lifecycle with proper startup and shutdown"""
    global job_manager

    # Startup
    logger.info("Starting ERP Integration Service")

    try:
        # Create database tables
        logger.info("Creating database tables...")
        Base.metadata.create_all(bind=engine)
        logger.info("Database tables created successfully")

        # Initialize and start job scheduler
        logger.info("Initializing job scheduler...")
        job_manager = get_job_manager()
        await job_manager.start()
        logger.info("Job scheduler started successfully")

        # Store job_manager in app state for access in endpoints
        app.state.job_manager = job_manager

        logger.info("ERP Integration Service startup completed")

    except Exception as e:
        logger.error(f"Failed to start application: {str(e)}")
        # If startup fails, ensure we don't leave partial state
        if job_manager:
            try:
                await job_manager.stop()
            except Exception as cleanup_error:
                logger.error(f"Error during cleanup: {cleanup_error}")
        raise

    yield

    # Shutdown
    logger.info("Shutting down ERP Integration Service")

    try:
        if job_manager:
            logger.info("Stopping job scheduler...")
            await job_manager.stop()
            logger.info("Job scheduler stopped successfully")
    except Exception as e:
        logger.error(f"Error during shutdown: {str(e)}")

    logger.info("ERP Integration Service shutdown completed")


# Create FastAPI app
app = FastAPI(
    title=settings.APP_NAME,
    version=settings.VERSION,
    description="Microservice for SAP and DWH data synchronization with job scheduling",
    lifespan=lifespan,
    docs_url="/docs" if settings.DEBUG else None,
    redoc_url="/redoc" if settings.DEBUG else None,
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_hosts_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Exception handlers
@app.exception_handler(Exception)
async def global_exception_handler(request, exc):
    """Global exception handler"""
    logger.error(f"Unhandled exception: {str(exc)}", exc_info=True)
    return JSONResponse(
        status_code=500,
        content={
            "error": "Internal server error",
            "message": "An unexpected error occurred",
        },
    )


# Health check endpoints
@app.get("/health")
async def health_check():
    """Basic health check"""
    return {
        "status": "healthy",
        "service": settings.APP_NAME,
        "version": settings.VERSION,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@app.get("/health/detailed")
async def detailed_health_check(
    job_manager: JobManager = Depends(get_current_job_manager),
):
    """Detailed health check including job scheduler status"""
    try:
        scheduler_status = "running" if job_manager.is_running() else "stopped"
        jobs_count = len(job_manager.get_jobs())

        return {
            "status": "healthy",
            "service": settings.APP_NAME,
            "version": settings.VERSION,
            "components": {
                "database": "connected",  # Could add actual DB check
                "scheduler": scheduler_status,
                "jobs_count": jobs_count,
            },
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
    except Exception as e:
        logger.error(f"Health check failed: {str(e)}")
        return JSONResponse(
            status_code=503, content={"status": "unhealthy", "error": str(e)}
        )


@app.get("/")
async def root():
    """Root endpoint with service information"""
    global job_manager

    try:
        scheduler_status = (
            "running" if job_manager and job_manager.is_running() else "stopped"
        )
        jobs_count = len(job_manager.get_jobs()) if job_manager else 0
    except Exception:
        scheduler_status = "unknown"
        jobs_count = 0

    return {
        "message": "ERP Integration Service",
        "version": settings.VERSION,
        "status": "running",
        "scheduler": {"status": scheduler_status, "jobs_count": jobs_count},
        "endpoints": {
            "health": "/health",
            "detailed_health": "/health/detailed",
            "jobs": "/api/v1/jobs",
            "docs": "/docs" if settings.DEBUG else "disabled",
            "data_sync": "/api/v1",
        },
    }


# Include API routers
app.include_router(api_router)


def setup_signal_handlers():
    """Setup signal handlers for graceful shutdown"""

    def signal_handler(signum, frame):
        logger.info(f"Received signal {signum}, initiating graceful shutdown...")
        # The lifespan context manager will handle the actual cleanup
        sys.exit(0)

    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)


if __name__ == "__main__":
    import uvicorn

    # Setup signal handlers
    # setup_signal_handlers()    

    # Run the application
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=int(getattr(settings, "PORT", 8000)),
        reload=True,
        log_level="info" if not settings.DEBUG else "debug",
        access_log=True,
    )
