from datetime import datetime, timezone
from typing import Any, Dict, Optional

from app.core.logger import get_logger
from app.database.connection import get_db
from app.database.repositories.repository_goods_receipt import GRStagingRepository
from app.database.repositories.repository_purchase_order import POStagingRepository
from app.pipelines.inbound.pipeline_good_receipt import GRTransformPipeline
from app.pipelines.inbound.pipeline_material import MaterialTransformPipeline
from app.pipelines.inbound.pipeline_purchase_order import POTransformPipeline
from app.pipelines.inbound.pipeline_vendor import VendorTransformPipeline


class TransformService:
    """
    Service layer for executing transform pipelines
    Provides a clean interface between API endpoints and pipeline layer
    """

    def __init__(self):
        self.logger = get_logger("TransformService")

    # =============================================================================
    # SHARED HELPER METHODS
    # =============================================================================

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
        execution_id = pipeline_config.get("execution_id")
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
        self, job_id: str, error: str, message: str, execution_id: Optional[str] = None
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

    # =============================================================================
    # PURCHASE ORDER TRANSFORM METHODS
    # =============================================================================

    async def execute_po_transform(
        self, pipeline_config: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Execute Purchase Order transform pipeline

        Args:
            pipeline_config: Pipeline configuration including:
                - job_info: Job metadata (job_id, job_name, job_type, execution_type)
                - job_parameters: Pipeline parameters (batch_id, limit, merge_strategy)
                - execution_id: Unique execution identifier

        Returns:
            Dict containing execution result with status, stats, and timing info
        """
        job_info, job_parameters, execution_id, job_id = self._extract_config_info(
            pipeline_config
        )

        try:
            self.logger.info(
                f"Starting PO transform for job {job_id} with parameters: {job_parameters}"
            )

            # Create and execute pipeline
            pipeline = POTransformPipeline()

            result = await pipeline.run(pipeline_config=pipeline_config)

            # Process result
            if isinstance(result, dict) and result.get("status") == "success":
                stats = result.get("stats", {})
                self.logger.info(
                    f"PO transform completed successfully for job {job_id}: {stats}"
                )
                return self._build_success_response(
                    job_id=job_id,
                    execution_id=execution_id,
                    stats=stats,
                    message="PO transform completed successfully",
                )
            else:
                error_msg = (
                    result.get("error", "Unknown error")
                    if isinstance(result, dict)
                    else "Pipeline execution failed"
                )
                self.logger.error(f"PO transform failed for job {job_id}: {error_msg}")
                return self._build_failure_response(
                    job_id=job_id,
                    execution_id=execution_id,
                    error=error_msg,
                    message="PO transform failed",
                )

        except Exception as e:
            self.logger.error(
                f"Error executing PO transform for job {job_id}: {str(e)}",
                exc_info=True,
            )
            return self._build_failure_response(
                job_id=job_id,
                execution_id=execution_id,
                error=str(e),
                message="PO transform failed with exception",
            )

    def get_po_staging_status(self) -> Dict[str, Any]:
        """Get status of PO data in staging tables"""
        db = next(get_db())
        try:
            staging_repo = POStagingRepository(db)

            unprocessed_count = staging_repo.get_unprocessed_count()
            processed_count = staging_repo.get_processed_count()
            total_count = unprocessed_count + processed_count

            staging_stats = staging_repo.get_staging_stats()

            return {
                "staging_status": {
                    "total_records": total_count,
                    "unprocessed_records": unprocessed_count,
                    "processed_records": processed_count,
                    "ready_for_transform": unprocessed_count > 0,
                },
                "detailed_stats": staging_stats,
                "message": "PO staging status retrieved successfully",
                "retrieved_at": datetime.now(timezone.utc).isoformat(),
            }
        finally:
            db.close()

    def get_po_available_batches(self) -> Dict[str, Any]:
        """Get list of PO batch IDs available for transformation"""
        db = next(get_db())
        try:
            staging_repo = POStagingRepository(db)
            batch_ids = staging_repo.get_unprocessed_batch_ids()

            return {
                "available_batches": batch_ids,
                "total_batches": len(batch_ids),
                "message": "Available PO batches retrieved successfully",
                "retrieved_at": datetime.now(timezone.utc).isoformat(),
            }
        finally:
            db.close()

    def cleanup_failed_po_transforms(self) -> Dict[str, Any]:
        """Cleanup failed PO transform attempts (reset processed flags)"""
        db = next(get_db())
        try:
            staging_repo = POStagingRepository(db)
            reset_stats = staging_repo.reset_failed_transforms()

            return {
                "message": f"Reset {reset_stats['total_reset']} failed PO transform records",
                "reset_stats": reset_stats,
                "reset_at": datetime.now(timezone.utc).isoformat(),
            }
        finally:
            db.close()

    # =============================================================================
    # GOODS RECEIPT TRANSFORM METHODS
    # =============================================================================

    async def execute_gr_transform(
        self, pipeline_config: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Execute Goods Receipt transform pipeline

        Args:
            pipeline_config: Pipeline configuration including:
                - job_info: Job metadata (job_id, job_name, job_type, execution_type)
                - job_parameters: Pipeline parameters (batch_id, limit, material_doc,
                  purchase_order, merge_strategy)
                - execution_id: Unique execution identifier

        Returns:
            Dict containing execution result with status, stats, and timing info
        """
        job_info, job_parameters, execution_id, job_id = self._extract_config_info(
            pipeline_config
        )

        try:
            self.logger.info(
                f"Starting GR transform for job {job_id} with parameters: {job_parameters}"
            )

            # Create and execute pipeline
            pipeline = GRTransformPipeline()

            result = await pipeline.run(pipeline_config=pipeline_config)

            # Process result
            if isinstance(result, dict) and result.get("status") == "success":
                stats = result.get("stats", {})
                self.logger.info(
                    f"GR transform completed successfully for job {job_id}: {stats}"
                )
                return self._build_success_response(
                    job_id=job_id,
                    execution_id=execution_id,
                    stats=stats,
                    message="GR transform completed successfully",
                )
            else:
                error_msg = (
                    result.get("error", "Unknown error")
                    if isinstance(result, dict)
                    else "Pipeline execution failed"
                )
                self.logger.error(f"GR transform failed for job {job_id}: {error_msg}")
                return self._build_failure_response(
                    job_id=job_id,
                    execution_id=execution_id,
                    error=error_msg,
                    message="GR transform failed",
                )

        except Exception as e:
            self.logger.error(
                f"Error executing GR transform for job {job_id}: {str(e)}",
                exc_info=True,
            )
            return self._build_failure_response(
                job_id=job_id,
                execution_id=execution_id,
                error=str(e),
                message="GR transform failed with exception",
            )

    def get_gr_staging_status(self) -> Dict[str, Any]:
        """Get status of GR data in staging tables"""
        db = next(get_db())
        try:
            staging_repo = GRStagingRepository(db)

            unprocessed_count = staging_repo.get_unprocessed_count()
            processed_count = staging_repo.get_processed_count()
            total_count = unprocessed_count + processed_count

            staging_stats = staging_repo.get_staging_stats()

            return {
                "staging_status": {
                    "total_records": total_count,
                    "unprocessed_records": unprocessed_count,
                    "processed_records": processed_count,
                    "ready_for_transform": unprocessed_count > 0,
                },
                "detailed_stats": staging_stats,
                "message": "GR staging status retrieved successfully",
                "retrieved_at": datetime.now(timezone.utc).isoformat(),
            }
        finally:
            db.close()

    def get_gr_available_batches(self) -> Dict[str, Any]:
        """Get list of GR batch IDs available for transformation"""
        db = next(get_db())
        try:
            staging_repo = GRStagingRepository(db)
            batch_ids = staging_repo.get_unprocessed_batch_ids()

            return {
                "available_batches": batch_ids,
                "total_batches": len(batch_ids),
                "message": "Available GR batches retrieved successfully",
                "retrieved_at": datetime.now(timezone.utc).isoformat(),
            }
        finally:
            db.close()

    def cleanup_failed_gr_transforms(self) -> Dict[str, Any]:
        """Cleanup failed GR transform attempts (reset processed flags)"""
        db = next(get_db())
        try:
            staging_repo = GRStagingRepository(db)
            reset_stats = staging_repo.reset_failed_transforms()

            return {
                "message": f"Reset {reset_stats['total_reset']} failed GR transform records",
                "reset_stats": reset_stats,
                "reset_at": datetime.now(timezone.utc).isoformat(),
            }
        finally:
            db.close()

    # =============================================================================
    # VENDOR TRANSFORM METHODS
    # =============================================================================

    async def execute_vendor_transform(
        self, pipeline_config: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Execute Vendor transform pipeline

        Args:
            pipeline_config: Pipeline configuration including:
                - job_info: Job metadata (job_id, job_name, job_type, execution_type)
                - job_parameters: Pipeline parameters (batch_id, limit)
                - execution_id: Unique execution identifier

        Returns:
            Dict containing execution result with status, stats, and timing info
        """
        job_info, job_parameters, execution_id, job_id = self._extract_config_info(
            pipeline_config
        )

        try:
            self.logger.info(
                f"Starting Vendor transform for job {job_id} with parameters: {job_parameters}"
            )

            # Create and execute pipeline
            pipeline = VendorTransformPipeline()
            result = await pipeline.run(pipeline_config=pipeline_config)

            # Process result
            if isinstance(result, dict) and result.get("status") == "success":
                stats = result.get("stats", {})
                self.logger.info(
                    f"Vendor transform completed successfully for job {job_id}: {stats}"
                )
                return self._build_success_response(
                    job_id=job_id,
                    execution_id=execution_id,
                    stats=stats,
                    message="Vendor transform completed successfully",
                )
            else:
                error_msg = (
                    result.get("error", "Unknown error")
                    if isinstance(result, dict)
                    else "Pipeline execution failed"
                )
                self.logger.error(
                    f"Vendor transform failed for job {job_id}: {error_msg}"
                )
                return self._build_failure_response(
                    job_id=job_id,
                    execution_id=execution_id,
                    error=error_msg,
                    message="Vendor transform failed",
                )

        except Exception as e:
            self.logger.error(
                f"Error executing Vendor transform for job {job_id}: {str(e)}",
                exc_info=True,
            )
            return self._build_failure_response(
                job_id=job_id,
                execution_id=execution_id,
                error=str(e),
                message="Vendor transform failed with exception",
            )

    # =============================================================================
    # MATERIAL TRANSFORM METHODS
    # =============================================================================

    async def execute_material_transform(
        self, pipeline_config: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Execute Material transform pipeline

        Args:
            pipeline_config: Pipeline configuration including:
                - job_info: Job metadata (job_id, job_name, job_type, execution_type)
                - job_parameters: Pipeline parameters (batch_id, limit)
                - execution_id: Unique execution identifier

        Returns:
            Dict containing execution result with status, stats, and timing info
        """
        job_info, job_parameters, execution_id, job_id = self._extract_config_info(
            pipeline_config
        )

        try:
            self.logger.info(
                f"Starting Material transform for job {job_id} with parameters: {job_parameters}"
            )

            # Create and execute pipeline
            pipeline = MaterialTransformPipeline()
            result = await pipeline.run(pipeline_config=pipeline_config)

            # Process result
            if isinstance(result, dict) and result.get("status") == "success":
                stats = result.get("stats", {})
                self.logger.info(
                    f"Material transform completed successfully for job {job_id}: {stats}"
                )
                return self._build_success_response(
                    job_id=job_id,
                    execution_id=execution_id,
                    stats=stats,
                    message="Material transform completed successfully",
                )
            else:
                error_msg = (
                    result.get("error", "Unknown error")
                    if isinstance(result, dict)
                    else "Pipeline execution failed"
                )
                self.logger.error(
                    f"Material transform failed for job {job_id}: {error_msg}"
                )
                return self._build_failure_response(
                    job_id=job_id,
                    execution_id=execution_id,
                    error=error_msg,
                    message="Material transform failed",
                )

        except Exception as e:
            self.logger.error(
                f"Error executing Material transform for job {job_id}: {str(e)}",
                exc_info=True,
            )
            return self._build_failure_response(
                job_id=job_id,
                execution_id=execution_id,
                error=str(e),
                message="Material transform failed with exception",
            )

    # =============================================================================
    # SYSTEM MONITORING METHODS
    # =============================================================================

    def get_transform_system_status(self) -> Dict[str, Any]:
        """Get overall transform system status"""
        db = next(get_db())
        try:
            po_staging_repo = POStagingRepository(db)
            gr_staging_repo = GRStagingRepository(db)

            # Get PO staging stats
            po_unprocessed = po_staging_repo.get_unprocessed_count()
            po_processed = po_staging_repo.get_processed_count()

            # Get GR staging stats
            gr_unprocessed = gr_staging_repo.get_unprocessed_count()
            gr_processed = gr_staging_repo.get_processed_count()

            return {
                "system_status": "healthy",
                "transform_services": {
                    "po_transform": "available",
                    "gr_transform": "available",
                    "vendor_transform": "available",
                    "material_transform": "available",
                },
                "staging_summary": {
                    "po": {
                        "unprocessed": po_unprocessed,
                        "processed": po_processed,
                        "total": po_unprocessed + po_processed,
                        "ready_for_transform": po_unprocessed > 0,
                    },
                    "gr": {
                        "unprocessed": gr_unprocessed,
                        "processed": gr_processed,
                        "total": gr_unprocessed + gr_processed,
                        "ready_for_transform": gr_unprocessed > 0,
                    },
                },
                "active_jobs": {
                    "po_transform_jobs": 0,
                    "gr_transform_jobs": 0,
                    "vendor_transform_jobs": 0,
                    "material_transform_jobs": 0,
                    "total": 0,
                },
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
        finally:
            db.close()

    def get_transform_metrics(self) -> Dict[str, Any]:
        """Get transform performance metrics"""
        try:
            # This would typically query from metrics/monitoring system
            return {
                "daily_metrics": {
                    "po_transforms": {
                        "completed": 0,
                        "failed": 0,
                        "avg_duration_seconds": 0,
                        "total_records_processed": 0,
                    },
                    "gr_transforms": {
                        "completed": 0,
                        "failed": 0,
                        "avg_duration_seconds": 0,
                        "total_records_processed": 0,
                    },
                    "vendor_transforms": {
                        "completed": 0,
                        "failed": 0,
                        "avg_duration_seconds": 0,
                        "total_records_processed": 0,
                    },
                    "material_transforms": {
                        "completed": 0,
                        "failed": 0,
                        "avg_duration_seconds": 0,
                        "total_records_processed": 0,
                    },
                },
                "system_performance": {
                    "avg_cpu_usage": 0,
                    "avg_memory_usage": 0,
                    "peak_concurrent_jobs": 0,
                },
                "data_quality": {
                    "po_validation_pass_rate": 0.0,
                    "gr_validation_pass_rate": 0.0,
                    "vendor_validation_pass_rate": 0.0,
                    "material_validation_pass_rate": 0.0,
                    "common_errors": [],
                },
                "generated_at": datetime.now(timezone.utc).isoformat(),
            }
        except Exception as e:
            self.logger.error(f"Error getting transform metrics: {str(e)}")
            raise
