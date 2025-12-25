"""
Invoice Repository Module

Repository classes for invoice CRUD operations and business queries
"""

import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import and_, desc, func, select
from sqlalchemy.orm import Session, joinedload, load_only, selectinload

from app.core.logger import get_logger
from app.database.models.main.fact_invoice import ModelInvoiceHeader, ModelInvoiceItem
from app.domain.enums import (
    ApprovalStatusEnum,
    HeaderMatchingStatusEnum,
    PostingStatusEnum,
)
from app.schemas.main.schema_invoice import (
    InvoiceCreateRequest,
    InvoiceHeaderCreate,
    InvoiceHeaderUpdate,
    InvoiceItemCreate,
    InvoiceItemSearchFilter,
    InvoiceItemUpdate,
    InvoiceMatchingStatus,
    InvoicePostingStatus,
    InvoiceSearchFilter,
    InvoiceSummary,
)


class InvoiceHeaderRepository:
    """Repository for Invoice Header operations"""

    def __init__(self, db: Session):
        self.db = db
        self.logger = get_logger(self.__class__.__name__)

    def create(self, obj_in: InvoiceHeaderCreate) -> ModelInvoiceHeader:
        """Create a new invoice header"""
        db_obj = ModelInvoiceHeader(
            company_code=obj_in.company_code,
            branch_code=obj_in.branch_code,
            department_code=obj_in.department_code,
            team_code=obj_in.team_code,
            invoice_type=obj_in.invoice_type,
            vendor_tax_code=obj_in.vendor_tax_code,
            vendor_name=obj_in.vendor_name,
            vendor_address=obj_in.vendor_address,
            buyer_tax_code=obj_in.buyer_tax_code,
            buyer_name=obj_in.buyer_name,
            buyer_address=obj_in.buyer_address,
            invoice_number=obj_in.invoice_number,
            template_code=obj_in.template_code,
            invoice_series=obj_in.invoice_series,
            issued_date=obj_in.issued_date,
            received_at=obj_in.received_at,
            currency_code=obj_in.currency_code,
            total_amount_before_vat=obj_in.total_amount_before_vat,
            total_vat_amount=obj_in.total_vat_amount,
            total_amount_after_vat=obj_in.total_amount_after_vat,
            vat_rate_summary=obj_in.vat_rate_summary,
            signature_valid=obj_in.signature_valid,
            verified_by_gdt=obj_in.verified_by_gdt,
            reference_code=obj_in.reference_code,
            created_by=obj_in.created_by,
            updated_by=obj_in.created_by,
        )
        self.db.add(db_obj)
        self.db.commit()
        self.db.refresh(db_obj)
        return db_obj

    def get(self, invoice_id: uuid.UUID) -> Optional[ModelInvoiceHeader]:
        """Get invoice header by ID"""
        return (
            self.db.query(ModelInvoiceHeader)
            .filter(ModelInvoiceHeader.invoice_id == invoice_id)
            .first()
        )

    def get_by_id(self, invoice_id: uuid.UUID) -> Optional[ModelInvoiceHeader]:
        """Get invoice header by ID - alias for get method"""
        return self.get(invoice_id)

    def get_with_items(self, invoice_id: uuid.UUID) -> Optional[ModelInvoiceHeader]:
        """Get invoice header with all items loaded"""
        return (
            self.db.query(ModelInvoiceHeader)
            .options(selectinload(ModelInvoiceHeader.items))
            .filter(ModelInvoiceHeader.invoice_id == invoice_id)
            .first()
        )

    def get_with_items_by_ids(
        self, invoice_ids: list[uuid.UUID]
    ) -> list[ModelInvoiceHeader]:
        """Get multiple invoice headers with all items loaded"""
        return (
            self.db.query(ModelInvoiceHeader)
            .options(selectinload(ModelInvoiceHeader.items))
            .filter(ModelInvoiceHeader.invoice_id.in_(invoice_ids))
            .all()
        )

    def get_by_invoice_number(
        self, vendor_tax_code: str, invoice_number: str, template_code: str
    ) -> Optional[ModelInvoiceHeader]:
        """Get invoice by vendor and invoice number (unique business key)"""
        return (
            self.db.query(ModelInvoiceHeader)
            .filter(
                and_(
                    ModelInvoiceHeader.vendor_tax_code == vendor_tax_code,
                    ModelInvoiceHeader.invoice_number == invoice_number,
                    ModelInvoiceHeader.template_code == template_code,
                    ModelInvoiceHeader.is_active.is_(True),
                )
            )
            .first()
        )

    def search_invoices(
        self, search_filter: InvoiceSearchFilter, skip: int = 0, limit: int = 100
    ) -> Tuple[List[ModelInvoiceHeader], int]:
        """Search invoices with complex filtering"""
        query = self.db.query(ModelInvoiceHeader)

        # Basic filters
        if search_filter.company_code:
            query = query.filter(
                ModelInvoiceHeader.company_code == search_filter.company_code
            )

        if search_filter.branch_code:
            query = query.filter(
                ModelInvoiceHeader.branch_code == search_filter.branch_code
            )

        if search_filter.vendor_tax_code:
            query = query.filter(
                ModelInvoiceHeader.vendor_tax_code.ilike(
                    f"%{search_filter.vendor_tax_code}%"
                )
            )

        if search_filter.vendor_name:
            query = query.filter(
                ModelInvoiceHeader.vendor_name.ilike(f"%{search_filter.vendor_name}%")
            )

        if search_filter.invoice_number:
            query = query.filter(
                ModelInvoiceHeader.invoice_number.ilike(
                    f"%{search_filter.invoice_number}%"
                )
            )

        if search_filter.invoice_type:
            query = query.filter(
                ModelInvoiceHeader.invoice_type == search_filter.invoice_type
            )

        # Date filters
        if search_filter.issued_date_from:
            query = query.filter(
                ModelInvoiceHeader.issued_date >= search_filter.issued_date_from
            )

        if search_filter.issued_date_to:
            query = query.filter(
                ModelInvoiceHeader.issued_date <= search_filter.issued_date_to
            )

        if search_filter.received_at_from:
            query = query.filter(
                ModelInvoiceHeader.received_at >= search_filter.received_at_from
            )

        if search_filter.received_at_to:
            query = query.filter(
                ModelInvoiceHeader.received_at <= search_filter.received_at_to
            )

        # Amount filters
        if search_filter.total_amount_from:
            query = query.filter(
                ModelInvoiceHeader.total_amount_after_vat
                >= search_filter.total_amount_from
            )

        if search_filter.total_amount_to:
            query = query.filter(
                ModelInvoiceHeader.total_amount_after_vat
                <= search_filter.total_amount_to
            )

        # Status filters
        if search_filter.approval_status:
            query = query.filter(
                ModelInvoiceHeader.approval_status == search_filter.approval_status
            )

        if search_filter.matching_status:
            query = query.filter(
                ModelInvoiceHeader.matching_status == search_filter.matching_status
            )

        if search_filter.posting_status:
            query = query.filter(
                ModelInvoiceHeader.posting_status == search_filter.posting_status
            )

        if search_filter.signature_valid is not None:
            query = query.filter(
                ModelInvoiceHeader.signature_valid == search_filter.signature_valid
            )

        if search_filter.verified_by_gdt is not None:
            query = query.filter(
                ModelInvoiceHeader.verified_by_gdt == search_filter.verified_by_gdt
            )

        # Activity filter
        if search_filter.is_active:
            query = query.filter(
                ModelInvoiceHeader.is_active == search_filter.is_active
            )

        total = query.count()
        items = (
            query.order_by(desc(ModelInvoiceHeader.created_at))
            .offset(skip)
            .limit(limit)
            .all()
        )
        return items, total

    def get_pending_matching(self, limit: int = 100) -> List[ModelInvoiceHeader]:
        """Get invoices pending matching"""
        return (
            self.db.query(ModelInvoiceHeader)
            .filter(
                and_(
                    ModelInvoiceHeader.matching_status.in_(
                        [
                            HeaderMatchingStatusEnum.NOT_STARTED,
                            HeaderMatchingStatusEnum.UNMATCHED,
                            HeaderMatchingStatusEnum.IN_PROGRESS,
                            HeaderMatchingStatusEnum.PARTIALLY_MATCHED,
                        ]
                    ),
                    ModelInvoiceHeader.is_active.is_(True),
                )
            )
            .order_by(ModelInvoiceHeader.received_at)
            .limit(limit)
            .all()
        )

    def get_pending_posting(self, limit: int = 100) -> List[ModelInvoiceHeader]:
        """Get invoices ready for posting to SAP"""
        return (
            self.db.query(ModelInvoiceHeader)
            .filter(
                and_(
                    ModelInvoiceHeader.posting_status == PostingStatusEnum.PENDING,
                    ModelInvoiceHeader.approval_status == ApprovalStatusEnum.APPROVED,
                    ModelInvoiceHeader.is_active.is_(True),
                )
            )
            .order_by(ModelInvoiceHeader.matching_completed_at)
            .limit(limit)
            .all()
        )

    def get_requiring_manual_review(self, limit: int = 100) -> List[ModelInvoiceHeader]:
        """Get invoices requiring manual review"""
        return (
            self.db.query(ModelInvoiceHeader)
            .filter(
                and_(
                    ModelInvoiceHeader.matching_status.in_(
                        ["matched", "partial_matched"]
                    ),
                    ModelInvoiceHeader.approval_status == "approved",
                    ModelInvoiceHeader.is_active.is_(True),
                )
            )
            .order_by(ModelInvoiceHeader.matching_completed_at)
            .limit(limit)
            .all()
        )

    def get_invoice_headers_by_dynamic_filters(
        self,
        filters: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        """
        Lấy danh sách Invoice Header theo filter linh hoạt (dynamic)
        --------------------------------------------------------
        Args:
            filters: dict các điều kiện lọc, ví dụ:
                {
                    "vendor_tax_code": "012938091",
                    "company_code": "1000",
                    "issued_date__gte": "2024-01-01",
                    "issued_date__lte": "2024-12-31",
                    "fields": "invoice_id,issued_date,vendor_tax_code"
                }
        Returns:
            list[dict]: danh sách Invoice header (chỉ gồm các field được chọn nếu có)
        """
        filters = filters or {}
        query = self.db.query(ModelInvoiceHeader)

        # -------------------------------------------------
        # 1️⃣ Xử lý fields & is_active
        # -------------------------------------------------
        fields = filters.pop("fields", None)
        is_active = filters.pop("is_active", None)

        selected_fields = []
        if fields:
            selected_fields = [f.strip() for f in fields.split(",") if f.strip()]
            valid_fields = [
                getattr(ModelInvoiceHeader, f)
                for f in selected_fields
                if hasattr(ModelInvoiceHeader, f)
            ]
            if valid_fields:
                query = query.options(load_only(*valid_fields))

        # -------------------------------------------------
        # 2️⃣ Áp dụng filters động với operator
        # -------------------------------------------------
        op_map = {
            "__gte": ">=",
            "__lte": "<=",
            "__gt": ">",
            "__lt": "<",
            "__like": "like",
        }

        conditions = []
        for key, value in filters.items():
            operator = "="
            column_name = key

            # Nhận biết toán tử (gte, lte, ...)
            for suffix, op_symbol in op_map.items():
                if key.endswith(suffix):
                    operator = op_symbol
                    column_name = key[: -len(suffix)]
                    break

            if not hasattr(ModelInvoiceHeader, column_name):
                self.logger.warning(
                    f"⚠️ Field '{column_name}' không tồn tại trong model"
                )
                continue

            column = getattr(ModelInvoiceHeader, column_name)

            # Chuẩn hóa giá trị ngày
            if isinstance(value, str) and value[:4].isdigit() and len(value) >= 10:
                try:
                    value = datetime.fromisoformat(value)
                except Exception:
                    pass

            # Xây dựng điều kiện theo operator
            if operator == "=":
                if isinstance(value, str) and "," in value:
                    values = [v.strip() for v in value.split(",") if v.strip()]
                    conditions.append(column.in_(values))
                else:
                    conditions.append(column == value)
            elif operator == ">=":
                conditions.append(column >= value)
            elif operator == "<=":
                conditions.append(column <= value)
            elif operator == ">":
                conditions.append(column > value)
            elif operator == "<":
                conditions.append(column < value)
            elif operator == "like":
                conditions.append(column.like(f"%{value}%"))

        if conditions:
            query = query.filter(and_(*conditions))

        if is_active:
            query = query.filter(ModelInvoiceHeader.is_active == is_active)

        # -------------------------------------------------
        # 3️⃣ Trả kết quả
        # -------------------------------------------------
        rows = query.all()
        results = []
        for row in rows:
            data = {k: v for k, v in row.__dict__.items() if not k.startswith("_")}
            if selected_fields:
                data = {k: data[k] for k in selected_fields if k in data}
            results.append(data)

        return results

    def get_invoices_by_date_range(
        self, start_date: datetime, end_date: datetime
    ) -> List[ModelInvoiceHeader]:
        """Get invoices by issued date range"""
        return (
            self.db.query(ModelInvoiceHeader)
            .filter(
                and_(
                    ModelInvoiceHeader.issued_date >= start_date.date(),
                    ModelInvoiceHeader.issued_date <= end_date.date(),
                )
            )
            .order_by(desc(ModelInvoiceHeader.issued_date))
            .all()
        )
    
    def update(
        self, invoice_id: uuid.UUID, obj_in: InvoiceHeaderUpdate
    ) -> Optional[ModelInvoiceHeader]:
        """Update invoice header"""
        db_obj = self.get(invoice_id)
        if not db_obj:
            return None

        update_data = obj_in.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            setattr(db_obj, field, value)

        self.db.commit()
        self.db.refresh(db_obj)
        return db_obj

    def update_matching_status(
        self, invoice_id: uuid.UUID, status_update: InvoiceMatchingStatus
    ) -> Optional[ModelInvoiceHeader]:
        """Update invoice matching status and related fields"""
        db_obj = self.get(invoice_id)
        if not db_obj:
            return None

        db_obj.matching_status = status_update.matching_status
        if status_update.matching_rule_id:
            db_obj.matching_rule_id = status_update.matching_rule_id
        if status_update.matching_score:
            db_obj.matching_score = status_update.matching_score

        db_obj.matching_completed_at = datetime.now(timezone.utc)
        db_obj.matching_completed_by = status_update.updated_by
        db_obj.updated_by = status_update.updated_by

        self.db.commit()
        self.db.refresh(db_obj)
        return db_obj

    def update_posting_status(
        self, invoice_id: uuid.UUID, status_update: InvoicePostingStatus
    ) -> Optional[ModelInvoiceHeader]:
        """Update invoice posting status"""
        db_obj = self.get(invoice_id)
        if not db_obj:
            return None

        db_obj.posting_status = status_update.posting_status

        if status_update.posting_status == "posted":
            db_obj.posted_at = datetime.now(timezone.utc)
            db_obj.posted_by = status_update.posted_by

        db_obj.updated_by = status_update.posted_by

        self.db.commit()
        self.db.refresh(db_obj)
        return db_obj

    def get_summary_statistics(
        self, search_filter: Optional[InvoiceSearchFilter] = None
    ) -> InvoiceSummary:
        """Get invoice summary statistics"""
        base_query = self.db.query(ModelInvoiceHeader).filter(
            ModelInvoiceHeader.is_active.is_(True)
        )

        # Apply filters if provided
        if search_filter:
            if search_filter.company_code:
                base_query = base_query.filter(
                    ModelInvoiceHeader.company_code == search_filter.company_code
                )
            if search_filter.issued_date_from:
                base_query = base_query.filter(
                    ModelInvoiceHeader.issued_date >= search_filter.issued_date_from
                )
            if search_filter.issued_date_to:
                base_query = base_query.filter(
                    ModelInvoiceHeader.issued_date <= search_filter.issued_date_to
                )

        # Count totals
        total_invoices = base_query.count()
        total_amount = base_query.with_entities(
            func.coalesce(func.sum(ModelInvoiceHeader.total_amount_after_vat), 0)
        ).scalar() or Decimal("0")

        # Status counts
        pending_approval = base_query.filter(
            ModelInvoiceHeader.approval_status == "pending"
        ).count()

        matched = base_query.filter(
            ModelInvoiceHeader.matching_status.in_(["matched", "partial_matched"])
        ).count()

        not_matched = base_query.filter(
            ModelInvoiceHeader.matching_status == "not_matched"
        ).count()

        posted = base_query.filter(
            ModelInvoiceHeader.posting_status == "posted"
        ).count()

        not_posted = base_query.filter(
            ModelInvoiceHeader.posting_status == "not_posted"
        ).count()

        # Status breakdown
        status_counts = (
            base_query.with_entities(ModelInvoiceHeader.approval_status, func.count())
            .group_by(ModelInvoiceHeader.approval_status)
            .all()
        )
        by_status = {status: count for status, count in status_counts}

        # Vendor breakdown (top 10)
        vendor_stats = (
            base_query.with_entities(
                ModelInvoiceHeader.vendor_tax_code,
                ModelInvoiceHeader.vendor_name,
                func.count().label("count"),
                func.coalesce(
                    func.sum(ModelInvoiceHeader.total_amount_after_vat), 0
                ).label("total"),
            )
            .group_by(
                ModelInvoiceHeader.vendor_tax_code, ModelInvoiceHeader.vendor_name
            )
            .order_by(desc("total"))
            .limit(10)
            .all()
        )

        by_vendor = {
            vendor_tax_code: {
                "name": vendor_name,
                "count": count,
                "total_amount": float(total),
            }
            for vendor_tax_code, vendor_name, count, total in vendor_stats
        }

        return InvoiceSummary(
            total_invoices=total_invoices,
            total_amount=total_amount,
            pending_approval=pending_approval,
            matched=matched,
            not_matched=not_matched,
            posted=posted,
            not_posted=not_posted,
            by_status=by_status,
            by_vendor=by_vendor,
        )

    def bulk_create(
        self, invoices: List[InvoiceCreateRequest]
    ) -> List[ModelInvoiceHeader]:
        """Bulk create invoices with items"""
        created_invoices = []

        for invoice_request in invoices:
            # Create header
            header = self.create(invoice_request.header)

            # Create items
            item_repo = InvoiceItemRepository(self.db)
            for item_data in invoice_request.items:
                item_data.invoice_id = header.invoice_id
                item_repo.create(item_data)

            created_invoices.append(header)

        return created_invoices

    def delete(self, invoice_id: uuid.UUID) -> bool:
        """Soft delete invoice (mark as inactive)"""
        db_obj = self.get(invoice_id)
        if not db_obj:
            return False

        db_obj.is_active = False
        self.db.commit()
        return True

    def hard_delete(self, invoice_id: uuid.UUID) -> bool:
        """Hard delete invoice and all related items"""
        db_obj = self.get_with_items(invoice_id)
        if not db_obj:
            return False

        self.db.delete(db_obj)
        self.db.commit()
        return True


class InvoiceItemRepository:
    """Repository for Invoice Item operations"""

    def __init__(self, db: Session):
        self.db = db

    def create(self, obj_in: InvoiceItemCreate) -> ModelInvoiceItem:
        """Create a new invoice item"""
        db_obj = ModelInvoiceItem(
            invoice_id=obj_in.invoice_id,
            line_number=obj_in.line_number,
            product_code=obj_in.product_code,
            product_name=obj_in.product_name,
            unit_name=obj_in.unit_name,
            quantity=obj_in.quantity,
            unit_price=obj_in.unit_price,
            amount_before_vat=obj_in.amount_before_vat,
            vat_rate=obj_in.vat_rate,
            vat_amount=obj_in.vat_amount,
            amount_after_vat=obj_in.amount_after_vat,
            promotion_flag=obj_in.promotion_flag,
            line_type=obj_in.line_type,
            barcode=obj_in.barcode,
            created_by=obj_in.created_by,
            updated_by=obj_in.created_by,
        )
        self.db.add(db_obj)
        self.db.commit()
        self.db.refresh(db_obj)
        return db_obj

    def get(self, invoice_item_id: uuid.UUID) -> Optional[ModelInvoiceItem]:
        """Get invoice item by ID"""
        return (
            self.db.query(ModelInvoiceItem)
            .filter(ModelInvoiceItem.invoice_item_id == invoice_item_id)
            .first()
        )

    def get_by_id(self, invoice_item_id: uuid.UUID) -> Optional[ModelInvoiceItem]:
        """Get invoice item by ID - alias for get method"""
        return self.get(invoice_item_id)

    def get_with_header(self, invoice_item_id: uuid.UUID) -> Optional[ModelInvoiceItem]:
        """Get invoice item with header loaded"""
        return (
            self.db.query(ModelInvoiceItem)
            .options(joinedload(ModelInvoiceItem.header))
            .filter(ModelInvoiceItem.invoice_item_id == invoice_item_id)
            .first()
        )

    def get_by_invoice(self, invoice_id: uuid.UUID) -> List[ModelInvoiceItem]:
        """Get all items for an invoice"""
        return (
            self.db.query(ModelInvoiceItem)
            .filter(
                and_(
                    ModelInvoiceItem.invoice_id == invoice_id,
                    ModelInvoiceItem.is_active.is_(True),
                )
            )
            .order_by(ModelInvoiceItem.line_number)
            .all()
        )

    def search_items(
        self, search_filter: InvoiceItemSearchFilter, skip: int = 0, limit: int = 100
    ) -> Tuple[List[ModelInvoiceItem], int]:
        """Search invoice items with filtering"""
        query = self.db.query(ModelInvoiceItem)

        # Basic filters
        if search_filter.invoice_id:
            query = query.filter(
                ModelInvoiceItem.invoice_id == search_filter.invoice_id
            )

        if search_filter.product_code:
            query = query.filter(
                ModelInvoiceItem.product_code.ilike(f"%{search_filter.product_code}%")
            )

        if search_filter.product_name:
            query = query.filter(
                ModelInvoiceItem.product_name.ilike(f"%{search_filter.product_name}%")
            )

        if search_filter.line_type:
            query = query.filter(ModelInvoiceItem.line_type == search_filter.line_type)

        # Amount filters
        if search_filter.quantity_from:
            query = query.filter(
                ModelInvoiceItem.quantity >= search_filter.quantity_from
            )

        if search_filter.quantity_to:
            query = query.filter(ModelInvoiceItem.quantity <= search_filter.quantity_to)

        if search_filter.unit_price_from:
            query = query.filter(
                ModelInvoiceItem.unit_price >= search_filter.unit_price_from
            )

        if search_filter.unit_price_to:
            query = query.filter(
                ModelInvoiceItem.unit_price <= search_filter.unit_price_to
            )

        if search_filter.amount_from:
            query = query.filter(
                ModelInvoiceItem.amount_after_vat >= search_filter.amount_from
            )

        if search_filter.amount_to:
            query = query.filter(
                ModelInvoiceItem.amount_after_vat <= search_filter.amount_to
            )

        # Status filters
        if search_filter.matching_status:
            query = query.filter(
                ModelInvoiceItem.matching_status == search_filter.matching_status
            )

        if search_filter.tolerance_status:
            query = query.filter(
                ModelInvoiceItem.tolerance_status == search_filter.tolerance_status
            )

        if search_filter.promotion_flag is not None:
            query = query.filter(
                ModelInvoiceItem.promotion_flag == search_filter.promotion_flag
            )

        # Activity filter
        if search_filter.is_active:
            query = query.filter(ModelInvoiceItem.is_active == search_filter.is_active)

        total = query.count()
        items = (
            query.order_by(ModelInvoiceItem.invoice_id, ModelInvoiceItem.line_number)
            .offset(skip)
            .limit(limit)
            .all()
        )
        return items, total

    def get_unmatched_items(self, limit: int = 100) -> List[ModelInvoiceItem]:
        """Get invoice items that haven't been matched yet"""
        return (
            self.db.query(ModelInvoiceItem)
            .join(ModelInvoiceHeader)
            .filter(
                and_(
                    ModelInvoiceItem.matching_status == "not_matched",
                    ModelInvoiceHeader.approval_status == "approved",
                    ModelInvoiceItem.is_active.is_(True),
                    ModelInvoiceHeader.is_active.is_(True),
                )
            )
            .order_by(ModelInvoiceHeader.received_at, ModelInvoiceItem.line_number)
            .limit(limit)
            .all()
        )

    def get_items_with_tolerance_issues(
        self, limit: int = 100
    ) -> List[ModelInvoiceItem]:
        """Get items that exceed tolerance thresholds"""
        return (
            self.db.query(ModelInvoiceItem)
            .join(ModelInvoiceHeader)
            .filter(
                and_(
                    ModelInvoiceItem.tolerance_status == "exceeded",
                    ModelInvoiceHeader.approval_status == "approved",
                    ModelInvoiceItem.is_active.is_(True),
                    ModelInvoiceHeader.is_active.is_(True),
                )
            )
            .order_by(desc(ModelInvoiceItem.variance_percentage))
            .limit(limit)
            .all()
        )

    def get_invoice_items_by_invoice_ids(
        self, invoice_ids: List[uuid.UUID]
    ) -> List[ModelInvoiceItem]:
        """Lấy PO items theo PO header id"""

        query = (
            select(ModelInvoiceItem)
            .where(ModelInvoiceItem.invoice_id.in_(invoice_ids))
            .order_by(ModelInvoiceItem.invoice_id, ModelInvoiceItem.invoice_item_id)
        )

        result = self.db.execute(query)
        invoice_items = list(result.scalars().all())

        return invoice_items

    def update(
        self, invoice_item_id: uuid.UUID, obj_in: InvoiceItemUpdate
    ) -> Optional[ModelInvoiceItem]:
        """Update invoice item"""
        db_obj = self.get(invoice_item_id)
        if not db_obj:
            return None

        update_data = obj_in.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            setattr(db_obj, field, value)

        self.db.commit()
        self.db.refresh(db_obj)
        return db_obj

    def update_matching_results(
        self,
        invoice_item_id: uuid.UUID,
        matching_status: str,
        matching_score: Optional[Decimal] = None,
        variance_amount: Optional[Decimal] = None,
        variance_percentage: Optional[Decimal] = None,
        tolerance_status: str = "within_tolerance",
        updated_by: str = "system",
    ) -> Optional[ModelInvoiceItem]:
        """Update item matching results"""
        db_obj = self.get(invoice_item_id)
        if not db_obj:
            return None

        db_obj.matching_status = matching_status
        if matching_score is not None:
            db_obj.line_matching_score = matching_score
            db_obj.best_match_score = max(
                db_obj.best_match_score or Decimal("0"), matching_score
            )

        if variance_amount is not None:
            db_obj.variance_amount = variance_amount

        if variance_percentage is not None:
            db_obj.variance_percentage = variance_percentage

        db_obj.tolerance_status = tolerance_status
        db_obj.matching_count = db_obj.matching_count + 1
        db_obj.updated_by = updated_by

        self.db.commit()
        self.db.refresh(db_obj)
        return db_obj

    def bulk_create(self, items: List[InvoiceItemCreate]) -> List[ModelInvoiceItem]:
        """Bulk create invoice items"""
        db_objs = []
        for item_data in items:
            db_obj = ModelInvoiceItem(
                invoice_id=item_data.invoice_id,
                line_number=item_data.line_number,
                product_code=item_data.product_code,
                product_name=item_data.product_name,
                unit_name=item_data.unit_name,
                quantity=item_data.quantity,
                unit_price=item_data.unit_price,
                amount_before_vat=item_data.amount_before_vat,
                vat_rate=item_data.vat_rate,
                vat_amount=item_data.vat_amount,
                amount_after_vat=item_data.amount_after_vat,
                promotion_flag=item_data.promotion_flag,
                line_type=item_data.line_type,
                barcode=item_data.barcode,
                created_by=item_data.created_by,
                updated_by=item_data.created_by,
            )
            db_objs.append(db_obj)

        self.db.add_all(db_objs)
        self.db.commit()

        for db_obj in db_objs:
            self.db.refresh(db_obj)

        return db_objs

    def delete(self, invoice_item_id: uuid.UUID) -> bool:
        """Soft delete invoice item (mark as inactive)"""
        db_obj = self.get(invoice_item_id)
        if not db_obj:
            return False

        db_obj.is_active = False
        self.db.commit()
        return True

    def hard_delete(self, invoice_item_id: uuid.UUID) -> bool:
        """Hard delete invoice item"""
        db_obj = self.get(invoice_item_id)
        if not db_obj:
            return False

        self.db.delete(db_obj)
        self.db.commit()
        return True


# Repository factory functions
def get_invoice_header_repository(db: Session) -> InvoiceHeaderRepository:
    """Get InvoiceHeaderRepository instance"""
    return InvoiceHeaderRepository(db)


def get_invoice_item_repository(db: Session) -> InvoiceItemRepository:
    """Get InvoiceItemRepository instance"""
    return InvoiceItemRepository(db)
