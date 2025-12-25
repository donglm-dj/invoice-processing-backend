# app/pipelines/inbound/po_pipeline.py

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Tuple

from app.database.connection import get_db
from app.database.models.main.fact_purchase_order import (
    ModelPurchaseOrderItem,
)
from app.database.repositories.repository_purchase_order import (
    POMainRepository,
    POStagingRepository,
)
from app.domain.enums import IngestionPipelineName, TransformPipelineName
from app.pipelines.inbound.base_inbound_pipeline import (
    BaseIngestionPipeline,
    BaseTransformPipeline,
)
from app.schemas.main.schema_main_po import (
    SchemaPurchaseOrderHeaderCreate,
    SchemaPurchaseOrderItemCreate,
)
from app.schemas.sap.schema_sap_po import (
    SchemaSAPPOHeaderResponse,
    SchemaSAPPOItemResponse,
)
from app.schemas.staging.schema_staging_po import (
    SchemaPOHeaderStagingCreate,
    SchemaPOItemStagingCreate,
)
from app.services.sap.service_purchase_order import POService
from app.utils.schema_mapper import AutoMapper


# =====================================================
# Pipeline 1: Extract từ SAP -> Validate -> Load vào STAGING
# =====================================================
class POIngestionPipeline(BaseIngestionPipeline):
    """
    - extract(): gọi SAP API lấy cả Header & Item (get_complete_purchase_orders)
    - validate(): map SAP model -> Staging schema (POHeaderStagingCreate, POItemStagingCreate)
    - load_to_staging(): bulk insert vào 2 bảng staging qua POStagingRepository
    """

    def __init__(self) -> None:
        super().__init__(IngestionPipelineName.PURCHASE_ORDER.value)
        self.po_service = POService()

    async def extract(self, parameters: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Trả về 1 phần tử duy nhất chứa headers & items để các bước sau dùng tiếp.
        BaseInboundPipeline sẽ đếm 1 record cho lượt này (OK).
        """
        start_date = parameters.get("start_date")
        end_date = parameters.get("end_date")
        company_code = parameters.get("company_code")
        purchasing_org = parameters.get("purchasing_org")
        supplier = parameters.get("supplier")
        limit = parameters.get("batch_size", 1000)

        # Chuẩn hoá date input khi cấu hình truyền dạng string
        if isinstance(start_date, str):
            start_date = datetime.strptime(start_date, "%Y-%m-%d").date()
        if isinstance(end_date, str):
            end_date = datetime.strptime(end_date, "%Y-%m-%d").date()

        # Lấy dữ liệu từ SAP
        result: Tuple[List[SchemaSAPPOHeaderResponse], List[SchemaSAPPOItemResponse]]
        result = await self.po_service.get_purchase_orders(
            start_date=start_date,
            end_date=end_date,
            company_code=company_code,
            purchasing_org=purchasing_org,
            supplier=supplier,
            limit=limit,
        )
        headers, items = result

        # Gói vào 1 record cho pipeline
        return [{"headers": headers, "items": items}]

    async def validate(self, data: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        Map từ SAP response -> Staging schema. Giữ cấu trúc 1 phần tử gồm 2 list:
        { "headers": List[POHeaderStagingCreate], "items": List[POItemStagingCreate] }
        """
        if not data:
            return []

        record = data[0]
        sap_headers: List[SchemaSAPPOHeaderResponse] = record.get("headers", [])
        sap_items: List[SchemaSAPPOItemResponse] = record.get("items", [])

        header_payload: List[SchemaPOHeaderStagingCreate] = []
        item_payload: List[SchemaPOItemStagingCreate] = []

        header_payload = AutoMapper.map_list(sap_headers, SchemaPOHeaderStagingCreate)
        item_payload = AutoMapper.map_list(sap_items, SchemaPOItemStagingCreate)

        return [{"headers": header_payload, "items": item_payload}]

    async def load_to_staging(self, data: List[Dict[str, Any]], user_id: str) -> bool:
        """
        Ghi batch vào 2 bảng staging bằng repository:
        - create_po_header_batch
        - create_po_item_batch
        """
        if not data:
            self.logger.info("No data to load to staging.")
            return True

        db = next(get_db())
        try:
            payload = data[0]
            headers: List[SchemaPOHeaderStagingCreate] = payload.get("headers", [])
            items: List[SchemaPOItemStagingCreate] = payload.get("items", [])

            if not headers and not items:
                self.logger.info("Validated data is empty.")
                return True

            repo = POStagingRepository(db)
            batch_id = f"po_{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}_{uuid.uuid4().hex[:8]}"

            # Set batch_id & source_system cho từng record (nếu cần)
            headers = [
                SchemaPOHeaderStagingCreate(
                    **{**h.model_dump(), "batch_id": batch_id, "source_system": "SAP"}
                )
                for h in headers
            ]
            items = [
                SchemaPOItemStagingCreate(
                    **{**i.model_dump(), "batch_id": batch_id, "source_system": "SAP"}
                )
                for i in items
            ]

            if headers:
                repo.create_po_header_batch(headers, batch_id=batch_id, user_id=user_id)
            if items:
                repo.create_po_item_batch(items, batch_id=batch_id, user_id=user_id)

            self.logger.info(
                f"Loaded to staging: headers={len(headers)}, items={len(items)}, batch_id={batch_id}"
            )
            return True
        except Exception as e:
            self.logger.error(f"Error loading PO data to staging: {str(e)}")
            return False
        finally:
            db.close()


# =====================================================
# Pipeline 2: Transform từ STAGING sang MAIN
# =====================================================
# """
# - Lấy các header chưa xử lý + toàn bộ items tương ứng từ staging (get_unprocessed_staging_data)
# - Map sang schema main (PurchaseOrderHeaderCreate, PurchaseOrderItemCreate)
# - Ghi vào main bằng POMainRepository.create_po_with_items
# - Đánh dấu staging là processed (mark_staging_as_processed)
# """
class POTransformPipeline(BaseTransformPipeline):
    """Transform Staging -> Main with create/update support"""

    def __init__(self) -> None:
        super().__init__(TransformPipelineName.PURCHASE_ORDER.value)

    async def extract_from_staging(self, db_session, limit: int) -> Dict[str, Any]:
        staging_repo = POStagingRepository(db_session)
        staging_bundle = staging_repo.get_unprocessed_staging_data(limit=limit)
        return staging_bundle

    async def transform_and_load(
        self,
        db_session,
        staging_data: Dict[str, Any],
        merge_strategy: str,
        user_id: str,
    ) -> None:
        main_repo = POMainRepository(db_session)

        headers = staging_data.get("headers", [])
        items = staging_data.get("items", [])

        # ===== Group headers by po_number and get latest =====
        headers_by_po: Dict[str, List] = {}
        for h in headers:
            headers_by_po.setdefault(h.po_number, []).append(h)

        # Get latest header for each PO (based on staging timestamp)
        latest_headers = []
        for po_number, po_headers in headers_by_po.items():
            # Sort by timestamp descending (newest first)
            sorted_headers = sorted(
                po_headers,
                key=lambda x: getattr(x, "created_at", datetime.min.date()),
                reverse=True,
            )
            latest_headers.append(sorted_headers[0])
        # ===========================================================

        # Index items by PO
        items_by_po: Dict[str, List] = {}
        for it in items:
            items_by_po.setdefault(it.po_number, []).append(it)

        # Get existing POs
        po_numbers = [h.po_number for h in latest_headers]
        existing_pos = main_repo.get_existing_po_numbers(po_numbers)
        existing_po_set = set(existing_pos)

        processed_po_numbers: List[str] = []

        for h in latest_headers:
            try:
                po_exists = h.po_number in existing_po_set

                # Apply merge strategy
                if po_exists and merge_strategy == "skip_existing":
                    self.logger.info(f"Skipping existing PO: {h.po_number}")
                    self.stats["skipped"] += 1
                    processed_po_numbers.append(h.po_number)
                    continue

                if po_exists and merge_strategy == "merge_latest":
                    if not self._should_update_po(main_repo, h):
                        self.logger.info(
                            f"Skipping PO {h.po_number} - staging data not newer"
                        )
                        self.stats["skipped"] += 1
                        processed_po_numbers.append(h.po_number)
                        continue

                # Prepare data
                header_main = SchemaPurchaseOrderHeaderCreate.model_validate(
                    h, from_attributes=True
                )
                related_items = items_by_po.get(h.po_number, [])
                related_items_schema = [
                    SchemaPOItemStagingCreate.model_validate(it, from_attributes=True)
                    for it in related_items
                ]
                items_main = AutoMapper.map_list(
                    related_items_schema, SchemaPurchaseOrderItemCreate
                )

                # Create or Update
                if po_exists:
                    self._update_po_with_items(
                        main_repo, header_main, items_main, user_id=user_id
                    )
                    self.stats["updated"] += 1
                    self.logger.info(f"Updated PO: {h.po_number}")
                else:
                    main_repo.create_po_with_items(
                        header_main, items_main, user_id=user_id
                    )
                    self.stats["created"] += 1
                    self.logger.info(f"Created PO: {h.po_number}")

                processed_po_numbers.append(h.po_number)

            except Exception as ex:
                self.logger.error(f"Error processing PO {h.po_number}: {str(ex)}")
                self.stats["failed"] += 1

        if processed_po_numbers:
            await self.mark_processed(db_session, processed_po_numbers, user_id=user_id)

    async def mark_processed(
        self, db_session, processed_keys: List[Any], user_id: str
    ) -> None:
        staging_repo = POStagingRepository(db_session)

        staging_repo.mark_staging_as_processed(processed_keys, user_id=user_id)

    def _should_update_po(self, main_repo, staging_header) -> bool:
        try:
            main_po = main_repo.get_po_by_number(staging_header.po_number)
            if not main_po:
                return True

            staging_date = (
                getattr(staging_header, "creation_date", None)
                or datetime.now(timezone.utc).date()
            )
            main_date = (
                getattr(main_po, "creation_date", None)
                or datetime.now(timezone.utc).date()
            )

            return staging_date >= main_date
        except Exception as e:
            self.logger.warning(
                f"Error checking update requirement for PO {staging_header.po_number}: {e}"
            )
            return True

    def _update_po_with_items(self, main_repo, header, items, user_id: str) -> None:
        main_repo.delete_po_items(header.po_number)
        main_repo.update_po_header(header, user_id=user_id)

        db_header = main_repo.get_po_by_number(header.po_number)
        if db_header is not None:
            for item in items:
                db_item = ModelPurchaseOrderItem(
                    **item.model_dump(), po_id=db_header.po_id
                )
                main_repo.create_po_item(db_item, user_id=user_id)

            main_repo.recalculate_po_totals(header.po_number)
