"""
Match Material Map Repository
"""

from typing import Optional
from uuid import UUID

from sqlalchemy import desc, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.models.model_match_material_map import ModelMatchMaterialMap
from app.database.schemas import MatchMaterialMapCreate, MatchMaterialMapUpdate
from app.utils.exceptions import DataAccessError, NotFoundError


class MatchMaterialMapRepository:
    """Repository for material mapping"""

    def __init__(self, db: Session):
        self.db = db

    def create(
        self, mapping_data: MatchMaterialMapCreate, created_by: str
    ) -> ModelMatchMaterialMap:
        """Create new material mapping"""
        try:
            db_mapping = ModelMatchMaterialMap(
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
            raise DataAccessError(f"Failed to create material mapping: {str(e)}")

    def get_by_id(self, mapping_id: UUID) -> Optional[ModelMatchMaterialMap]:
        """Get material mapping by ID"""
        return (
            self.db.query(ModelMatchMaterialMap)
            .filter(
                ModelMatchMaterialMap.mapping_id == mapping_id,
                ModelMatchMaterialMap.is_active.is_(True),
            )
            .first()
        )

    def find_material_mapping(
        self,
        product_name: str,
        company_code: Optional[str] = None,
        vendor_tax_code: Optional[str] = None,
    ) -> Optional[ModelMatchMaterialMap]:
        """Find material mapping for product name"""
        query = self.db.query(ModelMatchMaterialMap).filter(
            ModelMatchMaterialMap.invoice_product_name.ilike(f"%{product_name}%"),
            ModelMatchMaterialMap.is_active.is_(True),
        )

        # Apply filters with fallback to global mappings
        if company_code:
            query = query.filter(
                or_(
                    ModelMatchMaterialMap.company_code == company_code,
                    ModelMatchMaterialMap.company_code.is_(None),
                )
            )

        if vendor_tax_code:
            query = query.filter(
                or_(
                    ModelMatchMaterialMap.vendor_tax_code == vendor_tax_code,
                    ModelMatchMaterialMap.vendor_tax_code.is_(None),
                )
            )

        # Order by specificity and confidence
        return query.order_by(
            desc(ModelMatchMaterialMap.confidence_score),
            desc(ModelMatchMaterialMap.created_at),
        ).first()

    def update(
        self, 
        mapping_id: UUID, 
        mapping_data: MatchMaterialMapUpdate, 
        updated_by: str
    ) -> Optional[ModelMatchMaterialMap]:
        """Update material mapping"""
        try:
            db_mapping = self.get_by_id(mapping_id)
            if not db_mapping:
                raise NotFoundError(f"Material mapping not found: {mapping_id}")

            update_data = mapping_data.model_dump(exclude_unset=True)
            for field, value in update_data.items():
                setattr(db_mapping, field, value)

            db_mapping.updated_by = updated_by

            self.db.commit()
            self.db.refresh(db_mapping)
            return db_mapping

        except IntegrityError as e:
            self.db.rollback()
            raise DataAccessError(f"Failed to update material mapping: {str(e)}")

    def delete(self, mapping_id: UUID, deleted_by: str) -> bool:
        """Soft delete material mapping"""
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
            raise DataAccessError(f"Failed to delete material mapping: {str(e)}")