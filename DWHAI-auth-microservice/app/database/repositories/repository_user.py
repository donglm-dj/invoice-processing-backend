from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from datetime import datetime

from app.database.repositories.base import BaseRepository
from app.database.models.modelUser import modelUser

class UserRepository(BaseRepository[modelUser]):
    def __init__(self, db: AsyncSession):
        super().__init__(modelUser, db)
    
    async def get_by_email(self, email: str) -> Optional[modelUser]:
        """Get user by email"""
        result = await self.db.execute(
            select(modelUser).where(modelUser.email == email)
        )
        return result.scalar_one_or_none()
    
    async def get_by_username(self, username: str) -> Optional[modelUser]:
        """Get user by username"""
        result = await self.db.execute(
            select(modelUser).where(modelUser.username == username)
        )
        return result.scalar_one_or_none()
    
    async def get_by_username_or_email(self, identifier: str) -> Optional[modelUser]:
        """Get user by username or email"""
        result = await self.db.execute(
            select(modelUser).where(
                (modelUser.username == identifier) | (modelUser.email == identifier)
            )
        )
        return result.scalar_one_or_none()
    
    async def increment_failed_login(self, user: modelUser) -> modelUser:
        """Increment failed login attempts"""
        user.failed_login_attempts += 1
        return await self.update(user)
    
    async def reset_failed_login(self, user: modelUser) -> modelUser:
        """Reset failed login attempts"""
        user.failed_login_attempts = 0
        user.locked_until = None
        return await self.update(user)
    
    async def lock_account(self, user: modelUser, locked_until: datetime) -> modelUser:
        """Lock user account until specified time"""
        user.locked_until = locked_until
        return await self.update(user)
    
    async def update_last_login(self, user: modelUser) -> modelUser:
        """Update last login timestamp"""
        user.last_login = datetime.utcnow()
        return await self.update(user)
    
    async def verify_email(self, user: modelUser) -> modelUser:
        """Mark user email as verified"""
        user.is_verified = True
        return await self.update(user)
    
    async def deactivate(self, user: modelUser) -> modelUser:
        """Deactivate user account"""
        user.is_active = False
        return await self.update(user)
    
    async def activate(self, user: modelUser) -> modelUser:
        """Activate user account"""
        user.is_active = True
        return await self.update(user)