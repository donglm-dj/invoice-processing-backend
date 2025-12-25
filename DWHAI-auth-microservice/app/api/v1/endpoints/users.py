from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from typing import List
from uuid import UUID

from app.database.session import get_db
from app.schemas.schemaUser import UserResponse, UserUpdate
from app.services.service_user import UserService
from app.api.dependencies import (
    get_current_user,
    get_current_verified_user
)
from app.database.models.modelUser import modelUser
from app.core.exceptions import (
    ResourceNotFoundException,
    ValidationException
)

router = APIRouter(prefix="/users", tags=["Users"])

@router.get(
    "/me",
    response_model=UserResponse,
    summary="Get current user profile",
    description="Get the profile of the currently authenticated user"
)
async def get_current_user_profile(
    current_user: modelUser = Depends(get_current_user)
):
    """Get current user profile"""
    return current_user

@router.put(
    "/me",
    response_model=UserResponse,
    summary="Update current user profile",
    description="Update the profile of the currently authenticated user"
)
async def update_current_user_profile(
    user_data: UserUpdate,
    current_user: modelUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Update current user profile"""
    user_service = UserService(db)
    
    try:
        updated_user = await user_service.update_user(current_user.id, user_data)
        return updated_user
        
    except ValidationException as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )

@router.get(
    "/me/verified",
    response_model=UserResponse,
    summary="Get verified user profile",
    description="Get profile (requires verified email)"
)
async def get_verified_user_profile(
    current_user: modelUser = Depends(get_current_verified_user)
):
    """
    Get profile of verified user
    Requires: Valid access token + verified email
    """
    return current_user

@router.get(
    "/{user_id}",
    response_model=UserResponse,
    summary="Get user by ID",
    description="Get user profile by user ID (requires authentication)"
)
async def get_user_by_id(
    user_id: str,
    current_user: modelUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Get user by ID"""
    user_service = UserService(db)
    
    try:
        user = await user_service.get_user_by_id(UUID(user_id))
        return user
        
    except ResourceNotFoundException as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e)
        )

@router.get(
    "/",
    response_model=List[UserResponse],
    summary="List users",
    description="List all users with pagination (requires authentication)"
)
async def list_users(
    skip: int = 0,
    limit: int = 100,
    current_user: modelUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """List all users with pagination"""
    user_service = UserService(db)
    users = await user_service.list_users(skip=skip, limit=limit)
    return users

@router.delete(
    "/me",
    status_code=status.HTTP_200_OK,
    summary="Deactivate account",
    description="Deactivate current user account"
)
async def deactivate_account(
    current_user: modelUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Deactivate current user account"""
    user_service = UserService(db)
    await user_service.deactivate_user(current_user.id)
    
    return {"message": "Account deactivated successfully"}