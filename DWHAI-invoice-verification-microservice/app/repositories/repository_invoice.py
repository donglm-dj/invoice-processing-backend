"""
Repository for invoice database operations
"""

import uuid
from datetime import datetime
from typing import List, Optional, cast

from sqlalchemy import select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.invoice import ModelInvoiceHeader
from app.utils.exceptions import DatabaseException, InvoiceNotFoundException
from app.utils.logger import setup_logger

logger = setup_logger(__name__)


class InvoiceRepository:
    """Handles all invoice-related database operations"""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_unverified_invoices(
        self, matching_status: str = "not_started", limit: Optional[int] = None
    ) -> List[ModelInvoiceHeader]:
        """
        Get invoices that need verification

        Args:
            matching_status: Filter by matching status (default: NOT_MATCH)
            limit: Maximum number of invoices to return

        Returns:
            List of invoice headers
        """
        try:
            query = select(ModelInvoiceHeader).where(
                ModelInvoiceHeader.matching_status == matching_status,
                ModelInvoiceHeader.verified_by_gdt.is_(False),
            )

            if limit:
                query = query.limit(limit)

            result = await self.session.execute(query)
            invoices = list(result.scalars().all())

            logger.info(
                f"Retrieved {len(invoices)} unverified invoices",
                extra={"matching_status": matching_status, "count": len(invoices)},
            )

            return invoices

        except Exception as e:
            logger.error(f"Error fetching unverified invoices: {e}")
            raise DatabaseException(
                "Failed to fetch unverified invoices",
                details={"error": str(e), "matching_status": matching_status},
            )

    async def get_invoice_by_id(
        self, invoice_id: uuid.UUID
    ) -> Optional[ModelInvoiceHeader]:
        """
        Get invoice by ID

        Args:
            invoice_id: Invoice UUID

        Returns:
            Invoice header or None
        """
        try:
            query = select(ModelInvoiceHeader).where(
                ModelInvoiceHeader.invoice_id == invoice_id
            )
            result = await self.session.execute(query)
            return result.scalar_one_or_none()

        except Exception as e:
            logger.error(f"Error fetching invoice {invoice_id}: {e}")
            raise DatabaseException(
                "Failed to fetch invoice",
                details={"invoice_id": str(invoice_id), "error": str(e)},
            )

    async def get_invoice_by_details(
        self, vendor_tax_code: str, invoice_series: str, invoice_number: str
    ) -> Optional[ModelInvoiceHeader]:
        """
        Get invoice by business key (vendor_tax_code + series + number)

        Args:
            vendor_tax_code: Vendor tax code
            invoice_series: Invoice series
            invoice_number: Invoice number

        Returns:
            Invoice header or None
        """
        try:
            query = select(ModelInvoiceHeader).where(
                ModelInvoiceHeader.vendor_tax_code == vendor_tax_code,
                ModelInvoiceHeader.invoice_series == invoice_series,
                ModelInvoiceHeader.invoice_number == invoice_number,
            )
            result = await self.session.execute(query)
            return result.scalar_one_or_none()

        except Exception as e:
            logger.error(
                f"Error fetching invoice by details: {e}",
                extra={
                    "vendor_tax_code": vendor_tax_code,
                    "invoice_series": invoice_series,
                    "invoice_number": invoice_number,
                },
            )
            raise DatabaseException(
                "Failed to fetch invoice by details",
                details={
                    "vendor_tax_code": vendor_tax_code,
                    "invoice_series": invoice_series,
                    "invoice_number": invoice_number,
                    "error": str(e),
                },
            )

    async def mark_invoice_verified(
        self,
        vendor_tax_code: str,
        invoice_series: str,
        invoice_number: str,
        verified_by: Optional[str] = "system",
    ) -> bool:
        """
        Mark invoice as verified by GDT

        Args:
            vendor_tax_code: Vendor tax code
            invoice_series: Invoice series
            invoice_number: Invoice number
            verified_by: User who verified (default: system)

        Returns:
            True if update successful
        """
        try:
            stmt = (
                update(ModelInvoiceHeader)
                .where(
                    ModelInvoiceHeader.vendor_tax_code == vendor_tax_code,
                    ModelInvoiceHeader.invoice_series == invoice_series,
                    ModelInvoiceHeader.invoice_number == invoice_number,
                )
                .values(
                    verified_by_gdt=True,
                    updated_at=datetime.utcnow(),
                    updated_by=verified_by,
                )
            )

            result = cast(CursorResult, await self.session.execute(stmt))
            await self.session.commit()

            if result.rowcount == 0:
                logger.warning(
                    "No invoice found to mark as verified",
                    extra={
                        "vendor_tax_code": vendor_tax_code,
                        "invoice_series": invoice_series,
                        "invoice_number": invoice_number,
                    },
                )
                return False

            logger.info(
                f"Invoice marked as verified: {invoice_series}-{invoice_number}",
                extra={
                    "vendor_tax_code": vendor_tax_code,
                    "invoice_series": invoice_series,
                    "invoice_number": invoice_number,
                },
            )

            return True

        except Exception as e:
            await self.session.rollback()
            logger.error(
                f"Error marking invoice as verified: {e}",
                extra={
                    "vendor_tax_code": vendor_tax_code,
                    "invoice_series": invoice_series,
                    "invoice_number": invoice_number,
                },
            )
            raise DatabaseException(
                "Failed to mark invoice as verified",
                details={
                    "vendor_tax_code": vendor_tax_code,
                    "invoice_series": invoice_series,
                    "invoice_number": invoice_number,
                    "error": str(e),
                },
            )

    async def update_matching_status(
        self,
        invoice_id: uuid.UUID,
        matching_status: str,
        updated_by: Optional[str] = "system",
    ) -> bool:
        """
        Update invoice matching status

        Args:
            invoice_id: Invoice UUID
            matching_status: New matching status
            updated_by: User who updated

        Returns:
            True if update successful
        """
        try:
            stmt = (
                update(ModelInvoiceHeader)
                .where(ModelInvoiceHeader.invoice_id == invoice_id)
                .values(
                    matching_status=matching_status,
                    matching_completed_at=datetime.utcnow(),
                    matching_completed_by=updated_by,
                    updated_at=datetime.utcnow(),
                    updated_by=updated_by,
                )
            )

            result = cast(CursorResult, await self.session.execute(stmt))
            await self.session.commit()

            if result.rowcount == 0:
                raise InvoiceNotFoundException(
                    f"Invoice not found: {invoice_id}",
                    details={"invoice_id": str(invoice_id)},
                )

            logger.info(
                f"Invoice matching status updated to {matching_status}",
                extra={
                    "invoice_id": str(invoice_id),
                    "matching_status": matching_status,
                },
            )

            return True

        except InvoiceNotFoundException:
            raise
        except Exception as e:
            await self.session.rollback()
            logger.error(f"Error updating matching status: {e}")
            raise DatabaseException(
                "Failed to update matching status",
                details={
                    "invoice_id": str(invoice_id),
                    "matching_status": matching_status,
                    "error": str(e),
                },
            )

    async def get_statistics(self) -> dict:
        """
        Get invoice verification statistics

        Returns:
            Dictionary with statistics
        """
        try:
            # Total invoices
            total_query = select(ModelInvoiceHeader.invoice_id)
            total_result = await self.session.execute(total_query)
            total_count = len(total_result.all())

            # Verified invoices
            verified_query = select(ModelInvoiceHeader.invoice_id).where(
                ModelInvoiceHeader.verified_by_gdt.is_(True)
            )
            verified_result = await self.session.execute(verified_query)
            verified_count = len(verified_result.all())

            # Pending verification
            pending_query = select(ModelInvoiceHeader.invoice_id).where(
                ModelInvoiceHeader.verified_by_gdt.is_(False),
                ModelInvoiceHeader.matching_status == "not_started",
            )
            pending_result = await self.session.execute(pending_query)
            pending_count = len(pending_result.all())

            return {
                "total_invoices": total_count,
                "verified_invoices": verified_count,
                "pending_verification": pending_count,
                "verification_rate": round(verified_count / total_count * 100, 2)
                if total_count > 0
                else 0,
            }

        except Exception as e:
            logger.error(f"Error getting statistics: {e}")
            raise DatabaseException(
                "Failed to get statistics", details={"error": str(e)}
            )
