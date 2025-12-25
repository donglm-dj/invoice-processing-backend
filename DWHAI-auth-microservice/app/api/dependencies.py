from typing import Optional
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.ext.asyncio import AsyncSession
from jose import JWTError #type: ignore

from app.database.session import get_db
from app.core.security import decode_token
from app.core.constants import TOKEN_TYPE_ACCESS
from app.database.models.modelUser import modelUser
from app.database.repositories.repository_user import UserRepository

# Security scheme
security = HTTPBearer()

async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: AsyncSession = Depends(get_db)
) -> modelUser:
    """
    Dependency để lấy current user từ JWT token
    Dùng cho các protected endpoints
    """
    token = credentials.credentials
    
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    
    try:
        payload = decode_token(token)
        if payload is None:
            raise credentials_exception
            
        if payload.get("type") != TOKEN_TYPE_ACCESS:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid token type"
            )
            
        user_id = payload.get("sub")
        if user_id is None:
            raise credentials_exception
            
    except JWTError:
        raise credentials_exception
    
    user_repo = UserRepository(db)
    user = await user_repo.get_by_id(user_id)
    
    if user is None:
        raise credentials_exception
        
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Inactive user"
        )
    
    return user

async def get_current_active_user(
    current_user: modelUser = Depends(get_current_user)
) -> modelUser:
    """
    Dependency để đảm bảo user đang active
    """
    if not current_user.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Inactive user"
        )
    return current_user

async def get_current_verified_user(
    current_user: modelUser = Depends(get_current_user)
) -> modelUser:
    """
    Dependency để đảm bảo user đã verify email
    """
    if not current_user.is_verified:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Email not verified"
        )
    return current_user

# Optional authentication - không bắt buộc phải login
async def get_optional_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(
        HTTPBearer(auto_error=False)
    ),
    db: AsyncSession = Depends(get_db)
) -> Optional[modelUser]:
    """
    Dependency để lấy user nếu có token, trả về None nếu không có
    Dùng cho các endpoints có thể hoạt động cả khi logged in và logged out
    """
    if credentials is None:
        return None
    
    try:
        token = credentials.credentials
        payload = decode_token(token)
        
        if payload is None or payload.get("type") != TOKEN_TYPE_ACCESS:
            return None
            
        user_id = payload.get("sub")
        if user_id is None:
            return None
            
        user_repo = UserRepository(db)
        user = await user_repo.get_by_id(user_id)
        
        if user and user.is_active:
            return user
            
    except Exception:
        return None
    
    return None