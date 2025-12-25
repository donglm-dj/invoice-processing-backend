from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Dict, Optional

from sqlalchemy import (
    DateTime,
    ForeignKey,
    String,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.config.settings import settings
from app.database.models.base import BaseAuditORM


class ModelMatchAuditLog(BaseAuditORM):
    """Audit log for all matching actions"""

    __tablename__: str = "match_audit_log"
    __table_args__ = ({"schema": settings.database_schema},)

    audit_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    session_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{settings.database_schema}.match_sessions.session_id"),
    )
    invoice_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    action_type: Mapped[str] = mapped_column(String(50), nullable=False)
    action_details: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB)
    performed_by: Mapped[str] = mapped_column(String(50), nullable=False)
    performed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=func.current_timestamp()
    )
    source_system: Mapped[str] = mapped_column(String(20), default="matching_service")

    # Relationships
    session = relationship("ModelMatchSession")

    def __repr__(self):
        return f"<MatchAuditLog(audit_id={self.audit_id}, action_type='{self.action_type}', performed_at={self.performed_at})>"
