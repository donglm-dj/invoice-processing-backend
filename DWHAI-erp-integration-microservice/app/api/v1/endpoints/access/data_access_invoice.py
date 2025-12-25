"""
Invoice Endpoints Module

FastAPI endpoints for invoice operations
"""

import uuid
from datetime import datetime, timezone
from typing import Annotated, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.api.helpers.invoice_filters import InvoiceFilterBuilder
from app.database.connection import get_db
from app.schemas.main.schema_invoice import (
    InvoiceHeader,
    InvoiceHeaderList,
    InvoiceHeaderUpdate,
    InvoiceHeaderWithItems,
    InvoiceItem,
    InvoiceItemList,
    InvoiceItemUpdate,
    InvoiceSummary,
    SchemaInvoiceHeaderSummary,
)
from app.services.outbound.service_access_invoice import get_invoice_service

router = APIRouter(prefix="/data-access/invoices", tags=["Data Access"])


# ==================== Invoice Header Endpoints ====================


@router.get("/summary", response_model=InvoiceSummary)
def get_invoice_summary(
    company_code: Optional[str] = Query(None, description="Filter by company code"),
    issued_date_from: Optional[str] = Query(
        None, description="Filter from date (YYYY-MM-DD)"
    ),
    issued_date_to: Optional[str] = Query(
        None, description="Filter to date (YYYY-MM-DD)"
    ),
    db: Session = Depends(get_db),
):
    """
    Get invoice summary statistics with optional filters

    Returns aggregated statistics including:
    - Total invoices and amounts
    - Status breakdowns
    - Top vendors
    """
    service = get_invoice_service(db)

    search_filter = InvoiceFilterBuilder.build_header_filter(
        company_code=company_code,
        issued_date_from=issued_date_from,
        issued_date_to=issued_date_to,
    )

    return service.get_invoice_summary(search_filter)


@router.get("/search", response_model=InvoiceHeaderList)
def search_invoices(
    # Pagination
    page: int = Query(1, ge=1, description="Page number"),
    size: int = Query(20, ge=1, le=100, description="Page size"),
    # Basic filters
    company_code: Optional[str] = Query(None, description="Company code"),
    branch_code: Optional[str] = Query(None, description="Branch code"),
    vendor_tax_code: Optional[str] = Query(None, description="Vendor tax code"),
    vendor_name: Optional[str] = Query(None, description="Vendor name (fuzzy search)"),
    invoice_number: Optional[str] = Query(None, description="Invoice number"),
    invoice_type: Optional[str] = Query(None, description="Invoice type"),
    # Date filters
    issued_date_from: Optional[str] = Query(
        None, description="Issued from (YYYY-MM-DD)"
    ),
    issued_date_to: Optional[str] = Query(None, description="Issued to (YYYY-MM-DD)"),
    # Amount filters
    total_amount_from: Optional[float] = Query(None, description="Min total amount"),
    total_amount_to: Optional[float] = Query(None, description="Max total amount"),
    # Status filters
    approval_status: Optional[str] = Query(None, description="Approval status"),
    matching_status: Optional[str] = Query(None, description="Matching status"),
    posting_status: Optional[str] = Query(None, description="Posting status"),
    signature_valid: Optional[bool] = Query(None, description="Signature validity"),
    verified_by_gdt: Optional[bool] = Query(None, description="GDT verification"),
    # Activity
    is_active: Optional[str] = Query("Y", description="Active status (Y/N)"),
    db: Session = Depends(get_db),
):
    """
    Search invoices with multiple filters and pagination

    Supports fuzzy search on vendor_name and invoice_number
    """
    service = get_invoice_service(db)

    search_filter = InvoiceFilterBuilder.build_header_filter(
        company_code=company_code,
        branch_code=branch_code,
        vendor_tax_code=vendor_tax_code,
        vendor_name=vendor_name,
        invoice_number=invoice_number,
        invoice_type=invoice_type,
        issued_date_from=issued_date_from,
        issued_date_to=issued_date_to,
        total_amount_from=total_amount_from,
        total_amount_to=total_amount_to,
        approval_status=approval_status,
        matching_status=matching_status,
        posting_status=posting_status,
        signature_valid=signature_valid,
        verified_by_gdt=verified_by_gdt,
        is_active=is_active,
    )

    return service.search_invoices(search_filter, page, size)


