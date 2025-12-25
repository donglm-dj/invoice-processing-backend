import os
import logging
from dotenv import load_dotenv
from msal import ConfidentialClientApplication
from cache.redis_manager import get_redis_storage

# Load environment variables
load_dotenv()

# MSAL and Azure App configuration
CLIENT_ID = os.getenv("CLIENT_ID")
CLIENT_SECRET = os.getenv("CLIENT_SECRET")
# SCOPES should be a list of strings
SCOPES = os.getenv("SCOPES", "https://graph.microsoft.com/.default").split(" ")

# Configure logging
logger = logging.getLogger(__name__)

def get_access_token():
    """
    Retrieves a valid MS Graph access token, refreshing if necessary.

    This function implements a cache-aside pattern:
    1. It first attempts to retrieve a non-expired access token from the Redis cache.
    2. If the token is not in the cache (i.e., it has expired and been removed by Redis's TTL),
       it proceeds to the refresh logic.
    3. It fetches the long-lived refresh token from Redis.
    4. It uses the refresh token to acquire a new access token from Microsoft's identity platform.
    5. The new access token (and potentially a new refresh token) is saved back into Redis with a new TTL.
    
    Returns:
        A valid access token string.

    Raises:
        Exception: If the refresh token is not found, indicating a need for re-authentication.
        Exception: If the token refresh process fails.
    """
    redis = get_redis_storage()

    # 1. Attempt to get the access token from Redis cache
    access_token = redis.get_access_token()
    if access_token:
        logger.debug("Found valid access token in Redis cache.")
        return access_token

    logger.warning("Access token not found or expired in Redis. Attempting to refresh...")

    # 2. If token is expired/missing, fetch the refresh token
    refresh_token = redis.get_refresh_token()
    if not refresh_token:
        logger.error("CRITICAL: Refresh token not found in Redis. User must re-authenticate.")
        # This is a critical failure. The user must go through the interactive login again.
        raise Exception("Refresh token not found. Please re-authenticate via the /auth/login endpoint.")

    # 3. Acquire a new token using the refresh token
    client = ConfidentialClientApplication(
        client_id=CLIENT_ID,
        client_credential=CLIENT_SECRET
    )
    
    result = client.acquire_token_by_refresh_token(refresh_token, scopes=SCOPES)
    
    # 4. Process the result
    if "access_token" in result:
        new_access_token = result['access_token']
        # Microsoft may optionally return a new refresh token
        new_refresh_token = result.get('refresh_token')
        expires_in = result.get('expires_in', 3600) # Default to 1 hour
        
        # 5. Save the new token(s) back to Redis
        redis.save_tokens(
            access_token=new_access_token,
            expires_in=expires_in,
            # If a new refresh token is issued, use it; otherwise, persist the old one
            refresh_token=new_refresh_token or refresh_token 
        )
        
        logger.info("Successfully refreshed and stored new access token.")
        return new_access_token
    else:
        error = result.get("error")
        error_description = result.get("error_description")
        logger.error(f"Failed to refresh token. Error: {error}. Description: {error_description}")
        # This could be due to a revoked refresh token or other issues.
        raise Exception(f"Failed to refresh token: {error_description}")