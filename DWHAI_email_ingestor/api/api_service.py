"""
api_service.py
HTTP API điều khiển Email Ingestion Microservice
Chạy trên port riêng (8111) - không conflict với webhook (8100)
"""
from fastapi import FastAPI, HTTPException, Response, status, Query, Body
from pydantic import BaseModel
from typing import Optional
from enum import Enum
from main_orchestrator import orchestrator
from core.session_manager import TriggerMode
from cache.redis_manager import get_redis_storage
from utils.config import API_PORT, CLIENT_ID, CLIENT_SECRET, SCOPES, REDIRECT_URI, DEFAULT_POLLING_INTERVAL
from msal import ConfidentialClientApplication

app = FastAPI(
    title="Email Ingestion Control API",
    description="API điều khiển email ingestion microservice",
    version="1.0.0"
)

class PollingModeEnum(str, Enum):
    manual = "manual"
    scheduled = "scheduled"

class StartSessionRequest(BaseModel):
    """Request để start session"""
    polling_mode: PollingModeEnum = PollingModeEnum.scheduled
    polling_interval: int = DEFAULT_POLLING_INTERVAL
    enable_webhook: bool = True

class StopSessionRequest(BaseModel):
    """Request để stop session"""
    reason: Optional[str] = "user_requested"

@app.get("/")
async def root():
    """Root endpoint"""
    return {
        "service": "Email Ingestion Microservice",
        "version": "1.0.0",
        "status": "running"
    }

@app.get("/health")
async def health_check(response: Response):
    """Health check"""
    redis_manager = get_redis_storage()
    if await redis_manager.check_redis_connection():
        return {"status": "healthy"}
    else:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "unhealthy", "dependencies": {"redis": "unhealthy"}}