@router.get("/pending-matching", response_model=InvoiceHeaderList)
def get_pending_matching_invoices(
    page: int = Query(1, ge=1, description="Page number"),
    size: int = Query(20, ge=1, le=100, description="Page size"),
    db: Session = Depends(get_db),
):
    """
    Get invoices pending matching process

    Returns approved invoices that haven't been matched yet
    """
    service = get_invoice_service(db)
    return service.get_pending_matching_invoices(page, size)


@router.get("/pending-posting", response_model=InvoiceHeaderList)
def get_pending_posting_invoices(
    page: int = Query(1, ge=1, description="Page number"),
    size: int = Query(20, ge=1, le=100, description="Page size"),
    db: Session = Depends(get_db),
):
    """
    Get invoices ready for posting to SAP

    Returns matched and approved invoices that haven't been posted
    """
    service = get_invoice_service(db)
    return service.get_pending_posting_invoices(page, size)


@router.get("/requiring-review", response_model=InvoiceHeaderList)
def get_invoices_requiring_review(
    page: int = Query(1, ge=1, description="Page number"),
    size: int = Query(20, ge=1, le=100, description="Page size"),
    db: Session = Depends(get_db),
):
    """
    Get invoices requiring manual review

    Returns matched/partial matched invoices that need manual verification
    """
    service = get_invoice_service(db)
    return service.get_invoices_requiring_review(page, size)


@router.get("/batch", response_model=List[InvoiceHeaderWithItems])
def get_invoices_by_ids(
    invoice_ids: Annotated[List[str], Query(..., description="List of invoice UUIDs")],
    db: Annotated[Session, Depends(get_db)],
):
    try:
        ids = [uuid.UUID(i) for i in invoice_ids]
    except ValueError:
        raise HTTPException(
            status_code=400, detail="Invalid UUID format in invoice_ids"
        )

    service = get_invoice_service(db)
    invoices = service.get_invoices_with_items(invoice_ids=ids)

    if not invoices:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Invoices with IDs {ids} not found",
        )

    return invoices


@router.get("/headers/dynamic-filters")
async def get_invoice_headers_by_dynamic_filters(
    request: Request,
    db: Session = Depends(get_db),
):
    """
    Get Invoice Header(s) with dynamic filters.
    Example:
      /api/v1/data-access/invoices/headers/dynamic-filters
      ?vendor_tax_code=1000000002
      &company_code=1000
      &fields=invoice_id,vendor_tax_code
      &is_active=True
    """
    # ✅ Mọi giá trị đều là list[str]
    filters: Dict[str, List[str]] = {}

    for key, value in request.query_params.multi_items():
        if key not in filters:
            filters[key] = []
        filters[key].append(value)

    # Nếu cần, có thể flatten các trường chỉ có 1 giá trị về string
    normalized_filters = {k: v[0] if len(v) == 1 else v for k, v in filters.items()}

    service = get_invoice_service(db)
    return service.get_invoice_headers_by_dynamic_filters(filters=normalized_filters)

@router.get(
    "/date-range/list",
    response_model=List[SchemaInvoiceHeaderSummary],
    summary="Get Invoices by Date Range",
)
def get_invoices_by_date_range(
    start_date: datetime = Query(..., description="Ngày bắt đầu (ISO format)"),
    end_date: datetime = Query(..., description="Ngày kết thúc (ISO format)"),
    db: Session = Depends(get_db),
):
    """
    Lấy danh sách Invoices trong khoảng thời gian (theo issued_date)

    Args:
        start_date: Ngày bắt đầu (ISO 8601 format)
        end_date: Ngày kết thúc (ISO 8601 format)

    Returns:
        Danh sách Invoice headers trong khoảng thời gian

    Raises:
        400: Ngày bắt đầu lớn hơn ngày kết thúc
    """
    service = get_invoice_service(db)

    try:
        invoices = service.get_invoices_by_date_range(start_date, end_date)
        return invoices
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )

