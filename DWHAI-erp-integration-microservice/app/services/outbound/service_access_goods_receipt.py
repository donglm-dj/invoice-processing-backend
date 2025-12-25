# app/services/outbound/service_access_goods_receipt.py

from datetime import datetime
from decimal import Decimal
from typing import List, Optional, Tuple
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.logger import get_logger
from app.database.repositories.repository_goods_receipt import GRMainRepository
from app.schemas.main.schema_main_gr import (
    SchemaGoodReceiptDocumentResponse,
    SchemaGoodReceiptHeaderResponse,
    SchemaGoodReceiptHeaderSummary,
    SchemaGoodReceiptItemResponse,
    SchemaGRStatistics,
    SchemaGRValueSummary,
)


class GoodsReceiptService:
    """Service layer for Goods Receipt read-only operations"""

    def __init__(self, db: Session):
        self.logger = get_logger(self.__class__.__name__)
        self.db = db
        self.repo = GRMainRepository(db)

    def get_goods_receipt(
        self, material_document_number: str, fiscal_year: int
    ) -> Optional[SchemaGoodReceiptDocumentResponse]:
        """
        Lấy thông tin chi tiết Goods Receipt theo số document và fiscal year (bao gồm items)

        Args:
            material_document_number: Số material document
            fiscal_year: Năm tài chính

        Returns:
            SchemaGoodReceiptDocumentResponse hoặc None nếu không tìm thấy
        """
        gr_header = self.repo.get_gr_with_items(material_document_number, fiscal_year)
        if not gr_header:
            return None

        return SchemaGoodReceiptDocumentResponse(
            header=SchemaGoodReceiptHeaderResponse.model_validate(gr_header),
            items=[
                SchemaGoodReceiptItemResponse.model_validate(item)
                for item in gr_header.items
            ],
        )

    def get_goods_receipt_summary(
        self, material_document_number: str, fiscal_year: int
    ) -> Optional[SchemaGoodReceiptHeaderSummary]:
        """
        Lấy thông tin tóm tắt Goods Receipt (không bao gồm items)

        Args:
            material_document_number: Số material document
            fiscal_year: Năm tài chính

        Returns:
            SchemaGoodReceiptHeaderSummary hoặc None nếu không tìm thấy
        """
        gr_header = self.repo.get_gr_by_number(material_document_number, fiscal_year)
        if not gr_header:
            return None

        return SchemaGoodReceiptHeaderSummary.model_validate(gr_header)

    def get_goods_receipt_by_id(
        self, gr_id: UUID
    ) -> Optional[SchemaGoodReceiptHeaderSummary]:
        """
        Lấy thông tin tóm tắt Goods Receipt theo ID

        Args:
            gr_id: UUID của GR cần tìm

        Returns:
            SchemaGoodReceiptHeaderSummary hoặc None nếu không tìm thấy
        """
        gr_header = self.repo.get_gr_by_id(gr_id)
        if not gr_header:
            return None

        return SchemaGoodReceiptHeaderSummary.model_validate(gr_header)

    def get_goods_receipts_by_vendor(
        self, vendor_code: str, limit: int = 100
    ) -> List[SchemaGoodReceiptHeaderSummary]:
        """
        Lấy danh sách GR theo vendor (không bao gồm items)

        Args:
            vendor_code: Mã vendor
            limit: Số lượng records tối đa (default: 100)

        Returns:
            Danh sách GR headers
        """
        gr_headers = self.repo.get_grs_by_vendor(vendor_code, limit)
        return [SchemaGoodReceiptHeaderSummary.model_validate(gr) for gr in gr_headers]

    def get_goods_receipts_by_date_range(
        self, start_date: datetime, end_date: datetime
    ) -> List[SchemaGoodReceiptHeaderSummary]:
        """
        Lấy danh sách GR trong khoảng thời gian (không bao gồm items)

        Args:
            start_date: Ngày bắt đầu
            end_date: Ngày kết thúc

        Returns:
            Danh sách GR headers

        Raises:
            ValueError: Nếu start_date > end_date
        """
        if start_date > end_date:
            raise ValueError("start_date must be before or equal to end_date")

        gr_headers = self.repo.get_grs_by_date_range(start_date, end_date)
        return [SchemaGoodReceiptHeaderSummary.model_validate(gr) for gr in gr_headers]

    def get_gr_items(
        self, material_document_number: str, fiscal_year: int
    ) -> List[SchemaGoodReceiptItemResponse]:
        """
        Lấy danh sách items của GR

        Args:
            material_document_number: Số material document
            fiscal_year: Năm tài chính

        Returns:
            Danh sách items

        Raises:
            ValueError: Nếu GR không tồn tại
        """
        gr_header = self.repo.get_gr_with_items(material_document_number, fiscal_year)
        if not gr_header:
            raise ValueError(
                f"Goods Receipt {material_document_number}/{fiscal_year} not found"
            )

        return [
            SchemaGoodReceiptItemResponse.model_validate(item)
            for item in gr_header.items
        ]

    def get_gr_value_summary(
        self, material_document_number: str, fiscal_year: int
    ) -> SchemaGRValueSummary:
        """
        Lấy thông tin tóm tắt về giá trị của GR

        Args:
            material_document_number: Số material document
            fiscal_year: Năm tài chính

        Returns:
            SchemaGRValueSummary

        Raises:
            ValueError: Nếu GR không tồn tại
        """
        gr_header = self.repo.get_gr_by_number(material_document_number, fiscal_year)
        if not gr_header:
            raise ValueError(
                f"Goods Receipt {material_document_number}/{fiscal_year} not found"
            )

        return SchemaGRValueSummary(
            material_document_number=gr_header.material_document_number,
            fiscal_year=gr_header.fiscal_year,
            document_date=gr_header.document_date,
            posting_date=gr_header.posting_date,
            total_quantity=gr_header.total_quantity or Decimal("0.000"),
            total_amount=gr_header.total_amount or Decimal("0.00"),
            items_count=gr_header.items_count or 0,
            document_type=gr_header.document_type,
        )

    def get_gr_summary_statistics(self) -> SchemaGRStatistics:
        """
        Lấy thống kê tổng quan về GR

        Returns:
            SchemaGRStatistics chứa các thông tin thống kê:
            - total_grs: Tổng số GR
            - total_quantity: Tổng số lượng
            - doc_type_distribution: Phân bố theo document type
        """
        stats = self.repo.get_gr_summary_stats()
        return SchemaGRStatistics(**stats)

    def validate_gr_exists(
        self, material_document_number: str, fiscal_year: int
    ) -> bool:
        """
        Kiểm tra GR có tồn tại hay không

        Args:
            material_document_number: Số material document
            fiscal_year: Năm tài chính

        Returns:
            True nếu GR tồn tại, False nếu không
        """
        return (
            self.repo.get_gr_by_number(material_document_number, fiscal_year)
            is not None
        )

    def get_existing_gr_keys(
        self, gr_keys: List[Tuple[str, int]]
    ) -> List[Tuple[str, int]]:
        """
        Lấy danh sách GR keys đã tồn tại từ danh sách input
        Hữu ích cho việc kiểm tra trước khi sync dữ liệu từ SAP

        Args:
            gr_keys: Danh sách tuple (material_document_number, fiscal_year) cần kiểm tra

        Returns:
            Danh sách tuple (material_document_number, fiscal_year) đã tồn tại trong DB
        """
        return self.repo.get_existing_gr_keys(gr_keys)

    def get_gr_item_by_id(
        self, gr_item_id: UUID
    ) -> Optional[SchemaGoodReceiptItemResponse]:
        """
        Lấy thông tin chi tiết GR item theo ID

        Args:
            gr_item_id: UUID của GR item cần tìm

        Returns:
            SchemaGoodReceiptItemResponse hoặc None nếu không tìm thấy
        """
        gr_item = self.repo.get_gr_item_by_item_id(gr_item_id)
        if not gr_item:
            return None

        return SchemaGoodReceiptItemResponse.model_validate(gr_item)

    def get_gr_items_by_po_reference(
        self, po_number: str, po_item_number: str
    ) -> Optional[List[SchemaGoodReceiptItemResponse]]:
        """
        Lấy thông tin chi tiết GR item theo PO Ref

        Args:
            po_number: PO number
            po_item: PO item number

        Returns:
            SchemaGoodReceiptItemResponse hoặc None nếu không tìm thấy
        """
        gr_items = self.repo.get_gr_items_by_po_reference(
            po_number=po_number, po_item_number=po_item_number
        )
        if not gr_items:
            return None

        return [
            SchemaGoodReceiptItemResponse.model_validate(gr_item)
            for gr_item in gr_items
        ]

    def get_gr_items_by_po_refs(
        self, po_refs: List[dict]
    ) -> Optional[List[SchemaGoodReceiptItemResponse]]:
        """Batch fetch theo danh sách PO refs"""
        if not po_refs:
            return None

        gr_items = self.repo.get_gr_items_by_po_refs(po_refs)
        if not gr_items:
            return None

        return [
            SchemaGoodReceiptItemResponse.model_validate(gr_item)
            for gr_item in gr_items
        ]
