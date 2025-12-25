# app/config/settings.py

"""
Configuration management using Pydantic Settings
"""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings"""

    # App Config
    APP_NAME: str = "Invoice Verification Service"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = False

    # Database
    POSTGRES_HOST: str = "localhost"
    POSTGRES_PORT: int = 5432
    POSTGRES_DB: str = "erp_ai_agent_db"
    POSTGRES_USER: str = "postgres"
    POSTGRES_PASSWORD: str = "postgres"
    DATABASE_SCHEMA: str = "integration"
    DB_POOL_SIZE: int = 5
    DB_MAX_OVERFLOW: int = 10

    # Captcha Solver Configuration
    CAPTCHA_SOLVER_TYPE: str = Field(
        default="tesseract",
        description="Captcha solver strategy: openai, tesseract, easyocr, manual, auto",
    )

    # OpenAI Configuration (for captcha solving)
    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = "gpt-4o-mini"  # Changed to gpt-4o-mini (cheaper)
    CAPTCHA_MAX_TOKENS: int = 50  # Increased for better captcha response

    # Selenium
    SELENIUM_HEADLESS: bool = True
    SELENIUM_TIMEOUT: int = 10
    PAGE_LOAD_TIMEOUT: int = 30

    # GDT URLs
    GDT_INVOICE_URL: str = "https://hoadondientu.gdt.gov.vn/"
    GDT_BUSINESS_URL: str = "https://tracuunnt.gdt.gov.vn/tcnnt/mstdn.jsp#"

    # Retry Config
    MAX_RETRY_ATTEMPTS: int = 3
    RETRY_DELAY_SECONDS: int = 2
    CAPTCHA_RETRY_ATTEMPTS: int = 3

    # Processing
    BATCH_SIZE: int = 10
    MAX_CONCURRENT_WORKERS: int = 3

    # Logging
    LOG_LEVEL: str = "INFO"
    LOG_FORMAT: str = "json"  # json or text

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", case_sensitive=True
    )

    @property
    def database_url(self) -> str:
        """Construct database URL for SQLAlchemy"""
        return (
            f"postgresql+asyncpg://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}"
            f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
        )

    @property
    def database_url_sync(self) -> str:
        """Construct sync database URL"""
        return (
            f"postgresql://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}"
            f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
        )


@lru_cache()
def get_settings() -> Settings:
    """Get cached settings instance"""
    return Settings()


# Create global settings instance
settings = get_settings()
