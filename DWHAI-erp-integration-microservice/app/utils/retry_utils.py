import asyncio
import functools
from typing import Any, Callable, Tuple, Type, Union

import httpx

from app.core.logger import get_logger

logger = get_logger(__name__)

def async_retry(
    max_attempts: int = 3,
    delay: float = 1.0,
    backoff: float = 2.0,
    exceptions: Union[Type[Exception], Tuple[Type[Exception], ...]] = (
        httpx.HTTPError, 
        httpx.ConnectError, 
        httpx.TimeoutException
    )
):
    """
    Async retry decorator with exponential backoff
    
    Args:
        max_attempts: Maximum number of retry attempts
        delay: Initial delay between retries in seconds
        backoff: Multiplier for delay after each failure
        exceptions: Exception types to retry on
    """
    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        async def wrapper(*args, **kwargs) -> Any:
            attempt = 1
            current_delay = delay
            
            while attempt <= max_attempts:
                try:
                    return await func(*args, **kwargs)
                
                except exceptions as e:
                    if attempt == max_attempts:
                        logger.error(
                            f"Function {func.__name__} failed after {max_attempts} attempts",
                            error=str(e),
                            attempts=attempt
                        )
                        raise
                    
                    logger.warning(
                        f"Function {func.__name__} failed, retrying in {current_delay}s",
                        error=str(e),
                        attempt=attempt,
                        max_attempts=max_attempts
                    )
                    
                    await asyncio.sleep(current_delay)
                    current_delay *= backoff
                    attempt += 1
                
                except Exception as e:
                    # Don't retry on other exceptions
                    logger.error(
                        f"Function {func.__name__} failed with non-retryable error",
                        error=str(e)
                    )
                    raise
            
            return None  # Should never reach here
        
        return wrapper
    return decorator

def sync_retry(
    max_attempts: int = 3,
    delay: float = 1.0,
    backoff: float = 2.0,
    exceptions: Union[Type[Exception], Tuple[Type[Exception], ...]] = (Exception,)
):
    """
    Synchronous retry decorator with exponential backoff
    """
    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        def wrapper(*args, **kwargs) -> Any:
            attempt = 1
            current_delay = delay
            
            while attempt <= max_attempts:
                try:
                    return func(*args, **kwargs)
                
                except exceptions as e:
                    if attempt == max_attempts:
                        logger.error(
                            f"Function {func.__name__} failed after {max_attempts} attempts",
                            error=str(e),
                            attempts=attempt
                        )
                        raise
                    
                    logger.warning(
                        f"Function {func.__name__} failed, retrying in {current_delay}s",
                        error=str(e),
                        attempt=attempt,
                        max_attempts=max_attempts
                    )
                    
                    import time
                    time.sleep(current_delay)
                    current_delay *= backoff
                    attempt += 1
            
            return None
        
        return wrapper
    return decorator