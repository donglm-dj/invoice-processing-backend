from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional
from uuid import UUID

from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session

from app.database.models.main.dim_vendor import ModelVendor
from app.database.models.staging.staging_vendor import ModelVendorStaging
from app.schemas.main.schema_main_vendor import SchemaVendorCreate
from app.schemas.staging.schema_staging_vendor import SchemaVendorStagingCreate


class VendorStagingRepository:
    def __init__(self, db: Session):
        self.db = db

    def create_vendor_batch(
        self, vendors: List[SchemaVendorStagingCreate], batch_id: str, user_id: str
    ) -> List[ModelVendorStaging]:
        db_vendors = [
            ModelVendorStaging(
                **{**v.model_dump(), "batch_id": batch_id, "created_by": user_id}
            )
            for v in vendors
        ]
        self.db.add_all(db_vendors)
        self.db.commit()
        for v in db_vendors:
            self.db.refresh(v)
        return db_vendors

    def get_unprocessed_staging(self, limit: int = 1000) -> List[ModelVendorStaging]:
        return (
            self.db.query(ModelVendorStaging)
            .filter(ModelVendorStaging.is_active.is_(True))
            .limit(limit)
            .all()
        )

    def mark_as_processed(self, vendor_codes: List[str], user_id: str) -> None:
        if not vendor_codes:
            return
        self.db.query(ModelVendorStaging).filter(
            ModelVendorStaging.vendor_code.in_(vendor_codes)
        ).update(
            {
                ModelVendorStaging.is_active: False,
                ModelVendorStaging.updated_at: datetime.now(timezone.utc),
                ModelVendorStaging.updated_by: user_id,
            },
            synchronize_session=False,
        )
        self.db.commit()


class VendorMainRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_active_vendor(self, vendor_code: str) -> Optional[ModelVendor]:
        return (
            self.db.query(ModelVendor)
            .filter(
                and_(
                    ModelVendor.vendor_code == vendor_code,
                    ModelVendor.is_active.is_(True),
                )
            )
            .first()
        )

    def insert_new_vendor(
        self, vendor: SchemaVendorCreate, user_id: str
    ) -> ModelVendor:
        db_vendor = ModelVendor(**vendor.model_dump(), created_by=user_id)
        self.db.add(db_vendor)
        self.db.commit()
        self.db.refresh(db_vendor)
        return db_vendor

    def expire_vendor(
        self, vendor: ModelVendor, effective_to: date, user_id: str
    ) -> None:
        vendor.is_active = False
        vendor.effective_to = effective_to
        vendor.updated_by = user_id
        vendor.updated_at = datetime.now(timezone.utc)
        self.db.commit()

    def get_vendor_by_code(self, vendor_code: str) -> Optional[ModelVendor]:
        """Get vendor by code (regardless of active status)"""
        return (
            self.db.query(ModelVendor)
            .filter(ModelVendor.vendor_code == vendor_code)
            .order_by(ModelVendor.effective_from.desc())
            .first()
        )

    def get_all_vendors(
        self, active_only: bool = True, limit: int = 1000, offset: int = 0
    ) -> List[ModelVendor]:
        """Get all vendors with pagination"""
        query = self.db.query(ModelVendor)

        if active_only:
            query = query.filter(ModelVendor.is_active.is_(True))

        return query.order_by(ModelVendor.vendor_code).limit(limit).offset(offset).all()

    def search_vendors(
        self, search_term: str, active_only: bool = True, limit: int = 100
    ) -> List[ModelVendor]:
        """Search vendors by code, name, or tax code"""
        query = self.db.query(ModelVendor)

        if active_only:
            query = query.filter(ModelVendor.is_active.is_(True))

        search_pattern = f"%{search_term}%"
        query = query.filter(
            or_(
                ModelVendor.vendor_code.ilike(search_pattern),
                ModelVendor.vendor_short_name.ilike(search_pattern),
                ModelVendor.vendor_full_name.ilike(search_pattern),
                ModelVendor.vendor_tax_code.ilike(search_pattern),
            )
        )

        return query.order_by(ModelVendor.vendor_code).limit(limit).all()

    def get_vendor_statistics(self) -> Dict[str, Any]:
        """Get vendor statistics"""
        total_vendors = self.db.query(func.count(ModelVendor.id)).scalar() or 0

        active_vendors = (
            self.db.query(func.count(ModelVendor.id))
            .filter(ModelVendor.is_active.is_(True))
            .scalar()
            or 0
        )

        inactive_vendors = total_vendors - active_vendors

        return {
            "total_vendors": total_vendors,
            "active_vendors": active_vendors,
            "inactive_vendors": inactive_vendors,
        }

    def get_existing_vendor_codes(self, vendor_codes: List[str]) -> List[str]:
        """Check which vendor codes exist (active only)"""
        if not vendor_codes:
            return []

        result = (
            self.db.query(ModelVendor.vendor_code)
            .filter(
                and_(
                    ModelVendor.vendor_code.in_(vendor_codes),
                    ModelVendor.is_active.is_(True),
                )
            )
            .all()
        )

        return [row[0] for row in result]

    def get_by_id(self, vendor_id: UUID) -> Optional[ModelVendor]:
        """Get material by ID (active only)"""
        return (
            self.db.query(ModelVendor)
            .filter(
                and_(
                    ModelVendor.id == vendor_id,
                    ModelVendor.is_active.is_(True),
                )
            )
            .first()
        )
