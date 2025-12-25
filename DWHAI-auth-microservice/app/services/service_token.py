from typing import Sequence
from sqlalchemy.ext.asyncio import AsyncSession
from datetime import datetime, timedelta
import uuid
import secrets

from app.core.security import create_token_hash
from app.core.exceptions import AuthException, ResourceNotFoundException
from app.database.repositories.repository_token import (
    RefreshTokenRepository,
    PasswordResetTokenRepository,
    EmailVerificationTokenRepository
)
from app.database.repositories.repository_user import UserRepository
from app.database.models.modelToken import (
    modelRefreshToken,
    modelPasswordResetToken,
    modelEmailVerificationToken
)


class TokenService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.refresh_token_repo = RefreshTokenRepository(db)
        self.password_reset_repo = PasswordResetTokenRepository(db)
        self.email_verification_repo = EmailVerificationTokenRepository(db)
        self.user_repo = UserRepository(db)
    
    async def get_active_refresh_tokens(
        self,
        user_id: uuid.UUID
    ) -> Sequence[modelRefreshToken]:
        """Get all active refresh tokens for a user"""
        return await self.refresh_token_repo.get_active_tokens_by_user(str(user_id))
    
    async def revoke_refresh_token(self, token_hash: str) -> bool:
        """Revoke a specific refresh token"""
        token = await self.refresh_token_repo.get_by_token_hash(token_hash)
        if not token:
            raise ResourceNotFoundException("Token not found")
        
        await self.refresh_token_repo.revoke_token(token)
        return True
    
    async def create_password_reset_token(self, email: str) -> str:
        """Create password reset token"""
        user = await self.user_repo.get_by_email(email)
        if not user:
            raise ResourceNotFoundException("User not found")
        
        # Generate random token
        token = secrets.token_urlsafe(32)
        token_hash = create_token_hash(token)
        
        # Create token record
        reset_token = modelPasswordResetToken(
            id=uuid.uuid4(),
            user_id=user.id,
            token_hash=token_hash,
            expires_at=datetime.utcnow() + timedelta(hours=1),  # 1 hour expiry
            used=False
        )
        
        await self.password_reset_repo.create(reset_token)
        return token
    
    async def verify_password_reset_token(self, token: str) -> modelPasswordResetToken:
        """Verify password reset token"""
        token_hash = create_token_hash(token)
        stored_token = await self.password_reset_repo.get_by_token_hash(token_hash)
        
        if not stored_token:
            raise AuthException("Invalid or expired token")
        
        if stored_token.used:
            raise AuthException("Token already used")
        
        if stored_token.expires_at < datetime.utcnow():
            raise AuthException("Token expired")
        
        return stored_token
    
    async def create_email_verification_token(self, user_id: uuid.UUID) -> str:
        """Create email verification token"""
        user = await self.user_repo.get_by_id(user_id)
        if not user:
            raise ResourceNotFoundException("User not found")
        
        # Generate random token
        token = secrets.token_urlsafe(32)
        token_hash = create_token_hash(token)
        
        # Create token record
        verification_token = modelEmailVerificationToken(
            id=uuid.uuid4(),
            user_id=user.id,
            token_hash=token_hash,
            expires_at=datetime.utcnow() + timedelta(days=7),  # 7 days expiry
            verified=False
        )
        
        await self.email_verification_repo.create(verification_token)
        return token
    
    async def verify_email_token(self, token: str) -> bool:
        """Verify email verification token"""
        token_hash = create_token_hash(token)
        stored_token = await self.email_verification_repo.get_by_token_hash(token_hash)
        
        if not stored_token:
            raise AuthException("Invalid or expired token")
        
        if stored_token.verified:
            raise AuthException("Email already verified")
        
        if stored_token.expires_at < datetime.utcnow():
            raise AuthException("Token expired")
        
        # Mark token as verified
        await self.email_verification_repo.mark_as_verified(stored_token)
        
        # Mark user email as verified
        user = await self.user_repo.get_by_id(stored_token.user_id)
        if user:
            await self.user_repo.verify_email(user)
        
        return True
    
    async def cleanup_expired_tokens(self) -> int:
        """Cleanup expired refresh tokens"""
        return await self.refresh_token_repo.cleanup_expired_tokens()
    

    async def reset_password_with_token(self, token: str, new_password: str) -> bool:
        """Reset password using password reset token"""
        from app.core.security import hash_password
        
        # Verify token
        token_hash = create_token_hash(token)
        stored_token = await self.password_reset_repo.get_by_token_hash(token_hash)
        
        if not stored_token:
            raise AuthException("Invalid or expired token")
        
        if stored_token.used:
            raise AuthException("Token already used")
        
        if stored_token.expires_at < datetime.utcnow():
            raise AuthException("Token expired")
        
        # Get user
        user = await self.user_repo.get_by_id(stored_token.user_id)
        if not user:
            raise ResourceNotFoundException("User not found")
        
        # Update password
        user.password_hash = hash_password(new_password)
        await self.user_repo.update(user)
        
        # Mark token as used
        await self.password_reset_repo.mark_as_used(stored_token)
        
        return True