@router.get("/{invoice_id}", response_model=InvoiceHeaderWithItems)
def get_invoice_by_id(
    invoice_id: uuid.UUID,
    db: Session = Depends(get_db),
):
    """
    Get invoice by ID with all line items

    Returns complete invoice details including all line items
    """
    service = get_invoice_service(db)
    invoice = service.get_invoice_with_items(invoice_id)

    if not invoice:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Invoice with ID {invoice_id} not found",
        )

    return invoice


@router.get(
    "/by-number/{vendor_tax_code}/{invoice_number}/{template_code}",
    response_model=InvoiceHeader,
)
def get_invoice_by_number(
    vendor_tax_code: str,
    invoice_number: str,
    template_code: str,
    db: Session = Depends(get_db),
):
    """
    Get invoice by business key (vendor tax code + invoice number + template code)

    This is the natural business key for looking up invoices
    """
    service = get_invoice_service(db)
    invoice = service.get_invoice_by_number(
        vendor_tax_code, invoice_number, template_code
    )

    if not invoice:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Invoice not found: {vendor_tax_code}/{invoice_number}/{template_code}",
        )

    return invoice


# ==================== Invoice Item Endpoints ====================


@router.get("/{invoice_id}/items", response_model=list[InvoiceItem])
def get_invoice_items(
    invoice_id: uuid.UUID,
    db: Session = Depends(get_db),
):
    """
    Get all line items for a specific invoice

    Returns list of invoice items ordered by line number
    """
    service = get_invoice_service(db)

    # Verify invoice exists
    invoice = service.get_invoice_by_id(invoice_id)
    if not invoice:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Invoice with ID {invoice_id} not found",
        )

    return service.get_invoice_items_by_invoice(invoice_id)


@router.get("/items/search", response_model=InvoiceItemList)
def search_invoice_items(
    # Pagination
    page: int = Query(1, ge=1, description="Page number"),
    size: int = Query(20, ge=1, le=100, description="Page size"),
    # Basic filters
    invoice_id: Optional[uuid.UUID] = Query(None, description="Filter by invoice ID"),
    product_code: Optional[str] = Query(None, description="Product code"),
    product_name: Optional[str] = Query(
        None, description="Product name (fuzzy search)"
    ),
    line_type: Optional[str] = Query(None, description="Line type (goods/service)"),
    # Amount filters
    quantity_from: Optional[float] = Query(None, description="Min quantity"),
    quantity_to: Optional[float] = Query(None, description="Max quantity"),
    unit_price_from: Optional[float] = Query(None, description="Min unit price"),
    unit_price_to: Optional[float] = Query(None, description="Max unit price"),
    amount_from: Optional[float] = Query(None, description="Min line amount"),
    amount_to: Optional[float] = Query(None, description="Max line amount"),
    # Status filters
    matching_status: Optional[str] = Query(None, description="Matching status"),
    tolerance_status: Optional[str] = Query(None, description="Tolerance status"),
    promotion_flag: Optional[bool] = Query(None, description="Promotion flag"),
    # Activity
    is_active: Optional[str] = Query("Y", description="Active status (Y/N)"),
    db: Session = Depends(get_db),
):
    """
    Search invoice items with multiple filters and pagination

    Useful for finding specific products or analyzing line items across invoices
    """
    service = get_invoice_service(db)

    # Build filters dict dynamically
    search_filter = InvoiceFilterBuilder.build_item_filter(
        invoice_id=invoice_id,
        product_code=product_code,
        product_name=product_name,
        line_type=line_type,
        quantity_from=quantity_from,
        quantity_to=quantity_to,
        unit_price_from=unit_price_from,
        unit_price_to=unit_price_to,
        amount_from=amount_from,
        amount_to=amount_to,
        matching_status=matching_status,
        tolerance_status=tolerance_status,
        promotion_flag=promotion_flag,
        is_active=is_active,
    )

    return service.search_invoice_items(search_filter, page, size)


