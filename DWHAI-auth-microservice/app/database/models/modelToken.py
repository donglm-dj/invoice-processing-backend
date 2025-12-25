from __future__ import annotations

from typing import Optional, Dict, Any, TYPE_CHECKING
from datetime import datetime
from sqlalchemy import String, Boolean, ForeignKey, func, JSON
from sqlalchemy.dialects.postgresql import INET
from sqlalchemy.orm import Mapped, mapped_column, relationship
import uuid
from app.config import settings
from app.database.models.base import Base

if TYPE_CHECKING:
    from app.database.models.modelUser import modelUser

class modelRefreshToken(Base):
    __tablename__ = "refresh_tokens"
    __table_args__ = {"schema": settings.DATABASE_SCHEMA}
    
    # Primary key
    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True,
        default=uuid.uuid4
    )
    
    # Foreign key
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(f"{settings.DATABASE_SCHEMA}.users.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    
    # Token data
    token_hash: Mapped[str] = mapped_column(
        String(255),
        unique=True,
        nullable=False,
        index=True
    )
    expires_at: Mapped[datetime] = mapped_column(nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        server_default=func.now(),
        nullable=False
    )
    
    # Revocation
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)
    revoked_at: Mapped[Optional[datetime]]
    
    # Metadata
    device_info: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON)
    ip_address: Mapped[Optional[str]] = mapped_column(INET)
    
    # Relationships
    user: Mapped["modelUser"] = relationship(back_populates="refresh_tokens")
    
    def __repr__(self) -> str:
        return f"<RefreshToken {self.id}>"


class modelPasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"
    __table_args__ = {"schema": settings.DATABASE_SCHEMA}
    
    # Primary key
    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True,
        default=uuid.uuid4
    )
    
    # Foreign key
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(f"{settings.DATABASE_SCHEMA}.users.id", ondelete="CASCADE"),
        nullable=False
    )
    
    # Token data
    token_hash: Mapped[str] = mapped_column(
        String(255),
        unique=True,
        nullable=False,
        index=True
    )
    expires_at: Mapped[datetime] = mapped_column(nullable=False)
    used: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(
        server_default=func.now(),
        nullable=False
    )
    
    # Relationships
    user: Mapped["modelUser"] = relationship(back_populates="password_reset_tokens")
    
    def __repr__(self) -> str:
        return f"<PasswordResetToken {self.id}>"


class modelEmailVerificationToken(Base):
    __tablename__ = "email_verification_tokens"
    __table_args__ = {"schema": settings.DATABASE_SCHEMA}
    
    # Primary key
    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True,
        default=uuid.uuid4
    )
    
    # Foreign key
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(f"{settings.DATABASE_SCHEMA}.users.id", ondelete="CASCADE"),
        nullable=False
    )
    
    # Token data
    token_hash: Mapped[str] = mapped_column(
        String(255),
        unique=True,
        nullable=False,
        index=True
    )
    expires_at: Mapped[datetime] = mapped_column(nullable=False)
    verified: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(
        server_default=func.now(),
        nullable=False
    )
    
    # Relationships
    user: Mapped["modelUser"] = relationship(back_populates="email_verification_tokens")
    
    def __repr__(self) -> str:
        return f"<EmailVerificationToken {self.id}>"