from typing import Optional
from fastapi import Request

def get_client_ip(request: Request) -> Optional[str]:
    """
    Safely get client IP address from request
    Returns None if client is not available (e.g., during testing)
    """
    if request.client:
        return request.client.host
    return None

def get_user_agent(request: Request) -> Optional[str]:
    """Get user agent from request headers"""
    return request.headers.get("user-agent")

def get_request_metadata(request: Request) -> dict:
    """Get common request metadata for logging"""
    return {
        "ip_address": get_client_ip(request),
        "user_agent": get_user_agent(request)
    }