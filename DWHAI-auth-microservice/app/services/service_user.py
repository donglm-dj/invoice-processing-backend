from typing import Optional, Sequence
from sqlalchemy.ext.asyncio import AsyncSession
import uuid

from app.core.security import hash_password, verify_password
from app.core.exceptions import (
    AuthException,
    ResourceNotFoundException,
    ValidationException
)
from app.database.repositories.repository_user import UserRepository
from app.database.models.modelUser import modelUser
from app.schemas.schemaUser import UserUpdate
from app.schemas.schemaAuth import PasswordChange


class UserService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.user_repo = UserRepository(db)
    
    async def get_user_by_id(self, user_id: uuid.UUID) -> Optional[modelUser]:
        """Get user by ID"""
        user = await self.user_repo.get_by_id(user_id)
        if not user:
            raise ResourceNotFoundException("User not found")
        return user
    
    async def get_user_by_username(self, username: str) -> Optional[modelUser]:
        """Get user by username"""
        user = await self.user_repo.get_by_username(username)
        if not user:
            raise ResourceNotFoundException("User not found")
        return user
    
    async def get_user_by_email(self, email: str) -> Optional[modelUser]:
        """Get user by email"""
        user = await self.user_repo.get_by_email(email)
        if not user:
            raise ResourceNotFoundException("User not found")
        return user
    
    async def update_user(
        self,
        user_id: uuid.UUID,
        user_data: UserUpdate
    ) -> modelUser:
        """Update user information"""
        user = await self.user_repo.get_by_id(user_id)
        if not user:
            raise ResourceNotFoundException("User not found")
        
        # Update fields if provided
        if user_data.email is not None:
            # Check if email already exists
            existing_user = await self.user_repo.get_by_email(user_data.email)
            if existing_user and existing_user.id != user_id:
                raise ValidationException("Email already in use")
            user.email = user_data.email
            user.is_verified = False  # Require re-verification
        
        if user_data.full_name is not None:
            user.full_name = user_data.full_name
        
        updated_user = await self.user_repo.update(user)
        return updated_user
    
    async def change_password(
        self,
        user_id: uuid.UUID,
        password_data: PasswordChange
    ) -> bool:
        """Change user password"""
        user = await self.user_repo.get_by_id(user_id)
        if not user:
            raise ResourceNotFoundException("User not found")
        
        # Verify old password
        if not verify_password(password_data.old_password, user.password_hash):
            raise AuthException("Invalid current password")
        
        # Check if new password is different
        if verify_password(password_data.new_password, user.password_hash):
            raise ValidationException("New password must be different from current password")
        
        # Update password
        user.password_hash = hash_password(password_data.new_password)
        await self.user_repo.update(user)
        
        return True
    
    async def deactivate_user(self, user_id: uuid.UUID) -> modelUser:
        """Deactivate user account"""
        user = await self.user_repo.get_by_id(user_id)
        if not user:
            raise ResourceNotFoundException("User not found")
        
        return await self.user_repo.deactivate(user)
    
    async def activate_user(self, user_id: uuid.UUID) -> modelUser:
        """Activate user account"""
        user = await self.user_repo.get_by_id(user_id)
        if not user:
            raise ResourceNotFoundException("User not found")
        
        return await self.user_repo.activate(user)
    
    async def list_users(
        self,
        skip: int = 0,
        limit: int = 100
    ) -> Sequence[modelUser]:
        """List all users with pagination"""
        return await self.user_repo.get_all(skip=skip, limit=limit)