from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Any, Dict, Generic, List, Optional, TypedDict, TypeVar
from uuid import uuid4

from app.core.logger import get_logger
from app.database.connection import get_db
from app.datavalidation.quality_engine import DataQualityEngine
from app.services.pipeline_logging_service import PipelineLoggingService

TExtract = TypeVar("TExtract")
TValidated = TypeVar("TValidated")
TLoadResult = TypeVar("TLoadResult")


class PipelineStats(TypedDict):
    extracted: int
    validated: int
    loaded: int
    failed: int
    start_time: Optional[datetime]
    end_time: Optional[datetime]
    duration_seconds: Optional[float]


class TransformStats(TypedDict):
    created: int
    updated: int
    skipped: int
    failed: int
    start_time: Optional[datetime]
    end_time: Optional[datetime]
    duration_seconds: Optional[float]


def count_records(raw_data: List[Any]) -> int:
    """Helper để đếm số record trong batch"""
    if not raw_data:
        return 0

    # Nếu raw_data = [{"headers": [...], "items": [...]}]
    if (
        isinstance(raw_data[0], dict)
        and "headers" in raw_data[0]
        and "items" in raw_data[0]
    ):
        total = 0
        for batch in raw_data:
            total += len(batch.get("headers", []))
        return total

    return len(raw_data)


# ==============================================================
# BaseIngestionPipeline - Base class for Ingestion operations
# ==============================================================


class BaseIngestionPipeline(Generic[TExtract, TValidated, TLoadResult], ABC):
    def __init__(self, pipeline_name: str):
        self.pipeline_name = pipeline_name
        self.logger = get_logger(f"Pipeline.{pipeline_name}")
        self.quality_engine = DataQualityEngine()
        self.stats: PipelineStats = {
            "extracted": 0,
            "validated": 0,
            "loaded": 0,
            "failed": 0,
            "start_time": None,
            "end_time": None,
            "duration_seconds": None,
        }

    @abstractmethod
    async def extract(self, parameters: Dict[str, Any]) -> List[TExtract]:
        """
        Extract data from source

        Args:
            parameters: Job parameters (from job_parameters in config)
        """
        pass

    @abstractmethod
    async def validate(self, data: List[TExtract]) -> List[TValidated]:
        """Validate extracted data"""
        pass

    @abstractmethod
    async def load_to_staging(
        self, data: List[TValidated], user_id: str
    ) -> TLoadResult:
        """Load validated data to staging table"""
        pass

    async def run(self, pipeline_config: Dict[str, Any]) -> Dict[str, Any]:
        """
        Main pipeline execution with error handling and logging

        Expected config structure:
        {
            "job_info": {
                "job_id": "ingestion_po_job",
                "job_name": "Purchase Order Ingestion",
                "job_type": "pipeline",
                "execution_type": "scheduled"
            },
            "job_parameters": {
                "start_date": "yesterday",
                "end_date": "today",
                "batch_size": 1000
            },
            "execution_id": "uuid..."  # Added by execute_pipeline_job
        }
        """
        db_session = next(get_db())
        logging_service = PipelineLoggingService(db_session)

        # Extract job info and parameters
        job_info = pipeline_config.get("job_info", {})
        job_parameters = pipeline_config.get("job_parameters", {})

        job_id = job_info.get("job_id", f"unknown_{self.pipeline_name}")
        execution_type = job_info.get("execution_type", "manual")
        run_as_user = job_info.get("run_as_user", "system")

        # Prepare execution context
        execution_id = pipeline_config.get("execution_id") or uuid4()

        start_time_utc = datetime.now(timezone.utc)
        self.stats["start_time"] = start_time_utc

        final_status = "UNKNOWN"
        error_message = None

        try:
            # Log START to PostgreSQL
            logging_service.start_pipeline_execution(
                pipeline_name=self.pipeline_name,
                pipeline_config=pipeline_config,
                execution_id=execution_id,
            )

            self.logger.info(
                f"Starting pipeline {self.pipeline_name} "
                f"(execution_id: {execution_id}, job_id: {job_id}, "
                f"type: {execution_type})"
            )

            # Extract phase - pass only job_parameters
            raw_data = await self.extract(parameters=job_parameters)
            self.stats["extracted"] = count_records(raw_data)
            self.logger.info(f"Extracted {self.stats['extracted']} records")

            if not raw_data:
                self.logger.warning("No data extracted, pipeline completed")
                final_status = "SUCCESS"
                return self._build_result("success")

            # Validate phase
            validated_data = await self.validate(raw_data)
            self.stats["validated"] = count_records(validated_data)
            self.stats["failed"] = self.stats["extracted"] - self.stats["validated"]

            self.logger.info(
                f"Validated {self.stats['validated']} records, "
                f"failed {self.stats['failed']}"
            )

            # Load phase
            if validated_data:
                success = await self.load_to_staging(
                    data=validated_data, user_id=run_as_user
                )
                if success:
                    self.stats["loaded"] = count_records(validated_data)
                    self.logger.info(
                        f"Loaded {self.stats['loaded']} records to staging"
                    )
                else:
                    raise Exception("Failed to load data to staging")

            final_status = "SUCCESS"
            return self._build_result("success")

        except Exception as e:
            final_status = "FAILED"
            error_message = str(e)

            self.logger.error(
                f"Pipeline {self.pipeline_name} failed: {error_message}", exc_info=True
            )

            return self._build_result("error", error_message)

        finally:
            # Calculate metrics
            end_time_utc = datetime.now(timezone.utc)
            self.stats["end_time"] = end_time_utc
            self.stats["duration_seconds"] = (
                end_time_utc - start_time_utc
            ).total_seconds()

            # Prepare final metrics for logging
            final_metrics = {
                "extracted": self.stats["extracted"],
                "validated": self.stats["validated"],
                "loaded": self.stats["loaded"],
                "failed": self.stats["failed"],
            }

            # Log COMPLETE to PostgreSQL
            logging_service.complete_pipeline_execution(
                execution_id=execution_id,
                status=final_status,
                error_message=error_message,
                error_details=error_message,
                final_metrics=final_metrics,
            )

            self.logger.info(
                f"Pipeline {self.pipeline_name} completed in "
                f"{self.stats['duration_seconds']:.2f}s with status {final_status}"
            )

            # Close DB session
            db_session.close()

    def _build_result(self, status: str, error: Optional[str] = None) -> Dict[str, Any]:
        return {
            "pipeline": self.pipeline_name,
            "status": status,
            "stats": self.stats,
            "error": error,
        }


