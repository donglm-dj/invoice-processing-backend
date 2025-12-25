# app/services/sap/material_service.py
from datetime import date
from typing import Dict, List, Optional

from app.schemas.sap.schema_sap_material import SchemaSAPMaterialResponse
from app.services.sap.service_base import BaseSAPService


class MaterialService(BaseSAPService):
    def __init__(self):
        super().__init__()
        self.endpoint = "/sap/opu/odata/SAP/ZMAT_ODATA_SRV/MaterialSet"

    def _get_datetime_fields(self) -> Dict[str, str]:
        """Define datetime fields cho Material entities"""
        return {
            "CreatedDate": "date",
            "LastChangeDate": "date",
        }

    def _build_material_filters(
        self,
        material_type: Optional[str] = None,
        material_group: Optional[str] = None,
        material_code: Optional[str] = None,
    ) -> List[str]:
        """Build material-specific filters"""
        filters = []
        if material_type:
            filters.append(f"MaterialType eq '{material_type}'")
        if material_group:
            filters.append(f"MaterialGroup eq '{material_group}'")
        if material_code:
            filters.append(f"Material eq '{material_code}'")
        return filters

    async def get_materials(
        self,
        created_date: Optional[date] = None,
        updated_date: Optional[date] = None,
        material_type: Optional[str] = None,
        material_group: Optional[str] = None,
        material_code: Optional[str] = None,
        limit: int = 1000,
        sap_client: str = "120",
    ) -> List[SchemaSAPMaterialResponse]:
        """
        Fetch Material Master Data from SAP API
        """
        # Build all filters
        filters = []
        
        # Date filters
        if created_date:
            filters.extend(
                self._build_date_filters(
                    start_date=created_date,
                    end_date=None,
                    date_field="CreatedDate",
                )
            )
        if updated_date:
            filters.extend(
                self._build_date_filters(
                    start_date=updated_date,
                    end_date=None,
                    date_field="LastChangeDate",
                )
            )
        
        # Material-specific filters
        filters.extend(
            self._build_material_filters(
                material_type=material_type,
                material_group=material_group,
                material_code=material_code,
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
            self.logger.info(f"Fetching Materials with params: {params}")

            # Fetch raw data
            materials_raw = await self._fetch_odata_results(self.endpoint, params)

            # Parse materials
            materials = self._parse_records(
                materials_raw, SchemaSAPMaterialResponse, "material"
            )

            self.logger.info(f"Successfully fetched {len(materials)} materials")
            return materials

        except Exception as e:
            self.logger.error(f"Error fetching Materials from SAP: {str(e)}")
            raise

    async def get_material_by_code(
        self, material_code: str
    ) -> Optional[SchemaSAPMaterialResponse]:
        """
        Get specific material by material code
        """
        endpoint = f"{self.endpoint}('{material_code}')"

        params = {
            "$format": "json",
            "$select": self._get_material_select_fields(),
        }

        try:
            response = await self.sap_client.get(endpoint, params)
            material_data = response.get("d", {})

            if material_data:
                # Preprocess datetime fields
                processed_data = self._preprocess_sap_data([material_data])
                return SchemaSAPMaterialResponse(**processed_data[0])

            return None

        except Exception as e:
            self.logger.error(f"Error fetching material {material_code}: {str(e)}")
            raise

    async def get_materials_by_type(
        self,
        material_type: str,
        created_date: Optional[date] = None,
        limit: int = 1000,
    ) -> List[SchemaSAPMaterialResponse]:
        """Get materials by specific type"""
        return await self.get_materials(
            created_date=created_date,
            material_type=material_type,
            limit=limit,
        )

    async def get_materials_by_group(
        self,
        material_group: str,
        created_date: Optional[date] = None,
        limit: int = 1000,
    ) -> List[SchemaSAPMaterialResponse]:
        """Get materials by specific group"""
        return await self.get_materials(
            created_date=created_date,
            material_group=material_group,
            limit=limit,
        )    

    def _get_material_select_fields(self) -> str:
        """Get select fields for Material"""
        fields = [
            "Material",
            "MaterialType",
            "MaterialGroup",
            "BaseUnit",
            "CreatedDate",
            "LastChangeDate",
            "ShortText",
            "LongText",
        ]
        return ",".join(fields)