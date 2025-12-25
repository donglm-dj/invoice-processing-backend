# app/services/outbound/posting_queue_service.py

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from uuid import UUID

from app.core.config import settings
from app.core.logger import get_logger
from app.database.connection import get_db
from app.database.repositories.repository_post_queue import PostingRepository
from app.domain.enums import JobExecutionType, JobType
from app.pipelines.outbound.pipeline_invoice_posting import InvoicePostingPipeline
from app.schemas.main.schema_post_queue import (
    PostingStatistics,
    PostQueueAttemptCreate,
    PostQueueAttemptSummary,
    PostQueueAttemptUpdate,
    PostQueueCreate,
    PostQueueFilter,
    PostQueueItemCreate,
    PostQueueResponse,
    PostQueueSummary,
)
from app.schemas.sap.schema_sap_invoice_posting import (
    SchemaBatchInvoicePostingRequest,
    SchemaBatchInvoicePostingResponse,
    SchemaInvoicePostingConfig,
    SchemaPostingMetrics,
)
from app.services.outbound.service_post_queue_attempt import PostQueueAttemptService
from app.utils.exceptions import DataAccessError, NotFoundError
from app.utils.helpers import build_pipeline_config


class PostingQueueService:
    """Service for managing invoice posting queue operations"""

    def __init__(self):
        self.logger = get_logger(self.__class__.__name__)
        self.posting_pipeline = InvoicePostingPipeline()
        self.attempt_service = PostQueueAttemptService()

    async def log_posting_attempt(
        self,
        queue_id: UUID,
        attempt_no: int,
        request_payload: Dict[str, Any],
        status: str = "processing",
        created_by: str = "system",
    ) -> UUID:
        """Log a new posting attempt"""
        try:
            attempt_data = PostQueueAttemptCreate(
                queue_id=queue_id,
                attempt_no=attempt_no,
                request_payload=request_payload,
                status=status,
                created_by=created_by,
                updated_by=created_by,
            )

            attempt = await self.attempt_service.create_attempt(attempt_data)
            return attempt.attempt_id

        except Exception as e:
            self.logger.error(f"Error logging attempt for queue {queue_id}: {str(e)}")
            raise

    async def update_attempt_result(
        self,
        attempt_id: UUID,
        status: str,
        response_payload: Optional[Dict[str, Any]] = None,
        error_message: Optional[str] = None,
        updated_by: str = "system",
    ) -> None:
        """Update attempt with result"""
        try:
            update_data = PostQueueAttemptUpdate(
                status=status,
                response_payload=response_payload,
                error_message=error_message,
                updated_by=updated_by,
            )

            await self.attempt_service.update_attempt(attempt_id, update_data)

        except Exception as e:
            self.logger.error(f"Error updating attempt {attempt_id}: {str(e)}")
            raise

    async def get_queue_attempts(self, queue_id: UUID) -> List[PostQueueAttemptSummary]:
        """Get all attempts for a queue"""
        try:
            return await self.attempt_service.get_attempts_by_queue(queue_id)
        except Exception as e:
            self.logger.error(f"Error getting attempts for queue {queue_id}: {str(e)}")
            raise

    # Queue Management Methods
    async def create_post_queue(
        self,
        queue_data: PostQueueCreate,
        items_data: List[PostQueueItemCreate],
        user_id: str,
    ) -> PostQueueResponse:
        """Create a new posting queue with items"""
        db = next(get_db())
        try:
            repo = PostingRepository(db)

            # Create main queue entry
            db_queue = repo.create_post_queue(queue_data, user_id=user_id)

            # Create queue items
            if items_data:
                repo.create_post_queue_items_bulk(
                    items_data, db_queue.queue_id, user_id=user_id
                )

            db.commit()

            # Return complete queue with items
            complete_queue = repo.get_post_queue_by_id(db_queue.queue_id)

            self.logger.info(
                f"Created post queue {db_queue.queue_id} with {len(items_data)} items"
            )

            return PostQueueResponse.model_validate(
                complete_queue, from_attributes=True
            )

        except Exception as e:
            db.rollback()
            self.logger.error(f"Error creating post queue: {str(e)}")
            raise DataAccessError(f"Failed to create post queue: {str(e)}")
        finally:
            db.close()

    async def get_queue_by_id(self, queue_id: UUID) -> Optional[PostQueueResponse]:
        """Get queue by ID with items"""
        db = next(get_db())
        try:
            repo = PostingRepository(db)
            db_queue = repo.get_post_queue_by_id(queue_id)

            if not db_queue:
                return None

            return PostQueueResponse.model_validate(db_queue, from_attributes=True)

        except Exception as e:
            self.logger.error(f"Error getting queue {queue_id}: {str(e)}")
            raise DataAccessError(f"Failed to get queue: {str(e)}")
        finally:
            db.close()

    async def get_queues_by_invoice(self, invoice_id: UUID) -> List[PostQueueSummary]:
        """Get all queues for a specific invoice"""
        db = next(get_db())
        try:
            repo = PostingRepository(db)
            db_queues = repo.get_post_queue_by_invoice_id(invoice_id)

            result = []
            for queue in db_queues:
                summary = PostQueueSummary(
                    queue_id=queue.queue_id,
                    invoice_id=queue.invoice_id,
                    session_id=queue.session_id,
                    posting_status=queue.posting_status,
                    posting_type=queue.posting_type,
                    posting_priority=queue.posting_priority,
                    retry_count=queue.retry_count,
                    max_retry=queue.max_retry,
                    sap_document_number=queue.sap_document_number,
                    item_count=len(queue.items),
                    queued_at=queue.queued_at,
                    processing_started_at=queue.processing_started_at,
                    completed_at=queue.completed_at,
                )
                result.append(summary)

            return result

        except Exception as e:
            self.logger.error(
                f"Error getting queues for invoice {invoice_id}: {str(e)}"
            )
            raise DataAccessError(f"Failed to get queues for invoice: {str(e)}")
        finally:
            db.close()

    async def get_queues_by_filter(
        self, filter_params: PostQueueFilter
    ) -> List[PostQueueSummary]:
        """Get queues by filter criteria"""
        db = next(get_db())
        try:
            repo = PostingRepository(db)

            # Apply filters (simplified implementation)
            if filter_params.posting_status:
                queues = repo.get_post_queues_by_status(
                    filter_params.posting_status, limit=filter_params.limit
                )
            else:
                # Get all active queues with pagination
                queues = repo.get_post_queues_by_status(
                    "queued",  # Default to queued items
                    limit=filter_params.limit,
                )

            result = []
            for queue in queues[
                filter_params.skip : filter_params.skip + filter_params.limit
            ]:
                summary = PostQueueSummary(
                    queue_id=queue.queue_id,
                    invoice_id=queue.invoice_id,
                    session_id=queue.session_id,
                    posting_status=queue.posting_status,
                    posting_type=queue.posting_type,
                    posting_priority=queue.posting_priority,
                    retry_count=queue.retry_count,
                    max_retry=queue.max_retry,
                    sap_document_number=queue.sap_document_number,
                    item_count=len(queue.items),
                    queued_at=queue.queued_at,
                    processing_started_at=queue.processing_started_at,
                    completed_at=queue.completed_at,
                )
                result.append(summary)

            return result

        except Exception as e:
            self.logger.error(f"Error getting queues by filter: {str(e)}")
            raise DataAccessError(f"Failed to get queues by filter: {str(e)}")
        finally:
            db.close()

    async def update_queue_status(
        self,
        queue_id: UUID,
        status: str,
        sap_document_number: Optional[str] = None,
        error_message: Optional[str] = None,
        updated_by: str = "system",
    ) -> PostQueueResponse:
        """Update queue posting status"""
        db = next(get_db())
        try:
            repo = PostingRepository(db)

            update_data: Dict[str, Any] = {
                "posting_status": status,
                "updated_by": updated_by,
            }

            if sap_document_number:
                update_data["sap_document_number"] = sap_document_number
            if error_message:
                update_data["sap_response_message"] = error_message
            if status in ["posted", "failed", "cancelled"]:
                update_data["completed_at"] = datetime.now(timezone.utc)

            db_queue = repo.update_post_queue(queue_id, update_data)
            db.commit()

            self.logger.info(f"Updated queue {queue_id} status to {status}")

            return PostQueueResponse.model_validate(db_queue, from_attributes=True)

        except NotFoundError:
            raise
        except Exception as e:
            db.rollback()
            self.logger.error(f"Error updating queue {queue_id}: {str(e)}")
            raise DataAccessError(f"Failed to update queue status: {str(e)}")
        finally:
            db.close()

    async def cancel_queue(self, queue_id: UUID, cancelled_by: str = "system") -> bool:
        """Cancel a queued posting"""
        db = next(get_db())
        try:
            repo = PostingRepository(db)

            # Check if queue can be cancelled
            queue = repo.get_post_queue_by_id(queue_id)
            if not queue:
                raise NotFoundError(f"Queue {queue_id} not found")

            if queue.posting_status not in ["queued", "retry"]:
                raise DataAccessError(
                    f"Cannot cancel queue in {queue.posting_status} status"
                )

            # Update status to cancelled
            repo.update_post_queue(
                queue_id,
                {
                    "posting_status": "cancelled",
                    "updated_by": cancelled_by,
                    "completed_at": datetime.now(timezone.utc),
                },
            )

            db.commit()

            self.logger.info(f"Cancelled queue {queue_id}")
            return True

        except (NotFoundError, DataAccessError):
            raise
        except Exception as e:
            db.rollback()
            self.logger.error(f"Error cancelling queue {queue_id}: {str(e)}")
            raise DataAccessError(f"Failed to cancel queue: {str(e)}")
        finally:
            db.close()

    # Batch Processing Methods
    async def process_batch_posting(
        self, request: SchemaBatchInvoicePostingRequest
    ) -> SchemaBatchInvoicePostingResponse:
        """Process a batch of invoices for posting - uses pipeline_config structure"""
        self.logger.info(
            f"Starting batch posting {request.batch_id} with {len(request.invoices)} invoices"
        )

        response = SchemaBatchInvoicePostingResponse(
            batch_id=request.batch_id,
            total_invoices=len(request.invoices),
            posted_count=0,
            failed_count=0,
            retry_count=0,
            success_rate=0,
            processing_started_at=datetime.now(timezone.utc),
        )

        try:
            job_id = f"posting_invoice_{uuid.uuid4().hex[:8]}"

            # Prepare job parameters
            job_parameters = {
                "batch_size": request.batch_size,
                "max_concurrent": min(request.batch_size // 2, 10),
                "sap_client": request.sap_client,
                "invoice_filter": request.invoices,
            }

            # Build pipeline config with new structure
            pipeline_config = build_pipeline_config(
                job_id=job_id,
                job_name=f"Invoice Batch Posting - {request.batch_id}",
                job_type=JobType.PIPELINE,
                execution_type=JobExecutionType.MANUAL,
                run_as_user=settings.USER_SERVICE_POSTING,
                job_parameters=job_parameters,
            )

            # Run posting pipeline
            result = await self.posting_pipeline.run(pipeline_config)

            # Extract stats from pipeline result
            if result.get("status") == "success" and "stats" in result:
                stats = result["stats"]
                response.posted_count = stats.get("posted", 0)
                response.failed_count = stats.get("failed", 0)
                response.retry_count = stats.get("retried", 0)

            response.processing_completed_at = datetime.now(timezone.utc)
            response.success_rate = (
                (response.posted_count / response.total_invoices * 100)
                if response.total_invoices > 0
                else 0
            )

            self.logger.info(
                f"Batch posting {request.batch_id} completed: "
                f"{response.success_rate:.1f}% success rate"
            )

            return response

        except Exception as e:
            self.logger.error(f"Batch posting {request.batch_id} failed: {str(e)}")
            response.processing_completed_at = datetime.now(timezone.utc)
            response.errors.append(str(e))
            return response

    # Manual Operations
    async def post_single_invoice(
        self, invoice_id: UUID, priority: int = 5, sap_client: str = "120"
    ) -> Dict[str, Any]:
        """Manually trigger posting for a single invoice using pipeline.run()"""
        db = next(get_db())
        try:
            # Find the queue for this invoice
            repo = PostingRepository(db)
            db_queues = repo.get_post_queue_by_invoice_id(invoice_id)

            if not db_queues:
                return {
                    "status": "failed",
                    "error": f"No posting queue found for invoice {invoice_id}",
                }

            # Find the most recent unposted queue
            target_queue = None
            for queue in db_queues:
                if queue.posting_status in ["queued", "failed", "retry"]:
                    target_queue = queue
                    break

            if not target_queue:
                return {
                    "status": "failed",
                    "error": f"No eligible queue found for invoice {invoice_id}",
                }

            # Update priority if needed
            if priority != target_queue.posting_priority:
                repo.update_post_queue(
                    target_queue.queue_id,
                    {"posting_priority": priority, "updated_by": "manual"},
                )
                db.commit()

            job_id = f"posting_invoice_{uuid.uuid4().hex[:8]}"

            # Prepare job parameters
            job_parameters = {
                "batch_size": 1,
                "max_concurrent": 1,
                "sap_client": sap_client,
                "invoice_filter": [invoice_id],
            }

            # Build pipeline config
            pipeline_config = build_pipeline_config(
                job_id=job_id,
                job_name=f"Single Invoice Posting - {invoice_id}",
                job_type=JobType.PIPELINE,
                execution_type=JobExecutionType.MANUAL,
                run_as_user=settings.USER_SERVICE_POSTING,
                job_parameters=job_parameters,
            )

            # Run through pipeline
            result = await self.posting_pipeline.run(pipeline_config)

            # Return formatted result
            if result.get("status") == "success":
                stats = result.get("stats", {})
                return {
                    "status": "success",
                    "invoice_id": str(invoice_id),
                    "queue_id": str(target_queue.queue_id),
                    "posted": stats.get("posted", 0),
                    "failed": stats.get("failed", 0),
                    "message": result.get("message", "Posting completed"),
                }
            else:
                return {
                    "status": "failed",
                    "invoice_id": str(invoice_id),
                    "error": result.get("error", "Unknown error"),
                }

        except Exception as e:
            self.logger.error(
                f"Error in manual posting for invoice {invoice_id}: {str(e)}"
            )
            return {"status": "failed", "error": str(e)}
        finally:
            db.close()

    async def retry_failed_postings(
        self, max_items: int = 50, hours_threshold: int = 1
    ) -> Dict[str, Any]:
        """Retry failed postings that are eligible"""
        try:
            job_id = f"posting_retry_{uuid.uuid4().hex[:8]}"

            # Prepare job parameters
            job_parameters = {
                "batch_size": max_items,
                "max_concurrent": 3,
                "sap_client": "120",
                "hours_threshold": hours_threshold,
            }

            # Build pipeline config
            pipeline_config = build_pipeline_config(
                job_id=job_id,
                job_name="Retry Failed Postings",
                job_type=JobType.PIPELINE,
                execution_type=JobExecutionType.MANUAL,
                run_as_user=settings.USER_SERVICE_POSTING,
                job_parameters=job_parameters,
            )

            self.logger.info(f"Starting retry pipeline for max {max_items} items")

            # Run pipeline
            result = await self.posting_pipeline.run(pipeline_config)

            # Update message for retry context
            if result.get("status") == "success":
                stats = result.get("stats", {})
                result["message"] = (
                    f"Retry completed: {stats.get('posted', 0)} posted, "
                    f"{stats.get('failed', 0)} failed, "
                    f"{stats.get('retried', 0)} retried"
                )

            return result

        except Exception as e:
            self.logger.error(f"Error retrying failed postings: {str(e)}")
            return {"status": "failed", "error": str(e)}

    # Statistics and Monitoring
    async def get_posting_statistics(self, hours_back: int = 24) -> PostingStatistics:
        """Get posting statistics for the specified time period"""
        db = next(get_db())
        try:
            repo = PostingRepository(db)

            # Get statistics from database
            since_time = datetime.now(timezone.utc) - timedelta(hours=hours_back)

            # Count by status (simplified query - should be optimized)
            all_queues = repo.get_post_queues_by_status("posted", limit=10000)
            all_queues.extend(repo.get_post_queues_by_status("failed", limit=10000))
            all_queues.extend(repo.get_post_queues_by_status("queued", limit=10000))
            all_queues.extend(repo.get_post_queues_by_status("processing", limit=10000))
            all_queues.extend(repo.get_post_queues_by_status("retry", limit=10000))
            all_queues.extend(repo.get_post_queues_by_status("cancelled", limit=10000))

            # Filter by time period
            recent_queues = [q for q in all_queues if q.created_at >= since_time]

            # Calculate statistics
            stats = PostingStatistics()

            for queue in recent_queues:
                if queue.posting_status == "queued":
                    stats.total_queued += 1
                elif queue.posting_status == "processing":
                    stats.total_processing += 1
                elif queue.posting_status == "posted":
                    stats.total_posted += 1
                elif queue.posting_status == "failed":
                    stats.total_failed += 1
                elif queue.posting_status == "cancelled":
                    stats.total_cancelled += 1
                elif queue.posting_status == "retry":
                    stats.total_retry += 1

            # Calculate success rate
            total_completed = (
                stats.total_posted + stats.total_failed + stats.total_cancelled
            )
            if total_completed > 0:
                stats.success_rate_percentage = (
                    stats.total_posted / total_completed
                ) * 100

            # Calculate average processing time (for completed items)
            processing_times = []
            for queue in recent_queues:
                if (
                    queue.processing_started_at
                    and queue.completed_at
                    and queue.posting_status in ["posted", "failed", "cancelled"]
                ):
                    duration = (
                        queue.completed_at - queue.processing_started_at
                    ).total_seconds() / 60
                    processing_times.append(duration)

            if processing_times:
                stats.avg_processing_time_minutes = sum(processing_times) / len(
                    processing_times
                )

            return stats

        except Exception as e:
            self.logger.error(f"Error getting posting statistics: {str(e)}")
            return PostingStatistics()
        finally:
            db.close()

    async def get_queue_health_status(self) -> Dict[str, Any]:
        """Get overall health status of the posting queue"""
        db = next(get_db())
        try:
            repo = PostingRepository(db)

            # Get queue counts by status
            queued_count = len(repo.get_post_queues_by_status("queued", limit=1000))
            processing_count = len(
                repo.get_post_queues_by_status("processing", limit=1000)
            )
            failed_count = len(repo.get_post_queues_by_status("failed", limit=1000))
            retry_count = len(repo.get_ready_to_retry_queues())

            # Check for stuck processing items
            stuck_items = repo.get_long_running_queues(hours_threshold=2)

            # Determine overall health
            health_status = "healthy"
            warnings = []

            if processing_count > 100:
                warnings.append(
                    f"High number of items in processing: {processing_count}"
                )
                health_status = "warning"

            if queued_count > 500:
                warnings.append(f"High queue backlog: {queued_count}")
                health_status = "warning"

            if len(stuck_items) > 0:
                warnings.append(f"Found {len(stuck_items)} stuck processing items")
                health_status = "warning"

            if failed_count > 100:
                warnings.append(f"High number of failed items: {failed_count}")
                health_status = "critical"

            return {
                "status": health_status,
                "queue_counts": {
                    "queued": queued_count,
                    "processing": processing_count,
                    "failed": failed_count,
                    "retry_ready": retry_count,
                    "stuck_processing": len(stuck_items),
                },
                "warnings": warnings,
                "checked_at": datetime.now(timezone.utc).isoformat(),
            }

        except Exception as e:
            self.logger.error(f"Error getting queue health status: {str(e)}")
            return {
                "status": "error",
                "error": str(e),
                "checked_at": datetime.now(timezone.utc).isoformat(),
            }
        finally:
            db.close()

    # Cleanup and Maintenance
    async def cleanup_old_queues(
        self, days_old: int = 30, dry_run: bool = True
    ) -> Dict[str, Any]:
        """Clean up old completed queues"""
        db = next(get_db())
        try:
            repo = PostingRepository(db)

            if dry_run:
                # Just count what would be deleted
                cutoff_date = datetime.now(timezone.utc) - timedelta(days=days_old)
                # This would need a custom repository method for counting
                return {
                    "status": "dry_run",
                    "message": "Dry run completed - no changes made",
                    "cutoff_date": cutoff_date.isoformat(),
                }
            else:
                deleted_count = repo.delete_old_completed_queues(days_old)
                db.commit()

                self.logger.info(f"Cleaned up {deleted_count} old completed queues")

                return {
                    "status": "success",
                    "deleted_count": deleted_count,
                    "cutoff_days": days_old,
                }

        except Exception as e:
            db.rollback()
            self.logger.error(f"Error during cleanup: {str(e)}")
            return {"status": "failed", "error": str(e)}
        finally:
            db.close()

    async def reset_stuck_queues(self, hours_threshold: int = 4) -> Dict[str, Any]:
        """Reset queues that have been stuck in processing"""
        db = next(get_db())
        try:
            repo = PostingRepository(db)

            reset_count = repo.reset_stuck_processing_queues(hours_threshold)
            db.commit()

            self.logger.info(f"Reset {reset_count} stuck processing queues")

            return {
                "status": "success",
                "reset_count": reset_count,
                "hours_threshold": hours_threshold,
            }

        except Exception as e:
            db.rollback()
            self.logger.error(f"Error resetting stuck queues: {str(e)}")
            return {"status": "failed", "error": str(e)}
        finally:
            db.close()

    # Configuration and Settings
    async def update_posting_config(
        self, config: SchemaInvoicePostingConfig
    ) -> Dict[str, Any]:
        """Update posting configuration (stored in database or config file)"""
        try:
            # This would typically update a configuration table
            # For now, just validate and return success

            self.logger.info(f"Updated posting configuration: {config.model_dump()}")

            return {
                "status": "success",
                "message": "Configuration updated successfully",
                "config": config.model_dump(),
            }

        except Exception as e:
            self.logger.error(f"Error updating posting config: {str(e)}")
            return {"status": "failed", "error": str(e)}

    async def get_posting_metrics(
        self, start_date: datetime, end_date: datetime
    ) -> SchemaPostingMetrics:
        """Get detailed posting metrics for a date range"""
        db = next(get_db())
        try:
            # This would need custom repository methods for detailed metrics
            # For now, return basic metrics structure

            metrics = SchemaPostingMetrics(
                period_start=start_date,
                period_end=end_date,
                total_posted=0,
                total_failed=0,
                total_retried=0,
            )

            return metrics

        except Exception as e:
            self.logger.error(f"Error getting posting metrics: {str(e)}")
            return SchemaPostingMetrics(period_start=start_date, period_end=end_date)
        finally:
            db.close()

    # Utility Methods
    async def validate_queue_data(
        self, queue_data: PostQueueCreate, items_data: List[PostQueueItemCreate]
    ) -> Tuple[bool, List[str]]:
        """Validate queue data before creation"""
        errors = []

        # Validate header
        if not queue_data.invoice_id:
            errors.append("Invoice ID is required")
        if not queue_data.session_id:
            errors.append("Session ID is required")

        # Validate items
        if not items_data:
            errors.append("At least one queue item is required")
        else:
            for idx, item in enumerate(items_data):
                if not item.invoice_item_id:
                    errors.append(f"Item {idx + 1}: Invoice item ID is required")
                if not item.result_id:
                    errors.append(f"Item {idx + 1}: Result ID is required")

                # Validate SAP posting fields for MM posting
                if queue_data.posting_type == "MIRO":
                    if not item.sap_po_number:
                        errors.append(
                            f"Item {idx + 1}: PO number is required for MIRO posting"
                        )
                    if not item.sap_po_item:
                        errors.append(
                            f"Item {idx + 1}: PO item is required for MIRO posting"
                        )

        return len(errors) == 0, errors

    async def estimate_processing_time(
        self, queue_count: int, batch_size: int = 10, concurrent_limit: int = 5
    ) -> Dict[str, Any]:
        """Estimate processing time for a given number of queues"""
        try:
            # Base estimate: ~5 seconds per invoice for SAP posting
            avg_processing_time_per_invoice = 5.0

            # Calculate batches and concurrency
            total_batches = (queue_count + batch_size - 1) // batch_size
            items_per_concurrent_batch = min(batch_size, concurrent_limit)

            # Estimate time
            estimated_seconds = (
                queue_count / items_per_concurrent_batch
            ) * avg_processing_time_per_invoice

            # Add overhead for batch processing
            batch_overhead = total_batches * 2  # 2 seconds between batches
            total_estimated_seconds = estimated_seconds + batch_overhead

            return {
                "queue_count": queue_count,
                "batch_size": batch_size,
                "concurrent_limit": concurrent_limit,
                "total_batches": total_batches,
                "estimated_seconds": round(total_estimated_seconds),
                "estimated_minutes": round(total_estimated_seconds / 60, 1),
                "estimated_completion": (
                    datetime.now(timezone.utc)
                    + timedelta(seconds=total_estimated_seconds)
                ).isoformat(),
            }

        except Exception as e:
            self.logger.error(f"Error estimating processing time: {str(e)}")
            return {"error": str(e)}
