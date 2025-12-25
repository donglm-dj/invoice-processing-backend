import uuid
from datetime import date, datetime
from typing import Optional

from app.schemas.base import BaseSchema


class SchemaMaterialCreate(BaseSchema):
    material_code: str
    material_short_name: Optional[str] = None
    material_long_name: Optional[str] = None
    material_type: Optional[str] = None
    material_group: Optional[str] = None
    base_unit: Optional[str] = None
    created_date: Optional[date] = None
    updated_date: Optional[date] = None

    effective_from: date
    effective_to: Optional[date] = None

    class Config:
        from_attributes = True


class SchemaMaterialResponse(BaseSchema):
    """Schema for Material response"""

    id: uuid.UUID
    material_code: str
    material_short_name: Optional[str] = None
    material_long_name: Optional[str] = None
    material_type: Optional[str] = None
    material_group: Optional[str] = None
    base_unit: Optional[str] = None
    created_date: Optional[datetime] = None
    updated_date: Optional[datetime] = None
    effective_from: date
    effective_to: Optional[date] = None

    # Audit fields
    batch_id: Optional[str] = None
    source_system: str
    is_active: bool
    created_at: datetime
    updated_at: Optional[datetime] = None
    sync_timestamp: datetime

    class Config:
        from_attributes = True


class SchemaMaterialSummary(BaseSchema):
    """Schema for Material summary (minimal info)"""

    id: uuid.UUID
    material_code: str
    material_short_name: Optional[str] = None
    material_long_name: Optional[str] = None
    material_type: Optional[str] = None
    material_group: Optional[str] = None
    base_unit: Optional[str] = None
    is_active: bool

    class Config:
        from_attributes = True


class SchemaMaterialStatistics(BaseSchema):
    """Schema for Material statistics"""

    total_materials: int
    active_materials: int
    inactive_materials: int
    material_type_distribution: dict[str, int]
    material_group_distribution: dict[str, int]

    class Config:
        from_attributes = True
