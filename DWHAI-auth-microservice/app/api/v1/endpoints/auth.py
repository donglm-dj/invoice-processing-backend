from fastapi import APIRouter, Depends, HTTPException, status, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import get_db
from app.schemas.schemaAuth import (
    UserRegister,
    UserLogin,
    TokenResponse,
    TokenRefresh,
    PasswordChange,
    PasswordResetRequest,
    PasswordReset,    
    EmailVerification
)
from app.schemas.schemaUser import UserResponse
from app.services.service_auth import AuthService
from app.services.service_user import UserService
from app.services.service_token import TokenService
from app.services.service_audit import AuditService
from app.api.dependencies import get_current_user
from app.database.models.modelUser import modelUser
from app.core.constants import (
    ACTION_USER_REGISTERED,
    ACTION_LOGIN_SUCCESS,
    ACTION_LOGIN_FAILED,
    ACTION_LOGOUT,
    ACTION_TOKEN_REFRESHED,
    ACTION_PASSWORD_CHANGED,
    ACTION_PASSWORD_RESET_REQUESTED,
    ACTION_PASSWORD_RESET_COMPLETED,
    ACTION_EMAIL_VERIFIED,
    STATUS_SUCCESS,
    STATUS_FAILED
)
from app.core.exceptions import (
    AuthException,
    ResourceAlreadyExistsException,
    ValidationException,
    ResourceNotFoundException
)
from app.core.utils import get_client_ip, get_user_agent

router = APIRouter(prefix="/auth", tags=["Authentication"])

@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register new user",
    description="Register a new user account with email, username, and password"
)
async def register(
    user_data: UserRegister,
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    """Register new user"""
    auth_service = AuthService(db)
    audit_service = AuditService(db)
    
    try:
        user = await auth_service.register_user(user_data)
        
        # Log audit
        await audit_service.log_action(
            user_id=user.id,
            action=ACTION_USER_REGISTERED,
            ip_address=get_client_ip(request),
            user_agent=get_user_agent(request),
            status=STATUS_SUCCESS
        )
        
        return user
        
    except ResourceAlreadyExistsException as e:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(e)
        )
    except ValidationException as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(e)
        )

@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Login user",
    description="Authenticate user with username/email and password, returns access and refresh tokens"
)
async def login(
    credentials: UserLogin,
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    """Login user and return tokens"""
    auth_service = AuthService(db)
    audit_service = AuditService(db)
    
    try:
        tokens = await auth_service.login(
            username=credentials.username,
            password=credentials.password,
            ip_address=get_client_ip(request),
            user_agent=get_user_agent(request)
        )
        
        # Log successful login
        await audit_service.log_action(
            action=ACTION_LOGIN_SUCCESS,
            ip_address=get_client_ip(request),
            user_agent=get_user_agent(request),
            status=STATUS_SUCCESS,
            details={"username": credentials.username}
        )
        
        return tokens
        
    except AuthException as e:
        # Log failed attempt
        await audit_service.log_action(
            action=ACTION_LOGIN_FAILED,
            ip_address=get_client_ip(request),
            user_agent=get_user_agent(request),
            status=STATUS_FAILED,
            details={"username": credentials.username, "reason": str(e)}
        )
        
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(e)
        )

@router.post(
    "/refresh",
    response_model=TokenResponse,
    summary="Refresh access token",
    description="Get a new access token using a valid refresh token"
)
async def refresh_token(
    token_data: TokenRefresh,
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    """Refresh access token using refresh token"""
    auth_service = AuthService(db)
    audit_service = AuditService(db)
    
    try:
        tokens = await auth_service.refresh_access_token(token_data.refresh_token)
        
        # Log token refresh
        await audit_service.log_action(
            action=ACTION_TOKEN_REFRESHED,
            ip_address=get_client_ip(request),
            user_agent=get_user_agent(request),
            status=STATUS_SUCCESS
        )
        
        return tokens
        
    except AuthException as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(e)
        )

@router.post(
    "/logout",
    status_code=status.HTTP_200_OK,
    summary="Logout user",
    description="Revoke refresh token and logout user from current device"
)
async def logout(
    token_data: TokenRefresh,
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    """Logout user and revoke refresh token"""
    auth_service = AuthService(db)
    audit_service = AuditService(db)
    
    try:
        await auth_service.logout(token_data.refresh_token)
        
        # Log logout
        await audit_service.log_action(
            action=ACTION_LOGOUT,
            ip_address=get_client_ip(request),
            user_agent=get_user_agent(request),
            status=STATUS_SUCCESS
        )
        
        return {"message": "Successfully logged out"}
        
    except AuthException as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )

