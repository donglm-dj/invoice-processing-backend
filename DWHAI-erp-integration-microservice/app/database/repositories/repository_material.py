from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional
from uuid import UUID

from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session

from app.database.models.main.dim_material import ModelMaterial
from app.database.models.staging.staging_material import ModelMaterialStaging
from app.schemas.main.schema_main_material import SchemaMaterialCreate
from app.schemas.staging.schema_staging_material import SchemaMaterialStagingCreate


class MaterialStagingRepository:
    def __init__(self, db: Session):
        self.db = db

    def create_material_batch(
        self, materials: List[SchemaMaterialStagingCreate], batch_id: str, user_id: str
    ) -> List[ModelMaterialStaging]:
        db_materials = [
            ModelMaterialStaging(
                **{**m.model_dump(), "batch_id": batch_id, "created_by": user_id}
            )
            for m in materials
        ]
        self.db.add_all(db_materials)
        self.db.commit()
        for m in db_materials:
            self.db.refresh(m)
        return db_materials

    def get_unprocessed_staging(self, limit: int = 1000) -> List[ModelMaterialStaging]:
        return (
            self.db.query(ModelMaterialStaging)
            .filter(ModelMaterialStaging.is_active.is_(True))
            .limit(limit)
            .all()
        )

    def mark_as_processed(self, material_codes: List[str], user_id: str) -> None:
        if not material_codes:
            return
        self.db.query(ModelMaterialStaging).filter(
            ModelMaterialStaging.material_code.in_(material_codes)
        ).update(
            {
                ModelMaterialStaging.is_active: False,
                ModelMaterialStaging.updated_at: datetime.now(timezone.utc),
                ModelMaterialStaging.updated_by: user_id,
            },
            synchronize_session=False,
        )
        self.db.commit()


class MaterialMainRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_active_material(self, material_code: str) -> Optional[ModelMaterial]:
        return (
            self.db.query(ModelMaterial)
            .filter(
                and_(
                    ModelMaterial.material_code == material_code,
                    ModelMaterial.is_active.is_(True),
                )
            )
            .first()
        )

    def insert_new_material(
        self, material: SchemaMaterialCreate, user_id: str
    ) -> ModelMaterial:
        db_material = ModelMaterial(**material.model_dump(), created_by=user_id)
        self.db.add(db_material)
        self.db.commit()
        self.db.refresh(db_material)
        return db_material

    def expire_material(
        self, material: ModelMaterial, effective_to: date, user_id: str
    ) -> None:
        material.is_active = False
        material.effective_to = effective_to
        material.updated_by = user_id
        material.updated_at = datetime.now(timezone.utc)
        self.db.commit()

    def get_material_by_code(self, material_code: str) -> Optional[ModelMaterial]:
        """Get material by code (regardless of active status)"""
        return (
            self.db.query(ModelMaterial)
            .filter(ModelMaterial.material_code == material_code)
            .order_by(ModelMaterial.effective_from.desc())
            .first()
        )

    def get_all_materials(
        self, active_only: bool = True, limit: int = 1000, offset: int = 0
    ) -> List[ModelMaterial]:
        """Get all materials with pagination"""
        query = self.db.query(ModelMaterial)

        if active_only:
            query = query.filter(ModelMaterial.is_active.is_(True))

        return (
            query.order_by(ModelMaterial.material_code)
            .limit(limit)
            .offset(offset)
            .all()
        )

    def search_materials(
        self, search_term: str, active_only: bool = True, limit: int = 100
    ) -> List[ModelMaterial]:
        """Search materials by code or name"""
        query = self.db.query(ModelMaterial)

        if active_only:
            query = query.filter(ModelMaterial.is_active.is_(True))

        search_pattern = f"%{search_term}%"
        query = query.filter(
            or_(
                ModelMaterial.material_code.ilike(search_pattern),
                ModelMaterial.material_short_name.ilike(search_pattern),
                ModelMaterial.material_long_name.ilike(search_pattern),
            )
        )

        return query.order_by(ModelMaterial.material_code).limit(limit).all()

    def get_materials_by_type(
        self, material_type: str, active_only: bool = True, limit: int = 100
    ) -> List[ModelMaterial]:
        """Get materials by material type"""
        query = self.db.query(ModelMaterial).filter(
            ModelMaterial.material_type == material_type
        )

        if active_only:
            query = query.filter(ModelMaterial.is_active.is_(True))

        return query.order_by(ModelMaterial.material_code).limit(limit).all()

    def get_materials_by_group(
        self, material_group: str, active_only: bool = True, limit: int = 100
    ) -> List[ModelMaterial]:
        """Get materials by material group"""
        query = self.db.query(ModelMaterial).filter(
            ModelMaterial.material_group == material_group
        )

        if active_only:
            query = query.filter(ModelMaterial.is_active.is_(True))

        return query.order_by(ModelMaterial.material_code).limit(limit).all()

    def get_material_statistics(self) -> Dict[str, Any]:
        """Get material statistics"""
        total_materials = self.db.query(func.count(ModelMaterial.id)).scalar() or 0

        active_materials = (
            self.db.query(func.count(ModelMaterial.id))
            .filter(ModelMaterial.is_active.is_(True))
            .scalar()
            or 0
        )

        inactive_materials = total_materials - active_materials

        # Material type distribution (active only)
        type_distribution = (
            self.db.query(ModelMaterial.material_type, func.count(ModelMaterial.id))
            .filter(ModelMaterial.is_active.is_(True))
            .group_by(ModelMaterial.material_type)
            .all()
        )

        # Material group distribution (active only)
        group_distribution = (
            self.db.query(ModelMaterial.material_group, func.count(ModelMaterial.id))
            .filter(ModelMaterial.is_active.is_(True))
            .group_by(ModelMaterial.material_group)
            .all()
        )

        return {
            "total_materials": total_materials,
            "active_materials": active_materials,
            "inactive_materials": inactive_materials,
            "material_type_distribution": {
                row[0] or "Unknown": row[1] for row in type_distribution
            },
            "material_group_distribution": {
                row[0] or "Unknown": row[1] for row in group_distribution
            },
        }

    def get_existing_material_codes(self, material_codes: List[str]) -> List[str]:
        """Check which material codes exist (active only)"""
        if not material_codes:
            return []

        result = (
            self.db.query(ModelMaterial.material_code)
            .filter(
                and_(
                    ModelMaterial.material_code.in_(material_codes),
                    ModelMaterial.is_active.is_(True),
                )
            )
            .all()
        )

        return [row[0] for row in result]

    def get_by_id(self, material_id: UUID) -> Optional[ModelMaterial]:
        """Get material by ID (active only)"""
        return (
            self.db.query(ModelMaterial)
            .filter(
                and_(
                    ModelMaterial.id == material_id,
                    ModelMaterial.is_active.is_(True),
                )
            )
            .first()
        )
