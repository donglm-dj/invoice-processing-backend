# app/services/sap/po_service.py
from datetime import date
from typing import Any, Dict, List, Optional, Tuple

import httpx

from app.schemas.sap.schema_sap_po import (
    SchemaSAPPOHeaderResponse,
    SchemaSAPPOItemResponse,
)
from app.services.sap.service_base import BaseSAPService


class POService(BaseSAPService):
    def __init__(self):
        super().__init__()
        self.endpoint = (
            "/sap/opu/odata/sap/API_PURCHASEORDER_PROCESS_SRV/A_PurchaseOrder"
        )

    def _get_datetime_fields(self) -> Dict[str, str]:
        """Define datetime fields cho PO entities"""
        return {
            # Header datetime fields
            "CreationDate": "date",
            "PurchaseOrderDate": "date",
            "LastChangeDateTime": "datetime",
            # Item datetime fields có thể có
            "DeliveryDate": "date",
            "ScheduleLineDate": "date",
        }

    def _build_po_filters(
        self,
        company_code: Optional[str] = None,
        purchasing_org: Optional[str] = None,
        supplier: Optional[str] = None,
        plant: Optional[str] = None,
        material: Optional[str] = None,
    ) -> List[str]:
        """Build PO-specific filters"""
        filters = []
        if company_code:
            filters.append(f"CompanyCode eq '{company_code}'")
        if purchasing_org:
            filters.append(f"PurchasingOrganization eq '{purchasing_org}'")
        if supplier:
            filters.append(f"Supplier eq '{supplier}'")
        if plant:
            filters.append(f"to_PurchaseOrderItem/any(i:i/Plant eq '{plant}')")
        if material:
            filters.append(f"to_PurchaseOrderItem/any(i:i/Material eq '{material}')")
        return filters

    def _extract_items_from_headers(
        self, po_headers_raw: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """Extract tất cả items từ expanded headers"""
        all_items = []
        for po in po_headers_raw:
            items_data = po.get("to_PurchaseOrderItem", {}).get("results", [])
            all_items.extend(items_data)
        return all_items

    async def get_purchase_orders(
        self,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        company_code: Optional[str] = None,
        purchasing_org: Optional[str] = None,
        supplier: Optional[str] = None,
        plant: Optional[str] = None,
        material: Optional[str] = None,
        limit: int = 1000,
        sap_client: str = "120",
    ) -> Tuple[List[SchemaSAPPOHeaderResponse], List[SchemaSAPPOItemResponse]]:
        """
        Fetch Purchase Orders (Headers + Items) from SAP API in one call.
        Returns tuple of (headers, items)
        """

        # Build all filters
        filters = []
        filters.extend(self._build_date_filters(start_date, end_date))
        filters.extend(
            self._build_po_filters(
                company_code, purchasing_org, supplier, plant, material
            )
        )

        # Build parameters
        params = self._build_basic_params(
            limit=limit,
            sap_client=sap_client,
            select_fields="",
            expand_fields="to_PurchaseOrderItem",
        )

        if filters:
            params["$filter"] = " and ".join(filters)

        try:
            self.logger.info(f"Fetching Purchase Orders with params: {params}")

            # Fetch raw data
            po_headers_raw = await self._fetch_odata_results(self.endpoint, params)

            # Parse headers
            po_headers = self._parse_records(
                po_headers_raw, SchemaSAPPOHeaderResponse, "PO header"
            )

            # Extract and parse items
            items_raw = self._extract_items_from_headers(po_headers_raw)
            po_items = self._parse_records(
                items_raw, SchemaSAPPOItemResponse, "PO item"
            )

            self.logger.info(
                f"Successfully fetched {len(po_headers)} PO Headers and {len(po_items)} PO Items"
            )

            return po_headers, po_items

        except Exception as e:
            self.logger.error(f"Error fetching Purchase Orders from SAP: {str(e)}")
            raise

    async def get_purchase_order_by_number(
        self, po_number: str
    ) -> Tuple[Optional[SchemaSAPPOHeaderResponse], List[SchemaSAPPOItemResponse]]:
        """
        Get specific PO header + items by PO number
        """
        endpoint = f"/sap/opu/odata/sap/API_PURCHASEORDER_PROCESS_SRV/A_PurchaseOrder('{po_number}')"

        params = {
            "$format": "json",
            "$select": self._get_header_select_fields(),
            "$expand": f"to_PurchaseOrderItem($select={self._get_item_select_fields()})",
        }

        try:
            response = await self.sap_client.get(endpoint, params)
            header_data = response.get("d", {})

            header = None
            items: List[SchemaSAPPOItemResponse] = []
            if header_data:
                header = SchemaSAPPOHeaderResponse(**header_data)
                items_data = header_data.get("to_PurchaseOrderItem", {}).get(
                    "results", []
                )
                items = [SchemaSAPPOItemResponse(**i) for i in items_data]

            return header, items

        except httpx.HTTPStatusError as e:
            if e.response.status_code == 404:
                return None, []
            raise
        except Exception as e:
            self.logger.error(f"Error fetching PO {po_number}: {str(e)}")
            raise

    async def get_purchase_orders_by_supplier(
        self,
        supplier: str,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        limit: int = 1000,
    ) -> Tuple[List[SchemaSAPPOHeaderResponse], List[SchemaSAPPOItemResponse]]:
        """Get POs for specific supplier"""
        return await self.get_purchase_orders(
            start_date=start_date, end_date=end_date, supplier=supplier, limit=limit
        )

    async def get_purchase_orders_by_plant(
        self,
        plant: str,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        limit: int = 1000,
    ) -> Tuple[List[SchemaSAPPOHeaderResponse], List[SchemaSAPPOItemResponse]]:
        """Get POs for specific plant"""
        return await self.get_purchase_orders(
            start_date=start_date, end_date=end_date, plant=plant, limit=limit
        )

    async def get_po_statistics(
        self,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        company_code: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Get PO statistics (count, total value, etc.)"""
        try:
            headers, items = await self.get_purchase_orders(
                start_date=start_date, end_date=end_date, company_code=company_code
            )

            stats = {
                "total_pos": len(headers),
                "total_items": len(items),
                "total_value": sum(item.net_value or 0 for item in items),
                "currencies": list(
                    set(
                        header.currency_code
                        for header in headers
                        if header.currency_code
                    )
                ),
                "suppliers": list(
                    set(header.vendor_code for header in headers if header.vendor_code)
                ),
                "plants": list(set(item.plant for item in items if item.plant)),
                "companies": list(
                    set(
                        header.company_code for header in headers if header.company_code
                    )
                ),
            }

            return stats

        except Exception as e:
            self.logger.error(f"Error getting PO statistics: {str(e)}")
            raise

    def _get_header_select_fields(self) -> str:
        """Get select fields for PO Header"""
        fields = [
            "PurchasingDocument",
            "CompanyCode",
            "PurchasingDocumentCategory",
            "PurchasingDocumentType",
            "ControlIndicator",
            "DeletionIndicator",
            "CreationDate",
            "CreatedByUser",
            "Supplier",
            "PaymentTerms",
            "PurchasingOrganization",
            "PurchasingGroup",
            "DocumentCurrency",
            "PurchasingDocumentDate",
            "YourReference",
            "OurReference",
            "CollectiveNumber",
            "SupplyingPlant",
        ]
        return ",".join(fields)

    def _get_item_select_fields(self) -> str:
        """Get select fields for PO Items"""
        fields = [
            "PurchasingDocument",
            "PurchasingDocumentItem",
            "DeletionIndicator",
            "ShortText",
            "Material",
            "Plant",
            "StorageLocation",
            "MaterialGroup",
            "InfoRecord",
            "SupplierMaterialNumber",
            "OrderQuantity",
            "OrderUnit",
            "PriceUnit",
            "NetPrice",
            "PriceUnitQty",
            "NetOrderValue",
            "GrossOrderValue",
            "TaxCode",
            "OverdeliveryTolerance",
            "UnlimitedOverdelivery",
            "UnderdeliveryTolerance",
            "DeliveryCompleted",
            "FinalInvoice",
            "ItemCategory",
            "AccountAssignmentCategory",
            "PartialInvoiceFlag",
            "GoodsReceiptIndicator",
            "GRNonValuated",
            "InvoiceReceiptIndicator",
            "GRBasedInvoiceVerification",
            "PurchaseRequisition",
            "PurchaseRequisitionItem",
        ]
        return ",".join(fields)
