# app/services/sap/gr_service.py
from datetime import date
from typing import Any, Dict, List, Optional, Tuple

import httpx

from app.schemas.sap.schema_sap_gr import (
    SchemaSAPGRHeaderResponse,
    SchemaSAPGRItemResponse,
)
from app.services.sap.service_base import BaseSAPService


class GRService(BaseSAPService):
    def __init__(self):
        super().__init__()
        self.endpoint = (
            "/sap/opu/odata/sap/API_MATERIAL_DOCUMENT_SRV/A_MaterialDocumentHeader"
        )

    def _get_datetime_fields(self) -> Dict[str, str]:
        """Define datetime fields cho GR entities"""
        return {
            # Header datetime fields
            "DocumentDate": "date",
            "PostingDate": "date",
            "CreationDate": "date",
            "CreationTime": "time",
            # Item datetime fields có thể có
        }

    def _build_gr_filters(
        self,
        supplier: Optional[str] = None,
        plant: Optional[str] = None,
        material: Optional[str] = None,
    ) -> List[str]:
        """Build PO-specific filters"""
        # Build filters
        filters = []
        if plant:
            filters.append(f"to_MaterialDocumentItem/any(i:i/Plant eq '{plant}')")
        if material:
            filters.append(f"to_MaterialDocumentItem/any(i:i/Material eq '{material}')")
        if supplier:
            filters.append(f"to_MaterialDocumentItem/any(i:i/Supplier eq '{supplier}')")

        return filters

    def _extract_items_from_headers(
        self, gr_headers_raw: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """Extract tất cả items từ expanded headers"""
        all_items = []
        for gr in gr_headers_raw:
            items_data = gr.get("to_MaterialDocumentItem", {}).get("results", [])
            all_items.extend(items_data)
        return all_items

    async def get_goods_receipts(
        self,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        plant: Optional[str] = None,
        material: Optional[str] = None,
        supplier: Optional[str] = None,
        limit: int = 1000,
        sap_client: str = "120",
    ) -> Tuple[List[SchemaSAPGRHeaderResponse], List[SchemaSAPGRItemResponse]]:
        """
        Fetch Goods Receipts (Headers + Items) from SAP API in one call.
        Returns tuple of (headers, items)
        """
        # Build all filters
        filters = []
        filters.extend(self._build_date_filters(start_date, end_date))
        filters.extend(self._build_gr_filters(supplier, plant, material))

        # Build parameters
        params = self._build_basic_params(
            limit=limit,
            sap_client=sap_client,
            select_fields="",
            expand_fields="to_MaterialDocumentItem",
        )

        if filters:
            params["$filter"] = " and ".join(filters)

        try:
            self.logger.info(f"Fetching GRs with params: {params}")

            # Fetch raw data
            gr_headers_raw = await self._fetch_odata_results(self.endpoint, params)

            # Parse headers
            gr_headers = self._parse_records(
                gr_headers_raw, SchemaSAPGRHeaderResponse, "GR header"
            )

            # Extract and parse items
            items_raw = self._extract_items_from_headers(gr_headers_raw)
            gr_items = self._parse_records(
                items_raw, SchemaSAPGRItemResponse, "GR item"
            )

            self.logger.info(
                f"Successfully fetched {len(gr_headers)} GR Headers and {len(gr_items)} GR Items"
            )

            return gr_headers, gr_items

        except Exception as e:
            self.logger.error(f"Error fetching Goods Receipts from SAP: {str(e)}")
            raise

    async def get_goods_receipt_by_number(
        self, mblnr: str, mjahr: str
    ) -> Tuple[Optional[SchemaSAPGRHeaderResponse], List[SchemaSAPGRItemResponse]]:
        """
        Get specific GR header + items by (MaterialDocument, Year)
        """
        endpoint = (
            f"/sap/opu/odata/sap/API_GOODSRECEIPT_SRV/A_MaterialDocument"
            f"(MaterialDocument='{mblnr}',MaterialDocumentYear='{mjahr}')"
        )

        params = {
            "$format": "json",
            "$select": self._get_header_select_fields(),
            "$expand": f"to_MaterialDocumentItem($select={self._get_item_select_fields()})",
        }

        try:
            response = await self.sap_client.get(endpoint, params)
            header_data = response.get("d", {})

            header = None
            items: List[SchemaSAPGRItemResponse] = []
            if header_data:
                header = SchemaSAPGRHeaderResponse(**header_data)
                items_data = header_data.get("to_MaterialDocumentItem", {}).get(
                    "results", []
                )
                items = [SchemaSAPGRItemResponse(**i) for i in items_data]

            return header, items

        except httpx.HTTPStatusError as e:
            if e.response.status_code == 404:
                return None, []
            raise
        except Exception as e:
            self.logger.error(f"Error fetching GR {mblnr}/{mjahr}: {str(e)}")
            raise

    async def get_goods_receipts_by_supplier(
        self,
        supplier: str,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        limit: int = 1000,
    ) -> Tuple[List[SchemaSAPGRHeaderResponse], List[SchemaSAPGRItemResponse]]:
        """Get GRs for specific supplier"""
        return await self.get_goods_receipts(
            start_date=start_date, end_date=end_date, supplier=supplier, limit=limit
        )

    async def get_goods_receipts_by_plant(
        self,
        plant: str,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        limit: int = 1000,
    ) -> Tuple[List[SchemaSAPGRHeaderResponse], List[SchemaSAPGRItemResponse]]:
        """Get GRs for specific plant"""
        return await self.get_goods_receipts(
            start_date=start_date, end_date=end_date, plant=plant, limit=limit
        )

    async def get_gr_statistics(
        self,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
    ) -> Dict[str, Any]:
        """Get GR statistics (count, total qty, etc.)"""
        try:
            headers, items = await self.get_goods_receipts(
                start_date=start_date, end_date=end_date
            )

            stats = {
                "total_grs": len(headers),
                "total_items": len(items),
                "total_qty": sum(item.quantity or 0 for item in items),
                "plants": list(set(item.plant for item in items if item.plant)),
                "materials": list(
                    set(item.material_number for item in items if item.material_number)
                ),
                "suppliers": list(
                    set(item.vendor_code for item in items if item.vendor_code)
                ),
            }

            return stats

        except Exception as e:
            self.logger.error(f"Error getting GR statistics: {str(e)}")
            raise

    def _get_header_select_fields(self) -> str:
        """Get select fields for GR Header"""
        fields = [
            "MaterialDocument",
            "MaterialDocumentYear",
            "DocumentDate",
            "PostingDate",
            "EnteredByUser",
            "CreationDate",
            "CreationTime",
            "HeaderText",
            "ReferenceDocument",
        ]
        return ",".join(fields)

    def _get_item_select_fields(self) -> str:
        """Get select fields for GR Items"""
        fields = [
            "MaterialDocument",
            "MaterialDocumentYear",
            "MaterialDocumentItem",
            "Material",
            "Plant",
            "StorageLocation",
            "Batch",
            "MovementType",
            "EntryQuantity",
            "EntryUnit",
            "AmountInLocalCurrency",
            "PurchaseOrder",
            "PurchaseOrderItem",
            "Supplier",
            "OrderNumber",
            "DebitCreditIndicator",
        ]
        return ",".join(fields)
