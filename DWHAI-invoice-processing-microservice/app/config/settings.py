# app/config/settings.py

"""
Configuration Settings for Invoice Processing Microservice

This module provides comprehensive configuration management with:
- Environment-specific settings
- Type-safe configuration with validation
- Cached settings instances
- Structured configuration groups
"""

import secrets
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Type, Union
from dotenv import load_dotenv

from pydantic import (
    AnyHttpUrl,
    BaseModel,
    Field,
    ValidationInfo,
    field_validator,
    parse_obj_as,
    validator,
)
from pydantic_settings import BaseSettings

# Calculate path and load .env
BASE_DIR = Path(__file__).resolve().parent.parent.parent
ENV_FILE = BASE_DIR / '.env'

if ENV_FILE.exists():
    load_dotenv(ENV_FILE, override=False)

class DatabaseSettings(BaseModel):
    """Database configuration settings"""

    # Connection Settings
    hostname: str = Field(default="localhost")
    port: int = Field(default=5432, ge=1, le=65535)
    username: str = Field(default="postgres")
    password: str = Field(default="postgres")
    name: str = Field(default="erp_ai_agent_db")
    url: Optional[str] = Field(default=None)
    database_schema: str = Field(default="matching")

    # Connection Pool Settings
    pool_size: int = Field(default=5, ge=1, le=100)
    pool_overflow: int = Field(default=10, ge=0, le=50)
    pool_timeout: int = Field(default=30, ge=1)
    pool_recycle: int = Field(default=3600, ge=300)

    # Performance Settings
    echo: bool = Field(default=False)
    echo_pool: bool = Field(default=False)

    @field_validator("url", mode="before")
    @classmethod
    def assemble_db_connection(cls, v: Optional[str], info: ValidationInfo) -> Any:
        """Build database URL from components if not provided"""
        if isinstance(v, str) and v:
            return v

        data = info.data
        hostname = data.get("hostname", "localhost")
        port = data.get("port", 5432)
        username = data.get("username", "postgres")
        password = data.get("password", "postgres")
        name = data.get("name", "erp_ai_agent_db")

        return f"postgresql://{username}:{password}@{hostname}:{port}/{name}"


class ERPIntegrationServiceSettings(BaseModel):
    """ERP Integration microservice configuration settings"""

    # Connection Settings
    host: str = Field(default="localhost")
    port: int = Field(default=5432, ge=1, le=65535)

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}"


class RedisSettings(BaseModel):
    """Redis configuration settings"""

    host: str = Field(default="localhost")
    port: int = Field(default=6379, ge=1, le=65535)
    db: int = Field(default=0, ge=0, le=15)
    password: Optional[str] = Field(default=None)
    url: Optional[str] = Field(default=None)

    # Additional Redis databases for different purposes
    db_jobs: int = Field(default=1, ge=0, le=15)
    db_cache: int = Field(default=0, ge=0, le=15)

    # Connection Settings
    socket_timeout: int = Field(default=30, ge=1)
    socket_connect_timeout: int = Field(default=30, ge=1)
    connection_pool_max_connections: int = Field(default=50, ge=1)

    @validator("url", pre=True)
    def assemble_redis_connection(cls, v: Optional[str], values: Dict[str, Any]) -> Any:
        """Build Redis URL from components if not provided"""
        if isinstance(v, str) and v:
            return v

        host = values.get("host", "localhost")
        port = values.get("port", 6379)
        db = values.get("db", 0)
        password = values.get("password")

        auth_part = f":{password}@" if password else ""
        return f"redis://{auth_part}{host}:{port}/{db}"


