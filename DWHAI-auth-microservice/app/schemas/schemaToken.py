from pydantic import BaseModel
from typing import Optional, Dict, Any
from datetime import datetime
import uuid

class RefreshTokenBase(BaseModel):
    token_hash: str
    expires_at: datetime
    device_info: Optional[Dict[str, Any]] = None
    ip_address: Optional[str] = None


class RefreshTokenCreate(RefreshTokenBase):
    user_id: uuid.UUID


class RefreshTokenResponse(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    expires_at: datetime
    created_at: datetime
    revoked: bool
    device_info: Optional[Dict[str, Any]] = None
    ip_address: Optional[str] = None
    
    class Config:
        from_attributes = True


class PasswordResetTokenCreate(BaseModel):
    user_id: uuid.UUID
    token_hash: str
    expires_at: datetime


class EmailVerificationTokenCreate(BaseModel):
    user_id: uuid.UUID
    token_hash: str
    expires_at: datetime