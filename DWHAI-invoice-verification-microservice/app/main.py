"""
Main FastAPI application with lifecycle management
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1.endpoints import health, invoice
from app.config.settings import settings
from app.core.database import db_manager
from app.utils.exceptions import (
    BaseServiceException,
    BusinessStatusCheckException,
    CaptchaSolvingException,
    DatabaseException,
    SeleniumException,
    VerificationFailedException,
)
from app.utils.logger import setup_logger

logger = setup_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Application lifespan manager
    Handles startup and shutdown events
    """
    # Startup
    logger.info("Starting Invoice Verification Service...")
    logger.info(f"Environment: {'DEBUG' if settings.DEBUG else 'PRODUCTION'}")

    try:
        # Initialize database
        db_manager.init_db()  # ← Thêm await vì đây là async function
        logger.info("Database initialized")

        # Test database connection
        is_healthy = await db_manager.health_check()
        if is_healthy:
            logger.info("Database connection verified")
        else:
            logger.warning("Database health check failed")
            raise Exception("Database health check failed")  # ← Thêm raise để stop app

        logger.info(f"{settings.APP_NAME} v{settings.APP_VERSION} started successfully")

    except Exception as e:
        logger.error(f"Failed to initialize application: {e}", exc_info=True)
        raise  # ← Giữ nguyên để app không start nếu có lỗi

    yield

    # Shutdown
    logger.info("Shutting down Invoice Verification Service...")

    try:
        await db_manager.close()
        logger.info("Database connections closed")
    except Exception as e:
        logger.error(f"Error during shutdown: {e}")

    logger.info("Invoice Verification Service stopped")


# Create FastAPI application
app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="Microservice for verifying invoices on GDT website",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
)


# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Configure this properly in production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Exception handlers
@app.exception_handler(DatabaseException)
async def database_exception_handler(request: Request, exc: DatabaseException):
    """Handle database exceptions"""
    logger.error(f"Database error: {exc.message}", extra=exc.details)
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={
            "error": "database_error",
            "message": exc.message,
            "details": exc.details,
        },
    )


@app.exception_handler(SeleniumException)
async def selenium_exception_handler(request: Request, exc: SeleniumException):
    """Handle Selenium/browser automation exceptions"""
    logger.error(f"Selenium error: {exc.message}", extra=exc.details)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "error": "automation_error",
            "message": exc.message,
            "details": exc.details,
        },
    )


@app.exception_handler(CaptchaSolvingException)
async def captcha_exception_handler(request: Request, exc: CaptchaSolvingException):
    """Handle captcha solving exceptions"""
    logger.error(f"Captcha error: {exc.message}", extra=exc.details)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "error": "captcha_error",
            "message": exc.message,
            "details": exc.details,
        },
    )


@app.exception_handler(VerificationFailedException)
async def verification_exception_handler(
    request: Request, exc: VerificationFailedException
):
    """Handle verification failures"""
    logger.error(f"Verification error: {exc.message}", extra=exc.details)
    return JSONResponse(
        status_code=status.HTTP_400_BAD_REQUEST,
        content={
            "error": "verification_failed",
            "message": exc.message,
            "details": exc.details,
        },
    )


@app.exception_handler(BusinessStatusCheckException)
async def business_check_exception_handler(
    request: Request, exc: BusinessStatusCheckException
):
    """Handle business status check failures"""
    logger.error(f"Business check error: {exc.message}", extra=exc.details)
    return JSONResponse(
        status_code=status.HTTP_400_BAD_REQUEST,
        content={
            "error": "business_check_failed",
            "message": exc.message,
            "details": exc.details,
        },
    )


@app.exception_handler(BaseServiceException)
async def base_service_exception_handler(request: Request, exc: BaseServiceException):
    """Handle generic service exceptions"""
    logger.error(f"Service error: {exc.message}", extra=exc.details)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "error": "service_error",
            "message": exc.message,
            "details": exc.details,
        },
    )


@app.exception_handler(Exception)
async def generic_exception_handler(request: Request, exc: Exception):
    """Handle any unhandled exceptions"""
    logger.error(f"Unhandled error: {str(exc)}", exc_info=True)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "error": "internal_error",
            "message": "An unexpected error occurred",
            "details": {"error": str(exc)} if settings.DEBUG else {},
        },
    )


# Include routers
app.include_router(health.router)
app.include_router(invoice.router)


# Root endpoint
@app.get("/")
async def root():
    """Root endpoint"""
    return {
        "service": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "status": "running",
        "docs": "/docs",
        "health": "/health",
    }


# Run with uvicorn
if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8003,
        reload=settings.DEBUG,
        log_level=settings.LOG_LEVEL.lower(),
    )
