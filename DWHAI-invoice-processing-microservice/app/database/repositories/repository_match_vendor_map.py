"""
Match Vendor Map Repository
"""

from typing import Optional
from uuid import UUID

from sqlalchemy import desc, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.models.model_match_vendor_map import ModelMatchVendorMap
from app.database.schemas import MatchVendorMapCreate, MatchVendorMapUpdate
from app.utils.exceptions import DataAccessError, NotFoundError


class MatchVendorMapRepository:
    """Repository for vendor mapping"""

    def __init__(self, db: Session):
        self.db = db

    def create(
        self, mapping_data: MatchVendorMapCreate, created_by: str
    ) -> ModelMatchVendorMap:
        """Create new vendor mapping"""
        try:
            db_mapping = ModelMatchVendorMap(
                **mapping_data.model_dump(), 
                created_by=created_by, 
                updated_by=created_by
            )

            self.db.add(db_mapping)
            self.db.commit()
            self.db.refresh(db_mapping)
            return db_mapping

        except IntegrityError as e:
            self.db.rollback()
            raise DataAccessError(f"Failed to create vendor mapping: {str(e)}")

    def get_by_id(self, mapping_id: UUID) -> Optional[ModelMatchVendorMap]:
        """Get vendor mapping by ID"""
        return (
            self.db.query(ModelMatchVendorMap)
            .filter(
                ModelMatchVendorMap.mapping_id == mapping_id,
                ModelMatchVendorMap.is_active.is_(True),
            )
            .first()
        )

    def find_vendor_mapping(
        self, vendor_name: str, company_code: Optional[str] = None
    ) -> Optional[ModelMatchVendorMap]:
        """Find vendor mapping for vendor name"""
        query = self.db.query(ModelMatchVendorMap).filter(
            ModelMatchVendorMap.invoice_vendor_name.ilike(f"%{vendor_name}%"),
            ModelMatchVendorMap.is_active.is_(True),
        )

        if company_code:
            query = query.filter(
                or_(
                    ModelMatchVendorMap.company_code == company_code,
                    ModelMatchVendorMap.company_code.is_(None),
                )
            )

        return query.order_by(
            desc(ModelMatchVendorMap.confidence_score),
            desc(ModelMatchVendorMap.created_at),
        ).first()

    def update(
        self, 
        mapping_id: UUID, 
        mapping_data: MatchVendorMapUpdate, 
        updated_by: str
    ) -> Optional[ModelMatchVendorMap]:
        """Update vendor mapping"""
        try:
            db_mapping = self.get_by_id(mapping_id)
            if not db_mapping:
                raise NotFoundError(f"Vendor mapping not found: {mapping_id}")

            update_data = mapping_data.model_dump(exclude_unset=True)
            for field, value in update_data.items():
                setattr(db_mapping, field, value)

            db_mapping.updated_by = updated_by

            self.db.commit()
            self.db.refresh(db_mapping)
            return db_mapping

        except IntegrityError as e:
            self.db.rollback()
            raise DataAccessError(f"Failed to update vendor mapping: {str(e)}")

    def delete(self, mapping_id: UUID, deleted_by: str) -> bool:
        """Soft delete vendor mapping"""
        try:
            db_mapping = self.get_by_id(mapping_id)
            if not db_mapping:
                return False

            db_mapping.is_active = False
            db_mapping.updated_by = deleted_by

            self.db.commit()
            return True

        except Exception as e:
            self.db.rollback()
            raise DataAccessError(f"Failed to delete vendor mapping: {str(e)}")