@app.post("/session/start")
async def start_session(request: StartSessionRequest = Body(default_factory=StartSessionRequest)):
    """
    Khởi động phiên làm việc mới
    """
    try:
        mode = TriggerMode.MANUAL if request.polling_mode == "manual" else TriggerMode.SCHEDULED
        success = await orchestrator.start_session(
            polling_mode=mode,
            polling_interval=request.polling_interval,
            enable_webhook=request.enable_webhook
        )
        
        if not success:
            raise HTTPException(
                status_code=400,
                detail="Failed to start session. Check if session is already running."
            )
        
        status = orchestrator.get_status()
        return {
            "success": True,
            "message": "Session started successfully",
            "session_id": status["session"]["session_id"],
            "status": status
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/session/stop")
async def stop_session(request: StopSessionRequest = Body(default_factory=StopSessionRequest)):
    """
    Dừng phiên làm việc hiện tại
    """
    try:
        if not orchestrator.running:
            raise HTTPException(status_code=400, detail="No active session")
        
        # ✅ THÊM AWAIT VÀO ĐÂY
        await orchestrator.stop_session(reason=request.reason)
        
        return {
            "success": True,
            "message": "Session stopped successfully"
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/session/status")
async def get_session_status():
    """
    Lấy trạng thái phiên làm việc hiện tại
    """
    try:
        # ❌ KHÔNG CẦN AWAIT - get_status() là sync method
        status = orchestrator.get_status()
        return status
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/polling/trigger")
async def trigger_manual_poll():
    """
    Trigger một lần polling thủ công
    """
    try:
        if not orchestrator.running:
            raise HTTPException(
                status_code=400,
                detail="No active session. Start a session first."
            )
        
        # ✅ THÊM AWAIT VÀO ĐÂY
        result = await orchestrator.trigger_manual_poll()
        
        if result.get("status") == "error":
            raise HTTPException(status_code=500, detail=result.get("error"))
        
        return result
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/metrics")
async def get_metrics():
    """
    Lấy metrics tổng quan
    """
    redis_manager = get_redis_storage()
    processed = await redis_manager.get_total_emails_processed()
    failed = await redis_manager.get_total_emails_failed()
    queue_size = await redis_manager.get_inbound_queue_size()
    return {
        "emails_processed": processed,
        "emails_failed": failed,
        "current_queue_size": queue_size
    }

@app.get("/auth/token")
async def check_token():
    """
    Check if a valid access token exists.
    """
    redis_manager = get_redis_storage()
    token = redis_manager.get_access_token()
    if token:
        return {"status": "valid", "message": "Access token found"}
    else:
        raise HTTPException(status_code=404, detail="No access token found")

@app.get("/auth/login")
async def login_for_token():
    """
    Generates the Microsoft login URL for the user to authenticate.
    """
    if not all([CLIENT_ID, CLIENT_SECRET, SCOPES, REDIRECT_URI]):
        raise HTTPException(
            status_code=500,
            detail="Missing one or more required configuration variables for authentication."
        )

    app = ConfidentialClientApplication(
        client_id=CLIENT_ID,
        client_credential=CLIENT_SECRET
    )

    auth_url = app.get_authorization_request_url(
        scopes=SCOPES,
        redirect_uri=REDIRECT_URI
    )
    
    return {"auth_url": auth_url}

@app.get("/auth/callback")
async def auth_callback(code: str = Query(..., title="Authorization Code", description="The authorization code returned from Microsoft")):
    """
    Callback endpoint to handle the authorization code from Microsoft.
    This endpoint is designed to be the REDIRECT_URI.
    """
    if not all([CLIENT_ID, CLIENT_SECRET, SCOPES, REDIRECT_URI]):
        raise HTTPException(
            status_code=500,
            detail="Missing one or more required configuration variables for authentication."
        )
        
    app = ConfidentialClientApplication(
        client_id=CLIENT_ID,
        client_credential=CLIENT_SECRET
    )

    try:
        result = app.acquire_token_by_authorization_code(
            code=code,
            scopes=SCOPES,
            redirect_uri=REDIRECT_URI
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"An unexpected error occurred during token acquisition: {e}")

    if "access_token" in result:
        access_token = result["access_token"]
        refresh_token = result.get("refresh_token")
        expires_in = result.get("expires_in", 3600)

        redis_manager = get_redis_storage()
        redis_manager.save_tokens(
            access_token=access_token,
            expires_in=expires_in,
            refresh_token=refresh_token
        )
        
        return {"message": "Successfully acquired and stored tokens."}
    else:
        error = result.get("error")
        error_description = result.get("error_description")
        raise HTTPException(
            status_code=400,
            detail=f"Failed to acquire token. Error: {error}. Description: {error_description}"
        )

class SubmitCodeRequest(BaseModel):
    code: str

@app.post("/auth/submit-code")
async def submit_code(request: SubmitCodeRequest):
    """
    Manually submit an authorization code to get tokens.
    """
    if not all([CLIENT_ID, CLIENT_SECRET, SCOPES, REDIRECT_URI]):
        raise HTTPException(
            status_code=500,
            detail="Missing one or more required configuration variables for authentication."
        )
        
    app = ConfidentialClientApplication(
        client_id=CLIENT_ID,
        client_credential=CLIENT_SECRET
    )

    try:
        result = app.acquire_token_by_authorization_code(
            code=request.code,
            scopes=SCOPES,
            redirect_uri=REDIRECT_URI
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"An unexpected error occurred during token acquisition: {e}")

    if "access_token" in result:
        access_token = result["access_token"]
        refresh_token = result.get("refresh_token")
        expires_in = result.get("expires_in", 3600)

        redis_manager = get_redis_storage()
        redis_manager.save_tokens(
            access_token=access_token,
            expires_in=expires_in,
            refresh_token=refresh_token
        )
        
        return {"message": "Successfully acquired and stored tokens."}
    else:
        error = result.get("error")
        error_description = result.get("error_description")
        raise HTTPException(
            status_code=400,
            detail=f"Failed to acquire token. Error: {error}. Description: {error_description}"
        )

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=API_PORT)