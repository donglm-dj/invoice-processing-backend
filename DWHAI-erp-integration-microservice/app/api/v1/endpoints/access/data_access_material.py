# app/api/endpoints/material.py
from typing import List
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.schemas.main.schema_main_material import (
    SchemaMaterialResponse,
    SchemaMaterialStatistics,
    SchemaMaterialSummary,
)
from app.services.outbound.service_access_material import MaterialService

router = APIRouter(prefix="/data-access/materials", tags=["Data Access"])


@router.get(
    "/{material_id}",
    response_model=SchemaMaterialResponse,
    summary="Get Material by ID",
)
def get_material_by_id(
    material_id: UUID,
    db: Session = Depends(get_db),
):
    """
    Lấy thông tin chi tiết Material theo ID

    Args:
        material_id: UUID của material

    Returns:
        Thông tin đầy đủ của Material

    Raises:
        404: Không tìm thấy Material
    """
    service = MaterialService(db)
    material = service.get_material_by_id(material_id)

    if not material:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Material with id {material_id} not found",
        )

    return material


@router.get(
    "/by-code/{material_code}",
    response_model=SchemaMaterialResponse,
    summary="Get Material by Code",
)
def get_material(
    material_code: str,
    active_only: bool = Query(True, description="Chỉ lấy material đang active"),
    db: Session = Depends(get_db),
):
    """
    Lấy thông tin chi tiết Material theo mã

    Args:
        material_code: Mã material cần tìm
        active_only: Chỉ lấy material đang active (default: True)

    Returns:
        Thông tin đầy đủ của Material

    Raises:
        404: Không tìm thấy Material
    """
    service = MaterialService(db)
    material = service.get_material(material_code, active_only)

    if not material:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Material {material_code} not found",
        )

    return material


@router.get(
    "/{material_code}/summary",
    response_model=SchemaMaterialSummary,
    summary="Get Material Summary",
)
def get_material_summary(
    material_code: str,
    db: Session = Depends(get_db),
):
    """
    Lấy thông tin tóm tắt Material (chỉ các field chính)

    Args:
        material_code: Mã material cần tìm

    Returns:
        Thông tin tóm tắt của Material (active only)

    Raises:
        404: Không tìm thấy Material
    """
    service = MaterialService(db)
    material = service.get_material_summary(material_code)

    if not material:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Material {material_code} not found",
        )

    return material


@router.get(
    "/",
    response_model=List[SchemaMaterialSummary],
    summary="Get All Materials",
)
def get_all_materials(
    active_only: bool = Query(True, description="Chỉ lấy materials đang active"),
    limit: int = Query(
        1000, ge=1, le=5000, description="Số lượng records tối đa (1-5000)"
    ),
    offset: int = Query(0, ge=0, description="Vị trí bắt đầu"),
    db: Session = Depends(get_db),
):
    """
    Lấy danh sách tất cả Materials với pagination

    Args:
        active_only: Chỉ lấy materials đang active (default: True)
        limit: Số lượng records tối đa (1-5000, mặc định 1000)
        offset: Vị trí bắt đầu (default: 0)

    Returns:
        Danh sách material summaries
    """
    service = MaterialService(db)
    materials = service.get_all_materials(active_only, limit, offset)
    return materials


@router.get(
    "/search/query",
    response_model=List[SchemaMaterialSummary],
    summary="Search Materials",
)
def search_materials(
    search_term: str = Query(
        ..., description="Từ khóa tìm kiếm (code, short name, long name)"
    ),
    active_only: bool = Query(True, description="Chỉ tìm trong materials đang active"),
    limit: int = Query(
        100, ge=1, le=1000, description="Số lượng kết quả tối đa (1-1000)"
    ),
    db: Session = Depends(get_db),
):
    """
    Tìm kiếm Materials theo mã hoặc tên

    Args:
        search_term: Từ khóa tìm kiếm (tìm trong code, short name, long name)
        active_only: Chỉ tìm trong materials đang active (default: True)
        limit: Số lượng kết quả tối đa (1-1000, mặc định 100)

    Returns:
        Danh sách materials khớp với từ khóa
    """
    service = MaterialService(db)
    materials = service.search_materials(search_term, active_only, limit)
    return materials


