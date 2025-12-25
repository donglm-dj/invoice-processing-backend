# app/services/sap/vendor_service.py
from datetime import date
from typing import Dict, List, Optional

from app.schemas.sap.schema_sap_vendor import SchemaSAPVendorResponse
from app.services.sap.service_base import BaseSAPService


class VendorService(BaseSAPService):
    def __init__(self):
        super().__init__()
        self.endpoint = "/sap/opu/odata/sap/API_BUSINESS_PARTNER/A_Supplier"

    def _get_datetime_fields(self) -> Dict[str, str]:
        """Define datetime fields cho Vendor entities"""
        return {
            "CreationDate": "date",
            "LastChangeDate": "date",
        }

    def _build_vendor_filters(
        self,
        supplier_name: Optional[str] = None,
        vat_registration: Optional[str] = None,
    ) -> List[str]:
        """Build vendor-specific filters"""
        filters = []
        if supplier_name:
            filters.append(f"substringof('{supplier_name}', SupplierName)")
        if vat_registration:
            filters.append(f"VATRegistration eq '{vat_registration}'")
        return filters

    async def get_vendors(
        self,
        last_change_date: Optional[date] = None,
        supplier_name: Optional[str] = None,
        vat_registration: Optional[str] = None,
        limit: int = 1000,
        sap_client: str = "120",
    ) -> List[SchemaSAPVendorResponse]:
        """
        Fetch Vendor Master Data from SAP API
        """
        # Build all filters
        filters = []
        if last_change_date:
            filters.extend(
                self._build_date_filters(
                    start_date=last_change_date,
                    end_date=None,
                    date_field="LastChangeDate",
                )
            )
        filters.extend(
            self._build_vendor_filters(
                supplier_name=supplier_name,
                vat_registration=vat_registration,
            )
        )

        # Build parameters
        params = self._build_basic_params(
            limit=limit,
            sap_client=sap_client,
            select_fields="",
            expand_fields=None,
        )

        if filters:
            params["$filter"] = " and ".join(filters)

        try:
            self.logger.info(f"Fetching Vendors with params: {params}")

            # Fetch raw data
            vendors_raw = await self._fetch_odata_results(self.endpoint, params)

            # Parse vendors
            vendors = self._parse_records(
                vendors_raw, SchemaSAPVendorResponse, "vendor"
            )

            self.logger.info(f"Successfully fetched {len(vendors)} vendors")
            return vendors

        except Exception as e:
            self.logger.error(f"Error fetching Vendors from SAP: {str(e)}")
            raise

    async def get_vendor_by_code(
        self, vendor_code: str
    ) -> Optional[SchemaSAPVendorResponse]:
        """
        Get specific vendor by vendor code
        """
        endpoint = f"{self.endpoint}('{vendor_code}')"

        params = {
            "$format": "json",
            "$select": self._get_vendor_select_fields(),
        }

        try:
            response = await self.sap_client.get(endpoint, params)
            vendor_data = response.get("d", {})

            if vendor_data:
                # Preprocess datetime fields
                processed_data = self._preprocess_sap_data([vendor_data])
                return SchemaSAPVendorResponse(**processed_data[0])

            return None

        except Exception as e:
            self.logger.error(f"Error fetching vendor {vendor_code}: {str(e)}")
            raise

    def _get_vendor_select_fields(self) -> str:
        """Get select fields for Vendor"""
        fields = [
            "Supplier",
            "SupplierName",
            "SupplierFullName",
            "VATRegistration",
            "CreationDate",
            "LastChangeDate",
        ]
        return ",".join(fields)