class SecuritySettings(BaseModel):
    """Security configuration settings"""

    secret_key: str = Field(default_factory=lambda: secrets.token_urlsafe(32))
    algorithm: str = Field(default="HS256")
    access_token_expire_minutes: int = Field(default=30, ge=1)

    # Additional security settings
    allowed_hosts: List[str] = Field(default=["*"])
    cors_origins: List[str] = Field(
        default=["http://localhost:3000", "http://localhost:8080"]
    )

    @validator("secret_key")
    def validate_secret_key(cls, v: str) -> str:
        """Ensure secret key is sufficiently long"""
        if len(v) < 32:
            raise ValueError("Secret key must be at least 32 characters long")
        return v


class SAPSettings(BaseModel):
    """SAP integration configuration"""

    base_url: AnyHttpUrl = Field(
        default=parse_obj_as(AnyHttpUrl, "http://127.0.0.1:8001")
    )
    username: str = Field(default="your_sap_username")
    password: str = Field(default="your_sap_password")
    client: str = Field(default="mock_client")
    secret: str = Field(default="mock_secret")
    api_timeout: int = Field(default=30, ge=1, le=300)

    # Document Types
    default_company_code: str = Field(default="1000")
    document_type_miro: str = Field(default="RE")
    document_type_fb60: str = Field(default="KR")

    # Connection Settings
    max_retries: int = Field(default=3, ge=0, le=10)
    retry_delay: int = Field(default=1, ge=1)


class SchedulerSettings(BaseModel):
    """Job scheduler configuration"""

    timezone: str = Field(default="UTC")
    max_workers: int = Field(default=4, ge=1, le=20)
    coalesce: bool = Field(default=True)
    max_instances: int = Field(default=1, ge=1)
    misfire_grace_time: int = Field(default=30, ge=0)

    # Job Configuration
    job_config_path: Optional[Path] = Field(default=None)

    @validator("job_config_path", pre=True)
    def validate_job_config_path(cls, v: Optional[str]) -> Optional[Path]:
        """Convert string path to Path object and validate existence"""
        if v is None:
            return None

        path = Path(v)
        if not path.exists():
            # Create default job config directory if it doesn't exist
            path.parent.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def executors_config(self) -> Dict[str, Dict[str, Any]]:
        """Get executors configuration"""
        return {"default": {"type": "threadpool", "max_workers": self.max_workers}}

    @property
    def job_defaults_config(self) -> Dict[str, Any]:
        """Get job defaults configuration"""
        return {
            "coalesce": self.coalesce,
            "max_instances": self.max_instances,
            "misfire_grace_time": self.misfire_grace_time,
        }


class MatchingSettings(BaseModel):
    """Matching engine configuration"""

    # Core Settings
    batch_size: int = Field(default=100, ge=1, le=10000)
    timeout_seconds: int = Field(default=300, ge=1)
    default_score_threshold: float = Field(default=0.8, ge=0.0, le=1.0)
    auto_approval_threshold: float = Field(default=0.95, ge=0.0, le=1.0)
    manual_review_threshold: float = Field(default=0.6, ge=0.0, le=1.0)

    # Tolerance Settings
    default_quantity_tolerance: float = Field(default=0.05, ge=0.0, le=1.0)
    default_price_tolerance: float = Field(default=0.02, ge=0.0, le=1.0)
    default_amount_tolerance: float = Field(default=0.05, ge=0.0, le=1.0)

    # PO Candidate Finding
    po_search_days: int = Field(default=365, ge=1)
    max_po_candidates: int = Field(default=50, ge=1, le=1000)
    po_vendor_match_weight: float = Field(default=0.4, ge=0.0, le=1.0)
    po_amount_match_weight: float = Field(default=0.3, ge=0.0, le=1.0)
    po_date_match_weight: float = Field(default=0.2, ge=0.0, le=1.0)
    po_material_match_weight: float = Field(default=0.1, ge=0.0, le=1.0)

    # Fuzzy Matching
    fuzzy_match_threshold: float = Field(default=0.8, ge=0.0, le=1.0)
    fuzzy_match_algorithm: str = Field(default="fuzz_ratio")

    @validator("fuzzy_match_algorithm")
    def validate_fuzzy_algorithm(cls, v: str) -> str:
        """Validate fuzzy match algorithm"""
        valid_algorithms = {"fuzz_ratio", "token_sort_ratio", "token_set_ratio"}
        if v not in valid_algorithms:
            raise ValueError(f"Algorithm must be one of: {valid_algorithms}")
        return v

    @validator("auto_approval_threshold")
    def validate_auto_approval_threshold(
        cls, v: float, values: Dict[str, Any]
    ) -> float:
        """Ensure auto approval threshold is higher than default threshold"""
        default_threshold = values.get("default_score_threshold", 0.8)
        if v <= default_threshold:
            raise ValueError(
                "Auto approval threshold must be higher than default score threshold"
            )
        return v

    @validator("manual_review_threshold")
    def validate_manual_review_threshold(
        cls, v: float, values: Dict[str, Any]
    ) -> float:
        """Ensure manual review threshold is lower than default threshold"""
        default_threshold = values.get("default_score_threshold", 0.8)
        if v >= default_threshold:
            raise ValueError(
                "Manual review threshold must be lower than default score threshold"
            )
        return v


