"""
Invoice Service Module

Business logic layer for invoice operations
"""

import uuid
from collections import defaultdict
from typing import Any, Dict, List, Optional
from datetime import datetime
from sqlalchemy.orm import Session

from app.database.repositories.repository_invoice import (
    InvoiceHeaderRepository,
    InvoiceItemRepository,
)
from app.schemas.main.schema_invoice import (
    InvoiceHeader,
    InvoiceHeaderList,
    InvoiceHeaderUpdate,
    InvoiceHeaderWithItems,
    InvoiceItem,
    InvoiceItemList,
    InvoiceItemSearchFilter,
    InvoiceItemUpdate,
    InvoiceSearchFilter,
    InvoiceSummary,
    SchemaInvoiceHeaderSummary,
)


class InvoiceService:
    """Service for invoice business logic"""

    def __init__(self, db: Session):
        self.db = db
        self.header_repo = InvoiceHeaderRepository(db)
        self.item_repo = InvoiceItemRepository(db)

    def get_invoice_by_id(self, invoice_id: uuid.UUID) -> Optional[InvoiceHeader]:
        """Get invoice header by ID"""
        invoice = self.header_repo.get(invoice_id)
        if not invoice:
            return None
        return InvoiceHeader.model_validate(invoice)

    def get_invoice_with_items(
        self, invoice_id: uuid.UUID
    ) -> Optional[InvoiceHeaderWithItems]:
        """Get invoice with all line items"""
        invoice = self.header_repo.get_with_items(invoice_id)
        if not invoice:
            return None
        return InvoiceHeaderWithItems.model_validate(invoice)

    def get_invoices_with_items(
        self, invoice_ids: list[uuid.UUID]
    ) -> Optional[list[InvoiceHeaderWithItems]]:
        """Get invoice with all line items"""
        invoices = self.header_repo.get_with_items_by_ids(invoice_ids=invoice_ids)
        if not invoices:
            return None
        return [InvoiceHeaderWithItems.model_validate(inv) for inv in invoices]

    def get_invoice_by_number(
        self, vendor_tax_code: str, invoice_number: str, template_code: str
    ) -> Optional[InvoiceHeader]:
        """Get invoice by business key (vendor + invoice number + template)"""
        invoice = self.header_repo.get_by_invoice_number(
            vendor_tax_code, invoice_number, template_code
        )
        if not invoice:
            return None
        return InvoiceHeader.model_validate(invoice)

    def search_invoices(
        self, search_filter: InvoiceSearchFilter, page: int = 1, size: int = 20
    ) -> InvoiceHeaderList:
        """Search invoices with pagination and filtering"""
        # Calculate skip
        skip = (page - 1) * size

        # Search
        items, total = self.header_repo.search_invoices(search_filter, skip, size)

        # Convert to schema
        invoice_items = [InvoiceHeader.model_validate(item) for item in items]

        # Calculate pages
        pages = (total + size - 1) // size if total > 0 else 0

        return InvoiceHeaderList(
            items=invoice_items, total=total, page=page, size=size, pages=pages
        )

    def get_pending_matching_invoices(
        self, page: int = 1, size: int = 20
    ) -> InvoiceHeaderList:
        """Get invoices pending matching with pagination"""
        skip = (page - 1) * size
        all_items = self.header_repo.get_pending_matching(limit=1000)

        # Manual pagination
        total = len(all_items)
        items = all_items[skip : skip + size]
        pages = (total + size - 1) // size if total > 0 else 0

        invoice_items = [InvoiceHeader.model_validate(item) for item in items]

        return InvoiceHeaderList(
            items=invoice_items, total=total, page=page, size=size, pages=pages
        )

    def get_pending_posting_invoices(
        self, page: int = 1, size: int = 20
    ) -> InvoiceHeaderList:
        """Get invoices ready for posting"""
        skip = (page - 1) * size
        all_items = self.header_repo.get_pending_posting(limit=1000)

        total = len(all_items)
        items = all_items[skip : skip + size]
        pages = (total + size - 1) // size if total > 0 else 0

        invoice_items = [InvoiceHeader.model_validate(item) for item in items]

        return InvoiceHeaderList(
            items=invoice_items, total=total, page=page, size=size, pages=pages
        )

    def get_invoices_requiring_review(
        self, page: int = 1, size: int = 20
    ) -> InvoiceHeaderList:
        """Get invoices requiring manual review"""
        skip = (page - 1) * size
        all_items = self.header_repo.get_requiring_manual_review(limit=1000)

        total = len(all_items)
        items = all_items[skip : skip + size]
        pages = (total + size - 1) // size if total > 0 else 0

        invoice_items = [InvoiceHeader.model_validate(item) for item in items]

        return InvoiceHeaderList(
            items=invoice_items, total=total, page=page, size=size, pages=pages
        )

    def get_invoice_headers_by_dynamic_filters(
        self,
        filters: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        """
        Service: Lấy danh sách Invoice Header theo điều kiện động (dynamic filters)
        ----------------------------------------------------------------------
        Args:
            filters: dict chứa các điều kiện lọc linh hoạt, ví dụ:
                    {
                        "vendor_tax_code": "1000000002",
                        "company_code": "1000",
                        "fields": "invoice_id,vendor_tax_code,company_code,issued_date",
                        "is_active": True
                    }

        Returns:
            list[dict]: danh sách Invoice headers (đã áp dụng filter và field selection)
        """
        filters = filters or {}

        try:
            # Gọi repo xử lý truy vấn
            results = self.header_repo.get_invoice_headers_by_dynamic_filters(
                filters=filters
            )

            return results

        except Exception:
            raise

    def get_invoice_summary(
        self, search_filter: Optional[InvoiceSearchFilter] = None
    ) -> InvoiceSummary:
        """Get invoice summary statistics"""
        return self.header_repo.get_summary_statistics(search_filter)


    def get_invoices_by_date_range(
        self, start_date: datetime, end_date: datetime
    ) -> List[SchemaInvoiceHeaderSummary]:
        """
        Lấy danh sách Invoice trong khoảng thời gian (không bao gồm items)

        Args:
            start_date: Ngày bắt đầu
            end_date: Ngày kết thúc

        Returns:
            Danh sách Invoice headers

        Raises:
            ValueError: Nếu start_date > end_date
        """
        if start_date > end_date:
            raise ValueError("start_date must be before or equal to end_date")

        invoice_headers = self.header_repo.get_invoices_by_date_range(start_date, end_date)
        return [
            SchemaInvoiceHeaderSummary.model_validate(invoice)
            for invoice in invoice_headers
        ]


    def get_invoice_items_by_invoice_ids(
        self, invoice_ids: List[uuid.UUID]
    ) -> Optional[Dict[uuid.UUID, List[InvoiceItem]]]:
        """
        Lấy danh sách chi tiết Invoice items theo danh sách Invoice header IDs, gom theo từng Invoice.

        Args:
            po_ids: Danh sách UUID của các PO cần tìm.

        Returns:
            Dict[UUID, List[InvoiceItem]] hoặc None nếu không tìm thấy.
        """
        invoice_items = self.item_repo.get_invoice_items_by_invoice_ids(invoice_ids)
        if not invoice_items:
            return None

        grouped_items: Dict[uuid.UUID, List[InvoiceItem]] = defaultdict(list)

        for item in invoice_items:
            # Nếu repo trả ORM object → chuyển sang schema
            if not isinstance(item, dict):
                schema_item = InvoiceItem.model_validate(item.__dict__)
            else:
                schema_item = InvoiceItem.model_validate(item)

            grouped_items[item.invoice_id].append(schema_item)

        return dict(grouped_items)

    def get_invoice_item_by_id(
        self, invoice_item_id: uuid.UUID
    ) -> Optional[InvoiceItem]:
        """Get invoice item by ID"""
        item = self.item_repo.get(invoice_item_id)
        if not item:
            return None
        return InvoiceItem.model_validate(item)

    def get_invoice_items_by_invoice(self, invoice_id: uuid.UUID) -> List[InvoiceItem]:
        """Get all items for an invoice"""
        items = self.item_repo.get_by_invoice(invoice_id)
        return [InvoiceItem.model_validate(item) for item in items]

    def search_invoice_items(
        self, search_filter: InvoiceItemSearchFilter, page: int = 1, size: int = 20
    ) -> InvoiceItemList:
        """Search invoice items with pagination"""
        skip = (page - 1) * size
        items, total = self.item_repo.search_items(search_filter, skip, size)

        invoice_items = [InvoiceItem.model_validate(item) for item in items]
        pages = (total + size - 1) // size if total > 0 else 0

        return InvoiceItemList(
            items=invoice_items, total=total, page=page, size=size, pages=pages
        )

    def get_unmatched_items(self, page: int = 1, size: int = 20) -> InvoiceItemList:
        """Get unmatched invoice items"""
        skip = (page - 1) * size
        all_items = self.item_repo.get_unmatched_items(limit=1000)

        total = len(all_items)
        items = all_items[skip : skip + size]
        pages = (total + size - 1) // size if total > 0 else 0

        invoice_items = [InvoiceItem.model_validate(item) for item in items]

        return InvoiceItemList(
            items=invoice_items, total=total, page=page, size=size, pages=pages
        )

    def get_items_with_tolerance_issues(
        self, page: int = 1, size: int = 20
    ) -> InvoiceItemList:
        """Get items exceeding tolerance thresholds"""
        skip = (page - 1) * size
        all_items = self.item_repo.get_items_with_tolerance_issues(limit=1000)

        total = len(all_items)
        items = all_items[skip : skip + size]
        pages = (total + size - 1) // size if total > 0 else 0

        invoice_items = [InvoiceItem.model_validate(item) for item in items]

        return InvoiceItemList(
            items=invoice_items, total=total, page=page, size=size, pages=pages
        )

    def update_invoice_header(
        self, invoice_id: uuid.UUID, update_data: InvoiceHeaderUpdate
    ) -> Optional[InvoiceHeader]:
        """
        Update invoice header

        Args:
            invoice_id: Invoice ID to update
            update_data: Update data

        Returns:
            Updated invoice header or None if not found
        """
        # Check if invoice exists
        existing_invoice = self.header_repo.get(invoice_id)
        if not existing_invoice:
            return None

        # Update the invoice
        updated_invoice = self.header_repo.update(invoice_id, update_data)

        if not updated_invoice:
            return None

        return InvoiceHeader.model_validate(updated_invoice)

    def update_invoice_item(
        self, invoice_item_id: uuid.UUID, update_data: InvoiceItemUpdate
    ) -> Optional[InvoiceItem]:
        """
        Update invoice item

        Args:
            invoice_item_id: Invoice item ID to update
            update_data: Update data

        Returns:
            Updated invoice item or None if not found
        """
        # Check if item exists
        existing_item = self.item_repo.get(invoice_item_id)
        if not existing_item:
            return None

        # Update the item
        updated_item = self.item_repo.update(invoice_item_id, update_data)

        if not updated_item:
            return None

        return InvoiceItem.model_validate(updated_item)


def get_invoice_service(db: Session) -> InvoiceService:
    """Factory function to get InvoiceService instance"""
    return InvoiceService(db)
