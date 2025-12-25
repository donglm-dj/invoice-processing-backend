# app/pipelines/inbound/gr_pipeline.py

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Tuple

from app.database.connection import get_db
from app.database.models.main.fact_goods_receipt import (
    ModelGoodsReceiptItem,
)
from app.database.repositories.repository_goods_receipt import (
    GRMainRepository,
    GRStagingRepository,
)
from app.domain.enums import IngestionPipelineName, TransformPipelineName
from app.pipelines.inbound.base_inbound_pipeline import (
    BaseIngestionPipeline,
    BaseTransformPipeline,
)
from app.schemas.main.schema_main_gr import (
    SchemaGoodReceiptHeaderCreate,
    SchemaGoodReceiptItemCreate,
)
from app.schemas.sap.schema_sap_gr import (
    SchemaSAPGRHeaderResponse,
    SchemaSAPGRItemResponse,
)
from app.schemas.staging.schema_staging_gr import (
    SchemaGRHeaderStagingCreate,
    SchemaGRItemStagingCreate,
)
from app.services.sap.service_good_receipt import GRService
from app.utils.schema_mapper import AutoMapper


# =====================================================
# Pipeline 1: Extract từ SAP -> Validate -> Load vào STAGING
# =====================================================
class GRIngestionPipeline(BaseIngestionPipeline):
    """
    - extract(): gọi SAP API lấy cả Header & Item (get_goods_receipts)
    - validate(): map SAP model -> Staging schema (GRHeaderStagingCreate, GRItemStagingCreate)
    - load_to_staging(): bulk insert vào 2 bảng staging qua GRStagingRepository
    """

    def __init__(self) -> None:
        super().__init__(IngestionPipelineName.GOODS_RECEIPT.value)
        self.gr_service = GRService()

    async def extract(self, parameters: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Trả về 1 phần tử duy nhất chứa headers & items để các bước sau dùng tiếp.
        BaseInboundPipeline sẽ đếm 1 record cho lượt này (OK).
        """
        start_date = parameters.get("start_date")
        end_date = parameters.get("end_date")
        plant = parameters.get("plant")
        material = parameters.get("material")
        supplier = parameters.get("supplier")
        limit = parameters.get("batch_size", 1000)

        # Chuẩn hoá date input khi cấu hình truyền dạng string
        if isinstance(start_date, str):
            start_date = datetime.strptime(start_date, "%Y-%m-%d").date()
        if isinstance(end_date, str):
            end_date = datetime.strptime(end_date, "%Y-%m-%d").date()

        # Lấy dữ liệu từ SAP
        result: Tuple[List[SchemaSAPGRHeaderResponse], List[SchemaSAPGRItemResponse]]
        result = await self.gr_service.get_goods_receipts(
            start_date=start_date,
            end_date=end_date,
            plant=plant,
            material=material,
            supplier=supplier,
            limit=limit,
        )
        headers, items = result

        # Gói vào 1 record cho pipeline
        return [{"headers": headers, "items": items}]

    async def validate(self, data: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        Map từ SAP response -> Staging schema. Giữ cấu trúc 1 phần tử gồm 2 list:
        { "headers": List[GRHeaderStagingCreate], "items": List[GRItemStagingCreate] }
        """
        if not data:
            return []

        record = data[0]
        sap_headers: List[SchemaSAPGRHeaderResponse] = record.get("headers", [])
        sap_items: List[SchemaSAPGRItemResponse] = record.get("items", [])

        header_payload: List[SchemaGRHeaderStagingCreate] = []
        item_payload: List[SchemaGRItemStagingCreate] = []

        header_payload = AutoMapper.map_list(sap_headers, SchemaGRHeaderStagingCreate)
        item_payload = AutoMapper.map_list(sap_items, SchemaGRItemStagingCreate)

        return [{"headers": header_payload, "items": item_payload}]

    async def load_to_staging(self, data: List[Dict[str, Any]], user_id: str) -> bool:
        """
        Ghi batch vào 2 bảng staging bằng repository:
        - create_gr_header_batch
        - create_gr_item_batch
        """
        if not data:
            self.logger.info("No data to load to staging.")
            return True

        db = next(get_db())
        try:
            payload = data[0]
            headers: List[SchemaGRHeaderStagingCreate] = payload.get("headers", [])
            items: List[SchemaGRItemStagingCreate] = payload.get("items", [])

            if not headers and not items:
                self.logger.info("Validated data is empty.")
                return True

            repo = GRStagingRepository(db)
            batch_id = f"gr_{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}_{uuid.uuid4().hex[:8]}"

            # Set batch_id & source_system cho từng record (nếu cần)
            headers = [
                SchemaGRHeaderStagingCreate(
                    **{**h.model_dump(), "batch_id": batch_id, "source_system": "SAP"}
                )
                for h in headers
            ]
            items = [
                SchemaGRItemStagingCreate(
                    **{**i.model_dump(), "batch_id": batch_id, "source_system": "SAP"}
                )
                for i in items
            ]

            if headers:
                repo.create_gr_header_batch(headers, batch_id=batch_id, user_id=user_id)
            if items:
                repo.create_gr_item_batch(items, batch_id=batch_id, user_id=user_id)

            self.logger.info(
                f"Loaded to staging: headers={len(headers)}, items={len(items)}, batch_id={batch_id}"
            )
            return True
        except Exception as e:
            self.logger.error(f"Error loading GR data to staging: {str(e)}")
            return False
        finally:
            db.close()


# =====================================================
# Pipeline 2: Transform từ STAGING sang MAIN
# =====================================================
class GRTransformPipeline(BaseTransformPipeline):
    """Transform Staging -> Main with create/update support"""

    def __init__(self) -> None:
        super().__init__(TransformPipelineName.GOODS_RECEIPT.value)

    async def extract_from_staging(self, db_session, limit: int) -> Dict[str, Any]:
        staging_repo = GRStagingRepository(db_session)
        staging_bundle = staging_repo.get_unprocessed_staging_data(limit=limit)
        return staging_bundle

    async def transform_and_load(
        self,
        db_session,
        staging_data: Dict[str, Any],
        merge_strategy: str,
        user_id: str,
    ) -> None:
        main_repo = GRMainRepository(db_session)

        headers = staging_data.get("headers", [])
        items = staging_data.get("items", [])

        # ===== Group headers by gr_key and get latest =====
        headers_by_gr: Dict[Tuple[str, int], List] = {}
        for h in headers:
            gr_key = (h.material_document_number, h.fiscal_year)
            headers_by_gr.setdefault(gr_key, []).append(h)

        # Get latest header for each GR (based on staging timestamp)
        latest_headers = []
        for gr_key, gr_headers in headers_by_gr.items():
            # Sort by timestamp descending (newest first)
            sorted_headers = sorted(
                gr_headers,
                key=lambda x: getattr(x, "created_at", datetime.min.date()),
                reverse=True,
            )
            latest_headers.append(sorted_headers[0])
        # ===========================================================

        # Index items by GR
        items_by_gr: Dict[Tuple[str, int], List[SchemaGRItemStagingCreate]] = {}
        for it in items:
            key = (it.material_document_number, it.fiscal_year)
            items_by_gr.setdefault(key, []).append(it)

        # Get existing GRs
        gr_keys = [(h.material_document_number, h.fiscal_year) for h in latest_headers]
        existing_grs = main_repo.get_existing_gr_keys(gr_keys)
        existing_gr_set = set(existing_grs)

        processed_gr_keys: List[Dict[str, Any]] = []

        for h in latest_headers:
            try:
                gr_key = (h.material_document_number, h.fiscal_year)
                gr_exists = gr_key in existing_gr_set

                # Apply merge strategy
                if gr_exists and merge_strategy == "skip_existing":
                    self.logger.info(
                        f"Skipping existing GR: {h.material_document_number}/{h.fiscal_year}"
                    )
                    self.stats["skipped"] += 1
                    processed_gr_keys.append(
                        {
                            "material_document_number": h.material_document_number,
                            "fiscal_year": h.fiscal_year,
                        }
                    )
                    continue

                if gr_exists and merge_strategy == "merge_latest":
                    if not self._should_update_gr(main_repo, h):
                        self.logger.info(
                            f"Skipping GR {h.material_document_number}/{h.fiscal_year} - staging data not newer"
                        )
                        self.stats["skipped"] += 1
                        processed_gr_keys.append(
                            {
                                "material_document_number": h.material_document_number,
                                "fiscal_year": h.fiscal_year,
                            }
                        )
                        continue

                # Prepare data
                header_main = SchemaGoodReceiptHeaderCreate.model_validate(
                    h, from_attributes=True
                )
                related_items = items_by_gr.get(gr_key, [])
                related_items_schema = [
                    SchemaGRItemStagingCreate.model_validate(it, from_attributes=True)
                    for it in related_items
                ]
                items_main = AutoMapper.map_list(
                    related_items_schema, SchemaGoodReceiptItemCreate
                )

                # Create or Update
                if gr_exists:
                    self._update_gr_with_items(
                        main_repo, header_main, items_main, user_id=user_id
                    )
                    self.stats["updated"] += 1
                    self.logger.info(
                        f"Updated GR: {h.material_document_number}/{h.fiscal_year}"
                    )
                else:
                    main_repo.create_gr_with_items(
                        header_main, items_main, user_id=user_id
                    )
                    self.stats["created"] += 1
                    self.logger.info(
                        f"Created GR: {h.material_document_number}/{h.fiscal_year}"
                    )

                processed_gr_keys.append(
                    {
                        "material_document_number": h.material_document_number,
                        "fiscal_year": h.fiscal_year,
                    }
                )

            except Exception as ex:
                self.logger.error(
                    f"Error processing GR {h.material_document_number}/{h.fiscal_year}: {str(ex)}"
                )
                self.stats["failed"] += 1

        # Mark processed - Mark ALL staging records with these GR keys
        if processed_gr_keys:
            await self.mark_processed(db_session, processed_gr_keys, user_id=user_id)

    async def mark_processed(
        self, db_session, processed_keys: List[Any], user_id: str
    ) -> None:
        staging_repo = GRStagingRepository(db_session)

        staging_repo.mark_staging_as_processed(processed_keys, user_id=user_id)

    def _should_update_gr(self, main_repo, staging_header) -> bool:
        try:
            main_gr = main_repo.get_gr_by_number(
                staging_header.material_document_number, staging_header.fiscal_year
            )
            if not main_gr:
                return True

            staging_date = (
                getattr(staging_header, "entry_date", None)
                or datetime.now(timezone.utc).date()
            )
            main_date = (
                getattr(main_gr, "entry_date", None)
                or datetime.now(timezone.utc).date()
            )

            return staging_date >= main_date
        except Exception as e:
            self.logger.warning(
                f"Error checking update requirement for GR {staging_header.material_document_number}/{staging_header.fiscal_year}: {e}"
            )
            return True

    def _update_gr_with_items(self, main_repo, header, items, user_id: str) -> None:
        main_repo.delete_gr_items(header.material_document_number, header.fiscal_year)
        main_repo.update_gr_header(header, user_id=user_id)

        db_header = main_repo.get_gr_by_number(
            header.material_document_number, header.fiscal_year
        )
        if db_header is not None:
            for item in items:
                db_item = ModelGoodsReceiptItem(
                    **item.model_dump(), gr_id=db_header.gr_id
                )
                main_repo.create_gr_item(db_item, user_id=user_id)

            main_repo.recalculate_gr_totals(
                header.material_document_number, header.fiscal_year
            )