# ==============================================================
# BaseTransformPipeline - Base class for Transform operations
# ==============================================================


class BaseTransformPipeline(ABC):
    """
    Base class for Transform pipelines (Staging -> Main)
    Provides common logging, error handling, and transaction management
    """

    def __init__(self, pipeline_name: str):
        self.pipeline_name = pipeline_name
        self.logger = get_logger(f"Pipeline.{pipeline_name}")
        self.stats: TransformStats = {
            "created": 0,
            "updated": 0,
            "skipped": 0,
            "failed": 0,
            "start_time": None,
            "end_time": None,
            "duration_seconds": None,
        }

    @abstractmethod
    async def extract_from_staging(self, db_session, limit: int) -> Dict[str, Any]:
        """Extract unprocessed data from staging tables"""
        pass

    @abstractmethod
    async def transform_and_load(
        self,
        db_session,
        staging_data: Dict[str, Any],
        merge_strategy: str,
        user_id: str,
    ) -> None:
        """
        Transform staging data and load to main tables
        Updates self.stats during execution
        """
        pass

    @abstractmethod
    async def mark_processed(
        self, db_session, processed_keys: List[Any], user_id: str
    ) -> None:
        """Mark staging records as processed"""
        pass

    async def run(self, pipeline_config: Dict[str, Any]) -> Dict[str, Any]:
        """
        Main transform execution with error handling and logging

        Expected config structure:
        {
            "job_info": {
                "job_id": "transform_po_job",
                "job_name": "Purchase Order Transform",
                "job_type": "pipeline",
                "execution_type": "scheduled"
            },
            "job_parameters": {
                "batch_size": 1000,
                "merge_strategy": "overwrite"
            },
            "execution_id": "uuid..."  # Added by execute_pipeline_job
        }
        """
        db_session = next(get_db())
        logging_service = PipelineLoggingService(db_session)

        # Extract job info and parameters
        job_info = pipeline_config.get("job_info", {})
        job_parameters = pipeline_config.get("job_parameters", {})

        job_id = job_info.get("job_id", f"unknown_{self.pipeline_name}")
        execution_type = job_info.get("execution_type", "manual")
        run_as_user = job_info.get("run_as_user", "system")

        # Get execution parameters
        merge_strategy = job_parameters.get("merge_strategy", "overwrite")
        batch_size = job_parameters.get("batch_size", 1000)

        # Prepare execution context
        execution_id = pipeline_config.get("execution_id") or uuid4()

        start_time_utc = datetime.now(timezone.utc)
        self.stats["start_time"] = start_time_utc

        final_status = "UNKNOWN"
        error_message = None

        try:
            # Log START
            logging_service.start_pipeline_execution(
                pipeline_name=self.pipeline_name,
                pipeline_config=pipeline_config,
                execution_id=execution_id,
            )

            self.logger.info(
                f"Starting transform pipeline {self.pipeline_name} "
                f"(execution_id: {execution_id}, job_id: {job_id}, "
                f"type: {execution_type}, strategy: {merge_strategy})"
            )

            # Extract from staging
            staging_data = await self.extract_from_staging(db_session, batch_size)

            if not staging_data:
                self.logger.info("No unprocessed staging data found.")
                final_status = "SUCCESS"
                return self._build_result("success")

            # Transform and load
            await self.transform_and_load(
                db_session=db_session,
                staging_data=staging_data,
                merge_strategy=merge_strategy,
                user_id=run_as_user,
            )

            final_status = "SUCCESS"
            return self._build_result("success")

        except Exception as e:
            final_status = "FAILED"
            error_message = str(e)

            self.logger.error(
                f"Transform pipeline {self.pipeline_name} failed: {error_message}",
                exc_info=True,
            )

            return self._build_result("error", error_message)

        finally:
            end_time_utc = datetime.now(timezone.utc)
            self.stats["end_time"] = end_time_utc
            self.stats["duration_seconds"] = (
                end_time_utc - start_time_utc
            ).total_seconds()

            final_metrics = {
                "created": self.stats["created"],
                "updated": self.stats["updated"],
                "skipped": self.stats["skipped"],
                "failed": self.stats["failed"],
            }

            # Log COMPLETE
            logging_service.complete_pipeline_execution(
                execution_id=execution_id,
                status=final_status,
                error_message=error_message,
                error_details=error_message,
                final_metrics=final_metrics,
            )

            self.logger.info(
                f"Transform pipeline {self.pipeline_name} completed in "
                f"{self.stats['duration_seconds']:.2f}s with status {final_status} - "
                f"Created: {self.stats['created']}, Updated: {self.stats['updated']}, "
                f"Skipped: {self.stats['skipped']}, Failed: {self.stats['failed']}"
            )

            db_session.close()

    def _build_result(self, status: str, error: Optional[str] = None) -> Dict[str, Any]:
        return {
            "pipeline": self.pipeline_name,
            "status": status,
            "stats": self.stats,
            "error": error,
        }
