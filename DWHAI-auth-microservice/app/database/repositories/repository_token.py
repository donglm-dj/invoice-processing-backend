from typing import Optional, Sequence, cast
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update as sql_update, delete as sql_delete
from datetime import datetime
from sqlalchemy.engine import CursorResult

from app.database.repositories.base import BaseRepository
from app.database.models.modelToken import (
    modelRefreshToken,
    modelPasswordResetToken,
    modelEmailVerificationToken
)

class RefreshTokenRepository(BaseRepository[modelRefreshToken]):
    def __init__(self, db: AsyncSession):
        super().__init__(modelRefreshToken, db)
    
    async def get_by_token_hash(self, token_hash: str) -> Optional[modelRefreshToken]:
        """Get refresh token by hash"""
        result = await self.db.execute(
            select(modelRefreshToken).where(modelRefreshToken.token_hash == token_hash)
        )
        return result.scalar_one_or_none()
    
    async def get_active_tokens_by_user(self, user_id: str) -> Sequence[modelRefreshToken]:
        """Get all active refresh tokens for a user"""
        result = await self.db.execute(
            select(modelRefreshToken).where(
                modelRefreshToken.user_id == user_id,
                modelRefreshToken.revoked.is_(False),
                modelRefreshToken.expires_at > datetime.utcnow()
            )
        )
        return result.scalars().all()
    
    async def revoke_token(self, token: modelRefreshToken) -> modelRefreshToken:
        """Revoke a refresh token"""
        token.revoked = True
        token.revoked_at = datetime.utcnow()
        return await self.update(token)
    
    async def revoke_all_user_tokens(self, user_id: str) -> int:
        """Revoke all refresh tokens for a user"""
        result = await self.db.execute(
            sql_update(modelRefreshToken)
            .where(
                modelRefreshToken.user_id == user_id,
                modelRefreshToken.revoked.is_(False),
                modelRefreshToken.expires_at > datetime.utcnow()
            )
            .values(revoked=True, revoked_at=datetime.utcnow())
        )
        await self.db.commit()
        cursor_result = cast(CursorResult, result)
        return cursor_result.rowcount or 0
    
    async def cleanup_expired_tokens(self) -> int:
        """Delete expired tokens"""
        result = await self.db.execute(
            sql_delete(modelRefreshToken).where(
                modelRefreshToken.expires_at < datetime.utcnow()
            )
        )
        await self.db.commit()
        cursor_result = cast(CursorResult, result)
        return cursor_result.rowcount or 0


class PasswordResetTokenRepository(BaseRepository[modelPasswordResetToken]):
    def __init__(self, db: AsyncSession):
        super().__init__(modelPasswordResetToken, db)
    
    async def get_by_token_hash(self, token_hash: str) -> Optional[modelPasswordResetToken]:
        """Get password reset token by hash"""
        result = await self.db.execute(
            select(modelPasswordResetToken).where(
                modelPasswordResetToken.token_hash == token_hash
            )
        )
        return result.scalar_one_or_none()
    
    async def mark_as_used(self, token: modelPasswordResetToken) -> modelPasswordResetToken:
        """Mark token as used"""
        token.used = True
        return await self.update(token)


class EmailVerificationTokenRepository(BaseRepository[modelEmailVerificationToken]):
    def __init__(self, db: AsyncSession):
        super().__init__(modelEmailVerificationToken, db)
    
    async def get_by_token_hash(self, token_hash: str) -> Optional[modelEmailVerificationToken]:
        """Get email verification token by hash"""
        result = await self.db.execute(
            select(modelEmailVerificationToken).where(
                modelEmailVerificationToken.token_hash == token_hash
            )
        )
        return result.scalar_one_or_none()
    
    async def mark_as_verified(self, token: modelEmailVerificationToken) -> modelEmailVerificationToken:
        """Mark token as verified"""
        token.verified = True
        return await self.update(token)