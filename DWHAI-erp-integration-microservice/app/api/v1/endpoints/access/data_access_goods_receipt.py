# app/api/endpoints/goods_receipt.py

from datetime import datetime
from typing import List, Tuple
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.schemas.main.schema_main_gr import (
    SchemaGoodReceiptDocumentResponse,
    SchemaGoodReceiptHeaderSummary,
    SchemaGoodReceiptItemResponse,
    SchemaGRStatistics,
    SchemaGRValueSummary,
)
from app.services.outbound.service_access_goods_receipt import GoodsReceiptService

router = APIRouter(prefix="/data-access/goods-receipts", tags=["Data Access"])


class POReference(BaseModel):
    po_number: str
    po_item_number: str


class POReferenceBatchRequest(BaseModel):
    po_refs: List[POReference]


@router.get(
    "/date-range/list",
    response_model=List[SchemaGoodReceiptHeaderSummary],
    summary="Get Goods Receipts by Date Range",
)
def get_goods_receipts_by_date_range(
    start_date: datetime = Query(..., description="Ngày bắt đầu (ISO format)"),
    end_date: datetime = Query(..., description="Ngày kết thúc (ISO format)"),
    db: Session = Depends(get_db),
):
    """
    Lấy danh sách Goods Receipts trong khoảng thời gian

    Args:
        start_date: Ngày bắt đầu (ISO 8601 format)
        end_date: Ngày kết thúc (ISO 8601 format)

    Returns:
        Danh sách GR headers trong khoảng thời gian

    Raises:
        400: Ngày bắt đầu lớn hơn ngày kết thúc
    """
    service = GoodsReceiptService(db)

    try:
        grs = service.get_goods_receipts_by_date_range(start_date, end_date)
        return grs
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e),
        )

@router.get(
    "/by-id/{gr_id}",
    response_model=SchemaGoodReceiptHeaderSummary,
    summary="Get Goods Receipt by ID",
)
def get_goods_receipt_by_id(
    gr_id: UUID,
    db: Session = Depends(get_db),
):
    """
    Lấy thông tin tóm tắt Goods Receipt theo ID

    Args:
        gr_id: UUID của Goods Receipt

    Returns:
        Thông tin tóm tắt của GR header (không bao gồm items)

    Raises:
        404: Không tìm thấy Goods Receipt
    """
    service = GoodsReceiptService(db)
    gr = service.get_goods_receipt_by_id(gr_id)

    if not gr:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Goods Receipt with ID {gr_id} not found",
        )

    return gr


@router.get(
    "/document/{material_document_number}/{fiscal_year}/summary",
    response_model=SchemaGoodReceiptHeaderSummary,
    summary="Get Goods Receipt Summary",
)
def get_goods_receipt_summary(
    material_document_number: str,
    fiscal_year: int,
    db: Session = Depends(get_db),
):
    """
    Lấy thông tin tóm tắt Goods Receipt (không bao gồm items)

    Args:
        material_document_number: Số Material Document
        fiscal_year: Năm tài chính

    Returns:
        Thông tin header của GR (không có items)

    Raises:
        404: Không tìm thấy Goods Receipt
    """
    service = GoodsReceiptService(db)
    gr = service.get_goods_receipt_summary(material_document_number, fiscal_year)

    if not gr:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Goods Receipt {material_document_number}/{fiscal_year} not found",
        )

    return gr


@router.get(
    "/document/{material_document_number}/{fiscal_year}/items",
    response_model=List[SchemaGoodReceiptItemResponse],
    summary="Get Goods Receipt Items",
)
def get_goods_receipt_items(
    material_document_number: str,
    fiscal_year: int,
    db: Session = Depends(get_db),
):
    """
    Lấy danh sách items của Goods Receipt

    Args:
        material_document_number: Số Material Document
        fiscal_year: Năm tài chính

    Returns:
        Danh sách items của GR

    Raises:
        404: Không tìm thấy Goods Receipt
    """
    service = GoodsReceiptService(db)

    try:
        items = service.get_gr_items(material_document_number, fiscal_year)
        return items
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        )


