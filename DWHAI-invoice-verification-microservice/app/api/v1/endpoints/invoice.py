# app/api/v1/endpoints/invoice.py

"""
Invoice verification API endpoints
"""

import asyncio
from datetime import datetime

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException

from app.api.dependencies import get_invoice_repository
from app.config.settings import settings
from app.repositories.repository_invoice import InvoiceRepository
from app.schemas.invoice import (
    BatchProcessRequest,
    BatchProcessResponse,
    BusinessStatusRequest,
    BusinessStatusResponse,
    InvoiceVerificationRequest,
    InvoiceVerificationResponse,
)
from app.services.business_checker import BusinessStatusService
from app.services.captcha_solver import CaptchaSolverService
from app.services.invoice_verifier import InvoiceVerificationService
from app.services.selenium_manager import SeleniumManager
from app.utils.exceptions import (
    BusinessStatusCheckException,
    VerificationFailedException,
)
from app.utils.logger import setup_logger

logger = setup_logger(__name__)
router = APIRouter(prefix="/api/v1", tags=["Invoice Verification"])


@router.post("/verify-invoice", response_model=InvoiceVerificationResponse)
async def verify_single_invoice(
    request: InvoiceVerificationRequest,
    repo: InvoiceRepository = Depends(get_invoice_repository),
):
    """
    Verify a single invoice on GDT website

    This endpoint:
    1. Opens browser
    2. Navigates to GDT website
    3. Fills invoice information
    4. Solves captcha using GPT-4o
    5. Submits and parses result
    6. Updates database if verified
    """
    selenium_manager = None

    try:
        logger.info(
            f"Verify invoice request: {request.invoice_series}-{request.invoice_number}",
            extra={
                "vendor_tax_code": request.vendor_tax_code,
                "invoice_series": request.invoice_series,
                "invoice_number": request.invoice_number,
            },
        )

        # Initialize services
        selenium_manager = SeleniumManager()
        await selenium_manager.initialize()

        captcha_solver = CaptchaSolverService()

        verification_service = InvoiceVerificationService(
            selenium_manager=selenium_manager,
            captcha_solver=captcha_solver,
            invoice_repository=repo,
        )

        # Convert request to dict
        invoice_data = request.model_dump()

        # Verify invoice
        result = await verification_service.verify_invoice(invoice_data)

        return InvoiceVerificationResponse(**result)

    except VerificationFailedException as e:
        logger.error(f"Verification failed: {e.message}")
        raise HTTPException(status_code=400, detail=e.message)
    except Exception as e:
        logger.error(f"Unexpected error during verification: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Internal error: {str(e)}")
    finally:
        if selenium_manager:
            await selenium_manager.cleanup()


@router.post("/check-business-status", response_model=BusinessStatusResponse)
async def check_business_status(request: BusinessStatusRequest):
    """
    Check business/vendor status on GDT website

    Verifies if the vendor is actively registered and operating
    """
    selenium_manager = None

    try:
        logger.info(
            f"Business status check request: {request.vendor_tax_code}",
            extra={"vendor_tax_code": request.vendor_tax_code},
        )

        # Initialize services
        selenium_manager = SeleniumManager()
        await selenium_manager.initialize()

        captcha_solver = CaptchaSolverService()

        business_service = BusinessStatusService(
            selenium_manager=selenium_manager, captcha_solver=captcha_solver
        )

        # Check status
        result = await business_service.check_business_status(request.vendor_tax_code)

        return BusinessStatusResponse(**result)

    except BusinessStatusCheckException as e:
        logger.error(f"Business status check failed: {e.message}")
        raise HTTPException(status_code=400, detail=e.message)
    except Exception as e:
        logger.error(f"Unexpected error during business check: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Internal error: {str(e)}")
    finally:
        if selenium_manager:
            await selenium_manager.cleanup()


