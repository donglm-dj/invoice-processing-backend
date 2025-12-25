from __future__ import annotations

from typing import Optional, Dict, Any, TYPE_CHECKING
from datetime import datetime
from sqlalchemy import String, ForeignKey, BigInteger, func, JSON
from sqlalchemy.dialects.postgresql import INET
from sqlalchemy.orm import Mapped, mapped_column, relationship
import uuid
from app.config import settings


from app.database.models.base import Base

if TYPE_CHECKING:
    from app.database.models.modelUser import modelUser

class modelAuthAuditLog(Base):
    __tablename__ = "auth_audit_logs"
    __table_args__ = {"schema": settings.DATABASE_SCHEMA}

    
    # Primary key
    id: Mapped[int] = mapped_column(
        BigInteger,
        primary_key=True,
        autoincrement=True
    )
    
    # Foreign key (nullable for anonymous actions)
    user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey(f"{settings.DATABASE_SCHEMA}.users.id", ondelete="SET NULL"),
        index=True,
        nullable=True
    )
    
    # Action details
    action: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        index=True
    )
    status: Mapped[Optional[str]] = mapped_column(String(50))
    details: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON)
    
    # Request metadata
    ip_address: Mapped[Optional[str]] = mapped_column(INET)
    user_agent: Mapped[Optional[str]] = mapped_column(String)
    
    # Timestamp
    created_at: Mapped[datetime] = mapped_column(
        server_default=func.now(),
        nullable=False,
        index=True
    )
    
    # Relationships
    user: Mapped[Optional["modelUser"]] = relationship(back_populates="audit_logs")
    
    def __repr__(self) -> str:
        return f"<AuthAuditLog {self.action} at {self.created_at}>"