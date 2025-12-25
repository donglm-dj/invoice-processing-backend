from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, String, func, text
from sqlalchemy.dialects.postgresql import UUID as pgUUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

class Base(DeclarativeBase):
    pass


class BaseAuditORM(Base):
    """Audit fields không có Id"""

    __abstract__ = True

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
        comment="Active status: true=Active, false=Inactive",
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=func.now(), onupdate=func.now(), nullable=False
    )
    created_by: Mapped[str] = mapped_column(String(50), default="system")
    updated_by: Mapped[str] = mapped_column(String(50), default="system")

class BaseIdORM(Base):
    """Id cho entity"""

    __abstract__ = True

    id: Mapped[uuid.UUID] = mapped_column(
        pgUUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )


class BaseORM(BaseAuditORM, BaseIdORM):
    """Base model với common fields"""

    __abstract__ = True


class AuditMixin(Base):
    """Mixin cho audit fields"""

    __abstract__ = True

    source_system: Mapped[str] = mapped_column(
        String(10), default="SAP", nullable=False
    )
    batch_id: Mapped[str | None] = mapped_column(String(50), nullable=True)
    sync_timestamp: Mapped[datetime] = mapped_column(DateTime, default=func.now())