@router.post("/batch-verify", response_model=BatchProcessResponse)
async def batch_verify_invoices(
    request: BatchProcessRequest,
    background_tasks: BackgroundTasks,
    repo: InvoiceRepository = Depends(get_invoice_repository),
):
    """
    Batch verify multiple invoices

    This processes invoices in the background and returns immediately
    Use /health/stats endpoint to check progress
    """
    try:
        logger.info(
            "Batch verification request",
            extra={
                "batch_size": request.batch_size,
                "matching_status": request.matching_status_filter,
            },
        )

        # Get unverified invoices
        invoices = await repo.get_unverified_invoices(
            matching_status=request.matching_status_filter, limit=request.batch_size
        )

        if not invoices:
            return BatchProcessResponse(
                total_processed=0,
                successful=0,
                failed=0,
                processing_time_seconds=0,
                results=[],
            )

        # Process invoices
        start_time = datetime.utcnow()
        results = []
        successful = 0
        failed = 0

        # Process with concurrency control
        semaphore = asyncio.Semaphore(settings.MAX_CONCURRENT_WORKERS)

        async def process_invoice(invoice_row):
            async with semaphore:
                selenium_manager = None
                try:
                    # Convert row to dict
                    invoice_data = {
                        "vendor_tax_code": invoice_row.vendor_tax_code,
                        "invoice_type": invoice_row.invoice_type,
                        "invoice_series": invoice_row.invoice_series,
                        "invoice_number": invoice_row.invoice_number,
                        "total_vat_amount": float(invoice_row.total_vat_amount),
                        "total_amount_after_vat": float(
                            invoice_row.total_amount_after_vat
                        ),
                    }

                    # Initialize services
                    selenium_manager = SeleniumManager()
                    await selenium_manager.initialize()

                    captcha_solver = CaptchaSolverService()

                    verification_service = InvoiceVerificationService(
                        selenium_manager=selenium_manager,
                        captcha_solver=captcha_solver,
                        invoice_repository=repo,
                    )

                    # Verify
                    result = await verification_service.verify_invoice(invoice_data)
                    return {"status": "success", "result": result}

                except Exception as e:
                    logger.error(f"Failed to process invoice: {e}")
                    return {"status": "failed", "error": str(e)}
                finally:
                    if selenium_manager:
                        await selenium_manager.cleanup()

        # Process all invoices concurrently
        tasks = [process_invoice(inv) for inv in invoices]
        task_results = await asyncio.gather(*tasks, return_exceptions=True)

        # Aggregate results
        for task_result in task_results:
            if isinstance(task_result, dict):
                if task_result["status"] == "success":
                    successful += 1
                    if "result" in task_result and isinstance(
                        task_result["result"], dict
                    ):
                        results.append(
                            InvoiceVerificationResponse(**task_result["result"])
                        )
                else:
                    failed += 1
            else:
                failed += 1

        duration = (datetime.utcnow() - start_time).total_seconds()

        logger.info(
            f"Batch processing completed: {successful} successful, {failed} failed",
            extra={"duration_ms": duration * 1000},
        )

        return BatchProcessResponse(
            total_processed=len(invoices),
            successful=successful,
            failed=failed,
            processing_time_seconds=duration,
            results=results,
        )

    except Exception as e:
        logger.error(f"Batch processing error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/invoices/unverified")
async def get_unverified_invoices(
    limit: int = 10, repo: InvoiceRepository = Depends(get_invoice_repository)
):
    """
    Get list of unverified invoices
    """
    try:
        invoices = await repo.get_unverified_invoices(limit=limit)

        return {
            "status": "success",
            "count": len(invoices),
            "invoices": [
                {
                    "vendor_tax_code": inv.vendor_tax_code,
                    "invoice_type": inv.invoice_type,
                    "invoice_series": inv.invoice_series,
                    "invoice_number": inv.invoice_number,
                    "total_vat_amount": float(inv.total_vat_amount)
                    if inv.total_vat_amount is not None
                    else 0.0,
                    "total_amount_after_vat": float(inv.total_amount_after_vat)
                    if inv.total_amount_after_vat is not None
                    else 0.0,
                }
                for inv in invoices
            ],
        }
    except Exception as e:
        logger.error(f"Failed to get unverified invoices: {e}")
        raise HTTPException(status_code=500, detail=str(e))
