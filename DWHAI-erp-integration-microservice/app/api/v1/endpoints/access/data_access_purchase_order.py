# app/api/endpoints/purchase_order.py

from datetime import datetime
from typing import Annotated, Dict, List
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.schemas.main.schema_main_po import (
    SchemaPOStatistics,
    SchemaPOValueSummary,
    SchemaPurchaseOrderHeaderResponse,
    SchemaPurchaseOrderHeaderSummary,
    SchemaPurchaseOrderItemResponse,
)
from app.services.outbound.service_access_purchase_order import PurchaseOrderService

router = APIRouter(prefix="/data-access/purchase-orders", tags=["Data Access"])


@router.get(
    "/{po_number}",
    response_model=SchemaPurchaseOrderHeaderResponse,
    summary="Get Purchase Order with Items",
)
def get_purchase_order(
    po_number: str,
    db: Session = Depends(get_db),
):
    """
    Lấy thông tin chi tiết Purchase Order theo số PO (bao gồm items)

    Args:
        po_number: Số Purchase Order cần tìm

    Returns:
        Thông tin đầy đủ của PO bao gồm header và items

    Raises:
        404: Không tìm thấy Purchase Order
    """
    service = PurchaseOrderService(db)
    po = service.get_purchase_order(po_number)

    if not po:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Purchase Order {po_number} not found",
        )

    return po


@router.get(
    "/by-id/{po_id}",
    response_model=SchemaPurchaseOrderHeaderSummary,
    summary="Get Purchase Order by ID",
)
def get_purchase_order_by_id(
    po_id: UUID,
    db: Session = Depends(get_db),
):
    """
    Lấy thông tin tóm tắt Purchase Order theo ID

    Args:
        po_id: UUID của Purchase Order

    Returns:
        Thông tin tóm tắt của PO header (không bao gồm items)

    Raises:
        404: Không tìm thấy Purchase Order
    """
    service = PurchaseOrderService(db)
    po = service.get_purchase_order_by_id(po_id)

    if not po:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Purchase Order with ID {po_id} not found",
        )

    return po


@router.get(
    "/{po_number}/summary",
    response_model=SchemaPurchaseOrderHeaderSummary,
    summary="Get Purchase Order Summary",
)
def get_purchase_order_summary(
    po_number: str,
    db: Session = Depends(get_db),
):
    """
    Lấy thông tin tóm tắt Purchase Order (không bao gồm items)

    Args:
        po_number: Số Purchase Order cần tìm

    Returns:
        Thông tin header của PO (không có items)

    Raises:
        404: Không tìm thấy Purchase Order
    """
    service = PurchaseOrderService(db)
    po = service.get_purchase_order_summary(po_number)

    if not po:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Purchase Order {po_number} not found",
        )

    return po


@router.get(
    "/{po_number}/items",
    response_model=List[SchemaPurchaseOrderItemResponse],
    summary="Get Purchase Order Items",
)
def get_purchase_order_items(
    po_number: str,
    db: Session = Depends(get_db),
):
    """
    Lấy danh sách items của Purchase Order

    Args:
        po_number: Số Purchase Order

    Returns:
        Danh sách items của PO

    Raises:
        404: Không tìm thấy Purchase Order
    """
    service = PurchaseOrderService(db)

    try:
        items = service.get_po_items(po_number)
        return items
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        )


@router.get(
    "/{po_number}/value-summary",
    response_model=SchemaPOValueSummary,
    summary="Get Purchase Order Value Summary",
)
def get_purchase_order_value_summary(
    po_number: str,
    db: Session = Depends(get_db),
):
    """
    Lấy thông tin tóm tắt về giá trị của Purchase Order

    Args:
        po_number: Số Purchase Order

    Returns:
        Tóm tắt giá trị bao gồm total net/gross value và số lượng items

    Raises:
        404: Không tìm thấy Purchase Order
    """
    service = PurchaseOrderService(db)

    try:
        value_summary = service.get_po_value_summary(po_number)
        return value_summary
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        )


@router.get(
    "/vendor/{vendor_code}/list",
    response_model=List[SchemaPurchaseOrderHeaderSummary],
    summary="Get Purchase Orders by Vendor",
)
def get_purchase_orders_by_vendor(
    vendor_code: str,
    limit: int = Query(100, ge=1, le=1000, description="Số lượng records tối đa"),
    db: Session = Depends(get_db),
):
    """
    Lấy danh sách Purchase Orders theo vendor

    Args:
        vendor_code: Mã vendor
        limit: Số lượng records tối đa (1-1000, mặc định 100)

    Returns:
        Danh sách PO headers của vendor
    """
    service = PurchaseOrderService(db)
    pos = service.get_purchase_orders_by_vendor(vendor_code, limit)
    return pos


@router.get(
    "/date-range/list",
    response_model=List[SchemaPurchaseOrderHeaderSummary],
    summary="Get Purchase Orders by Date Range",
)
def get_purchase_orders_by_date_range(
    start_date: datetime = Query(..., description="Ngày bắt đầu (ISO format)"),
    end_date: datetime = Query(..., description="Ngày kết thúc (ISO format)"),
    db: Session = Depends(get_db),
):
    """
    Lấy danh sách Purchase Orders trong khoảng thời gian

    Args:
        start_date: Ngày bắt đầu (ISO 8601 format)
        end_date: Ngày kết thúc (ISO 8601 format)

    Returns:
        Danh sách PO headers trong khoảng thời gian

    Raises:
        400: Ngày bắt đầu lớn hơn ngày kết thúc
    """
    service = PurchaseOrderService(db)

    try:
        pos = service.get_purchase_orders_by_date_range(start_date, end_date)
        return pos
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )


