from typing import Any, Optional
from uuid import UUID

from app.schemas.main.schema_invoice import InvoiceItemSearchFilter, InvoiceSearchFilter


class InvoiceFilterBuilder:
    """Helper builder for invoice-related filters"""

    @staticmethod
    def build_header_filter(
        company_code: Optional[str] = None,
        branch_code: Optional[str] = None,
        vendor_tax_code: Optional[str] = None,
        vendor_name: Optional[str] = None,
        invoice_number: Optional[str] = None,
        invoice_type: Optional[str] = None,
        issued_date_from: Optional[str] = None,
        issued_date_to: Optional[str] = None,
        total_amount_from: Optional[float] = None,
        total_amount_to: Optional[float] = None,
        approval_status: Optional[str] = None,
        matching_status: Optional[str] = None,
        posting_status: Optional[str] = None,
        signature_valid: Optional[bool] = None,
        verified_by_gdt: Optional[bool] = None,
        is_active: Optional[str] = "Y",
    ) -> InvoiceSearchFilter:
        """Build InvoiceSearchFilter for header"""

        filters: dict[str, Any] = {}

        if company_code:
            filters["company_code"] = company_code
        if branch_code:
            filters["branch_code"] = branch_code
        if vendor_tax_code:
            filters["vendor_tax_code"] = vendor_tax_code
        if vendor_name:
            filters["vendor_name"] = vendor_name
        if invoice_number:
            filters["invoice_number"] = invoice_number
        if invoice_type:
            filters["invoice_type"] = invoice_type
        if issued_date_from:
            filters["issued_date_from"] = issued_date_from
        if issued_date_to:
            filters["issued_date_to"] = issued_date_to
        if total_amount_from is not None:
            filters["total_amount_from"] = total_amount_from
        if total_amount_to is not None:
            filters["total_amount_to"] = total_amount_to
        if approval_status:
            filters["approval_status"] = approval_status
        if matching_status:
            filters["matching_status"] = matching_status
        if posting_status:
            filters["posting_status"] = posting_status
        if signature_valid is not None:
            filters["signature_valid"] = signature_valid
        if verified_by_gdt is not None:
            filters["verified_by_gdt"] = verified_by_gdt
        if is_active:
            filters["is_active"] = is_active

        return InvoiceSearchFilter(**filters)

    @staticmethod
    def build_item_filter(
        invoice_id: Optional[UUID] = None,
        product_code: Optional[str] = None,
        product_name: Optional[str] = None,
        line_type: Optional[str] = None,
        quantity_from: Optional[float] = None,
        quantity_to: Optional[float] = None,
        unit_price_from: Optional[float] = None,
        unit_price_to: Optional[float] = None,
        amount_from: Optional[float] = None,
        amount_to: Optional[float] = None,
        matching_status: Optional[str] = None,
        tolerance_status: Optional[str] = None,
        promotion_flag: Optional[bool] = None,
        is_active: Optional[str] = "Y",
    ) -> InvoiceItemSearchFilter:
        """Build InvoiceItemSearchFilter for line items"""

        filters: dict[str, Any] = {}

        if invoice_id:
            filters["invoice_id"] = invoice_id
        if product_code:
            filters["product_code"] = product_code
        if product_name:
            filters["product_name"] = product_name
        if line_type:
            filters["line_type"] = line_type
        if quantity_from is not None:
            filters["quantity_from"] = quantity_from
        if quantity_to is not None:
            filters["quantity_to"] = quantity_to
        if unit_price_from is not None:
            filters["unit_price_from"] = unit_price_from
        if unit_price_to is not None:
            filters["unit_price_to"] = unit_price_to
        if amount_from is not None:
            filters["amount_from"] = amount_from
        if amount_to is not None:
            filters["amount_to"] = amount_to
        if matching_status:
            filters["matching_status"] = matching_status
        if tolerance_status:
            filters["tolerance_status"] = tolerance_status
        if promotion_flag is not None:
            filters["promotion_flag"] = promotion_flag
        if is_active:
            filters["is_active"] = is_active

        return InvoiceItemSearchFilter(**filters)
