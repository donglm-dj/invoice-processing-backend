from datetime import datetime, timezone
from typing import Any, Dict, Optional

from app.core.logger import get_logger
from app.pipelines.inbound.pipeline_good_receipt import GRIngestionPipeline
from app.pipelines.inbound.pipeline_material import MaterialIngestionPipeline
from app.pipelines.inbound.pipeline_purchase_order import POIngestionPipeline
from app.pipelines.inbound.pipeline_vendor import VendorIngestionPipeline


class IngestionService:
    """
    Service layer for executing ingestion pipelines
    Provides a clean interface between API endpoints and pipeline layer
    """

    def __init__(self):
        self.logger = get_logger("IngestionService")

    def _extract_config_info(self, pipeline_config: Dict[str, Any]) -> tuple:
        """
        Extract common configuration information from pipeline_config

        Args:
            pipeline_config: Pipeline configuration with job_info, job_parameters, execution_id

        Returns:
            Tuple of (job_info, job_parameters, execution_id, job_id)
        """
        job_info = pipeline_config.get("job_info", {})
        job_parameters = pipeline_config.get("job_parameters", {})
        execution_id = pipeline_config.get("execution_id") or ""
        job_id = job_info.get("job_id")

        return job_info, job_parameters, execution_id, job_id

    def _build_success_response(
        self, job_id: str, execution_id: str, stats: Dict[str, Any], message: str
    ) -> Dict[str, Any]:
        """
        Build standardized success response

        Args:
            job_id: Job identifier
            execution_id: Execution identifier
            stats: Pipeline execution statistics
            message: Success message

        Returns:
            Standardized success response dictionary
        """
        return {
            "status": "completed",
            "message": message,
            "job_id": job_id,
            "execution_id": execution_id,
            "stats": stats,
            "completed_at": datetime.now(timezone.utc).isoformat(),
        }

    def _build_failure_response(
        self,
        job_id: str,
        error: str,
        message: str,
        execution_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Build standardized failure response

        Args:
            job_id: Job identifier
            error: Error message/details
            message: Failure message
            execution_id: Optional execution identifier

        Returns:
            Standardized failure response dictionary
        """
        response = {
            "status": "failed",
            "message": message,
            "error": error,
            "job_id": job_id,
            "failed_at": datetime.now(timezone.utc).isoformat(),
        }

        if execution_id:
            response["execution_id"] = execution_id

        return response

    async def execute_po_ingestion(
        self, pipeline_config: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Execute Purchase Order ingestion pipeline

        Args:
            pipeline_config: Pipeline configuration including:
                - job_info: Job metadata (job_id, job_name, job_type, execution_type)
                - job_parameters: Pipeline parameters (start_date, end_date, company_code, batch_size)
                - execution_id: Unique execution identifier

        Returns:
            Dict containing execution result with status, stats, and timing info
        """
        job_info, job_parameters, execution_id, job_id = self._extract_config_info(
            pipeline_config
        )

        try:
            self.logger.info(
                f"Starting PO ingestion for job {job_id} with parameters: {job_parameters}"
            )

            # Create and execute pipeline
            pipeline = POIngestionPipeline()
            result = await pipeline.run(pipeline_config=pipeline_config)

            # Process result
            if isinstance(result, dict) and result.get("status") == "success":
                stats = result.get("stats", {})
                self.logger.info(
                    f"PO ingestion completed successfully for job {job_id}: {stats}"
                )
                return self._build_success_response(
                    job_id=job_id,
                    execution_id=execution_id,
                    stats=stats,
                    message="PO ingestion completed successfully",
                )
            else:
                error_msg = (
                    result.get("error", "Unknown error")
                    if isinstance(result, dict)
                    else "Pipeline execution failed"
                )
                self.logger.error(f"PO ingestion failed for job {job_id}: {error_msg}")
                return self._build_failure_response(
                    job_id=job_id,
                    execution_id=execution_id,
                    error=error_msg,
                    message="PO ingestion failed",
                )

        except Exception as e:
            self.logger.error(
                f"Error executing PO ingestion for job {job_id}: {str(e)}",
                exc_info=True,
            )
            return self._build_failure_response(
                job_id=job_id,
                execution_id=execution_id,
                error=str(e),
                message="PO ingestion failed with exception",
            )

    async def execute_gr_ingestion(
        self, pipeline_config: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Execute Goods Receipt ingestion pipeline

        Args:
            pipeline_config: Pipeline configuration including:
                - job_info: Job metadata (job_id, job_name, job_type, execution_type)
                - job_parameters: Pipeline parameters (start_date, end_date, company_code,
                  purchase_order, material_doc, batch_size)
                - execution_id: Unique execution identifier

        Returns:
            Dict containing execution result with status, stats, and timing info
        """
        job_info, job_parameters, execution_id, job_id = self._extract_config_info(
            pipeline_config
        )

        try:
            self.logger.info(
                f"Starting GR ingestion for job {job_id} with parameters: {job_parameters}"
            )

            # Create and execute pipeline
            pipeline = GRIngestionPipeline()
            result = await pipeline.run(pipeline_config=pipeline_config)

            # Process result
            if isinstance(result, dict) and result.get("status") == "success":
                stats = result.get("stats", {})
                self.logger.info(
                    f"GR ingestion completed successfully for job {job_id}: {stats}"
                )
                return self._build_success_response(
                    job_id=job_id,
                    execution_id=execution_id,
                    stats=stats,
                    message="GR ingestion completed successfully",
                )
            else:
                error_msg = (
                    result.get("error", "Unknown error")
                    if isinstance(result, dict)
                    else "Pipeline execution failed"
                )
                self.logger.error(f"GR ingestion failed for job {job_id}: {error_msg}")
                return self._build_failure_response(
                    job_id=job_id,
                    execution_id=execution_id,
                    error=error_msg,
                    message="GR ingestion failed",
                )

        except Exception as e:
            self.logger.error(
                f"Error executing GR ingestion for job {job_id}: {str(e)}",
                exc_info=True,
            )
            return self._build_failure_response(
                job_id=job_id,
                execution_id=execution_id,
                error=str(e),
                message="GR ingestion failed with exception",
            )

    async def execute_vendor_ingestion(
        self, pipeline_config: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Execute Vendor master data ingestion pipeline

        Args:
            pipeline_config: Pipeline configuration including:
                - job_info: Job metadata (job_id, job_name, job_type, execution_type)
                - job_parameters: Pipeline parameters (last_change_date, batch_size)
                - execution_id: Unique execution identifier

        Returns:
            Dict containing execution result with status, stats, and timing info
        """
        job_info, job_parameters, execution_id, job_id = self._extract_config_info(
            pipeline_config
        )

        try:
            self.logger.info(
                f"Starting Vendor ingestion for job {job_id} with parameters: {job_parameters}"
            )

            # Create and execute pipeline
            pipeline = VendorIngestionPipeline()
            result = await pipeline.run(pipeline_config=pipeline_config)

            # Process result
            if isinstance(result, dict) and result.get("status") == "success":
                stats = result.get("stats", {})
                self.logger.info(
                    f"Vendor ingestion completed successfully for job {job_id}: {stats}"
                )
                return self._build_success_response(
                    job_id=job_id,
                    execution_id=execution_id,
                    stats=stats,
                    message="Vendor ingestion completed successfully",
                )
            else:
                error_msg = (
                    result.get("error", "Unknown error")
                    if isinstance(result, dict)
                    else "Pipeline execution failed"
                )
                self.logger.error(
                    f"Vendor ingestion failed for job {job_id}: {error_msg}"
                )
                return self._build_failure_response(
                    job_id=job_id,
                    execution_id=execution_id,
                    error=error_msg,
                    message="Vendor ingestion failed",
                )

        except Exception as e:
            self.logger.error(
                f"Error executing Vendor ingestion for job {job_id}: {str(e)}",
                exc_info=True,
            )
            return self._build_failure_response(
                job_id=job_id,
                execution_id=execution_id,
                error=str(e),
                message="Vendor ingestion failed with exception",
            )

    async def execute_material_ingestion(
        self, pipeline_config: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Execute Material master data ingestion pipeline

        Args:
            pipeline_config: Pipeline configuration including:
                - job_info: Job metadata (job_id, job_name, job_type, execution_type)
                - job_parameters: Pipeline parameters (created_date, updated_date,
                  material_type, material_group, material_code, batch_size)
                - execution_id: Unique execution identifier

        Returns:
            Dict containing execution result with status, stats, and timing info
        """
        job_info, job_parameters, execution_id, job_id = self._extract_config_info(
            pipeline_config
        )

        try:
            self.logger.info(
                f"Starting Material ingestion for job {job_id} with parameters: {job_parameters}"
            )

            # Create and execute pipeline
            pipeline = MaterialIngestionPipeline()
            result = await pipeline.run(pipeline_config=pipeline_config)

            # Process result
            if isinstance(result, dict) and result.get("status") == "success":
                stats = result.get("stats", {})
                self.logger.info(
                    f"Material ingestion completed successfully for job {job_id}: {stats}"
                )
                return self._build_success_response(
                    job_id=job_id,
                    execution_id=execution_id,
                    stats=stats,
                    message="Material ingestion completed successfully",
                )
            else:
                error_msg = (
                    result.get("error", "Unknown error")
                    if isinstance(result, dict)
                    else "Pipeline execution failed"
                )
                self.logger.error(
                    f"Material ingestion failed for job {job_id}: {error_msg}"
                )
                return self._build_failure_response(
                    job_id=job_id,
                    execution_id=execution_id,
                    error=error_msg,
                    message="Material ingestion failed",
                )

        except Exception as e:
            self.logger.error(
                f"Error executing Material ingestion for job {job_id}: {str(e)}",
                exc_info=True,
            )
            return self._build_failure_response(
                job_id=job_id,
                execution_id=execution_id,
                error=str(e),
                message="Material ingestion failed with exception",
            )
