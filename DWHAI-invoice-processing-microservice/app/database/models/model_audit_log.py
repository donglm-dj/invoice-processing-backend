from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    DateTime,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.config.settings import settings
from app.database.models.base import BaseORM


class ModelAuditLog(BaseORM):
    """General audit log database model"""

    __tablename__ = "audit_logs"
    __table_args__ = ({"schema": settings.database_schema},)

    event_type: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    entity_type: Mapped[str | None] = mapped_column(String(50), index=True)
    entity_id: Mapped[str | None] = mapped_column(String(100), index=True)
    user_id: Mapped[str | None] = mapped_column(String(100), index=True)
    session_id: Mapped[str | None] = mapped_column(String(100), index=True)
    description: Mapped[str | None] = mapped_column(Text)
    details: Mapped[str | None] = mapped_column(Text)  # JSON string for compatibility
    timestamp: Mapped[datetime] = mapped_column(
        (DateTime(timezone=True)), nullable=False, index=True
    )
    ip_address: Mapped[str | None] = mapped_column(String(45))  # Supports IPv6
    user_agent: Mapped[str | None] = mapped_column(Text)

    def __repr__(self):
        return (
            f"<AuditLog(event_type='{self.event_type}', timestamp='{self.timestamp}')>"
        )
