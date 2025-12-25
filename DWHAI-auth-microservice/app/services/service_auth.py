from typing import Optional
from datetime import datetime, timedelta
from sqlalchemy.ext.asyncio import AsyncSession
import uuid

from app.core.security import (
    hash_password,
    verify_password,
    create_access_token,
    create_refresh_token,
    decode_token,
    create_token_hash
)
from app.core.exceptions import (
    AuthException,
    ResourceAlreadyExistsException    
)
from app.core.constants import (
    ERROR_INVALID_CREDENTIALS,
    ERROR_ACCOUNT_LOCKED,
    ERROR_ACCOUNT_INACTIVE,
    ERROR_INVALID_TOKEN,
    ERROR_TOKEN_REVOKED
)
from app.config import settings
from app.database.repositories.repository_user import UserRepository
from app.database.repositories.repository_token import RefreshTokenRepository
from app.database.models.modelUser import modelUser
from app.database.models.modelToken import modelRefreshToken
from app.schemas.schemaAuth import UserRegister, TokenResponse


class AuthService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.user_repo = UserRepository(db)
        self.token_repo = RefreshTokenRepository(db)
    
    async def register_user(self, user_data: UserRegister) -> modelUser:
        """Register new user"""
        # Check if user already exists
        existing_user = await self.user_repo.get_by_email(user_data.email)
        if existing_user:
            raise ResourceAlreadyExistsException("Email already registered")
        
        existing_user = await self.user_repo.get_by_username(user_data.username)
        if existing_user:
            raise ResourceAlreadyExistsException("Username already taken")
        
        # Create new user
        new_user = modelUser(
            id=uuid.uuid4(),
            email=user_data.email,
            username=user_data.username,
            password_hash=hash_password(user_data.password),
            full_name=user_data.full_name,
            is_active=True,
            is_verified=False
        )
        
        user = await self.user_repo.create(new_user)
        return user
    
    async def login(
        self,
        username: str,
        password: str,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None
    ) -> TokenResponse:
        """Authenticate user and return tokens"""
        # Get user by username or email
        user = await self.user_repo.get_by_username_or_email(username)
        
        if not user:
            raise AuthException(ERROR_INVALID_CREDENTIALS)
        
        # Check if account is locked
        if user.locked_until and user.locked_until > datetime.utcnow():
            raise AuthException(ERROR_ACCOUNT_LOCKED)
        
        # Verify password
        if not verify_password(password, user.password_hash):
            # Increment failed attempts
            await self.user_repo.increment_failed_login(user)
            
            # Lock account if too many failed attempts
            if user.failed_login_attempts + 1 >= settings.MAX_LOGIN_ATTEMPTS:
                locked_until = datetime.utcnow() + timedelta(
                    minutes=settings.ACCOUNT_LOCKOUT_DURATION_MINUTES
                )
                await self.user_repo.lock_account(user, locked_until)
            
            raise AuthException(ERROR_INVALID_CREDENTIALS)
        
        # Check if account is active
        if not user.is_active:
            raise AuthException(ERROR_ACCOUNT_INACTIVE)
        
        # Reset failed login attempts
        await self.user_repo.reset_failed_login(user)
        
        # Update last login
        await self.user_repo.update_last_login(user)
        
        # Generate tokens
        access_token = create_access_token({"sub": str(user.id)})
        refresh_token = create_refresh_token({"sub": str(user.id)})
        
        # Store refresh token
        refresh_token_obj = modelRefreshToken(
            id=uuid.uuid4(),
            user_id=user.id,
            token_hash=create_token_hash(refresh_token),
            expires_at=datetime.utcnow() + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
            ip_address=ip_address,
            device_info={"user_agent": user_agent} if user_agent else None
        )
        await self.token_repo.create(refresh_token_obj)
        
        return TokenResponse(
            access_token=access_token,
            refresh_token=refresh_token,
            token_type="bearer",
            expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
        )
    
    async def refresh_access_token(self, refresh_token: str) -> TokenResponse:
        """Refresh access token using refresh token"""
        # Decode refresh token
        payload = decode_token(refresh_token)
        if not payload:
            raise AuthException(ERROR_INVALID_TOKEN)
        
        if payload.get("type") != "refresh":
            raise AuthException(ERROR_INVALID_TOKEN)
        
        user_id = payload.get("sub")
        if not user_id:
            raise AuthException(ERROR_INVALID_TOKEN)
        
        # Verify refresh token in database
        token_hash = create_token_hash(refresh_token)
        stored_token = await self.token_repo.get_by_token_hash(token_hash)
        
        if not stored_token:
            raise AuthException(ERROR_INVALID_TOKEN)
        
        if stored_token.revoked:
            raise AuthException(ERROR_TOKEN_REVOKED)
        
        if stored_token.expires_at < datetime.utcnow():
            raise AuthException(ERROR_INVALID_TOKEN)
        
        # Get user
        user = await self.user_repo.get_by_id(user_id)
        if not user or not user.is_active:
            raise AuthException(ERROR_ACCOUNT_INACTIVE)
        
        # Generate new access token
        new_access_token = create_access_token({"sub": str(user.id)})
        
        return TokenResponse(
            access_token=new_access_token,
            refresh_token=refresh_token,  # Return same refresh token
            token_type="bearer",
            expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
        )
    
    async def logout(self, refresh_token: str) -> bool:
        """Logout user by revoking refresh token"""
        token_hash = create_token_hash(refresh_token)
        stored_token = await self.token_repo.get_by_token_hash(token_hash)
        
        if not stored_token:
            raise AuthException(ERROR_INVALID_TOKEN)
        
        await self.token_repo.revoke_token(stored_token)
        return True
    
    async def logout_all_devices(self, user_id: uuid.UUID) -> int:
        """Logout user from all devices"""
        count = await self.token_repo.revoke_all_user_tokens(str(user_id))
        return count