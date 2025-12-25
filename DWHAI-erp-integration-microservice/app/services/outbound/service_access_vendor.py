# app/services/outbound/service_access_vendor.py

from typing import List, Optional
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.logger import get_logger
from app.database.repositories.repository_vendor import VendorMainRepository
from app.schemas.main.schema_main_vendor import (
    SchemaVendorResponse,
    SchemaVendorStatistics,
    SchemaVendorSummary,
)


class VendorService:
    """Service layer for Vendor read-only operations"""

    def __init__(self, db: Session):
        self.logger = get_logger(self.__class__.__name__)
        self.db = db
        self.repo = VendorMainRepository(db)

    def get_vendor(
        self, vendor_code: str, active_only: bool = True
    ) -> Optional[SchemaVendorResponse]:
        """
        Lấy thông tin chi tiết Vendor theo mã

        Args:
            vendor_code: Mã vendor
            active_only: Chỉ lấy vendor đang active (default: True)

        Returns:
            SchemaVendorResponse hoặc None nếu không tìm thấy
        """
        if active_only:
            vendor = self.repo.get_active_vendor(vendor_code)
        else:
            vendor = self.repo.get_vendor_by_code(vendor_code)

        if not vendor:
            return None

        return SchemaVendorResponse.model_validate(vendor)

    def get_vendor_summary(self, vendor_code: str) -> Optional[SchemaVendorSummary]:
        """
        Lấy thông tin tóm tắt Vendor (chỉ các field chính)

        Args:
            vendor_code: Mã vendor

        Returns:
            SchemaVendorSummary hoặc None nếu không tìm thấy
        """
        vendor = self.repo.get_active_vendor(vendor_code)
        if not vendor:
            return None

        return SchemaVendorSummary.model_validate(vendor)

    def get_all_vendors(
        self, active_only: bool = True, limit: int = 1000, offset: int = 0
    ) -> List[SchemaVendorSummary]:
        """
        Lấy danh sách tất cả Vendors với pagination

        Args:
            active_only: Chỉ lấy vendors đang active (default: True)
            limit: Số lượng records tối đa (default: 1000)
            offset: Vị trí bắt đầu (default: 0)

        Returns:
            Danh sách vendor summaries
        """
        vendors = self.repo.get_all_vendors(active_only, limit, offset)
        return [SchemaVendorSummary.model_validate(v) for v in vendors]

    def search_vendors(
        self, search_term: str, active_only: bool = True, limit: int = 100
    ) -> List[SchemaVendorSummary]:
        """
        Tìm kiếm Vendors theo mã, tên hoặc mã số thuế

        Args:
            search_term: Từ khóa tìm kiếm (tìm trong code, short name, full name, tax code)
            active_only: Chỉ tìm trong vendors đang active (default: True)
            limit: Số lượng kết quả tối đa (default: 100)

        Returns:
            Danh sách vendors khớp với từ khóa
        """
        vendors = self.repo.search_vendors(search_term, active_only, limit)
        return [SchemaVendorSummary.model_validate(v) for v in vendors]

    def get_vendor_statistics(self) -> SchemaVendorStatistics:
        """
        Lấy thống kê tổng quan về Vendors

        Returns:
            SchemaVendorStatistics chứa:
            - total_vendors: Tổng số vendors
            - active_vendors: Số vendors đang active
            - inactive_vendors: Số vendors không active
        """
        stats = self.repo.get_vendor_statistics()
        return SchemaVendorStatistics(**stats)

    def validate_vendor_exists(
        self, vendor_code: str, active_only: bool = True
    ) -> bool:
        """
        Kiểm tra Vendor có tồn tại hay không

        Args:
            vendor_code: Mã vendor cần kiểm tra
            active_only: Chỉ kiểm tra trong vendors đang active (default: True)

        Returns:
            True nếu vendor tồn tại, False nếu không
        """
        if active_only:
            return self.repo.get_active_vendor(vendor_code) is not None
        return self.repo.get_vendor_by_code(vendor_code) is not None

    def get_existing_vendor_codes(self, vendor_codes: List[str]) -> List[str]:
        """
        Lấy danh sách vendor codes đã tồn tại từ danh sách input
        Hữu ích cho việc validation hoặc kiểm tra trước khi xử lý

        Args:
            vendor_codes: Danh sách vendor codes cần kiểm tra

        Returns:
            Danh sách vendor codes đã tồn tại trong DB (active only)
        """
        return self.repo.get_existing_vendor_codes(vendor_codes)

    def get_vendor_by_id(self, vendor_id: UUID) -> Optional[SchemaVendorResponse]:
        """
        Lấy thông tin chi tiết Vendor theo ID

        Args:
            vendor_id: UUID của vendor

        Returns:
            SchemaVendorResponse hoặc None nếu không tìm thấy
        """
        vendor = self.repo.get_by_id(vendor_id)

        if not vendor:
            return None

        return SchemaVendorResponse.model_validate(vendor)
