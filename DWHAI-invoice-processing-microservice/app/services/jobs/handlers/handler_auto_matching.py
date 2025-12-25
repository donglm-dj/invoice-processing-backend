"""
Auto Matching Job Handler
Handles automatic invoice matching based on configured criteria
"""

import asyncio
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from uuid import UUID

from sqlalchemy.orm import Session

from app.clients.client_erp_integration_service import (
    ERPIntegrationServiceClient,
    get_erp_integration_service_client,
)
from app.domain.enums import (
    HeaderMatchingStatusEnum,
    JobStatus,
)
from app.services.inbound.service_matching_execution import (
    BatchMatchingResult,
    MatchingService,
    MatchingServiceConfig,
    create_matching_service,
)
from app.services.jobs.handlers.handler_base import BaseJobHandler
from app.utils.logging import get_logger

logger = get_logger(__name__)


class AutoMatchingHandler(BaseJobHandler):
    """
    Handler for automatic invoice matching job

    Features:
    - Find eligible invoices based on criteria
    - Batch processing with concurrency control
    - Error handling and retry logic
    - Detailed execution metrics
    """

    def __init__(
        self, db_session: Session, job_config: Optional[Dict[str, Any]] = None
    ):
        """
        Initialize handler

        Args:
            db_session: Database session
            job_config: Job-specific configuration
        """
        super().__init__(db_session, job_config)

        # ERP Integration Client
        self.erp_client: ERPIntegrationServiceClient = (
            get_erp_integration_service_client()
        )

        # Initialize matching service
        self.matching_service = self._initialize_matching_service()

        # Parse job config
        self._parse_job_config()

        logger.info(f"AutoMatchingHandler initialized with config: {self.config}")

    def _initialize_matching_service(self) -> MatchingService:
        """Initialize matching service with appropriate config"""
        # Use production-like config for scheduled jobs
        service_config = MatchingServiceConfig(
            enable_auto_approval=True,
            enable_notifications=True,
            enable_posting_queue=True,
            session_timeout_minutes=180,
            max_concurrent_sessions=10,  # Controlled by batch
            auto_approval_confidence_threshold=0.92,
            manual_review_notification_threshold=0.65,
            batch_processing_enabled=True,
            max_batch_size=100,
        )

        return create_matching_service(
            db_session=self.db_session,
            service_config=service_config,
        )

    def _parse_job_config(self):
        """Parse job-specific configuration"""
        # Invoice filter criteria
        self.company_codes = self.config.get("company_codes", [])
        self.branch_codes = self.config.get("branch_codes", [])
        self.invoice_statuses = self.config.get(
            "invoice_statuses", ["pending", "extracted", "validated"]
        )

        # Matching criteria
        self.max_invoice_age_days = self.config.get("max_invoice_age_days", 30)
        self.min_total_amount = self.config.get("min_total_amount")
        self.max_total_amount = self.config.get("max_total_amount")

        # Processing limits
        self.max_invoices_per_run = self.config.get("max_invoices_per_run", 100)
        self.batch_size = self.config.get("batch_size", 10)
        self.max_concurrent = self.config.get("max_concurrent", 3)

        # Retry settings
        self.force_reprocess = self.config.get("force_reprocess", False)
        self.retry_failed_sessions = self.config.get("retry_failed_sessions", False)

    async def execute(self, execution_id: UUID, triggered_by: str) -> Dict[str, Any]:
        """
        Execute auto matching job

        Args:
            execution_id: Job execution ID for tracking
            triggered_by: Who/what triggered this job

        Returns:
            Execution result with metrics
        """
        start_time = datetime.now(timezone.utc)

        try:
            logger.info(
                f"[AutoMatching] Starting execution {execution_id} "
                f"(triggered by: {triggered_by})"
            )

            # Step 1: Find eligible invoices
            eligible_invoices = await self._find_eligible_invoices()

            if not eligible_invoices:
                return {
                    "status": JobStatus.COMPLETED.value,
                    "message": "No eligible invoices found for matching",
                    "metrics": {
                        "eligible_invoices": 0,
                        "processed_invoices": 0,
                        "successful_invoices": 0,
                        "failed_invoices": 0,
                    },
                    "duration_seconds": (
                        datetime.now(timezone.utc) - start_time
                    ).total_seconds(),
                }

            logger.info(
                f"[AutoMatching] Found {len(eligible_invoices)} eligible invoices"
            )

            # Step 2: Process invoices in batches
            batch_results = await self._process_invoices_in_batches(
                eligible_invoices,
                execution_id,
                triggered_by,
            )

            # Step 3: Aggregate results
            final_result = self._aggregate_batch_results(
                batch_results,
                len(eligible_invoices),
                start_time,
            )

            logger.info(
                f"[AutoMatching] ✓ Execution {execution_id} completed: "
                f"{final_result['metrics']['successful_invoices']}/"
                f"{final_result['metrics']['processed_invoices']} successful"
            )

            return final_result

        except Exception as e:
            logger.error(
                f"[AutoMatching] ✗ Execution {execution_id} failed: {e}",
                exc_info=True,
            )

            return {
                "status": JobStatus.FAILED.value,
                "message": f"Job execution failed: {str(e)}",
                "error": {
                    "type": type(e).__name__,
                    "message": str(e),
                },
                "duration_seconds": (
                    datetime.now(timezone.utc) - start_time
                ).total_seconds(),
            }

    async def _find_eligible_invoices(self) -> List[Dict[str, Any]]:
        """
        Find invoices eligible for automatic matching

        Returns:
            List of invoice header dicts from ERP service
        """
        try:
            # Build filter criteria
            filters = self._build_invoice_filters()

            logger.info(f"[AutoMatching] Searching invoices with filters: {filters}")

            # Call ERP Integration Service to get invoices
            invoices = await self.erp_client.get_invoice_by_dynamic_filter(
                filters=filters,
                limit=self.max_invoices_per_run,
                order_by="issued_date",
                order_direction="asc",
            )

            # Additional validation/filtering
            eligible = []
            for invoice in invoices:
                if self._is_invoice_eligible(invoice):
                    eligible.append(invoice)

            logger.info(
                f"[AutoMatching] Found {len(eligible)} eligible invoices "
                f"(out of {len(invoices)} total)"
            )

            return eligible

        except Exception as e:
            logger.error(f"Failed to find eligible invoices: {e}", exc_info=True)
            raise

    def _build_invoice_filters(self) -> Dict[str, Any]:
        """Build filter criteria for invoice search"""
        filters = {}

        # Status filter
        if self.invoice_statuses:
            filters["matching_status__in"] = self.invoice_statuses

        # Company codes filter
        if self.company_codes:
            filters["company_code__in"] = self.company_codes

        # Branch codes filter
        if self.branch_codes:
            filters["branch_code__in"] = self.branch_codes

        # Date filter (invoice age)
        if self.max_invoice_age_days:
            cutoff_date = datetime.now(timezone.utc) - timedelta(
                days=self.max_invoice_age_days
            )
            filters["issued_date__gte"] = cutoff_date.isoformat()

        # Amount filters
        if self.min_total_amount:
            filters["total_amount_after_vat__gte"] = self.min_total_amount

        if self.max_total_amount:
            filters["total_amount_after_vat__lte"] = self.max_total_amount

        # Exclude already matched (unless force_reprocess)
        if not self.force_reprocess:
            filters["matching_status__not_in"] = [
                HeaderMatchingStatusEnum.FULLY_MATCHED.value,
            ]

        return filters

    def _is_invoice_eligible(self, invoice: Dict[str, Any]) -> bool:
        """
        Additional business logic to determine if invoice is eligible

        Args:
            invoice: Invoice header dict from API

        Returns:
            True if eligible for matching
        """
        # Must have vendor tax code
        if not invoice.get("vendor_tax_code"):
            logger.debug(
                f"Invoice {invoice.get('invoice_number')} skipped: "
                f"missing vendor_tax_code"
            )
            return False

        # Must have company code
        if not invoice.get("company_code"):
            logger.debug(
                f"Invoice {invoice.get('invoice_number')} skipped: "
                f"missing company_code"
            )
            return False

        # Must have line items
        items = invoice.get("items", [])
        if not items or len(items) == 0:
            logger.debug(
                f"Invoice {invoice.get('invoice_number')} skipped: " f"no line items"
            )
            return False

        # Check if signature is valid (optional requirement)
        signature_valid = invoice.get("signature_valid")
        if signature_valid is False:
            logger.debug(
                f"Invoice {invoice.get('invoice_number')} skipped: "
                f"invalid signature"
            )
            return False

        return True

    async def _process_invoices_in_batches(
        self,
        invoices: List[Dict[str, Any]],
        execution_id: UUID,
        triggered_by: str,
    ) -> List[BatchMatchingResult]:
        """
        Process invoices in batches with concurrency control

        Args:
            invoices: List of invoice headers
            execution_id: Job execution ID
            triggered_by: Trigger source

        Returns:
            List of batch results
        """
        batch_results = []

        # Split into batches
        invoice_ids = [inv["invoice_id"] for inv in invoices]
        batches = [
            invoice_ids[i : i + self.batch_size]
            for i in range(0, len(invoice_ids), self.batch_size)
        ]

        logger.info(
            f"[AutoMatching] Processing {len(invoice_ids)} invoices "
            f"in {len(batches)} batches (batch_size={self.batch_size})"
        )

        # Process each batch
        for batch_num, batch_invoice_ids in enumerate(batches, 1):
            try:
                logger.info(
                    f"[AutoMatching] Processing batch {batch_num}/{len(batches)} "
                    f"({len(batch_invoice_ids)} invoices)"
                )

                # Convert invoice_ids to strings (if UUIDs)
                batch_invoice_ids_str = [str(inv_id) for inv_id in batch_invoice_ids]

                # Call matching service batch processing
                batch_result = await self.matching_service.process_batch_matching(
                    invoice_ids=batch_invoice_ids_str,
                    user_id=triggered_by,
                    force_reprocess=self.force_reprocess,
                    max_concurrent=self.max_concurrent,
                )

                batch_results.append(batch_result)

                logger.info(
                    f"[AutoMatching] ✓ Batch {batch_num} completed: "
                    f"{batch_result.successful_invoices}/"
                    f"{batch_result.total_invoices} successful"
                )

                # Optional: Add delay between batches to avoid overload
                if batch_num < len(batches):
                    await asyncio.sleep(1)

            except Exception as e:
                logger.error(
                    f"[AutoMatching] ✗ Batch {batch_num} failed: {e}",
                    exc_info=True,
                )
                # Continue to next batch even if one fails
                continue

        return batch_results

    def _aggregate_batch_results(
        self,
        batch_results: List[BatchMatchingResult],
        total_eligible: int,
        start_time: datetime,
    ) -> Dict[str, Any]:
        """
        Aggregate results from all batches

        Args:
            batch_results: List of batch matching results
            total_eligible: Total number of eligible invoices
            start_time: Job start time

        Returns:
            Aggregated result dict
        """
        total_processed = sum(b.total_invoices for b in batch_results)
        total_successful = sum(b.successful_invoices for b in batch_results)
        total_failed = sum(b.failed_invoices for b in batch_results)
        total_items_processed = sum(b.total_items_processed for b in batch_results)
        total_items_matched = sum(b.total_items_matched for b in batch_results)

        # Calculate overall success rate
        overall_success_rate = (
            (total_successful / total_processed * 100) if total_processed > 0 else 0.0
        )

        # Calculate duration
        duration = (datetime.now(timezone.utc) - start_time).total_seconds()

        # Aggregate error summary
        error_summary: dict[str, Any] = {}
        for batch in batch_results:
            for error_type, errors in batch.error_summary.items():
                if error_type not in error_summary:
                    error_summary[error_type] = []
                error_summary[error_type].extend(errors)

        # Determine final status
        if total_processed == 0:
            status = JobStatus.COMPLETED.value
        elif total_successful == total_processed:
            status = JobStatus.COMPLETED.value
        elif total_successful == 0:
            status = JobStatus.FAILED.value
        else:
            status = JobStatus.COMPLETED.value  # Partial success

        return {
            "status": status,
            "message": (
                f"Processed {total_processed} invoices: "
                f"{total_successful} successful, {total_failed} failed"
            ),
            "metrics": {
                "eligible_invoices": total_eligible,
                "processed_invoices": total_processed,
                "successful_invoices": total_successful,
                "failed_invoices": total_failed,
                "skipped_invoices": total_eligible - total_processed,
                "overall_success_rate": round(overall_success_rate, 2),
                "total_items_processed": total_items_processed,
                "total_items_matched": total_items_matched,
                "batches_processed": len(batch_results),
            },
            "error_summary": error_summary,
            "duration_seconds": round(duration, 2),
        }

    async def validate_config(self) -> Tuple[bool, Optional[str]]:
        """
        Validate job configuration

        Returns:
            Tuple of (is_valid, error_message)
        """
        # Validate batch size
        if self.batch_size < 1 or self.batch_size > 100:
            return False, "batch_size must be between 1 and 100"

        # Validate max concurrent
        if self.max_concurrent < 1 or self.max_concurrent > 10:
            return False, "max_concurrent must be between 1 and 10"

        # Validate max invoices per run
        if self.max_invoices_per_run < 1 or self.max_invoices_per_run > 1000:
            return False, "max_invoices_per_run must be between 1 and 1000"

        # Validate company codes (if provided)
        if self.company_codes:
            if not isinstance(self.company_codes, list):
                return False, "company_codes must be a list"

        # Validate invoice statuses
        if self.invoice_statuses:
            valid_statuses = [s.value for s in HeaderMatchingStatusEnum]
            for status in self.invoice_statuses:
                if status not in valid_statuses:
                    return False, f"Invalid invoice_status: {status}"

        return True, None

    def get_default_config(self) -> Dict[str, Any]:
        """Get default configuration for auto matching job"""
        return {
            "company_codes": [],  # Empty = all companies
            "branch_codes": [],  # Empty = all branches
            "invoice_statuses": [
                "pending",
                "extracted",
                "validated",
            ],
            "max_invoice_age_days": 30,
            "min_total_amount": None,
            "max_total_amount": None,
            "max_invoices_per_run": 100,
            "batch_size": 10,
            "max_concurrent": 3,
            "force_reprocess": False,
            "retry_failed_sessions": False,
        }
