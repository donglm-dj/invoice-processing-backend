# app/pipelines/outbound/pipeline_invoice_posting.py - Simplified version

import asyncio
import json
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional, TypedDict, cast
from uuid import UUID

from app.core.logger import get_logger
from app.database.connection import get_db
from app.database.models.main.service_post_queue import ModelPostQueue
from app.database.repositories.repository_post_queue import PostingRepository
from app.domain.enums import PostingPipelineName
from app.pipelines.outbound.base_outbound_pipeline import BaseOutboundPipeline
from app.schemas.sap.schema_sap_invoice_posting import (
    SchemaSAPInvoiceItemRequest,
    SchemaSAPInvoicePostingRequest,
    SchemaSAPInvoicePostingResponse,
)
from app.services.sap.service_invoice_posting import InvoicePostingService


class SAPInvoiceHeaderData(TypedDict):
    invoice_id: UUID
    comp_code: str
    diff_inv: str
    ref_doc_no: str
    currency: str
    doc_date: date
    pstng_date: date
    bline_date: date
    header_txt: str
    invoice_ind: str
    de_cre_ind: str
    gross_amount: Decimal
    tax_amount: Decimal

class InvoicePostingPipeline(BaseOutboundPipeline):
    """Main pipeline for posting invoices from post_queue to SAP"""

    def __init__(self):
        super().__init__(PostingPipelineName.INVOICE.value)
        self.invoice_posting_service = InvoicePostingService()
        self._prefetched_records = None

    async def get_pending_records(
        self, parameters: Dict[str, Any]
    ) -> List[ModelPostQueue]:
        """Get queues ready for posting"""

        # If records were pre-fetched (for manual single invoice), use them
        if self._prefetched_records is not None:
            records = self._prefetched_records
            self._prefetched_records = None  # Reset after use
            return records

        # Otherwise, fetch from database (normal batch operation)
        batch_size = parameters.get("batch_size", 10)
        invoice_filter = parameters.get("invoice_filter", None)

        db = next(get_db())
        try:
            repo = PostingRepository(db)

            # If specific invoices requested, fetch those
            if invoice_filter:
                all_queues = []
                for inv_id in invoice_filter:
                    queues = repo.get_post_queue_by_invoice_id(inv_id)
                    for q in queues:
                        if q.posting_status in ["queued", "failed", "retry"]:
                            all_queues.append(q)
                return all_queues[:batch_size]

            # Otherwise, get regular pending queues
            queued_items = repo.get_post_queues_by_status(
                "queued", limit=batch_size // 2
            )
            retry_items = repo.get_ready_to_retry_queues()

            combined_queues = queued_items + retry_items[: batch_size // 2]
            return combined_queues[:batch_size]

        except Exception as e:
            self.logger.error(f"Error getting ready queues: {str(e)}")
            return []
        finally:
            db.close()

    def set_prefetched_records(self, records: List[ModelPostQueue]) -> None:
        """Set pre-fetched records for manual operations"""
        self._prefetched_records = records

    async def process_records(
        self, records: List[ModelPostQueue], parameters: Dict[str, Any]
    ) -> None:
        """Process and post records to SAP"""
        if not records:
            self.logger.info("No records to process")
            return

        max_concurrent = parameters.get("max_concurrent", 5)
        sap_client = parameters.get("sap_client", "120")
        batch_size = parameters.get("batch_size", 10)

        self.logger.info(
            f"Processing {len(records)} invoices with max concurrency {max_concurrent}"
        )

        # Process with concurrency control
        semaphore = asyncio.Semaphore(max_concurrent)

        # Group into batches
        queue_batches = [
            records[i : i + batch_size] for i in range(0, len(records), batch_size)
        ]

        for batch_idx, queue_batch in enumerate(queue_batches):
            self.logger.info(f"Processing batch {batch_idx + 1}/{len(queue_batches)}")

            batch_tasks = [
                self._process_single_queue(queue, sap_client, semaphore)
                for queue in queue_batch
            ]

            batch_results = await asyncio.gather(*batch_tasks, return_exceptions=True)

            # Aggregate results
            for result in batch_results:
                if isinstance(result, BaseException):
                    self.stats["failed"] += 1
                    self.logger.error(f"Batch processing error: {str(result)}")
                    continue

                self.stats["processed"] += 1
                status = result.get("status")
                if status == "posted":
                    self.stats["posted"] += 1
                elif status == "failed":
                    self.stats["failed"] += 1
                elif status == "retry":
                    self.stats["retried"] += 1

            # Pause between batches
            if batch_idx < len(queue_batches) - 1:
                await asyncio.sleep(2)

    async def _process_single_queue(
        self, queue: ModelPostQueue, sap_client: str, semaphore: asyncio.Semaphore
    ) -> Dict[str, Any]:
        """Process a single invoice queue with attempt logging"""
        async with semaphore:
            db = next(get_db())
            attempt_id = None

            try:
                repo = PostingRepository(db)

                # Get next attempt number
                from app.services.outbound.service_post_queue_attempt import (
                    PostQueueAttemptService,
                )

                attempt_service = PostQueueAttemptService()
                attempt_no = await attempt_service.get_next_attempt_number(
                    queue.queue_id
                )

                # Mark as processing
                update_data = {
                    "posting_status": "processing",
                    "processing_started_at": datetime.now(timezone.utc),
                }

                if queue.posting_status == "retry":
                    update_data["retry_count"] = (queue.retry_count or 0) + 1

                await repo.update_queue(str(queue.queue_id), update_data)
                db.commit()

                # Transform to SAP format
                sap_request = self._transform_queue_to_sap_request(queue)
                if not sap_request:
                    error_msg = "Failed to transform data"
                    attempt_id = await self._log_attempt(
                        queue.queue_id, attempt_no, {}, "failed", error_msg
                    )
                    await repo.mark_queue_as_failed(str(queue.queue_id), error_msg)
                    db.commit()
                    return {"status": "failed", "queue_id": str(queue.queue_id)}

                # Log attempt start
                request_payload = {
                    "sap_client": sap_client,
                    "invoice_id": str(queue.invoice_id),
                    "posting_type": queue.posting_type,
                    "request_data": sap_request.model_dump()
                    if hasattr(sap_request, "model_dump")
                    else str(sap_request),
                }

                attempt_id = await self._log_attempt(
                    queue.queue_id, attempt_no, request_payload, "processing"
                )

                # Post to SAP
                sap_response = await self.invoice_posting_service.post_invoice_to_sap(
                    sap_request, sap_client
                )

                overall_status_summary = self.determine_overall_response_status(
                    sap_response
                )

                overall_status = overall_status_summary.get("overall_status")
                overall_error_message = overall_status_summary.get(
                    "overall_error_message"
                )
                sap_document_number = overall_status_summary.get("sap_document_number")

                # Update based on response
                if overall_status == "posted":
                    await self._update_attempt_result(
                        attempt_id=attempt_id,
                        status="success",
                        response_payload={
                            "summary": overall_status_summary,
                            "raw": [m.model_dump() for m in sap_response],
                        },
                    )

                    await repo.mark_queue_as_completed(
                        queue_id=str(queue.queue_id),
                        sap_document_number=sap_document_number,
                    )
                    db.commit()
                    return {"status": "posted", "queue_id": str(queue.queue_id)}
                else:
                    error_msg = overall_error_message or "SAP posting failed"

                    await self._update_attempt_result(
                        attempt_id=attempt_id,
                        status="failed",
                        response_payload={
                            "summary": overall_status_summary,
                            "raw": [m.model_dump() for m in sap_response],
                        },
                        error_message=overall_error_message,
                    )

                    # Check retry logic
                    current_retry_count = cast(
                        int, update_data.get("retry_count", queue.retry_count or 0) or 0
                    )
                    max_retry = queue.max_retry or 3

                    if current_retry_count < max_retry:
                        await repo.update_queue(
                            str(queue.queue_id),
                            {
                                "posting_status": "retry",
                                "retry_after": 1,
                                "sap_response_message": error_msg,
                                "processing_started_at": None,
                            },
                        )
                        db.commit()
                        return {"status": "retry", "queue_id": str(queue.queue_id)}
                    else:
                        await repo.mark_queue_as_failed(str(queue.queue_id), error_msg)
                        db.commit()
                        return {"status": "failed", "queue_id": str(queue.queue_id)}

            except Exception as e:
                error_msg = str(e)
                self.logger.error(
                    f"Error processing queue {queue.queue_id}: {error_msg}"
                )

                try:
                    if attempt_id:
                        await self._update_attempt_result(
                            attempt_id, "failed", {}, error_msg
                        )
                    else:
                        from app.services.outbound.service_post_queue_attempt import (
                            PostQueueAttemptService,
                        )

                        attempt_service = PostQueueAttemptService()
                        attempt_no = await attempt_service.get_next_attempt_number(
                            queue.queue_id
                        )
                        await self._log_attempt(
                            queue.queue_id, attempt_no, {}, "failed", error_msg
                        )

                    await repo.mark_queue_as_failed(str(queue.queue_id), error_msg)
                    db.commit()
                except Exception as update_error:
                    self.logger.error(f"Error updating after failure: {update_error}")
                    db.rollback()

                return {"status": "failed", "queue_id": str(queue.queue_id)}
            finally:
                db.close()

    def determine_overall_response_status(
        self, messages: List[SchemaSAPInvoicePostingResponse]
    ) -> Dict[str, Any]:
        """Determine overall status from SAP response messages"""
        n_errors = 0
        n_success = 0
        n_warnings = 0
        sap_document_number = None

        for m in messages:
            if m.sap_message_type == "E":
                n_errors += 1
            elif (
                m.sap_message_type == "S" or m.sap_document_number is not None
            ):  # Temporary: Treat presence of doc number as success
                n_success += 1
            elif m.sap_message_type == "W":
                n_warnings += 1

            if not sap_document_number:
                sap_document_number = m.sap_document_number or None

        # Decide overall status
        if n_errors == 0 and n_success > 0:
            overall_status = "posted"
            overall_error_message = None
        elif n_errors > 0 and n_success == 0:
            overall_status = "failed"
            overall_error_message = "SAP_ERROR"
        elif n_errors > 0 and n_success > 0:
            overall_status = "partial_failed"
            overall_error_message = "SAP_PARTIAL"
        elif n_warnings > 0 and n_success == 0:
            overall_status = "warning"
            overall_error_message = "SAP_WARNING"
        else:
            overall_status = "unknown"
            overall_error_message = "UNCLEAR_RESPONSE"

        return {
            "overall_status": overall_status,
            "overall_error_message": overall_error_message,
            "n_errors": n_errors,
            "n_success": n_success,
            "n_warnings": n_warnings,
            "sap_document_number": sap_document_number,
        }

    def _transform_queue_to_sap_request(
        self, queue: ModelPostQueue
    ) -> Optional[SchemaSAPInvoicePostingRequest]:
        """Transform post queue to SAP request"""
        try:
            header_data: SAPInvoiceHeaderData = {
                "invoice_id": queue.invoice_id,
                "comp_code": queue.sap_company_code or "1000",
                "diff_inv": queue.sap_vendor_code or "",
                "ref_doc_no": queue.sap_reference or f"REF-{queue.queue_id}",
                "currency": "VND",
                "doc_date": (
                    queue.sap_posting_date or datetime.now(timezone.utc).date()
                ),
                "pstng_date": (
                    queue.sap_posting_date or datetime.now(timezone.utc).date()
                ),
                "bline_date": (
                    queue.sap_posting_date or datetime.now(timezone.utc).date()
                ),
                "header_txt": f"Auto-posted invoice {''}",
                "invoice_ind": "X",
                "de_cre_ind": "",
                "gross_amount": Decimal(
                    queue.sap_gross_amount or 0
                    ),
                "tax_amount": Decimal(
                    queue.sap_tax_amount or 0
                    ),
            }

            items_data: list[SchemaSAPInvoiceItemRequest] = []
            for item in queue.items:
                if item.is_active:
                    items_data.append(
                        SchemaSAPInvoiceItemRequest(
                            po_number=item.sap_po_number or "",
                            po_item=item.sap_po_item or "00010",
                            tax_code=item.sap_tax_code or "V2",
                            item_amount=Decimal(item.sap_item_amount or 0),
                            quantity=self.to_decimal(item.sap_quantity),
                            po_unit=item.sap_po_unit or "",
                            ref_doc=item.sap_ref_doc,
                            ref_doc_it=item.sap_ref_doc_item,
                            material_code=item.sap_material_code,
                            plant=item.sap_plant,
                        )
                    )

            if not items_data:
                return None

            return SchemaSAPInvoicePostingRequest(items=items_data, **header_data)
        except Exception as e:
            self.logger.error(f"Transform error: {e}")
            return None

    def to_decimal(self, value: Any, default: Decimal = Decimal(0)) -> Decimal:
        """Convert value to Decimal"""
        if value is None:
            return default

        try:
            if isinstance(value, Decimal):
                return value
            return Decimal(str(value))
        except Exception:
            return default

    async def _log_attempt(
        self,
        queue_id: UUID,
        attempt_no: int,
        request_payload: Dict[str, Any],
        status: str = "processing",
        error_message: Optional[str] = None,
    ) -> UUID:
        """Helper to log posting attempt"""
        try:
            from app.schemas.main.schema_post_queue import PostQueueAttemptCreate
            from app.services.outbound.service_post_queue_attempt import (
                PostQueueAttemptService,
            )

            attempt_service = PostQueueAttemptService()

            attempt_data = PostQueueAttemptCreate(
                queue_id=queue_id,
                attempt_no=attempt_no,
                request_payload=json.loads(
                    json.dumps(request_payload, default=self.json_encoder)
                ),
                status=status,
                error_message=error_message,
                attempt_at=datetime.now(timezone.utc),
                created_by="pipeline",
            )

            attempt = await attempt_service.create_attempt(attempt_data)
            return attempt.attempt_id

        except Exception as e:
            self.logger.error(f"Error logging attempt for queue {queue_id}: {str(e)}")
            from uuid import uuid4

            return uuid4()

    async def _update_attempt_result(
        self,
        attempt_id: UUID,
        status: str,
        response_payload: Optional[Dict[str, Any]] = None,
        error_message: Optional[str] = None,
    ) -> None:
        """Helper to update attempt result"""
        try:
            from app.schemas.main.schema_post_queue import PostQueueAttemptUpdate
            from app.services.outbound.service_post_queue_attempt import (
                PostQueueAttemptService,
            )

            attempt_service = PostQueueAttemptService()

            update_data = PostQueueAttemptUpdate(
                status=status,
                response_payload=json.loads(
                    json.dumps(response_payload, default=self.json_encoder)
                ),
                error_message=error_message,
                updated_by="pipeline",
            )

            await attempt_service.update_attempt(attempt_id, update_data)

        except Exception as e:
            self.logger.error(f"Error updating attempt {attempt_id}: {str(e)}")

    def json_encoder(self, obj):
        """JSON encoder for special types"""
        if isinstance(obj, (UUID, Decimal, date, datetime)):
            return str(obj)
        raise TypeError(
            f"Object of type {obj.__class__.__name__} is not JSON serializable"
        )


class PostingRetryPipeline:
    """Pipeline for retrying failed postings - follows inbound pattern"""

    def __init__(self):
        self.logger = get_logger("Pipeline.PostingRetry")
        self.base_pipeline = InvoicePostingPipeline()

    async def run(self, config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Run retry pipeline"""
        if config is None:
            config = {}

        max_items = config.get("max_items", 50)

        # Use base pipeline with retry-focused config
        retry_config = {
            "batch_size": max_items,
            "max_concurrent": 3,
            "sap_client": config.get("sap_client", "120"),
        }

        self.logger.info(f"Starting retry pipeline for max {max_items} items")

        result = await self.base_pipeline.run(retry_config)

        # Update message for retry context
        if result.get("status") == "success":
            result["message"] = (
                f"Retry completed: {result.get('stats', {}).get('posted', 0)} posted"
            )

        return result


class PostingCleanupPipeline:
    """Pipeline for cleaning up old posting queues - follows inbound pattern"""

    def __init__(self):
        self.logger = get_logger("Pipeline.PostingCleanup")

    async def run(self, config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Run cleanup pipeline"""
        if config is None:
            config = {}

        return config
        # days_old = config.get("days_old", 30)
        # dry_run = config.get("dry_run", False)

        # try:
        #     self.logger.info(f"Starting cleanup pipeline: days_old={days_old}, dry_run={dry_run}")

        #     service = PostingQueueService()
        #     result = await service.cleanup_old_queues(days_old=days_old, dry_run=dry_run)

        #     if result.get("status") == "success":
        #         deleted_count = result.get("deleted_count", 0)
        #         self.logger.info(f"Cleanup completed: deleted {deleted_count} old queues")

        #     return result

        # except Exception as e:
        #     self.logger.error(f"Cleanup pipeline failed: {str(e)}")
        #     return {"status": "failed", "error": str(e), "deleted_count": 0}


class PostingHealthCheckPipeline:
    """Pipeline for checking posting queue health - follows inbound pattern"""

    def __init__(self):
        self.logger = get_logger("Pipeline.PostingHealthCheck")

    async def run(self, config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Run health check pipeline"""
        if config is None:
            config = {}

        return config
        # try:
        #     self.logger.info("Starting health check pipeline")

        #     service = PostingQueueService()
        #     result = await service.get_queue_health_status()

        #     health_status = result.get("status", "unknown")
        #     warnings = result.get("warnings", [])

        #     if health_status == "critical":
        #         self.logger.warning(f"CRITICAL health issues: {warnings}")
        #     elif health_status == "warning":
        #         self.logger.warning(f"Health warnings: {warnings}")
        #     else:
        #         self.logger.info("Health check passed")

        #     return {"status": "success", "health_result": result}

        # except Exception as e:
        #     self.logger.error(f"Health check pipeline failed: {str(e)}")
        #     return {"status": "failed", "error": str(e), "health_status": "error"}
