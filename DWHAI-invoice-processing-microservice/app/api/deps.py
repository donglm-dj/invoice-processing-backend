"""
API Dependencies
Minimal dependency injection for FastAPI endpoints including:
- Database sessions
- Authentication

This is a simplified version for initial development and testing.
Additional services and repositories will be added later as needed.
"""

import traceback
from typing import Generator, Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.config.database import SessionLocal
from app.config.settings import get_settings
from app.utils.exceptions import AuthenticationError
from app.utils.logging import get_logger

logger = get_logger(__name__)
security = HTTPBearer(auto_error=False)


def get_database() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    except Exception as e:
        # Log chi tiết stacktrace thay vì swallow error
        tb_str = traceback.format_exc()
        logger.error(f"❌ Database session error: {e}\n{tb_str}")
        raise HTTPException(
            status_code=503, detail=f"Database service unavailable: {str(e)}"
        )
    finally:
        db.close()


async def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
) -> dict:
    """
    Get current authenticated user
    Simple implementation for development and testing
    """
    settings = get_settings()

    if not credentials and getattr(settings, "REQUIRE_AUTH", False):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not credentials:
        # Return anonymous user for development
        return {
            "user_id": "anonymous",
            "username": "anonymous",
            "roles": ["user"],
            "is_authenticated": False,
        }

    try:
        # Simple token validation for development
        token = credentials.credentials
        if getattr(settings, "REQUIRE_AUTH", False) and not token:
            raise AuthenticationError("Invalid token")

        # Mock user data - replace with actual token validation later
        return {
            "user_id": "user_123",
            "username": "test_user",
            "roles": ["user", "matcher"],
            "is_authenticated": True,
            "token": token,
        }
    except Exception as e:
        logger.error(f"Authentication error: {e}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