@router.post(
    "/logout-all",
    status_code=status.HTTP_200_OK,
    summary="Logout from all devices",
    description="Revoke all refresh tokens and logout user from all devices"
)
async def logout_all(
    request: Request,
    current_user: modelUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Logout user from all devices"""
    auth_service = AuthService(db)
    audit_service = AuditService(db)
    
    count = await auth_service.logout_all_devices(current_user.id)
    
    # Log logout all
    await audit_service.log_action(
        user_id=current_user.id,
        action="LOGOUT_ALL_DEVICES",
        ip_address=get_client_ip(request),
        user_agent=get_user_agent(request),
        status=STATUS_SUCCESS,
        details={"devices_count": count}
    )
    
    return {
        "message": f"Successfully logged out from {count} device(s)"
    }

@router.post(
    "/change-password",
    status_code=status.HTTP_200_OK,
    summary="Change password",
    description="Change user password (requires authentication)"
)
async def change_password(
    password_data: PasswordChange,
    request: Request,
    current_user: modelUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Change user password"""
    user_service = UserService(db)
    audit_service = AuditService(db)
    
    try:
        await user_service.change_password(current_user.id, password_data)
        
        # Log password change
        await audit_service.log_action(
            user_id=current_user.id,
            action=ACTION_PASSWORD_CHANGED,
            ip_address=get_client_ip(request),
            user_agent=get_user_agent(request),
            status=STATUS_SUCCESS
        )
        
        return {"message": "Password changed successfully"}
        
    except (AuthException, ValidationException) as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )

@router.post(
    "/password-reset/request",
    status_code=status.HTTP_200_OK,
    summary="Request password reset",
    description="Request a password reset token to be sent to user's email"
)
async def request_password_reset(
    reset_request: PasswordResetRequest,
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    """Request password reset token"""
    token_service = TokenService(db)
    audit_service = AuditService(db)
    
    try:
        token = await token_service.create_password_reset_token(reset_request.email)
        
        # Log password reset request
        await audit_service.log_action(
            action=ACTION_PASSWORD_RESET_REQUESTED,
            ip_address=get_client_ip(request),
            user_agent=get_user_agent(request),
            status=STATUS_SUCCESS,
            details={"email": reset_request.email}
        )
        
        # TODO: Send email with token
        # For now, return token in response (in production, send via email only)
        
        return {
            "message": "Password reset instructions sent to email",
            "token": token  # Remove this in production
        }
        
    except Exception:
        # Don't reveal if email exists or not for security
        return {
            "message": "If the email exists, password reset instructions have been sent"
        }

@router.post(
    "/password-reset/confirm",
    status_code=status.HTTP_200_OK,
    summary="Confirm password reset",
    description="Reset password using the token received via email"
)
async def confirm_password_reset(
    reset_data: PasswordReset,
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    """Reset password using token"""
    token_service = TokenService(db)
    audit_service = AuditService(db)
    
    try:
        # Use service method instead of direct repo access
        await token_service.reset_password_with_token(
            token=reset_data.token,
            new_password=reset_data.new_password
        )
        
        # Get user for audit log (optional - có thể return user_id từ service)
        stored_token = await token_service.verify_password_reset_token(reset_data.token)
        
        # Log password reset
        await audit_service.log_action(
            user_id=stored_token.user_id,
            action=ACTION_PASSWORD_RESET_COMPLETED,
            ip_address=get_client_ip(request),
            user_agent=get_user_agent(request),
            status=STATUS_SUCCESS
        )
        
        return {"message": "Password reset successfully"}
        
    except AuthException as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )
    except ResourceNotFoundException as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e)
        )

@router.post(
    "/verify-email/request",
    status_code=status.HTTP_200_OK,
    summary="Request email verification",
    description="Request a new email verification token"
)
async def request_email_verification(
    request: Request,
    current_user: modelUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Request email verification token"""
    token_service = TokenService(db)
    
    if current_user.is_verified:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email already verified"
        )
    
    token = await token_service.create_email_verification_token(current_user.id)
    
    # TODO: Send email with token
    # For now, return token in response (in production, send via email only)
    
    return {
        "message": "Verification email sent",
        "token": token  # Remove this in production
    }

@router.post(
    "/verify-email/confirm",
    status_code=status.HTTP_200_OK,
    summary="Confirm email verification",
    description="Verify email using the token received"
)
async def confirm_email_verification(
    verification_data: EmailVerification,
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    """Verify email using token"""
    token_service = TokenService(db)
    audit_service = AuditService(db)
    
    try:
        await token_service.verify_email_token(verification_data.token)
        
        # Log email verification
        await audit_service.log_action(
            action=ACTION_EMAIL_VERIFIED,
            ip_address=get_client_ip(request),
            user_agent=get_user_agent(request),
            status=STATUS_SUCCESS
        )
        
        return {"message": "Email verified successfully"}
        
    except AuthException as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )