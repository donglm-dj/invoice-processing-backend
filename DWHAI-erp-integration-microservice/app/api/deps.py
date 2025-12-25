# app/api/deps.py
from typing import Optional

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import settings
from app.core.logger import get_logger
from app.scheduler.job_manager import JobManager
from app.schemas.user import UserInfo
from app.utils.exceptions import AuthenticationError

logger = get_logger(__name__)
security = HTTPBearer(auto_error=False)


def get_current_job_manager(request: Request) -> JobManager:
    """
    Dependency để lấy JobManager trong các endpoint.
    Lấy trực tiếp từ app.state.job_manager.
    """
    job_manager = getattr(request.app.state, "job_manager", None)
    if not job_manager:
        raise HTTPException(status_code=503, detail="Job manager not available")
    return job_manager


async def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
) -> UserInfo:
    """
    Get current authenticated user
    Simple implementation for development and testing
    """

    if not credentials and getattr(settings, "REQUIRE_AUTH", False):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not credentials:
        # Return anonymous user for development
        return UserInfo(
            user_id="anonymous",
            username="anonymous",
            roles=["user"],
            is_authenticated=False,
            token="",
        )

    try:
        # Simple token validation for development
        token = credentials.credentials
        if getattr(settings, "REQUIRE_AUTH", False) and not token:
            raise AuthenticationError("Invalid token")

        # Mock user data - replace with actual token validation later
        return UserInfo(
            user_id="user_123",
            username="test_user",
            roles=["user", "matcher"],
            is_authenticated=True,
            token=token,
        )
    except Exception as e:
        logger.error(f"Authentication error: {e}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