class PipelineSettings(BaseModel):
    """Data pipeline configuration"""

    timeout: int = Field(default=3600, ge=1)
    retry_count: int = Field(default=3, ge=0, le=10)
    retry_delay: int = Field(default=60, ge=1)
    batch_size: int = Field(default=1000, ge=1, le=50000)

    # Parallel Processing
    parallel_workers: int = Field(default=4, ge=1, le=20)

    # Data Warehouse Settings
    dwh_timeout: int = Field(default=300, ge=1)
    dwh_batch_size: int = Field(default=5000, ge=1, le=100000)


class LoggingSettings(BaseModel):
    """Logging configuration"""

    level: str = Field(default="INFO")
    format: str = Field(
        default="%(asctime)s - %(name)s - %(levelname)s - [%(filename)s:%(lineno)d] - %(message)s"
    )
    file_path: Optional[Path] = Field(default=None)
    rotation: str = Field(default="midnight")
    retention_days: int = Field(default=30, ge=1, le=365)

    # File logging settings
    file_max_size_mb: int = Field(default=100, ge=1, le=1000)
    file_backup_count: int = Field(default=5, ge=1, le=50)

    @validator("level")
    def validate_log_level(cls, v: str) -> str:
        """Validate log level"""
        valid_levels = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        if v not in valid_levels:
            raise ValueError(f"Log level must be one of: {valid_levels}")
        return v

    @validator("file_path", pre=True)
    def validate_log_file_path(cls, v: Optional[str]) -> Optional[Path]:
        """Convert string path to Path object and create directories if needed"""
        if v is None:
            return None

        path = Path(v)
        path.parent.mkdir(parents=True, exist_ok=True)
        return path


class NotificationSettings(BaseModel):
    """Notification configuration"""

    # Email Settings
    email_enabled: bool = Field(default=False)
    smtp_host: Optional[str] = Field(default=None)
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_username: Optional[str] = Field(default=None)
    smtp_password: Optional[str] = Field(default=None)
    smtp_use_tls: bool = Field(default=True)
    email_from: Optional[str] = Field(default=None)
    alert_email_to: List[str] = Field(default=[])

    # Slack Settings
    slack_enabled: bool = Field(default=False)
    slack_webhook_url: Optional[AnyHttpUrl] = Field(default=None)

    @validator("alert_email_to", pre=True)
    def parse_email_list(cls, v: Union[str, List[str]]) -> List[str]:
        """Parse comma-separated email addresses"""
        if isinstance(v, str):
            return [email.strip() for email in v.split(",") if email.strip()]
        return v


