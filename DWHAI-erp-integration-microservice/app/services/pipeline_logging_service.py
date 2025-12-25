# app/services/pipeline_logging_service.py

import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from app.core.logger import get_logger
from app.database.models.audit.pipeline_log import DataQualityLog, PipelineLog
from app.utils.helpers import json_encoder

logger = get_logger(__name__)


class PipelineLoggingService:
    """Service for logging pipeline executions and data quality checks"""

    def __init__(self, db: Session):
        self.db = db

    def start_pipeline_execution(
        self,
        pipeline_name: str,
        pipeline_config: Dict[str, Any],
        execution_id: Optional[uuid.UUID] = None,
    ) -> uuid.UUID:
        """
        Start logging a pipeline execution

        Expected config structure:
        {
            "execution_id": "uuid...",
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
            }
        }
        """
        if not execution_id:
            execution_id = uuid.uuid4()

        try:
            # Extract job info
            job_info = pipeline_config.get("job_info", {})

            pipeline_log = PipelineLog(
                execution_id=execution_id,
                execution_type=job_info.get("execution_type", "manual"),
                run_as_user=job_info.get("run_as_user", "system"),
                job_type=job_info.get("job_type", "pipeline"),
                job_id=job_info.get("job_id"),
                pipeline_name=pipeline_name,
                status="RUNNING",
                start_time=datetime.now(timezone.utc),
                config_snapshot=json.loads(
                    json.dumps(pipeline_config, default=json_encoder)
                ),
                records_extracted=0,
                records_validated=0,
                records_loaded=0,
                records_failed=0,
                records_created=0,
                records_updated=0,
                records_skipped=0,
            )

            self.db.add(pipeline_log)
            self.db.commit()

            logger.info(
                f"Started pipeline execution logging: {pipeline_name} - {execution_id} "
                f"(job_id: {job_info.get('job_id')}, type: {job_info.get('execution_type')})"
            )
            return execution_id

        except Exception as e:
            logger.error(f"Failed to start pipeline execution logging: {str(e)}")
            self.db.rollback()
            raise

    def update_pipeline_progress(
        self,
        execution_id: uuid.UUID,
        records_extracted: Optional[int] = None,
        records_validated: Optional[int] = None,
        records_loaded: Optional[int] = None,
        records_failed: Optional[int] = None,
        records_created: Optional[int] = None,
        records_updated: Optional[int] = None,
        records_skipped: Optional[int] = None,
    ) -> None:
        """Update pipeline execution progress"""
        try:
            pipeline_log = (
                self.db.query(PipelineLog)
                .filter(PipelineLog.execution_id == execution_id)
                .first()
            )

            if not pipeline_log:
                logger.warning(f"Pipeline execution not found: {execution_id}")
                return

            # Sử dụng setattr để tránh lỗi type checking với SQLAlchemy columns
            if records_extracted is not None:
                setattr(pipeline_log, "records_extracted", records_extracted)
            if records_validated is not None:
                setattr(pipeline_log, "records_validated", records_validated)
            if records_loaded is not None:
                setattr(pipeline_log, "records_loaded", records_loaded)
            if records_failed is not None:
                setattr(pipeline_log, "records_failed", records_failed)
            if records_validated is not None:
                setattr(pipeline_log, "records_created", records_created)
            if records_loaded is not None:
                setattr(pipeline_log, "records_updated", records_updated)
            if records_failed is not None:
                setattr(pipeline_log, "records_skipped", records_skipped)

            self.db.commit()
            logger.debug(f"Updated pipeline progress: {execution_id}")

        except Exception as e:
            logger.error(f"Failed to update pipeline progress: {str(e)}")
            self.db.rollback()

    def complete_pipeline_execution(
        self,
        execution_id: uuid.UUID,
        status: str = "SUCCESS",
        error_message: Optional[str] = None,
        error_details: Optional[str] = None,
        final_metrics: Optional[Dict[str, int]] = None,
    ) -> None:
        """Complete pipeline execution logging"""
        try:
            pipeline_log = (
                self.db.query(PipelineLog)
                .filter(PipelineLog.execution_id == execution_id)
                .first()
            )

            if not pipeline_log:
                logger.warning(f"Pipeline execution not found: {execution_id}")
                return

            end_time = datetime.now(timezone.utc)
            start_time = getattr(pipeline_log, "start_time", end_time)
            duration = int((end_time - start_time).total_seconds())

            # Sử dụng setattr để tránh lỗi type checking
            setattr(pipeline_log, "status", status)
            setattr(pipeline_log, "end_time", end_time)
            setattr(pipeline_log, "duration_seconds", duration)
            setattr(pipeline_log, "error_message", error_message)
            setattr(pipeline_log, "error_details", error_details)

            # Update final metrics if provided
            if final_metrics:
                current_extracted = getattr(pipeline_log, "records_extracted", 0) or 0
                current_validated = getattr(pipeline_log, "records_validated", 0) or 0
                current_loaded = getattr(pipeline_log, "records_loaded", 0) or 0
                current_failed = getattr(pipeline_log, "records_failed", 0) or 0
                current_created = getattr(pipeline_log, "records_created", 0) or 0
                current_updated = getattr(pipeline_log, "records_updated", 0) or 0
                current_skipped = getattr(pipeline_log, "records_skipped", 0) or 0

                setattr(
                    pipeline_log,
                    "records_extracted",
                    final_metrics.get("extracted", current_extracted),
                )
                setattr(
                    pipeline_log,
                    "records_validated",
                    final_metrics.get("validated", current_validated),
                )
                setattr(
                    pipeline_log,
                    "records_loaded",
                    final_metrics.get("loaded", current_loaded),
                )
                setattr(
                    pipeline_log,
                    "records_failed",
                    final_metrics.get("failed", current_failed),
                )
                setattr(
                    pipeline_log,
                    "records_created",
                    final_metrics.get("created", current_created),
                )
                setattr(
                    pipeline_log,
                    "records_updated",
                    final_metrics.get("updated", current_updated),
                )
                setattr(
                    pipeline_log,
                    "records_skipped",
                    final_metrics.get("skipped", current_skipped),
                )

            self.db.commit()
            logger.info(
                f"Completed pipeline execution logging: {execution_id} - {status} ({duration}s)"
            )

        except Exception as e:
            logger.error(f"Failed to complete pipeline execution logging: {str(e)}")
            self.db.rollback()

    def log_data_quality_check(
        self,
        pipeline_execution_id: str,
        table_name: str,
        rule_name: str,
        rule_type: str,
        total_records: int,
        passed_records: int,
        failed_records: int,
        severity: str = "ERROR",
        error_details: Optional[str] = None,
        sample_failed_records: Optional[List[Dict[str, Any]]] = None,
    ) -> None:
        """Log data quality check results"""
        try:
            pass_rate = (
                (passed_records / total_records * 100) if total_records > 0 else 0
            )

            dq_log = DataQualityLog(
                pipeline_execution_id=pipeline_execution_id,
                table_name=table_name,
                rule_name=rule_name,
                rule_type=rule_type,
                total_records=total_records,
                passed_records=passed_records,
                failed_records=failed_records,
                pass_rate=round(pass_rate, 2),
                severity=severity,
                error_details=error_details,
                sample_failed_records=json.dumps(sample_failed_records)
                if sample_failed_records
                else None,
            )

            self.db.add(dq_log)
            self.db.commit()

            logger.info(
                f"Logged data quality check: {rule_name} - {pass_rate:.2f}% pass rate"
            )

        except Exception as e:
            logger.error(f"Failed to log data quality check: {str(e)}")
            self.db.rollback()

    def get_pipeline_execution_logs(
        self,
        pipeline_name: Optional[str] = None,
        status: Optional[str] = None,
        limit: int = 100,
    ) -> List[PipelineLog]:
        """Get pipeline execution logs"""
        try:
            query = self.db.query(PipelineLog)

            if pipeline_name:
                query = query.filter(PipelineLog.pipeline_name == pipeline_name)
            if status:
                query = query.filter(PipelineLog.status == status)

            return query.order_by(PipelineLog.start_time.desc()).limit(limit).all()

        except Exception as e:
            logger.error(f"Failed to get pipeline execution logs: {str(e)}")
            return []

    def get_data_quality_logs(
        self,
        pipeline_execution_id: Optional[str] = None,
        table_name: Optional[str] = None,
        severity: Optional[str] = None,
        limit: int = 100,
    ) -> List[DataQualityLog]:
        """Get data quality logs"""
        try:
            query = self.db.query(DataQualityLog)

            if pipeline_execution_id:
                query = query.filter(
                    DataQualityLog.pipeline_execution_id == pipeline_execution_id
                )
            if table_name:
                query = query.filter(DataQualityLog.table_name == table_name)
            if severity:
                query = query.filter(DataQualityLog.severity == severity)

            return query.order_by(DataQualityLog.created_at.desc()).limit(limit).all()

        except Exception as e:
            logger.error(f"Failed to get data quality logs: {str(e)}")
            return []

    def get_pipeline_stats(self, pipeline_name: Optional[str] = None) -> Dict[str, Any]:
        """Get pipeline execution statistics"""
        try:
            query = self.db.query(PipelineLog)
            if pipeline_name:
                query = query.filter(PipelineLog.pipeline_name == pipeline_name)

            logs = query.all()

            if not logs:
                return {
                    "total_executions": 0,
                    "success_rate": 0.0,
                    "avg_duration": 0.0,
                    "status_distribution": {},
                    "recent_executions": [],
                }

            total_executions = len(logs)
            successful_executions = len(
                [log for log in logs if getattr(log, "status", None) == "SUCCESS"]
            )
            success_rate = (successful_executions / total_executions) * 100

            # Sử dụng getattr để tránh lỗi với SQLAlchemy columns
            durations = [
                getattr(log, "duration_seconds", 0)
                for log in logs
                if getattr(log, "duration_seconds", None) is not None
            ]
            avg_duration = sum(durations) / len(durations) if durations else 0.0

            # Type annotation rõ ràng cho status_distribution
            status_distribution: Dict[str, int] = {}
            for log in logs:
                status = getattr(log, "status", "UNKNOWN")
                status_distribution[status] = status_distribution.get(status, 0) + 1

            # Sử dụng getattr thay vì truy cập trực tiếp column để tránh lỗi sorting
            recent_executions = sorted(
                logs,
                key=lambda x: getattr(
                    x, "start_time", datetime.min.replace(tzinfo=timezone.utc)
                ),
                reverse=True,
            )[:10]

            return {
                "total_executions": total_executions,
                "success_rate": round(success_rate, 2),
                "avg_duration": round(avg_duration, 2),
                "status_distribution": status_distribution,
                "recent_executions": [
                    {
                        "execution_id": getattr(log, "execution_id", ""),
                        "status": getattr(log, "status", "UNKNOWN"),
                        "start_time": getattr(
                            log, "start_time", datetime.now(timezone.utc)
                        ).isoformat(),
                        "duration": getattr(log, "duration_seconds", 0),
                        "records_loaded": getattr(log, "records_loaded", 0),
                    }
                    for log in recent_executions
                ],
            }

        except Exception as e:
            logger.error(f"Failed to get pipeline stats: {str(e)}")
            return {}

    def get_execution_summary(self, execution_id: str) -> Optional[Dict[str, Any]]:
        """Get detailed summary of a specific pipeline execution"""
        try:
            pipeline_log = (
                self.db.query(PipelineLog)
                .filter(PipelineLog.execution_id == execution_id)
                .first()
            )

            if not pipeline_log:
                return None

            # Lấy data quality logs liên quan
            dq_logs = (
                self.db.query(DataQualityLog)
                .filter(DataQualityLog.pipeline_execution_id == execution_id)
                .all()
            )

            return {
                "execution_id": getattr(pipeline_log, "execution_id", ""),
                "pipeline_name": getattr(pipeline_log, "pipeline_name", ""),
                "status": getattr(pipeline_log, "status", "UNKNOWN"),
                "start_time": getattr(
                    pipeline_log, "start_time", datetime.now(timezone.utc)
                ).isoformat(),
                "end_time": getattr(
                    pipeline_log, "end_time", datetime.now(timezone.utc)
                ).isoformat()
                if getattr(pipeline_log, "end_time", None)
                else None,
                "duration_seconds": getattr(pipeline_log, "duration_seconds", 0),
                "records_extracted": getattr(pipeline_log, "records_extracted", 0),
                "records_validated": getattr(pipeline_log, "records_validated", 0),
                "records_loaded": getattr(pipeline_log, "records_loaded", 0),
                "records_failed": getattr(pipeline_log, "records_failed", 0),
                "error_message": getattr(pipeline_log, "error_message", None),
                "error_details": getattr(pipeline_log, "error_details", None),
                "data_quality_checks": len(dq_logs),
                "data_quality_failures": len(
                    [dq for dq in dq_logs if getattr(dq, "failed_records", 0) > 0]
                ),
            }

        except Exception as e:
            logger.error(f"Failed to get execution summary: {str(e)}")
            return None

    def cleanup_old_logs(self, days_to_keep: int = 30) -> int:
        """Clean up old pipeline logs"""
        try:
            cutoff_date = datetime.now(timezone.utc) - timedelta(days=days_to_keep)

            # Xóa data quality logs trước (do foreign key constraint)
            dq_deleted = (
                self.db.query(DataQualityLog)
                .filter(DataQualityLog.created_at < cutoff_date)
                .delete(synchronize_session=False)
            )

            # Xóa pipeline logs
            pipeline_deleted = (
                self.db.query(PipelineLog)
                .filter(PipelineLog.start_time < cutoff_date)
                .delete(synchronize_session=False)
            )

            self.db.commit()

            total_deleted = dq_deleted + pipeline_deleted
            logger.info(
                f"Cleaned up {total_deleted} old log records (older than {days_to_keep} days)"
            )

            return total_deleted

        except Exception as e:
            logger.error(f"Failed to cleanup old logs: {str(e)}")
            self.db.rollback()
            return 0
