from __future__ import annotations

from typing import Optional, List, TYPE_CHECKING
from datetime import datetime
from sqlalchemy import String, Boolean, Integer, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
import uuid
from app.config import settings
from app.database.models.base import Base

if TYPE_CHECKING:
    from app.database.models.modelToken import (
        modelRefreshToken,
        modelPasswordResetToken,
        modelEmailVerificationToken,
    )
    from app.database.models.modelAudit import modelAuthAuditLog

class modelUser(Base):
    __tablename__ = "users"
    __table_args__ = {"schema": settings.DATABASE_SCHEMA}
    
    # Primary key
    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True,
        default=uuid.uuid4
    )
    
    # Basic info
    email: Mapped[str] = mapped_column(
        String(255),
        unique=True,
        nullable=False,
        index=True
    )
    username: Mapped[str] = mapped_column(
        String(100),
        unique=True,
        nullable=False,
        index=True
    )
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[Optional[str]] = mapped_column(String(255))
    
    # Status flags
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    
    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        server_default=func.now(),
        nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False
    )
    last_login: Mapped[Optional[datetime]]
    
    # Security
    failed_login_attempts: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[Optional[datetime]]
    
    # Relationships
    refresh_tokens: Mapped[List["modelRefreshToken"]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan"
    )

    password_reset_tokens: Mapped[List["modelPasswordResetToken"]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan"
    )
    email_verification_tokens: Mapped[List["modelEmailVerificationToken"]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan"
    )
    audit_logs: Mapped[List["modelAuthAuditLog"]] = relationship(
        back_populates="user"
    )
    
    def __repr__(self) -> str:
        return f"<User {self.username}>"