class FileStorageSettings(BaseModel):
    """File storage configuration"""

    upload_dir: Path = Field(default=Path("uploads"))
    max_upload_size: int = Field(default=52428800, ge=1024)  # 50MB
    allowed_file_types: List[str] = Field(default=["xlsx", "csv", "json", "xml"])

    @validator("upload_dir", pre=True)
    def validate_upload_dir(cls, v: Union[str, Path]) -> Path:
        """Convert to Path and create directory if needed"""
        path = Path(v) if isinstance(v, str) else v
        path.mkdir(parents=True, exist_ok=True)
        return path

    @validator("allowed_file_types", pre=True)
    def parse_file_types(cls, v: Union[str, List[str]]) -> List[str]:
        """Parse comma-separated file types"""
        if isinstance(v, str):
            return [ft.strip().lower() for ft in v.split(",") if ft.strip()]
        return [ft.lower() for ft in v]


class PerformanceSettings(BaseModel):
    """Performance and monitoring configuration"""

    # Async Settings
    async_pool_size: int = Field(default=100, ge=1, le=1000)

    # HTTP Settings
    http_timeout: int = Field(default=30, ge=1, le=300)
    http_retries: int = Field(default=3, ge=0, le=10)
    http_backoff_factor: float = Field(default=0.5, ge=0.1, le=2.0)

    # Caching
    cache_ttl_seconds: int = Field(default=3600, ge=1)

    # Rate Limiting
    rate_limit_enabled: bool = Field(default=True)
    rate_limit_requests: int = Field(default=100, ge=1)
    rate_limit_window: int = Field(default=3600, ge=1)

    # Health Checks
    health_check_interval_seconds: int = Field(default=30, ge=1)
    health_check_timeout_seconds: int = Field(default=10, ge=1)

    # Monitoring
    enable_metrics: bool = Field(default=True)
    metrics_port: int = Field(default=8001, ge=1024, le=65535)


class FeatureFlags(BaseModel):
    """Feature toggle configuration"""

    enable_ml_matching: bool = Field(default=False)
    enable_advanced_fuzzy_matching: bool = Field(default=True)
    enable_parallel_processing: bool = Field(default=True)
    enable_caching: bool = Field(default=True)
    enable_metrics: bool = Field(default=True)
    enable_request_logging: bool = Field(default=True)
    docs_enabled: bool = Field(default=True)

    # Validation Settings
    validation_enabled: bool = Field(default=True)
    validation_strict_mode: bool = Field(default=False)
    validation_fail_on_error: bool = Field(default=True)