@router.get(
    "/filter/by-type",
    response_model=List[SchemaMaterialSummary],
    summary="Get Materials by Type",
)
def get_materials_by_type(
    material_type: str = Query(..., description="Loại material (VD: ROH, FERT, HALB)"),
    active_only: bool = Query(True, description="Chỉ lấy materials đang active"),
    limit: int = Query(
        100, ge=1, le=1000, description="Số lượng records tối đa (1-1000)"
    ),
    db: Session = Depends(get_db),
):
    """
    Lấy danh sách Materials theo loại

    Args:
        material_type: Loại material (VD: ROH, FERT, HALB, etc.)
        active_only: Chỉ lấy materials đang active (default: True)
        limit: Số lượng records tối đa (1-1000, mặc định 100)

    Returns:
        Danh sách materials thuộc loại được chỉ định
    """
    service = MaterialService(db)
    materials = service.get_materials_by_type(material_type, active_only, limit)
    return materials


@router.get(
    "/filter/by-group",
    response_model=List[SchemaMaterialSummary],
    summary="Get Materials by Group",
)
def get_materials_by_group(
    material_group: str = Query(..., description="Nhóm material"),
    active_only: bool = Query(True, description="Chỉ lấy materials đang active"),
    limit: int = Query(
        100, ge=1, le=1000, description="Số lượng records tối đa (1-1000)"
    ),
    db: Session = Depends(get_db),
):
    """
    Lấy danh sách Materials theo nhóm

    Args:
        material_group: Nhóm material
        active_only: Chỉ lấy materials đang active (default: True)
        limit: Số lượng records tối đa (1-1000, mặc định 100)

    Returns:
        Danh sách materials thuộc nhóm được chỉ định
    """
    service = MaterialService(db)
    materials = service.get_materials_by_group(material_group, active_only, limit)
    return materials


@router.get(
    "/statistics/overview",
    response_model=SchemaMaterialStatistics,
    summary="Get Material Statistics",
)
def get_material_statistics(
    db: Session = Depends(get_db),
):
    """
    Lấy thống kê tổng quan về Materials

    Returns:
        SchemaMaterialStatistics chứa:
        - total_materials: Tổng số materials
        - active_materials: Số materials đang active
        - inactive_materials: Số materials không active
        - material_type_distribution: Phân bố theo loại
        - material_group_distribution: Phân bố theo nhóm
    """
    service = MaterialService(db)
    statistics = service.get_material_statistics()
    return statistics


@router.post(
    "/validate/exists",
    response_model=bool,
    summary="Validate Material Exists",
)
def validate_material_exists(
    material_code: str = Query(..., description="Mã material cần kiểm tra"),
    active_only: bool = Query(
        True, description="Chỉ kiểm tra trong materials đang active"
    ),
    db: Session = Depends(get_db),
):
    """
    Kiểm tra Material có tồn tại hay không

    Args:
        material_code: Mã material cần kiểm tra
        active_only: Chỉ kiểm tra trong materials đang active (default: True)

    Returns:
        True nếu material tồn tại, False nếu không
    """
    service = MaterialService(db)
    exists = service.validate_material_exists(material_code, active_only)
    return exists


@router.post(
    "/validate/batch-exists",
    response_model=List[str],
    summary="Get Existing Material Codes from List",
)
def get_existing_material_codes(
    material_codes: List[str] = Query(
        ..., description="Danh sách material codes cần kiểm tra"
    ),
    db: Session = Depends(get_db),
):
    """
    Lấy danh sách material codes đã tồn tại từ danh sách input
    Hữu ích cho việc validation hoặc kiểm tra trước khi xử lý

    Args:
        material_codes: Danh sách material codes cần kiểm tra

    Returns:
        Danh sách material codes đã tồn tại trong DB (active only)
    """
    service = MaterialService(db)
    existing_codes = service.get_existing_material_codes(material_codes)
    return existing_codes
