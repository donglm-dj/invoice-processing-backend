from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional, cast
from uuid import UUID

from sqlalchemy import and_, desc, func, select
from sqlalchemy.orm import Session, joinedload, load_only

from app.core.logger import get_logger
from app.database.models.main.fact_purchase_order import (
    ModelPurchaseOrderHeader,
    ModelPurchaseOrderItem,
)
from app.database.models.staging.staging_purchase_order import (
    ModelPOHeaderStaging,
    ModelPOItemStaging,
)
from app.database.repositories.repository_base import BaseRepository
from app.schemas.main.schema_main_po import (
    SchemaPurchaseOrderHeaderCreate,
    SchemaPurchaseOrderItemCreate,
)
from app.schemas.staging.schema_staging_po import (
    SchemaPOHeaderStagingCreate,
    SchemaPOItemStagingCreate,
)


class POStagingRepository(BaseRepository):
    """Repository for PO Staging operations"""

    def __init__(self, db: Session):
        self.db = db

    def create_po_header_batch(
        self,
        headers: List[SchemaPOHeaderStagingCreate],
        batch_id: str,
        user_id: Optional[str] = None,
    ) -> List[ModelPOHeaderStaging]:
        db_headers = [
            ModelPOHeaderStaging(
                **{**header.model_dump(), "batch_id": batch_id, "created_by": user_id}
            )
            for header in headers
        ]
        self.db.add_all(db_headers)
        self.db.commit()
        for header in db_headers:
            self.db.refresh(header)
        return db_headers

    def create_po_item_batch(
        self,
        items: List[SchemaPOItemStagingCreate],
        batch_id: str,
        user_id: Optional[str] = None,
    ) -> List[ModelPOItemStaging]:
        db_items = [
            ModelPOItemStaging(
                **{**item.model_dump(), "batch_id": batch_id, "created_by": user_id}
            )
            for item in items
        ]
        self.db.add_all(db_items)
        self.db.commit()
        for item in db_items:
            self.db.refresh(item)
        return db_items

    def get_staging_data_by_batch(self, batch_id: str) -> Dict[str, Any]:
        headers = (
            self.db.query(ModelPOHeaderStaging)
            .filter(ModelPOHeaderStaging.batch_id == batch_id)
            .all()
        )

        items = (
            self.db.query(ModelPOItemStaging)
            .filter(ModelPOItemStaging.batch_id == batch_id)
            .all()
        )

        return {
            "headers": headers,
            "items": items,
            "batch_id": batch_id,
            "total_headers": len(headers),
            "total_items": len(items),
        }

    def get_unprocessed_staging_data(self, limit: int = 1000) -> Dict[str, Any]:
        headers = (
            self.db.query(ModelPOHeaderStaging)
            .filter(ModelPOHeaderStaging.is_active.is_(True))
            .limit(limit)
            .all()
        )
        po_numbers = [h.po_number for h in headers]

        print(po_numbers)

        items = (
            self.db.query(ModelPOItemStaging)
            .filter(
                and_(
                    ModelPOItemStaging.is_active.is_(True),
                    ModelPOItemStaging.po_number.in_(po_numbers),
                )
            )
            .all()
        )

        return {
            "headers": headers,
            "items": items,
            "total_headers": len(headers),
            "total_items": len(items),
        }

    def mark_staging_as_processed(
        self, po_numbers: List[str], user_id: Optional[str] = None
    ) -> None:
        self.db.query(ModelPOHeaderStaging).filter(
            ModelPOHeaderStaging.po_number.in_(po_numbers)
        ).update(
            {
                ModelPOHeaderStaging.is_active: False,
                ModelPOHeaderStaging.updated_at: datetime.now(timezone.utc),
                ModelPOHeaderStaging.updated_by: user_id,
            },
            synchronize_session=False,
        )

        self.db.query(ModelPOItemStaging).filter(
            ModelPOItemStaging.po_number.in_(po_numbers)
        ).update(
            {
                ModelPOItemStaging.is_active: False,
                ModelPOItemStaging.updated_at: datetime.now(timezone.utc),
                ModelPOItemStaging.updated_by: user_id,
            },
            synchronize_session=False,
        )

        self.db.commit()

    def get_unprocessed_count(self) -> int:
        """Get count of unprocessed records in staging"""
        return (
            self.db.query(func.count(ModelPOHeaderStaging.id))
            .filter(
                and_(
                    ModelPOHeaderStaging.is_active.is_(True),
                    ~self.db.query(ModelPurchaseOrderHeader.po_number)
                    .filter(
                        ModelPurchaseOrderHeader.po_number
                        == ModelPOHeaderStaging.po_number
                    )
                    .exists(),
                )
            )
            .scalar()
            or 0
        )

    def get_processed_count(self) -> int:
        """Get count of processed records in staging"""
        return (
            self.db.query(func.count(ModelPOHeaderStaging.id))
            .filter(ModelPOHeaderStaging.is_active.is_(False))
            .scalar()
            or 0
        )

    def get_unprocessed_batch_ids(self) -> List[str]:
        """Get list of batch IDs that have unprocessed records"""
        result = (
            self.db.query(ModelPOHeaderStaging.batch_id)
            .filter(
                and_(
                    ModelPOHeaderStaging.is_active.is_(True),
                    ModelPOHeaderStaging.batch_id.isnot(None),
                    ~self.db.query(ModelPurchaseOrderHeader.po_number)
                    .filter(
                        ModelPurchaseOrderHeader.po_number
                        == ModelPOHeaderStaging.po_number
                    )
                    .exists(),
                )
            )
            .distinct()
            .all()
        )
        return [row[0] for row in result if row[0]]

    def reset_failed_transforms(self, user_id: Optional[str] = None) -> Dict[str, int]:
        """Reset failed transform attempts by setting is_active back to 'Y' for records that weren't successfully processed"""
        failed_records = (
            self.db.query(ModelPOHeaderStaging)
            .filter(
                and_(
                    ModelPOHeaderStaging.is_active.is_(False),
                    ~self.db.query(ModelPurchaseOrderHeader.po_number)
                    .filter(
                        ModelPurchaseOrderHeader.po_number
                        == ModelPOHeaderStaging.po_number
                    )
                    .exists(),
                )
            )
            .all()
        )

        failed_po_numbers = [record.po_number for record in failed_records]

        if not failed_po_numbers:
            return {"headers_reset": 0, "items_reset": 0, "total_reset": 0}

        headers_updated = (
            self.db.query(ModelPOHeaderStaging)
            .filter(ModelPOHeaderStaging.po_number.in_(failed_po_numbers))
            .update(
                {
                    ModelPOHeaderStaging.is_active: True,
                    ModelPOHeaderStaging.updated_at: datetime.now(timezone.utc),
                    ModelPOHeaderStaging.updated_by: user_id,
                },
                synchronize_session=False,
            )
        )

        items_updated = (
            self.db.query(ModelPOItemStaging)
            .filter(ModelPOItemStaging.po_number.in_(failed_po_numbers))
            .update(
                {
                    ModelPOItemStaging.is_active: True,
                    ModelPOItemStaging.updated_at: datetime.now(timezone.utc),
                    ModelPOItemStaging.updated_by: user_id,
                },
                synchronize_session=False,
            )
        )

        self.db.commit()

        return {
            "headers_reset": headers_updated,
            "items_reset": items_updated,
            "total_reset": headers_updated + items_updated,
        }

    def get_staging_stats(self) -> Dict[str, Any]:
        """Get comprehensive staging statistics"""
        total_headers = self.db.query(func.count(ModelPOHeaderStaging.id)).scalar() or 0
        unprocessed_headers = self.get_unprocessed_count()
        processed_headers = self.get_processed_count()

        total_items = self.db.query(func.count(ModelPOItemStaging.id)).scalar() or 0
        unprocessed_items = (
            self.db.query(func.count(ModelPOItemStaging.id))
            .filter(ModelPOItemStaging.is_active.is_(True))
            .scalar()
            or 0
        )
        processed_items = (
            self.db.query(func.count(ModelPOItemStaging.id))
            .filter(ModelPOItemStaging.is_active.is_(False))
            .scalar()
            or 0
        )

        batch_total_counts = (
            self.db.query(
                ModelPOHeaderStaging.batch_id,
                func.count(ModelPOHeaderStaging.id),
            )
            .filter(ModelPOHeaderStaging.batch_id.isnot(None))
            .group_by(ModelPOHeaderStaging.batch_id)
            .all()
        )

        batch_unprocessed_counts = (
            self.db.query(
                ModelPOHeaderStaging.batch_id,
                func.count(ModelPOHeaderStaging.id),
            )
            .filter(
                and_(
                    ModelPOHeaderStaging.batch_id.isnot(None),
                    ModelPOHeaderStaging.is_active.is_(True),
                )
            )
            .group_by(ModelPOHeaderStaging.batch_id)
            .all()
        )

        unprocessed_lookup = {row[0]: row[1] for row in batch_unprocessed_counts}

        return {
            "headers": {
                "total": total_headers,
                "unprocessed": unprocessed_headers,
                "processed": processed_headers,
            },
            "items": {
                "total": total_items,
                "unprocessed": unprocessed_items,
                "processed": processed_items,
            },
            "batches": [
                {
                    "batch_id": row[0],
                    "total_records": row[1],
                    "unprocessed_records": unprocessed_lookup.get(row[0], 0),
                }
                for row in batch_total_counts
            ],
        }