@router.get("/headers/dynamic-filters")
async def get_po_headers_by_dynamic_filters(
    request: Request,
    db: Session = Depends(get_db),
):
    """
    Get PO Header(s) with dynamic filters.
    Example:
      /api/v1/data-access/purchase-order/headers/dynamic-filters
      ?vendor_code=1000000002
      &company_code=1000
      &fields=id,po_number,vendor_code
      &is_active=Y
    """
    # ✅ Mọi giá trị đều là list[str]
    filters: Dict[str, List[str]] = {}

    for key, value in request.query_params.multi_items():
        if key not in filters:
            filters[key] = []
        filters[key].append(value)

    # Nếu cần, có thể flatten các trường chỉ có 1 giá trị về string
    normalized_filters = {k: v[0] if len(v) == 1 else v for k, v in filters.items()}

    service = PurchaseOrderService(db)
    return service.get_po_headers_by_dynamic_filters(filters=normalized_filters)


@router.get(
    "/statistics/summary",
    response_model=SchemaPOStatistics,
    summary="Get Purchase Order Statistics",
)
def get_purchase_order_statistics(
    db: Session = Depends(get_db),
):
    """
    Lấy thống kê tổng quan về Purchase Orders

    Returns:
        Thống kê bao gồm:
        - Tổng số PO
        - Tổng giá trị net
        - Phân bố theo status
        - Phân bố theo company code
    """
    service = PurchaseOrderService(db)
    stats = service.get_po_summary_statistics()
    return stats


@router.get(
    "/{po_number}/exists",
    response_model=dict,
    summary="Check if Purchase Order Exists",
)
def check_purchase_order_exists(
    po_number: str,
    db: Session = Depends(get_db),
):
    """
    Kiểm tra Purchase Order có tồn tại hay không

    Args:
        po_number: Số Purchase Order cần kiểm tra

    Returns:
        {"exists": true/false, "po_number": "..."}
    """
    service = PurchaseOrderService(db)
    exists = service.validate_po_exists(po_number)

    return {
        "exists": exists,
        "po_number": po_number,
    }


@router.post(
    "/validate/batch",
    response_model=dict,
    summary="Validate Multiple Purchase Orders",
)
def validate_purchase_orders_batch(
    po_numbers: List[str],
    db: Session = Depends(get_db),
):
    """
    Kiểm tra danh sách PO numbers nào đã tồn tại trong hệ thống

    Args:
        po_numbers: Danh sách số Purchase Order cần kiểm tra

    Returns:
        {
            "total_checked": số lượng PO được kiểm tra,
            "existing_count": số lượng PO đã tồn tại,
            "existing_pos": danh sách PO numbers đã tồn tại
        }
    """
    service = PurchaseOrderService(db)
    existing_pos = service.get_existing_po_numbers(po_numbers)

    return {
        "total_checked": len(po_numbers),
        "existing_count": len(existing_pos),
        "existing_pos": existing_pos,
    }


@router.get(
    "/item/by-id/{po_item_id}",
    response_model=SchemaPurchaseOrderItemResponse,
    summary="Get Purchase Order Item by ID",
)
def get_po_item_by_id(
    po_item_id: UUID,
    db: Session = Depends(get_db),
):
    """
    Lấy thông tin chi tiết PO item theo ID

    Args:
        po_item_id: UUID của PO item

    Returns:
        Thông tin chi tiết của PO item

    Raises:
        404: Không tìm thấy PO item
    """
    service = PurchaseOrderService(db)
    po_item = service.get_po_item_by_id(po_item_id)

    if not po_item:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Purchase Order item with ID {po_item_id} not found",
        )

    return po_item


@router.get(
    "/items/by-po-id/{po_id}",
    response_model=List[SchemaPurchaseOrderItemResponse],
    summary="Get Purchase Order Item by ID",
)
def get_po_items_by_po_id(
    po_id: UUID,
    db: Session = Depends(get_db),
):
    """
    Lấy thông tin chi tiết PO item theo ID

    Args:
        po_item_id: UUID của PO item

    Returns:
        Thông tin chi tiết của PO item

    Raises:
        404: Không tìm thấy PO item
    """
    service = PurchaseOrderService(db)
    po_item = service.get_po_items_by_po_id(po_id)

    if not po_item:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Purchase Order item with ID {po_id} not found",
        )

    return po_item


@router.get(
    "/items/by-po-ids",
    response_model=Dict[UUID, List[SchemaPurchaseOrderItemResponse]],
    summary="Get Purchase Order Items by multiple PO IDs",
)
def get_po_items_by_po_ids(
    po_ids: Annotated[List[str], Query(..., description="List of PO UUIDs")],
    db: Annotated[Session, Depends(get_db)],
):
    """
    Lấy danh sách chi tiết PO items theo danh sách PO header IDs.

    Returns:
        Dict[UUID, List[SchemaPurchaseOrderItemResponse]] – gom theo từng PO ID.
    """
    # ✅ Validate và convert string → UUID
    try:
        ids = [UUID(pid) for pid in po_ids]
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail="Invalid UUID format in po_ids",
        )

    # ✅ Gọi service xử lý
    service = PurchaseOrderService(db)
    po_items = service.get_po_items_by_po_ids(ids)

    # ✅ Nếu không có dữ liệu
    if not po_items:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Purchase Order items with IDs {ids} not found",
        )

    return po_items
