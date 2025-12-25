# app/api/endpoints/vendor.py
from typing import List
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.schemas.main.schema_main_vendor import (
    SchemaVendorResponse,
    SchemaVendorStatistics,
    SchemaVendorSummary,
)
from app.services.outbound.service_access_vendor import VendorService

router = APIRouter(prefix="/data-access/vendors", tags=["Data Access"])


@router.get(
    "/{vendor_id}",
    response_model=SchemaVendorResponse,
    summary="Get Vendor by ID",
)
def get_vendor_by_id(
    vendor_id: UUID,
    db: Session = Depends(get_db),
):
    """
    Lấy thông tin chi tiết Vendor theo ID

    Args:
        vendor_id: UUID của vendor

    Returns:
        Thông tin đầy đủ của Vendor

    Raises:
        404: Không tìm thấy Vendor
    """
    service = VendorService(db)
    vendor = service.get_vendor_by_id(vendor_id)

    if not vendor:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Vendor with id {vendor_id} not found",
        )

    return vendor


@router.get(
    "/by-code/{vendor_code}",
    response_model=SchemaVendorResponse,
    summary="Get Vendor by Code",
)
def get_vendor(
    vendor_code: str,
    active_only: bool = Query(True, description="Chỉ lấy vendor đang active"),
    db: Session = Depends(get_db),
):
    """
    Lấy thông tin chi tiết Vendor theo mã

    Args:
        vendor_code: Mã vendor cần tìm
        active_only: Chỉ lấy vendor đang active (default: True)

    Returns:
        Thông tin đầy đủ của Vendor

    Raises:
        404: Không tìm thấy Vendor
    """
    service = VendorService(db)
    vendor = service.get_vendor(vendor_code, active_only)

    if not vendor:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Vendor {vendor_code} not found",
        )

    return vendor


@router.get(
    "/{vendor_code}/summary",
    response_model=SchemaVendorSummary,
    summary="Get Vendor Summary",
)
def get_vendor_summary(
    vendor_code: str,
    db: Session = Depends(get_db),
):
    """
    Lấy thông tin tóm tắt Vendor (chỉ các field chính)

    Args:
        vendor_code: Mã vendor cần tìm

    Returns:
        Thông tin tóm tắt của Vendor (active only)

    Raises:
        404: Không tìm thấy Vendor
    """
    service = VendorService(db)
    vendor = service.get_vendor_summary(vendor_code)

    if not vendor:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Vendor {vendor_code} not found",
        )

    return vendor


@router.get(
    "/",
    response_model=List[SchemaVendorSummary],
    summary="Get All Vendors",
)
def get_all_vendors(
    active_only: bool = Query(True, description="Chỉ lấy vendors đang active"),
    limit: int = Query(
        1000, ge=1, le=5000, description="Số lượng records tối đa (1-5000)"
    ),
    offset: int = Query(0, ge=0, description="Vị trí bắt đầu"),
    db: Session = Depends(get_db),
):
    """
    Lấy danh sách tất cả Vendors với pagination

    Args:
        active_only: Chỉ lấy vendors đang active (default: True)
        limit: Số lượng records tối đa (1-5000, mặc định 1000)
        offset: Vị trí bắt đầu (default: 0)

    Returns:
        Danh sách vendor summaries
    """
    service = VendorService(db)
    vendors = service.get_all_vendors(active_only, limit, offset)
    return vendors


@router.get(
    "/search/query",
    response_model=List[SchemaVendorSummary],
    summary="Search Vendors",
)
def search_vendors(
    search_term: str = Query(
        ..., description="Từ khóa tìm kiếm (code, short name, full name, tax code)"
    ),
    active_only: bool = Query(True, description="Chỉ tìm trong vendors đang active"),
    limit: int = Query(
        100, ge=1, le=1000, description="Số lượng kết quả tối đa (1-1000)"
    ),
    db: Session = Depends(get_db),
):
    """
    Tìm kiếm Vendors theo mã, tên hoặc mã số thuế

    Args:
        search_term: Từ khóa tìm kiếm (tìm trong code, short name, full name, tax code)
        active_only: Chỉ tìm trong vendors đang active (default: True)
        limit: Số lượng kết quả tối đa (1-1000, mặc định 100)

    Returns:
        Danh sách vendors khớp với từ khóa
    """
    service = VendorService(db)
    vendors = service.search_vendors(search_term, active_only, limit)
    return vendors


@router.get(
    "/statistics/overview",
    response_model=SchemaVendorStatistics,
    summary="Get Vendor Statistics",
)
def get_vendor_statistics(
    db: Session = Depends(get_db),
):
    """
    Lấy thống kê tổng quan về Vendors

    Returns:
        SchemaVendorStatistics chứa:
        - total_vendors: Tổng số vendors
        - active_vendors: Số vendors đang active
        - inactive_vendors: Số vendors không active
    """
    service = VendorService(db)
    statistics = service.get_vendor_statistics()
    return statistics


@router.post(
    "/validate/exists",
    response_model=bool,
    summary="Validate Vendor Exists",
)
def validate_vendor_exists(
    vendor_code: str = Query(..., description="Mã vendor cần kiểm tra"),
    active_only: bool = Query(
        True, description="Chỉ kiểm tra trong vendors đang active"
    ),
    db: Session = Depends(get_db),
):
    """
    Kiểm tra Vendor có tồn tại hay không

    Args:
        vendor_code: Mã vendor cần kiểm tra
        active_only: Chỉ kiểm tra trong vendors đang active (default: True)

    Returns:
        True nếu vendor tồn tại, False nếu không
    """
    service = VendorService(db)
    exists = service.validate_vendor_exists(vendor_code, active_only)
    return exists


@router.post(
    "/validate/batch-exists",
    response_model=List[str],
    summary="Get Existing Vendor Codes from List",
)
def get_existing_vendor_codes(
    vendor_codes: List[str] = Query(
        ..., description="Danh sách vendor codes cần kiểm tra"
    ),
    db: Session = Depends(get_db),
):
    """
    Lấy danh sách vendor codes đã tồn tại từ danh sách input
    Hữu ích cho việc validation hoặc kiểm tra trước khi xử lý

    Args:
        vendor_codes: Danh sách vendor codes cần kiểm tra

    Returns:
        Danh sách vendor codes đã tồn tại trong DB (active only)
    """
    service = VendorService(db)
    existing_codes = service.get_existing_vendor_codes(vendor_codes)
    return existing_codes