class POMainRepository(BaseRepository):
    """Repository for main PO operations"""

    def __init__(self, db: Session):
        self.db = db
        self.logger = get_logger(self.__class__.__name__)

    # ================================================================================
    #                               HEADER
    # ================================================================================

    # =============
    # CREATE
    # =============
    def create_po_with_items(
        self,
        header_data: SchemaPurchaseOrderHeaderCreate,
        items_data: List[SchemaPurchaseOrderItemCreate],
        user_id: Optional[str] = None,
    ) -> ModelPurchaseOrderHeader:
        db_header = ModelPurchaseOrderHeader(
            **header_data.model_dump(), created_by=user_id
        )
        self.db.add(db_header)
        self.db.flush()

        db_items = []
        for item_data in items_data:
            db_item = ModelPurchaseOrderItem(
                **{
                    **item_data.model_dump(),
                    "po_id": db_header.po_id,
                    "created_by": user_id,
                }
            )
            db_items.append(db_item)
        self.db.add_all(db_items)

        total_net = sum(item.net_value or Decimal("0") for item in db_items)
        total_gross = sum(item.gross_value or Decimal("0") for item in db_items)

        db_header.total_net_value = cast(Decimal, total_net)
        db_header.total_gross_value = cast(Decimal, total_gross)
        db_header.items_count = len(db_items)

        self.db.commit()
        self.db.refresh(db_header)
        return db_header

    # =============
    # READ
    # =============
    def get_po_with_items(self, po_number: str) -> Optional[ModelPurchaseOrderHeader]:
        return (
            self.db.query(ModelPurchaseOrderHeader)
            .options(joinedload(ModelPurchaseOrderHeader.items))
            .filter(ModelPurchaseOrderHeader.po_number == po_number)
            .first()
        )

    def get_pos_by_vendor(
        self, vendor_code: str, limit: int = 100
    ) -> List[ModelPurchaseOrderHeader]:
        return (
            self.db.query(ModelPurchaseOrderHeader)
            .filter(ModelPurchaseOrderHeader.vendor_code == vendor_code)
            .order_by(desc(ModelPurchaseOrderHeader.document_date))
            .limit(limit)
            .all()
        )

    def get_po_headers_by_dynamic_filters(
        self,
        filters: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        """
        Lấy danh sách PO Header theo filter linh hoạt (dynamic)
        --------------------------------------------------------
        Args:
            filters: dict các điều kiện lọc, ví dụ:
                {
                    "vendor_code": "1000000002",
                    "company_code": "1000",
                    "document_date__gte": "2024-01-01",
                    "document_date__lte": "2024-12-31",
                    "fields": "po_id,po_number,vendor_code"
                }
        Returns:
            list[dict]: danh sách PO header (chỉ gồm các field được chọn nếu có)
        """
        filters = filters or {}
        query = self.db.query(ModelPurchaseOrderHeader)

        # -------------------------------------------------
        # 1️⃣ Xử lý fields & is_active
        # -------------------------------------------------
        fields = filters.pop("fields", None)
        is_active = filters.pop("is_active", None)

        selected_fields = []
        if fields:
            selected_fields = [f.strip() for f in fields.split(",") if f.strip()]
            valid_fields = [
                getattr(ModelPurchaseOrderHeader, f)
                for f in selected_fields
                if hasattr(ModelPurchaseOrderHeader, f)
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

            if not hasattr(ModelPurchaseOrderHeader, column_name):
                self.logger.warning(
                    f"⚠️ Field '{column_name}' không tồn tại trong model"
                )
                continue

            column = getattr(ModelPurchaseOrderHeader, column_name)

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
            query = query.filter(ModelPurchaseOrderHeader.is_active == is_active)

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

    def get_pos_by_date_range(
        self, start_date: datetime, end_date: datetime
    ) -> List[ModelPurchaseOrderHeader]:
        return (
            self.db.query(ModelPurchaseOrderHeader)
            .filter(
                and_(
                    ModelPurchaseOrderHeader.document_date >= start_date.date(),
                    ModelPurchaseOrderHeader.document_date <= end_date.date(),
                )
            )
            .order_by(desc(ModelPurchaseOrderHeader.document_date))
            .all()
        )

    def get_po_summary_stats(self) -> Dict[str, Any]:
        total_pos = self.db.query(func.count(ModelPurchaseOrderHeader.po_id)).scalar()
        total_net_value = self.db.query(
            func.sum(ModelPurchaseOrderHeader.total_net_value)
        ).scalar() or Decimal("0")

        status_counts = (
            self.db.query(
                ModelPurchaseOrderHeader.overall_status,
                func.count(ModelPurchaseOrderHeader.po_id),
            )
            .group_by(ModelPurchaseOrderHeader.overall_status)
            .all()
        )

        company_counts = (
            self.db.query(
                ModelPurchaseOrderHeader.company_code,
                func.count(ModelPurchaseOrderHeader.po_id),
                func.sum(ModelPurchaseOrderHeader.total_net_value),
            )
            .group_by(ModelPurchaseOrderHeader.company_code)
            .all()
        )

        return {
            "total_pos": total_pos,
            "total_net_value": float(total_net_value),
            "status_distribution": {row[0]: row[1] for row in status_counts},
            "company_distribution": [
                {
                    "company_code": row[0],
                    "count": row[1],
                    "value": float(row[2] or Decimal("0")),
                }
                for row in company_counts
            ],
        }

    def get_existing_po_numbers(self, po_numbers: List[str]) -> List[str]:
        """Trả về danh sách PO numbers đã tồn tại trong main table"""
        query = self.db.query(ModelPurchaseOrderHeader.po_number).filter(
            ModelPurchaseOrderHeader.po_number.in_(po_numbers)
        )
        return [row.po_number for row in query.all()]

    def get_po_by_id(self, po_id: UUID) -> Optional[ModelPurchaseOrderHeader]:
        """Lấy PO header theo PO id"""
        return (
            self.db.query(ModelPurchaseOrderHeader)
            .filter(ModelPurchaseOrderHeader.po_id == po_id)
            .first()
        )

    def get_po_by_number(self, po_number: str) -> Optional[ModelPurchaseOrderHeader]:
        """Lấy PO header theo số PO"""
        return (
            self.db.query(ModelPurchaseOrderHeader)
            .filter(ModelPurchaseOrderHeader.po_number == po_number)
            .first()
        )

    # =============
    # UPDATE
    # =============
    def update_po_status(
        self,
        po_number: str,
        status_updates: Dict[str, Any],
        user_id: Optional[str] = None,
    ) -> bool:
        """Update PO status - Fixed with object-based update"""
        po_header = (
            self.db.query(ModelPurchaseOrderHeader)
            .filter(ModelPurchaseOrderHeader.po_number == po_number)
            .first()
        )

        if po_header:
            # Update each field individually
            for key, value in status_updates.items():
                if hasattr(po_header, key):
                    setattr(po_header, key, value)

            po_header.updated_by = user_id or po_header.updated_by
            po_header.updated_at = datetime.now(timezone.utc)
            self.db.commit()
            return True

        return False

    def update_po_header(
        self,
        header_data: SchemaPurchaseOrderHeaderCreate,
        user_id: Optional[str] = None,
    ) -> None:
        """Update existing PO header - Fixed with object-based update"""
        # Alternative approach: Get object and update directly
        po_header = (
            self.db.query(ModelPurchaseOrderHeader)
            .filter(ModelPurchaseOrderHeader.po_number == header_data.po_number)
            .first()
        )

        if po_header:
            data_dict = header_data.model_dump(
                exclude_unset=True, exclude={"po_number", "po_id"}
            )

            # Update each field individually
            for key, value in data_dict.items():
                if hasattr(po_header, key):
                    setattr(po_header, key, value)

            po_header.updated_by = user_id or po_header.updated_by
            po_header.updated_at = datetime.now(timezone.utc)
            self.db.commit()

    def delete_po_items(self, po_number: str) -> None:
        """Xóa tất cả items của PO"""
        self.db.query(ModelPurchaseOrderItem).filter(
            ModelPurchaseOrderItem.po_number == po_number
        ).delete()
        self.db.commit()

    def create_po_item(self, item: ModelPurchaseOrderItem) -> ModelPurchaseOrderItem:
        self.db.add(item)
        self.db.commit()
        self.db.refresh(item)
        return item

    def get_po_item_by_item_id(
        self, po_item_id: UUID
    ) -> Optional[ModelPurchaseOrderItem]:
        """Lấy PO header theo PO id"""
        return (
            self.db.query(ModelPurchaseOrderItem)
            .filter(ModelPurchaseOrderItem.po_item_id == po_item_id)
            .first()
        )

    def get_po_items_by_po_id(
        self, po_id: UUID
    ) -> Optional[List[ModelPurchaseOrderItem]]:
        """Lấy PO items theo PO header id"""
        return (
            self.db.query(ModelPurchaseOrderItem)
            .filter(ModelPurchaseOrderItem.po_id == po_id)
            .all()
        )

    def get_po_items_by_po_ids(
        self, po_ids: List[UUID]
    ) -> List[ModelPurchaseOrderItem]:
        """Lấy PO items theo PO header id"""

        query = (
            select(ModelPurchaseOrderItem)
            .where(ModelPurchaseOrderItem.po_id.in_(po_ids))
            .order_by(ModelPurchaseOrderItem.po_id, ModelPurchaseOrderItem.po_item_id)
        )

        result = self.db.execute(query)
        po_items = list(result.scalars().all())

        return po_items

    def recalculate_po_totals(self, po_number: str) -> None:
        """Tính lại total value và item count cho PO - Fixed with fetch and individual field updates"""
        totals_result = (
            self.db.query(
                func.sum(ModelPurchaseOrderItem.net_value).label("total_net_value"),
                func.count(ModelPurchaseOrderItem.po_item_id).label("items_count"),
            )
            .filter(ModelPurchaseOrderItem.po_number == po_number)
            .first()
        )

        if totals_result is not None:
            total_net_value = totals_result.total_net_value or Decimal("0")
            items_count = totals_result.items_count or 0
        else:
            total_net_value = Decimal("0")
            items_count = 0

        # Fix: Get the object first and update it directly
        po_header = (
            self.db.query(ModelPurchaseOrderHeader)
            .filter(ModelPurchaseOrderHeader.po_number == po_number)
            .first()
        )

        if po_header:
            po_header.total_net_value = total_net_value
            po_header.items_count = items_count
            po_header.updated_at = datetime.now(timezone.utc)
            self.db.commit()
