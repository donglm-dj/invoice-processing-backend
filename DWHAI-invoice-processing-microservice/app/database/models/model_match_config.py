# app/database/models/model_match_config.py
from __future__ import annotations

import uuid

from sqlalchemy import (
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.config.settings import settings
from app.database.models.base import BaseAuditORM


class ModelMatchConfig(BaseAuditORM):
    """System-wide matching configuration"""

    __tablename__: str = "match_config"
    __table_args__ = ({"schema": settings.database_schema},)

    config_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    config_key: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    config_value: Mapped[str] = mapped_column(Text, nullable=False)
    config_description: Mapped[str | None] = mapped_column(Text)
    config_type: Mapped[str] = mapped_column(String(20), default="string")

    def __repr__(self):
        return f"<MatchConfig(config_key='{self.config_key}', config_value='{self.config_value}')>"
