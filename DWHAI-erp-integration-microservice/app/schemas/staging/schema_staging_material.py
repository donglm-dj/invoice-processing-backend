from datetime import date
from typing import Optional

from app.schemas.base import BaseSchema


class SchemaMaterialStagingCreate(BaseSchema):
    material_code: str
    material_short_name: Optional[str] = None
    material_long_name: Optional[str] = None
    material_type: Optional[str] = None
    material_group: Optional[str] = None
    base_unit: Optional[str] = None
    created_date: Optional[date] = None
    updated_date: Optional[date] = None

    batch_id: Optional[str] = None
    source_system: str = "SAP"

    class Config:
        from_attributes = True


class SchemaMaterialStagingResponse(SchemaMaterialStagingCreate):
    is_active: str
    created_at: date
    updated_at: date
    sync_timestamp: date
