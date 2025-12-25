import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List

from app.core.logger import get_logger
from app.database.connection import get_db
from app.database.repositories.repository_vendor import (
    VendorMainRepository,
    VendorStagingRepository,
)
from app.domain.enums import IngestionPipelineName, TransformPipelineName
from app.pipelines.inbound.base_inbound_pipeline import (
    BaseIngestionPipeline,
    BaseTransformPipeline,
)
from app.schemas.main.schema_main_vendor import SchemaVendorCreate
from app.schemas.sap.schema_sap_vendor import SchemaSAPVendorResponse
from app.schemas.staging.schema_staging_vendor import SchemaVendorStagingCreate
from app.services.sap.service_vendor import VendorService
from app.utils.schema_mapper import AutoMapper


class VendorIngestionPipeline(
    BaseIngestionPipeline[SchemaSAPVendorResponse, SchemaVendorStagingCreate, str]
):
    def __init__(self):
        super().__init__(IngestionPipelineName.VENDOR.value)
        self.logger = get_logger("Pipeline.Vendor")
        self.vendor_service = VendorService()

    # Extract
    async def extract(
        self, parameters: Dict[str, Any]
    ) -> List[SchemaSAPVendorResponse]:
        """Lấy dữ liệu vendor từ SAP service"""
        last_change_date = parameters.get("last_change_date")
        limit = parameters.get("batch_size", 1000)

        if isinstance(last_change_date, str):
            last_change_date = datetime.strptime(last_change_date, "%Y-%m-%d").date()

        return await self.vendor_service.get_vendors(
            last_change_date=last_change_date, limit=limit
        )

    # Validate
    async def validate(
        self, vendors: List[SchemaSAPVendorResponse]
    ) -> List[SchemaVendorStagingCreate]:
        """Map dữ liệu SAP sang staging schema"""
        return AutoMapper.map_list(vendors, SchemaVendorStagingCreate)

    # Load vào staging
    async def load_to_staging(
        self, data: List[SchemaVendorStagingCreate], user_id: str
    ) -> str:
        """Insert dữ liệu vào bảng staging"""
        if not data:
            return ""
        db = next(get_db())
        repo = VendorStagingRepository(db)
        batch_id = f"vendor_{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}_{uuid.uuid4().hex[:8]}"
        repo.create_vendor_batch(data, batch_id=batch_id, user_id=user_id)
        db.close()
        return batch_id


class VendorTransformPipeline(BaseTransformPipeline):
    """Transform Staging → Main with SCD Type 2"""

    def __init__(self):
        super().__init__(TransformPipelineName.VENDOR.value)

    async def extract_from_staging(self, db_session, limit: int) -> Dict[str, Any]:
        staging_repo = VendorStagingRepository(db_session)
        staging_vendors = staging_repo.get_unprocessed_staging(limit=limit)
        return {"vendors": staging_vendors}

    async def transform_and_load(
        self,
        db_session,
        staging_data: Dict[str, Any],
        merge_strategy: str,
        user_id: str,
    ) -> None:
        main_repo = VendorMainRepository(db_session)
        staging_vendors = staging_data.get("vendors", [])

        processed_codes: List[str] = []

        for stg in staging_vendors:
            try:
                existing = main_repo.get_active_vendor(stg.vendor_code)

                # Create new
                if not existing:
                    vendor_main = AutoMapper.map_with_defaults(
                        stg,
                        SchemaVendorCreate,
                        defaults={"effective_from": date.today()},
                    )
                    main_repo.insert_new_vendor(vendor_main, user_id=user_id)
                    self.stats["created"] += 1
                    self.logger.info(f"Created vendor: {stg.vendor_code}")

                else:
                    has_changes = (
                        existing.vendor_short_name != stg.vendor_short_name
                        or existing.vendor_full_name != stg.vendor_full_name
                        or existing.vendor_address != stg.vendor_address
                        or existing.vendor_tax_code != stg.vendor_tax_code
                    )

                    if has_changes:
                        # Expire old version
                        main_repo.expire_vendor(
                            existing,
                            effective_to=date.today() - timedelta(days=1),
                            user_id=user_id,
                        )

                        # Insert new version
                        vendor_main = AutoMapper.map_with_defaults(
                            stg,
                            SchemaVendorCreate,
                            defaults={"effective_from": date.today()},
                        )
                        main_repo.insert_new_vendor(vendor_main, user_id=user_id)
                        self.stats["updated"] += 1
                        self.logger.info(f"Updated vendor: {stg.vendor_code}")
                    else:
                        self.stats["skipped"] += 1

                processed_codes.append(stg.vendor_code)

            except Exception as e:
                self.logger.error(f"Error processing vendor {stg.vendor_code}: {e}")
                self.stats["failed"] += 1

        # Mark processed
        if processed_codes:
            await self.mark_processed(db_session, processed_codes, user_id=user_id)

    async def mark_processed(
        self, db_session, processed_keys: List[Any], user_id: str
    ) -> None:
        staging_repo = VendorStagingRepository(db_session)
        staging_repo.mark_as_processed(processed_keys, user_id=user_id)
