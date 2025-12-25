# app/services/outbound/service_access_purchase_order.py

from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.logger import get_logger
from app.database.repositories.repository_purchase_order import POMainRepository
from app.schemas.main.schema_main_po import (
    SchemaPOStatistics,
    SchemaPOValueSummary,
    SchemaPurchaseOrderHeaderResponse,
    SchemaPurchaseOrderHeaderSummary,
    SchemaPurchaseOrderItemResponse,
)


class PurchaseOrderService:
    """Service layer for Purchase Order read-only operations"""

    def __init__(self, db: Session):
        self.logger = get_logger(self.__class__.__name__)
        self.db = db
        self.repo = POMainRepository(db)

    def get_purchase_order(
        self, po_number: str
    ) -> Optional[SchemaPurchaseOrderHeaderResponse]:
        """
        Lấy thông tin chi tiết Purchase Order theo số PO (bao gồm items)

        Args:
            po_number: Số PO cần tìm

        Returns:
            SchemaPurchaseOrderHeaderResponse hoặc None nếu không tìm thấy
        """
        po_header = self.repo.get_po_with_items(po_number)
        if not po_header:
            return None

        return SchemaPurchaseOrderHeaderResponse.model_validate(po_header)

    def get_po_headers_by_dynamic_filters(
        self,
        filters: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        """
        Service: Lấy danh sách PO Header theo điều kiện động (dynamic filters)
        ----------------------------------------------------------------------
        Args:
            filters: dict chứa các điều kiện lọc linh hoạt, ví dụ:
                    {
                        "vendor_code": "1000000002",
                        "company_code": "1000",
                        "fields": "po_id,po_number,vendor_code,company_code,document_date",
                        "is_active": True
                    }

        Returns:
            list[dict]: danh sách PO headers (đã áp dụng filter và field selection)
        """
        filters = filters or {}

        # 🚦 Ghi log trace để debug dễ hơn
        self.logger.info(
            f"[Service] get_po_headers_by_dynamic_filters - filters: {filters}"
        )

        try:
            # Gọi repo xử lý truy vấn
            results = self.repo.get_po_headers_by_dynamic_filters(filters=filters)
            self.logger.info(f"[Service] -> {len(results)} PO headers fetched")
            return results

        except Exception as e:
            self.logger.exception(f"Lỗi khi lấy PO headers với filters={filters}: {e}")
            raise

    def get_purchase_order_summary(
        self, po_number: str
    ) -> Optional[SchemaPurchaseOrderHeaderSummary]:
        """
        Lấy thông tin tóm tắt Purchase Order (không bao gồm items)

        Args:
            po_number: Số PO cần tìm

        Returns:
            SchemaPurchaseOrderHeaderSummary hoặc None nếu không tìm thấy
        """
        po_header = self.repo.get_po_by_number(po_number)
        if not po_header:
            return None

        return SchemaPurchaseOrderHeaderSummary.model_validate(po_header)

    def get_purchase_order_by_id(
        self, po_id: UUID
    ) -> Optional[SchemaPurchaseOrderHeaderSummary]:
        """
        Lấy thông tin tóm tắt Purchase Order theo ID

        Args:
            po_id: UUID của PO cần tìm

        Returns:
            SchemaPurchaseOrderHeaderSummary hoặc None nếu không tìm thấy
        """
        po_header = self.repo.get_po_by_id(po_id)
        if not po_header:
            return None

        return SchemaPurchaseOrderHeaderSummary.model_validate(po_header)

    def get_purchase_orders_by_vendor(
        self, vendor_code: str, limit: int = 100
    ) -> List[SchemaPurchaseOrderHeaderSummary]:
        """
        Lấy danh sách PO theo vendor (không bao gồm items)

        Args:
            vendor_code: Mã vendor
            limit: Số lượng records tối đa (default: 100)

        Returns:
            Danh sách PO headers
        """
        po_headers = self.repo.get_pos_by_vendor(vendor_code, limit)
        return [
            SchemaPurchaseOrderHeaderSummary.model_validate(po) for po in po_headers
        ]

    def get_purchase_orders_by_date_range(
        self, start_date: datetime, end_date: datetime
    ) -> List[SchemaPurchaseOrderHeaderSummary]:
        """
        Lấy danh sách PO trong khoảng thời gian (không bao gồm items)

        Args:
            start_date: Ngày bắt đầu
            end_date: Ngày kết thúc

        Returns:
            Danh sách PO headers

        Raises:
            ValueError: Nếu start_date > end_date
        """
        if start_date > end_date:
            raise ValueError("start_date must be before or equal to end_date")

        po_headers = self.repo.get_pos_by_date_range(start_date, end_date)
        return [
            SchemaPurchaseOrderHeaderSummary.model_validate(po) for po in po_headers
        ]

    def get_po_items(self, po_number: str) -> List[SchemaPurchaseOrderItemResponse]:
        """
        Lấy danh sách items của PO

        Args:
            po_number: Số PO

        Returns:
            Danh sách items

        Raises:
            ValueError: Nếu PO không tồn tại
        """
        po_header = self.repo.get_po_with_items(po_number)
        if not po_header:
            raise ValueError(f"Purchase Order {po_number} not found")

        return [
            SchemaPurchaseOrderItemResponse.model_validate(item)
            for item in po_header.items
        ]

    def get_po_value_summary(self, po_number: str) -> SchemaPOValueSummary:
        """
        Lấy thông tin tóm tắt về giá trị của PO

        Args:
            po_number: Số PO

        Returns:
            SchemaPOValueSummary

        Raises:
            ValueError: Nếu PO không tồn tại
        """
        po_header = self.repo.get_po_by_number(po_number)
        if not po_header:
            raise ValueError(f"Purchase Order {po_number} not found")

        return SchemaPOValueSummary(
            po_number=po_header.po_number,
            vendor_code=po_header.vendor_code,
            currency_code=po_header.currency_code,
            document_date=date.fromisoformat(str(po_header.document_date))
            if po_header.document_date
            else None,
            total_net_value=po_header.total_net_value or Decimal("0"),
            total_gross_value=po_header.total_gross_value or Decimal("0"),
            items_count=po_header.items_count or 0,
        )

    def get_po_summary_statistics(self) -> SchemaPOStatistics:
        """
        Lấy thống kê tổng quan về PO

        Returns:
            SchemaPOStatistics chứa các thông tin thống kê:
            - total_pos: Tổng số PO
            - total_net_value: Tổng giá trị net
            - status_distribution: Phân bố theo status
            - company_distribution: Phân bố theo company code
        """
        stats = self.repo.get_po_summary_stats()
        return SchemaPOStatistics(**stats)

    def validate_po_exists(self, po_number: str) -> bool:
        """
        Kiểm tra PO có tồn tại hay không

        Args:
            po_number: Số PO cần kiểm tra

        Returns:
            True nếu PO tồn tại, False nếu không
        """
        return self.repo.get_po_by_number(po_number) is not None

    def get_existing_po_numbers(self, po_numbers: List[str]) -> List[str]:
        """
        Lấy danh sách PO numbers đã tồn tại từ danh sách input
        Hữu ích cho việc kiểm tra trước khi sync dữ liệu từ SAP

        Args:
            po_numbers: Danh sách PO numbers cần kiểm tra

        Returns:
            Danh sách PO numbers đã tồn tại trong DB
        """
        return self.repo.get_existing_po_numbers(po_numbers)

    def get_po_items_by_po_id(
        self, po_id: UUID
    ) -> Optional[List[SchemaPurchaseOrderItemResponse]]:
        """
        Lấy danh sách chi tiết PO items theo Header ID.

        Args:
            po_header_id: UUID của PO cần tìm.

        Returns:
            Danh sách SchemaPurchaseOrderItemResponse hoặc None nếu không tìm thấy.
        """
        po_items = self.repo.get_po_items_by_po_id(po_id)
        if not po_items:
            return None

        # Nếu repo trả về danh sách dict → chuyển từng dict thành schema
        return [
            SchemaPurchaseOrderItemResponse.model_validate(item) for item in po_items
        ]

    def get_po_items_by_po_ids(
        self, po_ids: List[UUID]
    ) -> Optional[Dict[UUID, List[SchemaPurchaseOrderItemResponse]]]:
        """
        Lấy danh sách chi tiết PO items theo danh sách PO header IDs, gom theo từng PO.

        Args:
            po_ids: Danh sách UUID của các PO cần tìm.

        Returns:
            Dict[UUID, List[SchemaPurchaseOrderItemResponse]] hoặc None nếu không tìm thấy.
        """
        po_items = self.repo.get_po_items_by_po_ids(po_ids)
        if not po_items:
            return None

        grouped_items: Dict[UUID, List[SchemaPurchaseOrderItemResponse]] = defaultdict(
            list
        )

        for item in po_items:
            # Nếu repo trả ORM object → chuyển sang schema
            if not isinstance(item, dict):
                schema_item = SchemaPurchaseOrderItemResponse.model_validate(
                    item.__dict__
                )
            else:
                schema_item = SchemaPurchaseOrderItemResponse.model_validate(item)

            grouped_items[item.po_id].append(schema_item)

        return dict(grouped_items)

    def get_po_item_by_id(
        self, po_item_id: UUID
    ) -> Optional[SchemaPurchaseOrderItemResponse]:
        """
        Lấy thông tin chi tiết PO item theo ID

        Args:
            po_item_id: UUID của PO item cần tìm

        Returns:
            SchemaPurchaseOrderItemResponse hoặc None nếu không tìm thấy
        """
        po_item = self.repo.get_po_item_by_item_id(po_item_id)
        if not po_item:
            return None

        return SchemaPurchaseOrderItemResponse.model_validate(po_item)