@router.get(
    "/item/by-id/{gr_item_id}",
    response_model=SchemaGoodReceiptItemResponse,
    summary="Get Goods Receipt Item by ID",
)
def get_gr_item_by_id(
    gr_item_id: UUID,
    db: Session = Depends(get_db),
):
    """
    Lấy thông tin chi tiết GR item theo ID

    Args:
        gr_item_id: UUID của GR item

    Returns:
        Thông tin chi tiết của GR item

    Raises:
        404: Không tìm thấy GR item
    """
    service = GoodsReceiptService(db)
    gr_item = service.get_gr_item_by_id(gr_item_id)

    if not gr_item:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Goods Receipt item with ID {gr_item_id} not found",
        )

    return gr_item


@router.post(
    "/items/by-po-refs",
    response_model=List[SchemaGoodReceiptItemResponse],
    summary="Batch get Goods Receipt Items by multiple PO references",
)
def get_gr_items_by_po_refs(
    request: POReferenceBatchRequest,
    db: Session = Depends(get_db),
):
    """
    Lấy danh sách GR items theo nhiều PO refs (po_number + po_item_number).
    """
    service = GoodsReceiptService(db)

    po_refs_dict = [ref.model_dump() for ref in request.po_refs]

    gr_items = service.get_gr_items_by_po_refs(po_refs_dict)

    if not gr_items:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No Goods Receipt items found for provided PO references",
        )

    return gr_items


@router.get(
    "/items/po-reference/{po_number}/{po_item_number}",
    response_model=List[SchemaGoodReceiptItemResponse],
    summary="Get Goods Receipt Items by PO reference",
)
def get_gr_items_by_po_reference(
    po_number: str,
    po_item_number: str,
    db: Session = Depends(get_db),
):
    """
    Lấy thông tin chi tiết GR item theo ID

    Args:
        gr_item_id: UUID của GR item

    Returns:
        Thông tin chi tiết của GR item

    Raises:
        404: Không tìm thấy GR item
    """
    service = GoodsReceiptService(db)
    gr_items = service.get_gr_items_by_po_reference(
        po_number=po_number, po_item_number=po_item_number
    )

    if not gr_items:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Goods Receipt item for PO {po_number} Item {po_item_number} not found",
        )

    return gr_items


@router.get(
    "/document/{material_document_number}/{fiscal_year}/value-summary",
    response_model=SchemaGRValueSummary,
    summary="Get Goods Receipt Value Summary",
)
def get_goods_receipt_value_summary(
    material_document_number: str,
    fiscal_year: int,
    db: Session = Depends(get_db),
):
    """
    Lấy thông tin tóm tắt về giá trị của Goods Receipt

    Args:
        material_document_number: Số Material Document
        fiscal_year: Năm tài chính

    Returns:
        Tóm tắt giá trị bao gồm total quantity/amount và số lượng items

    Raises:
        404: Không tìm thấy Goods Receipt
    """
    service = GoodsReceiptService(db)

    try:
        value_summary = service.get_gr_value_summary(
            material_document_number, fiscal_year
        )
        return value_summary
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        )


@router.get(
    "/vendor/{vendor_code}/list",
    response_model=List[SchemaGoodReceiptHeaderSummary],
    summary="Get Goods Receipts by Vendor",
)
def get_goods_receipts_by_vendor(
    vendor_code: str,
    limit: int = Query(100, ge=1, le=1000, description="Số lượng records tối đa"),
    db: Session = Depends(get_db),
):
    """
    Lấy danh sách Goods Receipts theo vendor

    Args:
        vendor_code: Mã vendor
        limit: Số lượng records tối đa (1-1000, mặc định 100)

    Returns:
        Danh sách GR headers của vendor
    """
    service = GoodsReceiptService(db)
    grs = service.get_goods_receipts_by_vendor(vendor_code, limit)
    return grs


