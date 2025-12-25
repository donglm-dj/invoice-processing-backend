# app/database/repositories/gr_repository.py

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple, cast
from uuid import UUID

from sqlalchemy import and_, desc, func, or_, tuple_
from sqlalchemy.orm import Session, joinedload

from app.database.models.main.fact_goods_receipt import (
    ModelGoodsReceiptHeader,
    ModelGoodsReceiptItem,
)
from app.database.models.staging.staging_goods_receipt import (
    ModelGRHeaderStaging,
    ModelGRItemStaging,
)
from app.database.repositories.repository_base import BaseRepository
from app.schemas.main.schema_main_gr import (
    SchemaGoodReceiptHeaderCreate,
    SchemaGoodReceiptItemCreate,
)
from app.schemas.staging.schema_staging_gr import (
    SchemaGRHeaderStagingCreate,
    SchemaGRItemStagingCreate,
)


class GRStagingRepository(BaseRepository):
    """Repository for GR Staging operations"""

    def __init__(self, db: Session):
        self.db = db

    def create_gr_header_batch(
        self,
        headers: List[SchemaGRHeaderStagingCreate],
        batch_id: str,
        user_id: Optional[str] = None,
    ) -> List[ModelGRHeaderStaging]:
        db_headers = [
            ModelGRHeaderStaging(
                **{**header.model_dump(), "batch_id": batch_id, "created_by": user_id}
            )
            for header in headers
        ]
        self.db.add_all(db_headers)
        self.db.commit()
        for header in db_headers:
            self.db.refresh(header)
        return db_headers

    def create_gr_item_batch(
        self,
        items: List[SchemaGRItemStagingCreate],
        batch_id: str,
        user_id: Optional[str] = None,
    ) -> List[ModelGRItemStaging]:
        db_items = [
            ModelGRItemStaging(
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
            self.db.query(ModelGRHeaderStaging)
            .filter(ModelGRHeaderStaging.batch_id == batch_id)
            .all()
        )

        items = (
            self.db.query(ModelGRItemStaging)
            .filter(ModelGRItemStaging.batch_id == batch_id)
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
        """
        Lấy các header staging is_active == True (chưa xử lý), cùng các item liên quan.
        Trả về headers + items.
        """
        headers = (
            self.db.query(ModelGRHeaderStaging)
            .filter(ModelGRHeaderStaging.is_active)
            .limit(limit)
            .all()
        )

        # build list of (material_document_number, fiscal_year) pairs
        keys: List[Tuple[str, int]] = [
            (h.material_document_number, h.fiscal_year) for h in headers
        ]

        items: List[ModelGRItemStaging] = []
        if keys:
            items = (
                self.db.query(ModelGRItemStaging)
                .filter(
                    and_(
                        ModelGRItemStaging.is_active,
                        tuple_(
                            ModelGRItemStaging.material_document_number,
                            ModelGRItemStaging.fiscal_year,
                        ).in_(keys),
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
        self, gr_keys: List[Dict[str, Any]], user_id: Optional[str] = None
    ) -> None:
        """
        gr_keys: list of dicts e.g. [{"material_document_number": "0000001234", "fiscal_year": 2024}, ...]
        Đánh dấu cả header + item tương ứng is_active -> False
        """
        keys = [(d["material_document_number"], d["fiscal_year"]) for d in gr_keys]
        if not keys:
            return

        # update headers
        self.db.query(ModelGRHeaderStaging).filter(
            tuple_(
                ModelGRHeaderStaging.material_document_number,
                ModelGRHeaderStaging.fiscal_year,
            ).in_(keys)
        ).update(
            {
                ModelGRHeaderStaging.is_active: False,
                ModelGRHeaderStaging.updated_at: datetime.now(timezone.utc),
                ModelGRHeaderStaging.updated_by: user_id,
            },
            synchronize_session=False,
        )

        # update items
        self.db.query(ModelGRItemStaging).filter(
            tuple_(
                ModelGRItemStaging.material_document_number,
                ModelGRItemStaging.fiscal_year,
            ).in_(keys)
        ).update(
            {
                ModelGRItemStaging.is_active: False,
                ModelGRItemStaging.updated_at: datetime.now(timezone.utc),
                ModelGRItemStaging.updated_by: user_id,
            },
            synchronize_session=False,
        )

        self.db.commit()

    def get_unprocessed_count(self) -> int:
        """Get count of unprocessed header records in staging that are not present in main."""
        return (
            self.db.query(func.count(ModelGRHeaderStaging.id))
            .filter(
                and_(
                    ModelGRHeaderStaging.is_active,
                    ~self.db.query(ModelGoodsReceiptHeader.gr_id)
                    .filter(
                        and_(
                            ModelGoodsReceiptHeader.material_document_number
                            == ModelGRHeaderStaging.material_document_number,
                            ModelGoodsReceiptHeader.fiscal_year
                            == ModelGRHeaderStaging.fiscal_year,
                        )
                    )
                    .exists(),
                )
            )
            .scalar()
            or 0
        )

    def get_processed_count(self) -> int:
        """Get count of processed header records in staging"""
        return (
            self.db.query(func.count(ModelGRHeaderStaging.id))
            .filter(ModelGRHeaderStaging.is_active.is_(False))
            .scalar()
            or 0
        )

    def get_unprocessed_batch_ids(self) -> List[str]:
        """Get list of batch IDs that have unprocessed records"""
        result = (
            self.db.query(ModelGRHeaderStaging.batch_id)
            .filter(
                and_(
                    ModelGRHeaderStaging.is_active,
                    ModelGRHeaderStaging.batch_id.isnot(None),
                    ~self.db.query(ModelGoodsReceiptHeader.gr_id)
                    .filter(
                        and_(
                            ModelGoodsReceiptHeader.material_document_number
                            == ModelGRHeaderStaging.material_document_number,
                            ModelGoodsReceiptHeader.fiscal_year
                            == ModelGRHeaderStaging.fiscal_year,
                        )
                    )
                    .exists(),
                )
            )
            .distinct()
            .all()
        )
        return [row[0] for row in result if row[0]]

    def reset_failed_transforms(self) -> Dict[str, int]:
        """
        Reset failed transform attempts by setting is_active back to True for records
        that were marked as processed but do not exist in main table.
        Returns counts of updated headers/items.
        """
        failed_records = (
            self.db.query(ModelGRHeaderStaging)
            .filter(
                and_(
                    ModelGRHeaderStaging.is_active.is_(False),
                    ~self.db.query(ModelGoodsReceiptHeader.gr_id)
                    .filter(
                        and_(
                            ModelGoodsReceiptHeader.material_document_number
                            == ModelGRHeaderStaging.material_document_number,
                            ModelGoodsReceiptHeader.fiscal_year
                            == ModelGRHeaderStaging.fiscal_year,
                        )
                    )
                    .exists(),
                )
            )
            .all()
        )

        failed_keys = [
            (r.material_document_number, r.fiscal_year) for r in failed_records
        ]

        if not failed_keys:
            return {"headers_reset": 0, "items_reset": 0, "total_reset": 0}

        headers_updated = (
            self.db.query(ModelGRHeaderStaging)
            .filter(
                tuple_(
                    ModelGRHeaderStaging.material_document_number,
                    ModelGRHeaderStaging.fiscal_year,
                ).in_(failed_keys)
            )
            .update(
                {
                    ModelGRHeaderStaging.is_active: True,
                    ModelGRHeaderStaging.updated_at: datetime.now(timezone.utc),
                    ModelGRHeaderStaging.updated_by: "system_reset",
                },
                synchronize_session=False,
            )
        )

        items_updated = (
            self.db.query(ModelGRItemStaging)
            .filter(
                tuple_(
                    ModelGRItemStaging.material_document_number,
                    ModelGRItemStaging.fiscal_year,
                ).in_(failed_keys)
            )
            .update(
                {
                    ModelGRItemStaging.is_active: True,
                    ModelGRItemStaging.updated_at: datetime.now(timezone.utc),
                    ModelGRItemStaging.updated_by: "system_reset",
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
        total_headers = self.db.query(func.count(ModelGRHeaderStaging.id)).scalar() or 0
        unprocessed_headers = self.get_unprocessed_count()
        processed_headers = self.get_processed_count()

        total_items = self.db.query(func.count(ModelGRItemStaging.id)).scalar() or 0
        unprocessed_items = (
            self.db.query(func.count(ModelGRItemStaging.id))
            .filter(ModelGRItemStaging.is_active)
            .scalar()
            or 0
        )
        processed_items = (
            self.db.query(func.count(ModelGRItemStaging.id))
            .filter(ModelGRItemStaging.is_active.is_(False))
            .scalar()
            or 0
        )

        batch_total_counts = (
            self.db.query(
                ModelGRHeaderStaging.batch_id,
                func.count(ModelGRHeaderStaging.id),
            )
            .filter(ModelGRHeaderStaging.batch_id.isnot(None))
            .group_by(ModelGRHeaderStaging.batch_id)
            .all()
        )

        batch_unprocessed_counts = (
            self.db.query(
                ModelGRHeaderStaging.batch_id,
                func.count(ModelGRHeaderStaging.id),
            )
            .filter(
                and_(
                    ModelGRHeaderStaging.batch_id.isnot(None),
                    ModelGRHeaderStaging.is_active,
                )
            )
            .group_by(ModelGRHeaderStaging.batch_id)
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


class GRMainRepository(BaseRepository):
    """Repository for main GR operations"""

    def __init__(self, db: Session):
        self.db = db

    def create_gr_with_items(
        self,
        header_data: SchemaGoodReceiptHeaderCreate,
        items_data: List[SchemaGoodReceiptItemCreate],
        user_id: Optional[str] = None,
    ) -> ModelGoodsReceiptHeader:
        db_header = ModelGoodsReceiptHeader(
            **header_data.model_dump(), created_by=user_id
        )
        self.db.add(db_header)
        self.db.flush()

        db_items = []
        for item_data in items_data:
            db_item = ModelGoodsReceiptItem(
                **{
                    **item_data.model_dump(),
                    "gr_id": db_header.gr_id,
                    "created_by": user_id,
                }
            )
            db_items.append(db_item)
        self.db.add_all(db_items)

        # Optionally aggregate totals if model has such fields (safe casting)
        try:
            total_qty = self.db.query(
                func.sum(ModelGoodsReceiptItem.entry_quantity)
            ).filter(
                ModelGoodsReceiptItem.gr_id == db_header.gr_id
            ).scalar() or Decimal("0")
        except Exception:
            total_qty = Decimal("0")

        # If header has aggregate fields, update them (safe)
        if hasattr(db_header, "total_quantity"):
            db_header.total_quantity = cast(Decimal, total_qty)

        db_header.items_count = len(db_items)

        self.db.commit()
        self.db.refresh(db_header)
        return db_header

    def get_gr_with_items(
        self, material_document_number: str, fiscal_year: int
    ) -> Optional[ModelGoodsReceiptHeader]:
        return (
            self.db.query(ModelGoodsReceiptHeader)
            .options(joinedload(ModelGoodsReceiptHeader.items))
            .filter(
                and_(
                    ModelGoodsReceiptHeader.material_document_number
                    == material_document_number,
                    ModelGoodsReceiptHeader.fiscal_year == fiscal_year,
                )
            )
            .first()
        )

    def get_grs_by_vendor(
        self, vendor_code: str, limit: int = 100
    ) -> List[ModelGoodsReceiptHeader]:
        """
        Return headers associated with given vendor_code (join to items).
        """
        return (
            self.db.query(ModelGoodsReceiptHeader)
            .join(ModelGoodsReceiptItem)
            .filter(ModelGoodsReceiptItem.vendor_code == vendor_code)
            .order_by(desc(ModelGoodsReceiptHeader.posting_date))
            .limit(limit)
            .all()
        )

    def get_grs_by_date_range(
        self, start_date: datetime, end_date: datetime
    ) -> List[ModelGoodsReceiptHeader]:
        return (
            self.db.query(ModelGoodsReceiptHeader)
            .filter(
                and_(
                    ModelGoodsReceiptHeader.posting_date >= start_date.date(),
                    ModelGoodsReceiptHeader.posting_date <= end_date.date(),
                )
            )
            .order_by(desc(ModelGoodsReceiptHeader.posting_date))
            .all()
        )

    def update_gr_status(
        self,
        material_document_number: str,
        fiscal_year: int,
        status_updates: Dict[str, Any],
        user_id: Optional[str] = None,
    ) -> bool:
        """
        Update GR header fields by object update.
        """
        gr_header = (
            self.db.query(ModelGoodsReceiptHeader)
            .filter(
                and_(
                    ModelGoodsReceiptHeader.material_document_number
                    == material_document_number,
                    ModelGoodsReceiptHeader.fiscal_year == fiscal_year,
                )
            )
            .first()
        )

        if gr_header:
            for key, value in status_updates.items():
                if hasattr(gr_header, key):
                    setattr(gr_header, key, value)

            gr_header.updated_by = user_id or gr_header.updated_by
            gr_header.updated_at = datetime.now(timezone.utc)
            self.db.commit()
            return True

        return False

    def get_gr_summary_stats(self) -> Dict[str, Any]:
        total_grs = self.db.query(func.count(ModelGoodsReceiptHeader.gr_id)).scalar()
        total_quantity = self.db.query(
            func.sum(ModelGoodsReceiptItem.entry_quantity)
        ).scalar() or Decimal("0")

        doc_type_counts = (
            self.db.query(
                ModelGoodsReceiptHeader.document_type,
                func.count(ModelGoodsReceiptHeader.gr_id),
            )
            .group_by(ModelGoodsReceiptHeader.document_type)
            .all()
        )

        return {
            "total_grs": total_grs,
            "total_quantity": float(total_quantity),
            "doc_type_distribution": {row[0]: row[1] for row in doc_type_counts},
        }

    def get_existing_gr_keys(
        self, gr_keys: List[Tuple[str, int]]
    ) -> List[Tuple[str, int]]:
        """
        Return list of (material_document_number, fiscal_year) that already exist in main table.
        gr_keys: list of tuples.
        """
        if not gr_keys:
            return []

        result = (
            self.db.query(
                ModelGoodsReceiptHeader.material_document_number,
                ModelGoodsReceiptHeader.fiscal_year,
            )
            .filter(
                tuple_(
                    ModelGoodsReceiptHeader.material_document_number,
                    ModelGoodsReceiptHeader.fiscal_year,
                ).in_(gr_keys)
            )
            .all()
        )
        return [(row[0], row[1]) for row in result]

    def get_gr_by_id(self, gr_id: UUID) -> Optional[ModelGoodsReceiptHeader]:
        """Get GR header by GR id"""
        return (
            self.db.query(ModelGoodsReceiptHeader)
            .filter(ModelGoodsReceiptHeader.gr_id == gr_id)
            .first()
        )

    def get_gr_by_number(
        self, material_document_number: str, fiscal_year: int
    ) -> Optional[ModelGoodsReceiptHeader]:
        """Get GR header by material doc number + year"""
        return (
            self.db.query(ModelGoodsReceiptHeader)
            .filter(
                and_(
                    ModelGoodsReceiptHeader.material_document_number
                    == material_document_number,
                    ModelGoodsReceiptHeader.fiscal_year == fiscal_year,
                )
            )
            .first()
        )

    def update_gr_header(
        self, header_data: SchemaGoodReceiptHeaderCreate, user_id: Optional[str] = None
    ) -> None:
        """
        Update existing GR header - using model_dump to update only set fields
        """
        gr_header = (
            self.db.query(ModelGoodsReceiptHeader)
            .filter(
                and_(
                    ModelGoodsReceiptHeader.material_document_number
                    == header_data.material_document_number,
                    ModelGoodsReceiptHeader.fiscal_year == header_data.fiscal_year,
                )
            )
            .first()
        )

        if gr_header:
            data_dict = header_data.model_dump(
                exclude_unset=True,
                exclude={"material_document_number", "fiscal_year", "gr_id"},
            )
            for key, value in data_dict.items():
                if hasattr(gr_header, key):
                    setattr(gr_header, key, value)

            gr_header.updated_by = user_id or gr_header.updated_by
            gr_header.updated_at = datetime.now(timezone.utc)
            self.db.commit()

    def delete_gr_items(self, material_document_number: str, fiscal_year: int) -> None:
        """Delete all items of a GR document"""
        self.db.query(ModelGoodsReceiptItem).filter(
            and_(
                ModelGoodsReceiptItem.material_document_number
                == material_document_number,
                ModelGoodsReceiptItem.fiscal_year == fiscal_year,
            )
        ).delete()
        self.db.commit()

    def create_gr_item(self, item: ModelGoodsReceiptItem) -> ModelGoodsReceiptItem:
        self.db.add(item)
        self.db.commit()
        self.db.refresh(item)
        return item

    def get_gr_item_by_item_id(
        self, gr_item_id: UUID
    ) -> Optional[ModelGoodsReceiptItem]:
        """Get GR header by GR id"""
        return (
            self.db.query(ModelGoodsReceiptItem)
            .filter(ModelGoodsReceiptItem.gr_item_id == gr_item_id)
            .first()
        )

    def get_gr_items_by_po_reference(
        self, po_number: str, po_item_number: str
    ) -> Optional[List[ModelGoodsReceiptItem]]:
        """Get GR items by PO reference"""
        return (
            self.db.query(ModelGoodsReceiptItem)
            .filter(
                and_(
                    ModelGoodsReceiptItem.purchase_order_number == po_number,
                    ModelGoodsReceiptItem.purchase_order_item == po_item_number,
                )
            )
            .all()
        )

    def get_gr_items_by_po_refs(
        self, po_refs: List[dict]
    ) -> Optional[List[ModelGoodsReceiptItem]]:
        """Batch fetch bằng OR conditions"""
        if not po_refs:
            return None

        conditions = [
            and_(
                ModelGoodsReceiptItem.purchase_order_number == ref["po_number"],
                ModelGoodsReceiptItem.purchase_order_item == ref["po_item_number"],
            )
            for ref in po_refs
        ]

        query = self.db.query(ModelGoodsReceiptItem).filter(or_(*conditions))
        return query.all()

    def recalculate_gr_totals(
        self, material_document_number: str, fiscal_year: int
    ) -> None:
        """
        Recalculate aggregates (items_count, total_quantity) for a GR header.
        Will only set attributes if present on header model.
        """
        totals_result = (
            self.db.query(
                func.sum(ModelGoodsReceiptItem.entry_quantity).label("total_quantity"),
                func.count(ModelGoodsReceiptItem.gr_item_id).label("items_count"),
            )
            .filter(
                and_(
                    ModelGoodsReceiptItem.material_document_number
                    == material_document_number,
                    ModelGoodsReceiptItem.fiscal_year == fiscal_year,
                )
            )
            .first()
        )

        if totals_result is not None:
            total_quantity = totals_result.total_quantity or Decimal("0")
            items_count = totals_result.items_count or 0
        else:
            total_quantity = Decimal("0")
            items_count = 0

        gr_header = (
            self.db.query(ModelGoodsReceiptHeader)
            .filter(
                and_(
                    ModelGoodsReceiptHeader.material_document_number
                    == material_document_number,
                    ModelGoodsReceiptHeader.fiscal_year == fiscal_year,
                )
            )
            .first()
        )

        if gr_header:
            if hasattr(gr_header, "total_quantity"):
                gr_header.total_quantity = cast(Decimal, total_quantity)
            if hasattr(gr_header, "items_count"):
                gr_header.items_count = items_count
            gr_header.updated_at = datetime.utcnow()
            self.db.commit()
