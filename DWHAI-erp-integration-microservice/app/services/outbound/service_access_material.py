# app/services/outbound/service_access_material.py

from typing import List, Optional
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.logger import get_logger
from app.database.repositories.repository_material import MaterialMainRepository
from app.schemas.main.schema_main_material import (
    SchemaMaterialResponse,
    SchemaMaterialStatistics,
    SchemaMaterialSummary,
)


class MaterialService:
    """Service layer for Material read-only operations"""

    def __init__(self, db: Session):
        self.logger = get_logger(self.__class__.__name__)
        self.db = db
        self.repo = MaterialMainRepository(db)

    def get_material(
        self, material_code: str, active_only: bool = True
    ) -> Optional[SchemaMaterialResponse]:
        """
        Lấy thông tin chi tiết Material theo mã

        Args:
            material_code: Mã material
            active_only: Chỉ lấy material đang active (default: True)

        Returns:
            SchemaMaterialResponse hoặc None nếu không tìm thấy
        """
        if active_only:
            material = self.repo.get_active_material(material_code)
        else:
            material = self.repo.get_material_by_code(material_code)

        if not material:
            return None

        return SchemaMaterialResponse.model_validate(material)

    def get_material_summary(
        self, material_code: str
    ) -> Optional[SchemaMaterialSummary]:
        """
        Lấy thông tin tóm tắt Material (chỉ các field chính)

        Args:
            material_code: Mã material

        Returns:
            SchemaMaterialSummary hoặc None nếu không tìm thấy
        """
        material = self.repo.get_active_material(material_code)
        if not material:
            return None

        return SchemaMaterialSummary.model_validate(material)

    def get_all_materials(
        self, active_only: bool = True, limit: int = 1000, offset: int = 0
    ) -> List[SchemaMaterialSummary]:
        """
        Lấy danh sách tất cả Materials với pagination

        Args:
            active_only: Chỉ lấy materials đang active (default: True)
            limit: Số lượng records tối đa (default: 1000)
            offset: Vị trí bắt đầu (default: 0)

        Returns:
            Danh sách material summaries
        """
        materials = self.repo.get_all_materials(active_only, limit, offset)
        return [SchemaMaterialSummary.model_validate(m) for m in materials]

    def search_materials(
        self, search_term: str, active_only: bool = True, limit: int = 100
    ) -> List[SchemaMaterialSummary]:
        """
        Tìm kiếm Materials theo mã hoặc tên

        Args:
            search_term: Từ khóa tìm kiếm (tìm trong code, short name, long name)
            active_only: Chỉ tìm trong materials đang active (default: True)
            limit: Số lượng kết quả tối đa (default: 100)

        Returns:
            Danh sách materials khớp với từ khóa
        """
        materials = self.repo.search_materials(search_term, active_only, limit)
        return [SchemaMaterialSummary.model_validate(m) for m in materials]

    def get_materials_by_type(
        self, material_type: str, active_only: bool = True, limit: int = 100
    ) -> List[SchemaMaterialSummary]:
        """
        Lấy danh sách Materials theo loại

        Args:
            material_type: Loại material (VD: ROH, FERT, HALB, etc.)
            active_only: Chỉ lấy materials đang active (default: True)
            limit: Số lượng records tối đa (default: 100)

        Returns:
            Danh sách materials thuộc loại được chỉ định
        """
        materials = self.repo.get_materials_by_type(material_type, active_only, limit)
        return [SchemaMaterialSummary.model_validate(m) for m in materials]

    def get_materials_by_group(
        self, material_group: str, active_only: bool = True, limit: int = 100
    ) -> List[SchemaMaterialSummary]:
        """
        Lấy danh sách Materials theo nhóm

        Args:
            material_group: Nhóm material
            active_only: Chỉ lấy materials đang active (default: True)
            limit: Số lượng records tối đa (default: 100)

        Returns:
            Danh sách materials thuộc nhóm được chỉ định
        """
        materials = self.repo.get_materials_by_group(material_group, active_only, limit)
        return [SchemaMaterialSummary.model_validate(m) for m in materials]

    def get_material_statistics(self) -> SchemaMaterialStatistics:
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
        stats = self.repo.get_material_statistics()
        return SchemaMaterialStatistics(**stats)

    def validate_material_exists(
        self, material_code: str, active_only: bool = True
    ) -> bool:
        """
        Kiểm tra Material có tồn tại hay không

        Args:
            material_code: Mã material cần kiểm tra
            active_only: Chỉ kiểm tra trong materials đang active (default: True)

        Returns:
            True nếu material tồn tại, False nếu không
        """
        if active_only:
            return self.repo.get_active_material(material_code) is not None
        return self.repo.get_material_by_code(material_code) is not None

    def get_existing_material_codes(self, material_codes: List[str]) -> List[str]:
        """
        Lấy danh sách material codes đã tồn tại từ danh sách input
        Hữu ích cho việc validation hoặc kiểm tra trước khi xử lý

        Args:
            material_codes: Danh sách material codes cần kiểm tra

        Returns:
            Danh sách material codes đã tồn tại trong DB (active only)
        """
        return self.repo.get_existing_material_codes(material_codes)

    def get_material_by_id(self, material_id: UUID) -> Optional[SchemaMaterialResponse]:
        """
        Lấy thông tin chi tiết Material theo ID

        Args:
            material_id: UUID của material

        Returns:
            SchemaMaterialResponse hoặc None nếu không tìm thấy
        """
        material = self.repo.get_by_id(material_id)

        if not material:
            return None

        return SchemaMaterialResponse.model_validate(material)