@router.get(
    "/statistics/summary",
    response_model=SchemaGRStatistics,
    summary="Get Goods Receipt Statistics",
)
def get_goods_receipt_statistics(
    db: Session = Depends(get_db),
):
    """
    Lấy thống kê tổng quan về Goods Receipts

    Returns:
        Thống kê bao gồm:
        - Tổng số GR
        - Tổng số lượng
        - Phân bố theo document type
    """
    service = GoodsReceiptService(db)
    stats = service.get_gr_summary_statistics()
    return stats


@router.get(
    "/document/{material_document_number}/{fiscal_year}/exists",
    response_model=dict,
    summary="Check if Goods Receipt Exists",
)
def check_goods_receipt_exists(
    material_document_number: str,
    fiscal_year: int,
    db: Session = Depends(get_db),
):
    """
    Kiểm tra Goods Receipt có tồn tại hay không

    Args:
        material_document_number: Số Material Document
        fiscal_year: Năm tài chính

    Returns:
        {"exists": true/false, "material_document_number": "...", "fiscal_year": ...}
    """
    service = GoodsReceiptService(db)
    exists = service.validate_gr_exists(material_document_number, fiscal_year)

    return {
        "exists": exists,
        "material_document_number": material_document_number,
        "fiscal_year": fiscal_year,
    }


@router.post(
    "/validate/batch",
    response_model=dict,
    summary="Validate Multiple Goods Receipts",
)
def validate_goods_receipts_batch(
    gr_keys: List[dict],
    db: Session = Depends(get_db),
):
    """
    Kiểm tra danh sách GR keys nào đã tồn tại trong hệ thống

    Args:
        gr_keys: Danh sách dict với format:
            [
                {"material_document_number": "...", "fiscal_year": 2024},
                ...
            ]

    Returns:
        {
            "total_checked": số lượng GR được kiểm tra,
            "existing_count": số lượng GR đã tồn tại,
            "existing_grs": [
                {"material_document_number": "...", "fiscal_year": ...},
                ...
            ]
        }

    Raises:
        400: Invalid input format
    """
    try:
        # Convert dict list to tuple list
        gr_tuples: List[Tuple[str, int]] = [
            (item["material_document_number"], item["fiscal_year"]) for item in gr_keys
        ]
    except (KeyError, TypeError) as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid input format. Expected list of dicts with 'material_document_number' and 'fiscal_year' keys. Error: {str(e)}",
        )

    service = GoodsReceiptService(db)
    existing_gr_tuples = service.get_existing_gr_keys(gr_tuples)

    # Convert tuple list back to dict list
    existing_grs = [
        {"material_document_number": mat_doc, "fiscal_year": year}
        for mat_doc, year in existing_gr_tuples
    ]

    return {
        "total_checked": len(gr_keys),
        "existing_count": len(existing_grs),
        "existing_grs": existing_grs,
    }

@router.get(
    "/document/{material_document_number}/{fiscal_year}",
    response_model=SchemaGoodReceiptDocumentResponse,
    summary="Get Goods Receipt with Items",
)
def get_goods_receipt(
    material_document_number: str,
    fiscal_year: int,
    db: Session = Depends(get_db),
):
    """
    Lấy thông tin chi tiết Goods Receipt (bao gồm items)

    Args:
        material_document_number: Số Material Document
        fiscal_year: Năm tài chính

    Returns:
        Thông tin đầy đủ của GR bao gồm header và items

    Raises:
        404: Không tìm thấy Goods Receipt
    """
    service = GoodsReceiptService(db)
    gr = service.get_goods_receipt(material_document_number, fiscal_year)

    if not gr:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Goods Receipt {material_document_number}/{fiscal_year} not found",
        )

    return gr
