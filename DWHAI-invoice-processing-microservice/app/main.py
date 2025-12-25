"""
FastAPI Application Entry Point - Updated with Settings Integration

Main application file that configures and starts the Invoice Matching System API.
This file handles application lifecycle, middleware, exception handling, and routing.
"""

import logging
import os
import sys
import time
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.utils.tracer import enable_tracing_for_package

# Add project root to Python path for imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.api.v1.routers import api_router
from app.config.settings import Settings, get_current_settings
from app.utils.exceptions import (
    BusinessLogicError,
    MatchingEngineError,
    ValidationError,
)
from app.utils.logging import get_logger

# Initialize settings and logger
settings: Settings = get_current_settings()
logger = get_logger(__name__)
logging.basicConfig(level=logging.DEBUG)


# Application lifecycle management
@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Application lifespan handler

    Manages startup and shutdown tasks for the application.
    """
    # Startup tasks
    logger.info(f"Starting {settings.app_name} v{settings.version}")
    logger.info(f"Environment: {settings.environment}")
    logger.info(f"Debug mode: {settings.debug}")

    try:
        # Initialize application components
        await startup_tasks()
        logger.info("Application startup completed successfully")

        yield  # Application runs here

    except Exception as e:
        logger.error(f"Application startup failed: {e}")
        raise

    finally:
        # Shutdown tasks
        logger.info("Starting application shutdown")
        await shutdown_tasks()
        logger.info("Application shutdown completed")


async def startup_tasks():
    """Initialize application components on startup"""

    # Log configuration summary
    logger.info("=== Configuration Summary ===")
    logger.info(f"App Name: {settings.app_name}")
    logger.info(f"Version: {settings.version}")
    logger.info(f"Environment: {settings.environment}")
    logger.info(f"Port: {settings.port}")
    logger.info(f"Debug: {settings.debug}")
    logger.info(f"Database: {settings.database.hostname}:{settings.database.port}")
    logger.info(f"Redis: {settings.redis.host}:{settings.redis.port}")
    logger.info(f"API Prefix: {settings.api_prefix}")
    logger.info("===========================")

    # Verify critical settings
    if (
        settings.is_production
        and settings.security.secret_key
        == "your-very-secret-key-change-this-in-production-min-32-chars"
    ):
        logger.error("CRITICAL: Default secret key detected in production!")
        raise ValueError("Secret key must be changed in production environment")

    # Initialize database connection pool (when database is ready)
    if settings.database.url:
        logger.info(f"Database URL configured: {settings.database.url[:100]}...")

    # Initialize Redis connection (when Redis is ready)
    if settings.redis.url:
        logger.info(f"Redis URL configured: {settings.redis.url}")

    # Initialize background tasks based on feature flags
    if settings.features.enable_parallel_processing:
        logger.info("Parallel processing enabled")

    if settings.features.enable_caching:
        logger.info("Caching enabled")

    if settings.database.url:
        try:
            from app.config.database import engine

            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            logger.info("✅ Database connection successful")
        except Exception as e:
            logger.error(f"❌ Database connection failed: {e}")
            raise

    logger.info("All startup tasks completed")


async def shutdown_tasks():
    """Cleanup tasks on shutdown"""

    # Cleanup database connections
    # await cleanup_database()

    # Cleanup Redis connections
    # await cleanup_redis()

    # Stop background tasks
    # await stop_background_tasks()

    logger.info("All shutdown tasks completed")


# Create FastAPI application using settings
app = FastAPI(
    title=settings.app_name,
    description=f"""
**{settings.app_name} API**

Automated 3-way matching system for invoices, purchase orders, and goods receipts.

## Features

* **Core Matching Engine** - Advanced algorithm for document matching
* **Batch Processing** - Process multiple invoices concurrently  
* **Auto-Approval Workflow** - Intelligent approval based on confidence scores
* **Session Management** - Track and manage matching sessions
* **Comprehensive Audit Trail** - Complete logging and audit capabilities
* **RESTful API** - Modern REST API with OpenAPI documentation

## Configuration

- **Environment**: {settings.environment}
- **Version**: {settings.version}
- **Debug Mode**: {settings.debug}
- **Features Enabled**: {', '.join([k for k, v in settings.features.model_dump().items() if v])}

## Getting Started

1. **Test single invoice matching:**
   ```
   POST {settings.api_prefix}/matching/invoice
   ```

2. **Check API health:**
   ```
   GET {settings.api_prefix}/health
   ```

3. **View service statistics:**
   ```  
   GET {settings.api_prefix}/matching/stats
   ```