@router.get("/items/unmatched", response_model=InvoiceItemList)
def get_unmatched_items(
    page: int = Query(1, ge=1, description="Page number"),
    size: int = Query(20, ge=1, le=100, description="Page size"),
    db: Session = Depends(get_db),
):
    """
    Get unmatched invoice items

    Returns items from approved invoices that haven't been matched yet
    """
    service = get_invoice_service(db)
    return service.get_unmatched_items(page, size)


@router.get("/items/tolerance-issues", response_model=InvoiceItemList)
def get_items_with_tolerance_issues(
    page: int = Query(1, ge=1, description="Page number"),
    size: int = Query(20, ge=1, le=100, description="Page size"),
    db: Session = Depends(get_db),
):
    """
    Get items with tolerance issues

    Returns items that exceed tolerance thresholds, ordered by variance percentage
    """
    service = get_invoice_service(db)
    return service.get_items_with_tolerance_issues(page, size)


@router.get(
    "/items/by-invoice-ids",
    response_model=Dict[uuid.UUID, List[InvoiceItem]],
    summary="Get Invoice Items by multiple Invoice IDs",
)
def get_invoice_items_by_invoice_ids(
    invoice_ids: Annotated[List[str], Query(..., description="List of Invoice UUIDs")],
    db: Annotated[Session, Depends(get_db)],
):
    """
    Lấy danh sách chi tiết PO items theo danh sách PO header IDs.

    Returns:
        Dict[UUID, List[SchemaPurchaseOrderItemResponse]] – gom theo từng PO ID.
    """
    # ✅ Validate và convert string → UUID
    try:
        ids = [uuid.UUID(invoice_id) for invoice_id in invoice_ids]
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail="Invalid UUID format in invoice_ids",
        )

    # ✅ Gọi service xử lý
    service = get_invoice_service(db)
    invoice_items = service.get_invoice_items_by_invoice_ids(ids)

    # ✅ Nếu không có dữ liệu
    if not invoice_items:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Invoice items with IDs {ids} not found",
        )

    return invoice_items


@router.get("/items/{invoice_item_id}", response_model=InvoiceItem)
def get_invoice_item_by_id(
    invoice_item_id: uuid.UUID,
    db: Session = Depends(get_db),
):
    """
    Get invoice item by ID

    Returns detailed information about a specific line item
    """
    service = get_invoice_service(db)
    item = service.get_invoice_item_by_id(invoice_item_id)

    if not item:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Invoice item with ID {invoice_item_id} not found",
        )

    return item


@router.put("/{invoice_id}", response_model=InvoiceHeader)
def update_invoice_header(
    invoice_id: uuid.UUID,
    update_data: InvoiceHeaderUpdate,
    db: Session = Depends(get_db),
):
    """
    Update invoice header by ID

    Updates invoice header fields. Only provided fields will be updated.

    Args:
        invoice_id: Invoice ID to update
        update_data: Fields to update

    Returns:
        Updated invoice header

    Raises:
        404: Invoice not found
    """
    service = get_invoice_service(db)

    # Set updated_at timestamp
    update_data.updated_at = datetime.now(timezone.utc)

    updated_invoice = service.update_invoice_header(invoice_id, update_data)

    if not updated_invoice:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Invoice with ID {invoice_id} not found",
        )

    return updated_invoice


@router.put("/items/{invoice_item_id}", response_model=InvoiceItem)
def update_invoice_item(
    invoice_item_id: uuid.UUID,
    update_data: InvoiceItemUpdate,
    db: Session = Depends(get_db),
):
    """
    Update invoice item by ID

    Updates invoice item fields. Only provided fields will be updated.

    Args:
        invoice_item_id: Invoice item ID to update
        update_data: Fields to update

    Returns:
        Updated invoice item

    Raises:
        404: Invoice item not found
    """
    service = get_invoice_service(db)

    # Set updated_at timestamp
    update_data.updated_at = datetime.now(timezone.utc)

    updated_item = service.update_invoice_item(invoice_item_id, update_data)

    if not updated_item:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Invoice item with ID {invoice_item_id} not found",
        )

    return updated_item
