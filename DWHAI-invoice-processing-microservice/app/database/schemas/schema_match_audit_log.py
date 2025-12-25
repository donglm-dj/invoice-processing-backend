"""
Match Audit Log and Config Schemas
"""

from datetime import datetime
from typing import Any, Dict, Optional
from uuid import UUID

from app.database.schemas.base import BaseSchema


# MatchAuditLog Schemas
class MatchAuditLogBase(BaseSchema):
    session_id: Optional[UUID] = None
    invoice_id: UUID
    action_type: str
    action_details: Optional[Dict[str, Any]] = None
    performed_by: str
    source_system: str = "matching_service"


class MatchAuditLogCreate(MatchAuditLogBase):
    pass


class MatchAuditLog(MatchAuditLogBase):
    audit_id: UUID
    performed_at: datetime
    is_active: bool = True
    created_at: datetime
    updated_at: datetime
    created_by: str
    updated_by: str
