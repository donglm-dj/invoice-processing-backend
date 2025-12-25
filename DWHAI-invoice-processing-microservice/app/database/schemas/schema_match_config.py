# app/database/schemas/schema_match_config.py
"""
Match Audit Log and Config Schemas
"""

from datetime import datetime
from typing import Optional
from uuid import UUID

from app.database.schemas.base import BaseSchema


class MatchConfigBase(BaseSchema):
    config_key: str
    config_value: str
    config_description: Optional[str] = None
    config_type: str = "string"


class MatchConfigCreate(MatchConfigBase):
    pass


class MatchConfigUpdate(BaseSchema):
    config_value: Optional[str] = None
    config_description: Optional[str] = None
    config_type: Optional[str] = None


class MatchConfig(MatchConfigBase):
    config_id: UUID
    is_active: bool = True
    created_at: datetime
    updated_at: datetime
    created_by: str
    updated_by: str