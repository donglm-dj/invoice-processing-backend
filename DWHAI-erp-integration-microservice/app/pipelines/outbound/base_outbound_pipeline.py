from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Any, Dict, Optional, TypedDict
from uuid import uuid4

from app.core.logger import get_logger
from app.database.connection import get_db
from app.services.pipeline_logging_service import PipelineLoggingService


class OutboundPipelineStats(TypedDict):
    """Statistics for outbound pipeline execution"""

    processed: int
    posted: int
    failed: int
    retried: int
    start_time: Optional[datetime]
    end_time: Optional[datetime]
    duration_seconds: Optional[float]


class BaseOutboundPipeline(ABC):
    """
    Base class for Outbound pipelines (Main -> External Systems like SAP)
    Provides common logging, error handling, and metrics tracking
    """

    def __init__(self, pipeline_name: str):
        self.pipeline_name = pipeline_name
        self.logger = get_logger(f"Pipeline.{pipeline_name}")
        self.stats: OutboundPipelineStats = {
            "processed": 0,
            "posted": 0,
            "failed": 0,
            "retried": 0,
            "start_time": None,
            "end_time": None,
            "duration_seconds": None,
        }

    @abstractmethod
    async def get_pending_records(self, parameters: Dict[str, Any]) -> Any:
        """
        Get records ready for posting to external system

        Args:
            parameters: Job parameters (from job_parameters in config)

        Returns:
            List of records or any structure needed for processing
        """
        pass

    @abstractmethod
    async def process_records(self, records: Any, parameters: Dict[str, Any]) -> None:
        """
        Process and post records to external system
        Updates self.stats during execution

        Args:
            records: Records to process
            parameters: Job parameters (from job_parameters in config)
        """
        pass

    async def run(self, pipeline_config: Dict[str, Any]) -> Dict[str, Any]:
        """
        Main outbound pipeline execution with error handling and logging

        Expected config structure:
        {
            "job_info": {
                "job_id": "outbound_po_job",
                "job_name": "Purchase Order Posting",
                "job_type": "pipeline",
                "execution_type": "scheduled"
            },
            "job_parameters": {
                "batch_size": 100,
                "max_concurrent": 5,
                "sap_client": "100"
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
                f"Starting outbound pipeline {self.pipeline_name} "
                f"(execution_id: {execution_id}, job_id: {job_id}, "
                f"type: {execution_type})"
            )

            # Get pending records - pass only job_parameters
            pending_records = await self.get_pending_records(job_parameters)

            if not pending_records:
                self.logger.info("No pending records found for posting")
                final_status = "SUCCESS"
                return self._build_result("success", "No pending records found")

            # Log number of records found
            record_count = (
                len(pending_records) if isinstance(pending_records, list) else 1
            )
            self.logger.info(f"Found {record_count} records ready for posting")

            # Process records (stats updated internally) - pass only job_parameters
            await self.process_records(pending_records, job_parameters)

            final_status = "SUCCESS"

            message = (
                f"Processed {self.stats['processed']} records: "
                f"{self.stats['posted']} posted, "
                f"{self.stats['failed']} failed, "
                f"{self.stats['retried']} retried"
            )

            return self._build_result("success", message)

        except Exception as e:
            final_status = "FAILED"
            error_message = str(e)

            self.logger.error(
                f"Outbound pipeline {self.pipeline_name} failed: {error_message}",
                exc_info=True,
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
                "processed": self.stats["processed"],
                "posted": self.stats["posted"],
                "failed": self.stats["failed"],
                "retried": self.stats["retried"],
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
                f"Outbound pipeline {self.pipeline_name} completed in "
                f"{self.stats['duration_seconds']:.2f}s with status {final_status} - "
                f"Processed: {self.stats['processed']}, "
                f"Posted: {self.stats['posted']}, "
                f"Failed: {self.stats['failed']}, "
                f"Retried: {self.stats['retried']}"
            )

            # Close DB session
            db_session.close()

    def _build_result(
        self, status: str, message: Optional[str] = None
    ) -> Dict[str, Any]:
        """Build standardized result dict"""
        return {
            "pipeline": self.pipeline_name,
            "status": status,
            "message": message,
            "stats": self.stats,
            "error": message if status == "error" else None,
        }
