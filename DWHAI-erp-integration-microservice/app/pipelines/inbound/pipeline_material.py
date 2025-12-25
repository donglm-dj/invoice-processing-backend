# app/pipelines/inbound/pipeline_material.py

import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List

from app.core.logger import get_logger
from app.database.connection import get_db
from app.database.repositories.repository_material import (
    MaterialMainRepository,
    MaterialStagingRepository,
)
from app.domain.enums import IngestionPipelineName, TransformPipelineName
from app.pipelines.inbound.base_inbound_pipeline import (
    BaseIngestionPipeline,
    BaseTransformPipeline,
)
from app.schemas.main.schema_main_material import SchemaMaterialCreate
from app.schemas.sap.schema_sap_material import SchemaSAPMaterialResponse
from app.schemas.staging.schema_staging_material import SchemaMaterialStagingCreate
from app.services.sap.service_material import MaterialService
from app.utils.schema_mapper import AutoMapper


class MaterialIngestionPipeline(
    BaseIngestionPipeline[SchemaSAPMaterialResponse, SchemaMaterialStagingCreate, str]
):
    def __init__(self):
        super().__init__(IngestionPipelineName.MATERIAL.value)
        self.logger = get_logger("Pipeline.Material")
        self.material_service = MaterialService()

    # Extract
    async def extract(
        self, parameters: Dict[str, Any]
    ) -> List[SchemaSAPMaterialResponse]:
        """Lấy dữ liệu Material từ SAP service theo điều kiện lọc"""
        created_date = parameters.get("created_date")
        updated_date = parameters.get("updated_date")
        material_type = parameters.get("material_type")
        material_group = parameters.get("material_group")
        material_code = parameters.get("material_code")
        limit = parameters.get("batch_size", 1000)

        # chuẩn hóa date string -> date object
        if isinstance(created_date, str):
            created_date = datetime.strptime(created_date, "%Y-%m-%d").date()
        if isinstance(updated_date, str):
            updated_date = datetime.strptime(updated_date, "%Y-%m-%d").date()

        return await self.material_service.get_materials(
            created_date=created_date,
            updated_date=updated_date,
            material_type=material_type,
            material_group=material_group,
            material_code=material_code,
            limit=limit,
        )

    # Validate
    async def validate(
        self, materials: List[SchemaSAPMaterialResponse]
    ) -> List[SchemaMaterialStagingCreate]:
        """Map dữ liệu SAP sang staging schema"""
        return AutoMapper.map_list(materials, SchemaMaterialStagingCreate)

    # Load vào staging
    async def load_to_staging(
        self, data: List[SchemaMaterialStagingCreate], user_id: str
    ) -> str:
        """Insert dữ liệu vào bảng staging"""
        if not data:
            return ""
        db = next(get_db())
        repo = MaterialStagingRepository(db)
        batch_id = f"material_{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}_{uuid.uuid4().hex[:8]}"
        repo.create_material_batch(data, batch_id=batch_id, user_id=user_id)
        db.close()
        return batch_id


class MaterialTransformPipeline(BaseTransformPipeline):
    """Transform Staging → Main with SCD Type 2"""

    def __init__(self):
        super().__init__(TransformPipelineName.MATERIAL.value)

    async def extract_from_staging(self, db_session, limit: int) -> Dict[str, Any]:
        staging_repo = MaterialStagingRepository(db_session)
        staging_materials = staging_repo.get_unprocessed_staging(limit=limit)
        return {"materials": staging_materials}

    async def transform_and_load(
        self,
        db_session,
        staging_data: Dict[str, Any],
        merge_strategy: str,
        user_id: str,
    ) -> None:
        main_repo = MaterialMainRepository(db_session)
        staging_materials = staging_data.get("materials", [])

        processed_codes: List[str] = []

        for stg in staging_materials:
            try:
                existing = main_repo.get_active_material(stg.material_code)

                # Create new
                if not existing:
                    material_main = AutoMapper.map_with_defaults(
                        stg,
                        SchemaMaterialCreate,
                        defaults={"effective_from": date.today()},
                    )
                    main_repo.insert_new_material(material_main, user_id=user_id)
                    self.stats["created"] += 1
                    self.logger.info(f"Created material: {stg.material_code}")

                else:
                    has_changes = (
                        existing.material_short_name != stg.material_short_name
                        or existing.base_unit != stg.base_unit
                        or existing.material_type != stg.material_type
                        or existing.material_group != stg.material_group
                    )

                    if has_changes:
                        # Expire old version
                        main_repo.expire_material(
                            existing,
                            effective_to=date.today() - timedelta(days=1),
                            user_id=user_id,
                        )

                        # Insert new version
                        material_main = AutoMapper.map_with_defaults(
                            stg,
                            SchemaMaterialCreate,
                            defaults={"effective_from": date.today()},
                        )
                        main_repo.insert_new_material(material_main, user_id=user_id)
                        self.stats["updated"] += 1
                        self.logger.info(f"Updated material: {stg.material_code}")
                    else:
                        self.stats["skipped"] += 1

                processed_codes.append(stg.material_code)

            except Exception as e:
                self.logger.error(f"Error processing material {stg.material_code}: {e}")
                self.stats["failed"] += 1

        # Mark processed
        if processed_codes:
            await self.mark_processed(db_session, processed_codes, user_id=user_id)

    async def mark_processed(
        self, db_session, processed_keys: List[Any], user_id: str
    ) -> None:
        staging_repo = MaterialStagingRepository(db_session)
        staging_repo.mark_as_processed(processed_keys, user_id=user_id)