""",
    version=settings.version,
    lifespan=lifespan,
    docs_url="/docs" if settings.features.docs_enabled else None,
    redoc_url="/redoc" if settings.features.docs_enabled else None,
    openapi_url="/openapi.json" if settings.features.docs_enabled else None,
    debug=settings.debug,
    contact={
        "name": "Invoice Matching System Team",
        "email": "support@company.com",
    },
    license_info={
        "name": "Private",
    },
)


# Configure CORS middleware using settings
if settings.security.cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.security.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["*"],
    )


# Configure trusted host middleware using settings
if settings.security.allowed_hosts and settings.security.allowed_hosts != ["*"]:
    app.add_middleware(
        TrustedHostMiddleware, allowed_hosts=settings.security.allowed_hosts
    )


# Custom middleware for request logging and timing (only if enabled)
if settings.features.enable_request_logging:

    @app.middleware("http")
    async def log_requests(request: Request, call_next):
        """Log all requests with timing information"""

        start_time = time.time()

        # Log request
        logger.info(
            f"Request: {request.method} {request.url.path} "
            f"from {request.client.host if request.client else 'unknown'}"
        )

        # Process request
        try:
            response = await call_next(request)

            # Calculate processing time
            process_time = time.time() - start_time

            # Log response
            logger.info(f"Response: {response.status_code} " f"in {process_time:.3f}s")

            # Add timing header
            response.headers["X-Process-Time"] = str(process_time)

            return response

        except Exception as e:
            process_time = time.time() - start_time
            logger.error(
                f"Request failed: {request.method} {request.url.path} "
                f"after {process_time:.3f}s - {str(e)}"
            )
            raise


# Exception handlers (same as before but using settings for logging level)
@app.exception_handler(ValidationError)
async def validation_error_handler(request: Request, exc: ValidationError):
    """Handle custom validation errors"""
    if settings.logging.level == "DEBUG":
        logger.debug(f"Validation error details: {exc}", exc_info=True)
    else:
        logger.warning(f"Validation error: {exc}")

    return JSONResponse(
        status_code=status.HTTP_400_BAD_REQUEST,
        content={
            "error": "Validation Error",
            "message": str(exc),
            "type": "validation_error",
            "path": request.url.path,
        },
    )


@app.exception_handler(BusinessLogicError)
async def business_logic_error_handler(request: Request, exc: BusinessLogicError):
    """Handle business logic errors"""
    logger.warning(f"Business logic error: {exc}")
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={
            "error": "Business Logic Error",
            "message": str(exc),
            "type": "business_logic_error",
            "path": request.url.path,
        },
    )


@app.exception_handler(MatchingEngineError)
async def matching_engine_error_handler(request: Request, exc: MatchingEngineError):
    """Handle matching engine errors"""
    logger.error(f"Matching engine error: {exc}")
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "error": "Matching Engine Error",
            "message": "An error occurred during matching processing",
            "type": "matching_engine_error",
            "path": request.url.path,
        },
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    """Handle Pydantic validation errors"""
    logger.warning(f"Request validation error: {exc}")
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={
            "error": "Request Validation Error",
            "message": "Invalid request data",
            "details": exc.errors(),
            "type": "request_validation_error",
            "path": request.url.path,
        },
    )


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    """Handle HTTP exceptions"""
    logger.warning(f"HTTP exception: {exc.status_code} - {exc.detail}")
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": f"HTTP {exc.status_code}",
            "message": exc.detail,
            "type": "http_error",
            "path": request.url.path,
        },
    )


@app.exception_handler(Exception)
async def general_exception_handler(request: Request, exc: Exception):
    """Handle all other exceptions"""
    logger.error(f"Unhandled exception: {exc}", exc_info=True)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "error": "Internal Server Error",
            "message": "An unexpected error occurred",
            "type": "internal_server_error",
            "path": request.url.path,
        },
    )


# Include API routers using settings
app.include_router(api_router, prefix=settings.api_prefix)


# Root endpoint using settings
@app.get("/", tags=["root"])
async def root():
    """
    Root endpoint - API welcome message

    Returns basic information about the API and available endpoints.
    """
    return {
        "message": f"Welcome to {settings.app_name} API",
        "version": settings.version,
        "environment": settings.environment,
        "status": "running",
        "documentation": {
            "swagger_ui": "/docs" if settings.features.docs_enabled else None,
            "redoc": "/redoc" if settings.features.docs_enabled else None,
            "openapi_spec": "/openapi.json" if settings.features.docs_enabled else None,
        },
        "api_endpoints": {
            "v1": settings.api_prefix,
            "health": f"{settings.api_prefix}/health",
            "info": f"{settings.api_prefix}/info",
            "config": f"{settings.api_prefix}/config",
        },
        "core_features": [
            "Invoice Matching",
            "Batch Processing",
            "Session Management",
            "Health Monitoring",
        ],
        "enabled_features": [k for k, v in settings.features.model_dump().items() if v],
    }


# Global health check using settings
@app.get("/health", tags=["health"])
async def global_health_check():
    """
    Global health check endpoint

    Provides overall system health status including all components.
    """
    health_status = {
        "status": "healthy",
        "timestamp": time.time(),
        "version": settings.version,
        "environment": settings.environment,
        "uptime_seconds": time.time(),  # This would be actual uptime in production
        "configuration": {
            "database_configured": bool(settings.database.url),
            "redis_configured": bool(settings.redis.url),
            "features_enabled": sum(settings.features.model_dump().values()),
            "debug_mode": settings.debug,
        },
        "components": {
            "api": "healthy",
            "database": "configured" if settings.database.url else "not_configured",
            "redis": "configured" if settings.redis.url else "not_configured",
            "matching_engine": "healthy",
        },
    }

    # Determine overall status
    component_statuses = list(health_status["components"].values())
    if "unhealthy" in component_statuses:
        health_status["status"] = "unhealthy"
        status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    elif "degraded" in component_statuses:
        health_status["status"] = "degraded"
        status_code = status.HTTP_200_OK
    else:
        status_code = status.HTTP_200_OK

    return JSONResponse(status_code=status_code, content=health_status)


# Application info endpoint using settings
@app.get("/info", tags=["info"])
async def app_info():
    """Application information and metadata"""
    return {
        "name": settings.app_name,
        "version": settings.version,
        "environment": settings.environment,
        "debug": settings.debug,
        "python_version": sys.version,
        "configuration_summary": {
            "database": {
                "host": settings.database.hostname,
                "port": settings.database.port,
                "name": settings.database.name,
            },
            "redis": {
                "host": settings.redis.host,
                "port": settings.redis.port,
                "db": settings.redis.db,
            },
            "features": settings.features.model_dump(),
            "security": {
                "cors_origins": settings.security.cors_origins,
                "allowed_hosts": settings.security.allowed_hosts,
            },
        },
        "api_docs": "/docs" if settings.features.docs_enabled else None,
        "health_check": "/health",
        "main_features": {
            "matching": f"{settings.api_prefix}/matching/*",
            "health_monitoring": f"{settings.api_prefix}/health",
            "statistics": f"{settings.api_prefix}/matching/stats",
        },
    }


# New endpoint to view current configuration (useful for debugging)
@app.get("/config", tags=["config"])
async def current_config():
    """
    Get current configuration (sensitive data masked)

    Useful for debugging and verification of loaded settings.
    """
    config_dict = settings.model_dump()

    # Mask sensitive information
    sensitive_keys = ["password", "secret_key", "secret", "token"]

    def mask_sensitive(obj, path=""):
        if isinstance(obj, dict):
            return {
                k: mask_sensitive(v, f"{path}.{k}" if path else k)
                for k, v in obj.items()
            }
        elif isinstance(obj, str) and any(
            key in path.lower() for key in sensitive_keys
        ):
            return "***MASKED***"
        else:
            return obj

    masked_config = mask_sensitive(config_dict)

    return {
        "environment": settings.environment,
        "loaded_from": ".env file and environment variables",
        "configuration": masked_config,
        "note": "Sensitive values are masked for security",
    }


# Development server configuration using settings
if __name__ == "__main__":

    enable_tracing_for_package("app.core")

    logger.info(f"Starting {settings.app_name} development server")
    logger.info(f"Environment: {settings.environment}")
    logger.info(f"Port: {settings.port}")
    logger.info(f"Debug: {settings.debug}")
    logger.info(f"Reload: {settings.reload}")
    logger.info(f"Workers: {settings.workers}")
    logger.info(f"Server will be available at: http://0.0.0.0:{settings.port}")

    if settings.features.docs_enabled:
        logger.info(f"API documentation: http://0.0.0.0:{settings.port}/docs")
    else:
        logger.info("API documentation is disabled")

    # Run the application with settings-based configuration
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=settings.port,
        reload=settings.reload and settings.is_development,
        log_level=settings.logging.level.lower(),
        access_log=settings.features.enable_request_logging,
        use_colors=settings.debug,
        workers=1 if settings.reload else settings.workers,
    )
