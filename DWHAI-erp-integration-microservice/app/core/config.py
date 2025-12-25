# app/core/config.py
import os
from typing import List, Optional

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Application settings with enhanced job scheduler and monitoring support"""

    # Database
    DATABASE_HOSTNAME: str = "localhost"
    DATABASE_PORT: int = 5432
    DATABASE_USERNAME: str = "postgres"
    DATABASE_PASSWORD: str = "postgres"
    DATABASE_NAME: str = "erp_ai_agent_db"
    DATABASE_SCHEMA: str = "integration"
    DATABASE_URL: str = "postgresql://postgres:postgres@localhost:5432/erp_ai_agent_db"

    # Application
    APP_NAME: str = "ERP Integration Microservice"
    VERSION: str = "1.0.0"
    DEBUG: bool = False
    PORT: int = 8000
    ENVIRONMENT: str = "development"

    # CORS settings - sửa lại để tránh lỗi parsing
    ALLOWED_HOSTS: str = "*"

    # SAP Connection
    SAP_BASE_URL: str = ""
    SAP_USERNAME: str = ""
    SAP_PASSWORD: str = ""
    SAP_CLIENT: str = "100"
    SAP_AUTH_METHOD: str = "basic"
    SAP_SECRET: str = "100"
    SAP_API_TIMEOUT: int = 30
    SAP_BYPASS_AUTH: bool = True

    # Security
    SECRET_KEY: str = "your-secret-key-here"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30

    # Redis (for caching and job queue)
    REDIS_URL: str = "redis://localhost:6379"
    REDIS_DB_JOBS: int = 1
    REDIS_DB_CACHE: int = 0

    # Job Scheduler Settings
    SCHEDULER_TIMEZONE: str = "UTC"
    SCHEDULER_MAX_WORKERS: int = 4
    SCHEDULER_COALESCE: bool = True
    SCHEDULER_MAX_INSTANCES: int = 1
    SCHEDULER_MISFIRE_GRACE_TIME: int = 30

    # Job configuration file path
    JOB_CONFIG_PATH: str = "config/scheduler/job_schedules.yaml"

    # Pipeline Settings
    PIPELINE_TIMEOUT: int = 3600  # 1 hour
    PIPELINE_RETRY_COUNT: int = 3
    PIPELINE_RETRY_DELAY: int = 60  # seconds
    PIPELINE_BATCH_SIZE: int = 1000

    # Logging
    LOG_LEVEL: str = "INFO"
    LOG_FORMAT: str = "%(asctime)s - %(name)s - %(levelname)s - [%(filename)s:%(lineno)d] - %(message)s"
    LOG_FILE: Optional[str] = None
    LOG_ROTATION: str = "midnight"
    LOG_RETENTION_DAYS: int = 30

    # API Settings
    API_PREFIX: str = "/api/v1"
    DOCS_ENABLED: bool = True
    ENABLE_REQUEST_LOGGING: bool = True

    # Data Warehouse Connection
    DWH_CONNECTION_STRING: Optional[str] = None
    DWH_TIMEOUT: int = 300
    DWH_BATCH_SIZE: int = 5000

    # Data Synchronization Settings
    SYNC_BATCH_SIZE: int = 1000
    SYNC_PARALLEL_WORKERS: int = 4
    SYNC_RETRY_ATTEMPTS: int = 3
    SYNC_RETRY_DELAY: int = 30

    # Data Validation Settings
    VALIDATION_ENABLED: bool = True
    VALIDATION_STRICT_MODE: bool = False
    VALIDATION_FAIL_ON_ERROR: bool = True

    # Monitoring and Health Checks
    HEALTH_CHECK_TIMEOUT: int = 30
    ENABLE_METRICS: bool = True
    METRICS_PORT: int = 8001

    # Email Notifications
    EMAIL_ENABLED: bool = False
    SMTP_HOST: Optional[str] = None
    SMTP_PORT: int = 587
    SMTP_USERNAME: Optional[str] = None
    SMTP_PASSWORD: Optional[str] = None
    SMTP_USE_TLS: bool = True
    EMAIL_FROM: Optional[str] = None
    ALERT_EMAIL_TO: str = ""  # Sửa thành string để parse sau

    # File Storage Settings
    UPLOAD_DIR: str = "uploads"
    MAX_UPLOAD_SIZE: int = 52428800  # 50MB
    ALLOWED_FILE_TYPES: str = "xlsx,csv,json,xml"  # Sửa thành string

    # Rate Limiting
    RATE_LIMIT_ENABLED: bool = True
    RATE_LIMIT_REQUESTS: int = 100
    RATE_LIMIT_WINDOW: int = 3600  # 1 hour

    # External Services Timeouts
    HTTP_TIMEOUT: int = 30
    HTTP_RETRIES: int = 3
    HTTP_BACKOFF_FACTOR: float = 0.5

    # User service for auditing
    USER_SERVICE_INGESTION: str = "service_ingestion"
    USER_SERVICE_TRANSFORM: str = "service_transform"
    USER_SERVICE_POSTING: str = "service_posting"

    # Properties để convert string thành list khi cần
    @property
    def allowed_hosts_list(self) -> List[str]:
        """Convert ALLOWED_HOSTS string to list"""
        if self.ALLOWED_HOSTS == "*":
            return ["*"]
        return [host.strip() for host in self.ALLOWED_HOSTS.split(",") if host.strip()]

    @property
    def alert_email_list(self) -> List[str]:
        """Convert ALERT_EMAIL_TO string to list"""
        if not self.ALERT_EMAIL_TO:
            return []
        return [
            email.strip() for email in self.ALERT_EMAIL_TO.split(",") if email.strip()
        ]

    @property
    def allowed_file_types_list(self) -> List[str]:
        """Convert ALLOWED_FILE_TYPES string to list"""
        return [ft.strip() for ft in self.ALLOWED_FILE_TYPES.split(",") if ft.strip()]

    @property
    def scheduler_job_defaults(self) -> dict:
        """Get scheduler job default settings"""
        return {
            "coalesce": self.SCHEDULER_COALESCE,
            "max_instances": self.SCHEDULER_MAX_INSTANCES,
            "misfire_grace_time": self.SCHEDULER_MISFIRE_GRACE_TIME,
        }

    @property
    def is_production(self) -> bool:
        """Check if running in production"""
        return not self.DEBUG and os.getenv("ENVIRONMENT", "").lower() == "production"

    @property
    def is_development(self) -> bool:
        """Check if running in development"""
        return self.DEBUG or os.getenv("ENVIRONMENT", "").lower() == "development"

    def get_redis_url_for_jobs(self) -> str:
        """Get Redis URL specifically for job storage"""
        base_url = self.REDIS_URL.rstrip("/")
        if "/" in base_url.split("//")[-1]:
            # Remove existing database number
            base_url = "/".join(base_url.split("/")[:-1])
        return f"{base_url}/{self.REDIS_DB_JOBS}"

    def get_redis_url_for_cache(self) -> str:
        """Get Redis URL specifically for caching"""
        base_url = self.REDIS_URL.rstrip("/")
        if "/" in base_url.split("//")[-1]:
            # Remove existing database number
            base_url = "/".join(base_url.split("/")[:-1])
        return f"{base_url}/{self.REDIS_DB_CACHE}"

    def get_effective_log_level(self) -> str:
        """Get effective log level based on debug mode"""
        if self.DEBUG:
            return "DEBUG"
        return self.LOG_LEVEL

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        case_sensitive = True


# Create global settings instance
settings = Settings()


# Helper functions for backward compatibility
def get_database_url() -> str:
    """Get database URL"""
    return settings.DATABASE_URL


def get_redis_url() -> str:
    """Get Redis URL"""
    return settings.REDIS_URL