class Settings(BaseSettings):
    """Main application settings"""

    # Application Info - WITH ENV ALIASES
    app_name: str = Field(default="ERP Integration Microservice", alias="APP_NAME")
    version: str = Field(default="1.0.0", alias="VERSION")
    debug: bool = Field(default=False, alias="DEBUG")
    environment: str = Field(default="development", alias="ENVIRONMENT")

    # Server Settings - WITH ENV ALIASES
    port: int = Field(default=8000, ge=1024, le=65535, alias="PORT")
    workers: int = Field(default=1, ge=1, le=20, alias="WORKERS")
    reload: bool = Field(default=False, alias="RELOAD")

    # API Settings - WITH ENV ALIASES
    api_prefix: str = Field(default="/api/v1", alias="API_PREFIX")

    # Audit Settings - WITH ENV ALIASES
    audit_retention_days: int = Field(default=730, ge=1, alias="AUDIT_RETENTION_DAYS")
    audit_detailed_logging: bool = Field(default=True, alias="AUDIT_DETAILED_LOGGING")

    # Database Settings - WITH ENV PREFIX MAPPING
    database_hostname: str = Field(default="localhost", alias="DATABASE_HOSTNAME")
    database_port: int = Field(default=5432, alias="DATABASE_PORT")
    database_username: str = Field(default="postgres", alias="DATABASE_USERNAME")
    database_password: str = Field(default="postgres", alias="DATABASE_PASSWORD")
    database_name: str = Field(default="erp_ai_agent_db", alias="DATABASE_NAME")
    database_url: Optional[str] = Field(default=None, alias="DATABASE_URL")
    database_schema: str = Field(default="matching", alias="DATABASE_SCHEMA")
    database_pool_size: int = Field(default=5, alias="DATABASE_POOL_SIZE")
    database_pool_overflow: int = Field(default=10, alias="DATABASE_POOL_OVERFLOW")
    database_pool_timeout: int = Field(default=30, alias="DATABASE_POOL_TIMEOUT")
    database_pool_recycle: int = Field(default=3600, alias="DATABASE_POOL_RECYCLE")
    database_echo: bool = Field(default=False, alias="DATABASE_ECHO")
    database_echo_pool: bool = Field(default=False, alias="DATABASE_ECHO_POOL")

    # ERP Integration Settings - WITH ENV PREFIX MAPPING
    erp_integration_hostname: str = Field(
        default="localhost", alias="ERP_INTEGRATION_SERVICE_HOST"
    )
    erp_integration_port: int = Field(
        default=5432, alias="ERP_INTEGRATION_SERVICE_PORT"
    )

    # Redis Settings - WITH ENV PREFIX MAPPING
    redis_host: str = Field(default="localhost", alias="REDIS_HOST")
    redis_port: int = Field(default=6379, alias="REDIS_PORT")
    redis_db: int = Field(default=0, alias="REDIS_DB")
    redis_password: Optional[str] = Field(default=None, alias="REDIS_PASSWORD")
    redis_url: Optional[str] = Field(default=None, alias="REDIS_URL")
    redis_db_jobs: int = Field(default=1, alias="REDIS_DB_JOBS")
    redis_db_cache: int = Field(default=0, alias="REDIS_DB_CACHE")
    redis_socket_timeout: int = Field(default=30, alias="REDIS_SOCKET_TIMEOUT")
    redis_socket_connect_timeout: int = Field(
        default=30, alias="REDIS_SOCKET_CONNECT_TIMEOUT"
    )
    redis_max_connections: int = Field(default=50, alias="REDIS_MAX_CONNECTIONS")

    # Security Settings - WITH ENV PREFIX MAPPING
    secret_key: str = Field(
        default_factory=lambda: secrets.token_urlsafe(32), alias="SECRET_KEY"
    )
    algorithm: str = Field(default="HS256", alias="ALGORITHM")
    access_token_expire_minutes: int = Field(
        default=30, alias="ACCESS_TOKEN_EXPIRE_MINUTES"
    )
    allowed_hosts: str = Field(
        default="*", alias="ALLOWED_HOSTS"
    )  # Will be converted to list
    cors_origins: str = Field(
        default="http://localhost:3000,http://localhost:8080", alias="CORS_ORIGINS"
    )  # Will be converted to list

    # Create nested objects from flat config
    @property
    def database(self) -> DatabaseSettings:
        """Get database settings object"""
        return DatabaseSettings(
            hostname=self.database_hostname,
            port=self.database_port,
            username=self.database_username,
            password=self.database_password,
            name=self.database_name,
            url=self.database_url,
            database_schema=self.database_schema,
            pool_size=self.database_pool_size,
            pool_overflow=self.database_pool_overflow,
            pool_timeout=self.database_pool_timeout,
            pool_recycle=self.database_pool_recycle,
            echo=self.database_echo,
            echo_pool=self.database_echo_pool,
        )

    @property
    def erpintegrationservice(self) -> ERPIntegrationServiceSettings:
        """Get database settings object"""
        return ERPIntegrationServiceSettings(
            host=self.erp_integration_hostname,
            port=self.erp_integration_port,
        )

    @property
    def redis(self) -> RedisSettings:
        """Get redis settings object"""
        return RedisSettings(
            host=self.redis_host,
            port=self.redis_port,
            db=self.redis_db,
            password=self.redis_password,
            url=self.redis_url,
            db_jobs=self.redis_db_jobs,
            db_cache=self.redis_db_cache,
            socket_timeout=self.redis_socket_timeout,
            socket_connect_timeout=self.redis_socket_connect_timeout,
            connection_pool_max_connections=self.redis_max_connections,
        )

    @property
    def security(self) -> SecuritySettings:
        """Get security settings object"""
        # Parse comma-separated strings to lists
        allowed_hosts_list = (
            [h.strip() for h in self.allowed_hosts.split(",")]
            if self.allowed_hosts != "*"
            else ["*"]
        )
        cors_origins_list = [o.strip() for o in self.cors_origins.split(",")]

        return SecuritySettings(
            secret_key=self.secret_key,
            algorithm=self.algorithm,
            access_token_expire_minutes=self.access_token_expire_minutes,
            allowed_hosts=allowed_hosts_list,
            cors_origins=cors_origins_list,
        )

    # Default nested objects (simplified for now)
    @property
    def sap(self) -> SAPSettings:
        """Get SAP settings object"""
        return SAPSettings()

    @property
    def scheduler(self) -> SchedulerSettings:
        """Get scheduler settings object"""
        return SchedulerSettings()

    @property
    def matching(self) -> MatchingSettings:
        """Get matching settings object"""
        return MatchingSettings()

    @property
    def pipeline(self) -> PipelineSettings:
        """Get pipeline settings object"""
        return PipelineSettings()

    @property
    def logging(self) -> LoggingSettings:
        """Get logging settings object"""
        return LoggingSettings()

    @property
    def notifications(self) -> NotificationSettings:
        """Get notifications settings object"""
        return NotificationSettings()

    @property
    def file_storage(self) -> FileStorageSettings:
        """Get file storage settings object"""
        return FileStorageSettings()

    @property
    def performance(self) -> PerformanceSettings:
        """Get performance settings object"""
        return PerformanceSettings()

    @property
    def features(self) -> FeatureFlags:
        """Get feature flags object"""
        return FeatureFlags()

    # FIXED MODEL CONFIG - Allow extra fields and use proper env file
    model_config = {
        "env_file": str(ENV_FILE),
        "env_file_encoding": "utf-8",
        "case_sensitive": False,  # Changed to False for easier mapping
        "validate_assignment": True,
        "extra": "ignore",  # CRITICAL: Ignore extra fields instead of forbidding them
        "populate_by_name": True,  # Allow population by field name AND alias
    }

    @validator("environment")
    def validate_environment(cls, v: str) -> str:
        """Validate environment value"""
        valid_environments = {"development", "production", "testing"}
        if v not in valid_environments:
            raise ValueError(f"Environment must be one of: {valid_environments}")
        return v

    @property
    def is_development(self) -> bool:
        """Check if running in development mode"""
        return self.environment == "development"

    @property
    def is_production(self) -> bool:
        """Check if running in production mode"""
        return self.environment == "production"

    @property
    def is_testing(self) -> bool:
        """Check if running in testing mode"""
        return self.environment == "testing"


class DevelopmentSettings(Settings):
    """Development environment specific settings"""

    debug: bool = True
    reload: bool = True


class ProductionSettings(Settings):
    """Production environment specific settings"""

    debug: bool = False
    workers: int = 4


class TestingSettings(Settings):
    """Testing environment specific settings"""

    debug: bool = True


# Settings factory function
@lru_cache()
def get_settings() -> Settings:
    """Get cached settings instance"""
    return Settings()


def get_settings_by_environment(environment: str = "development") -> Settings:
    """
    Get settings based on environment

    Args:
        environment: Environment name (development, production, testing)

    Returns:
        Settings instance for the specified environment
    """
    settings_map: dict[str, Type[Settings]] = {
        "development": DevelopmentSettings,
        "production": ProductionSettings,
        "testing": TestingSettings,
    }

    settings_class = settings_map.get(environment, DevelopmentSettings)
    return settings_class()


def get_current_settings() -> Settings:
    """Get settings for current environment"""
    import os

    environment = os.getenv("ENVIRONMENT", "development")
    return get_settings_by_environment(environment)


# Export main settings instance
settings = get_current_settings()
