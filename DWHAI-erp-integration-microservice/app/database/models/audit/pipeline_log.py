import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, Column, DateTime, Index, Integer, Numeric, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.config import settings
from app.database.models.base import BaseORM


class PipelineLog(BaseORM):
    """Pipeline execution audit log"""

    __tablename__ = "log_pipeline_execution"

    execution_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    execution_type = Column(String(30), nullable=False)
    run_as_user: Mapped[str] = mapped_column(
        String(50), nullable=False, default="system"
    )

    job_id = Column(String(50), nullable=False)
    job_type = Column(String(30), nullable=False)
    pipeline_name = Column(String(50), nullable=False)
    status = Column(String(20), nullable=False)  # RUNNING, SUCCESS, FAILED
    start_time = Column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
    end_time = Column(DateTime(timezone=True))
    duration_seconds = Column(Integer)

    # Metrics
    records_extracted = Column(Integer, default=0)
    records_validated = Column(Integer, default=0)
    records_loaded = Column(Integer, default=0)
    records_failed = Column(Integer, default=0)
    records_created = Column(Integer, default=0)
    records_updated = Column(Integer, default=0)
    records_skipped = Column(Integer, default=0)

    # Details
    config_snapshot = Column(JSON, nullable=True)
    error_message = Column(Text)
    error_details = Column(Text)

    __table_args__ = (
        Index("idx_pipeline_execution_name_time", "pipeline_name", "start_time"),
        Index("idx_pipeline_execution_execution_id", "execution_id"),
        Index("idx_pipeline_execution_status", "status"),
        {"schema": settings.DATABASE_SCHEMA},
    )


class DataQualityLog(BaseORM):
    """Data quality validation results"""

    __tablename__ = "log_data_quality_check"

    pipeline_execution_id = Column(String(36), nullable=False)
    table_name = Column(String(50), nullable=False)
    rule_name = Column(String(100), nullable=False)
    rule_type = Column(String(20), nullable=False)  # VALIDATION, BUSINESS_RULE, etc.

    # Results
    total_records = Column(Integer, nullable=False)
    passed_records = Column(Integer, nullable=False)
    failed_records = Column(Integer, nullable=False)
    pass_rate = Column(Numeric(5, 2))  # Percentage

    # Details
    severity = Column(String(10), default="ERROR")  # INFO, WARNING, ERROR, CRITICAL
    error_details = Column(Text)
    sample_failed_records = Column(Text)  # JSON array of sample failed records

    __table_args__ = (
        Index(
            "idx_data_quality_check_execution_table",
            "pipeline_execution_id",
            "table_name",
        ),
        Index("idx_data_quality_check_rule_name", "rule_name"),
        Index("idx_data_quality_check_severity", "severity"),
        {"schema": settings.DATABASE_SCHEMA},
    )
