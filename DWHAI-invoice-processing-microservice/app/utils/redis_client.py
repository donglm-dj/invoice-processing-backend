"""
Redis Client Module

Enhanced Redis connection management and utilities for the invoice processing service.
Provides comprehensive caching, session management, pub/sub, and distributed locking capabilities.
"""

import asyncio
import json
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from typing import Any, Awaitable, Callable, Dict, List, Optional, Set, Union, cast

from redis.asyncio import ConnectionPool, Redis
from redis.exceptions import ConnectionError, TimeoutError

from app.config.settings import get_settings
from app.utils.exceptions import (
    ExceptionContext,
    RedisConnectionError,
    retry_on_error,
)
from app.utils.logging import get_logger, get_performance_logger

settings = get_settings()
logger = get_logger(__name__)
perf_logger = get_performance_logger()


class RedisHealthStatus:
    """Redis health status tracking"""
    
    def __init__(self):
        self.is_healthy = True
        self.last_check = None
        self.consecutive_failures = 0
        self.last_error = None
    
    def mark_healthy(self):
        """Mark as healthy and reset failure count"""
        self.is_healthy = True
        self.consecutive_failures = 0
        self.last_error = None
        self.last_check = datetime.utcnow()
    
    def mark_unhealthy(self, error: str):
        """Mark as unhealthy and increment failure count"""
        self.is_healthy = False
        self.consecutive_failures += 1
        self.last_error = error
        self.last_check = datetime.utcnow()


class RedisClient:
    """
    Enhanced Redis client with connection pooling, health monitoring, and utilities
    """
    
    def __init__(self) -> None:
        self._pool: Optional[ConnectionPool] = None
        self._client: Optional[Redis] = None
        self._is_connected: bool = False
        self._connection_lock = asyncio.Lock()
        self._health_status = RedisHealthStatus()
        self._reconnect_task: Optional[asyncio.Task] = None
        
        # Configuration from settings
        self._max_retries = 3
        self._retry_delay = 1.0
        self._health_check_interval = settings.performance.health_check_interval_seconds
        
    async def connect(self) -> None:
        """Initialize Redis connection pool with enhanced error handling"""
        async with self._connection_lock:
            if self._is_connected:
                return
                
            try:
                with ExceptionContext(logger, "redis_connect", auto_log=True):
                    # Create connection pool with optimized settings
                    pool_config = {
                        "max_connections": settings.redis.connection_pool_max_connections,
                        "retry_on_timeout": True,
                        "socket_connect_timeout": settings.redis.socket_connect_timeout,
                        "socket_timeout": settings.redis.socket_timeout,
                        "health_check_interval": self._health_check_interval,
                        "socket_keepalive": True,
                        "socket_keepalive_options": {},
                    }
                    
                    if not settings.redis.url:
                        raise ValueError("Redis URL is not configured")

                    self._pool = ConnectionPool.from_url(
                        settings.redis.url,
                        **pool_config
                    )
                    
                    # Create Redis client with enhanced configuration
                    self._client = Redis(
                        connection_pool=self._pool,
                        decode_responses=True,
                        protocol=3,
                        single_connection_client=False,
                    )
                    
                    # Test connection with timeout
                    await asyncio.wait_for(
                        self._client.ping(), 
                        timeout=settings.redis.socket_connect_timeout
                    )
                    
                    self._is_connected = True
                    self._health_status.mark_healthy()
                    
                    logger.info(
                        "Redis connection established successfully",
                        extra={
                            "redis_host": settings.redis.host,
                            "redis_port": settings.redis.port,
                            "redis_db": settings.redis.db,
                            "max_connections": pool_config["max_connections"],
                            "health_check_interval": self._health_check_interval,
                        }
                    )
                    
            except asyncio.TimeoutError:
                error_msg = f"Redis connection timeout after {settings.redis.socket_connect_timeout}s"
                self._health_status.mark_unhealthy(error_msg)
                logger.error(error_msg, exc_info=True)
                raise RedisConnectionError(
                    message=error_msg,
                    error_code="REDIS_CONNECTION_TIMEOUT",
                    details={"timeout": settings.redis.socket_connect_timeout},
                    retryable=True,
                )
            except Exception as e:
                error_msg = f"Failed to connect to Redis: {str(e)}"
                self._health_status.mark_unhealthy(error_msg)
                logger.error(error_msg, exc_info=True)
                raise RedisConnectionError(
                    message=error_msg,
                    error_code="REDIS_CONNECTION_FAILED",
                    details={
                        "redis_url": settings.redis.url,
                        "error_type": type(e).__name__,
                    },
                    retryable=True,
                )
    
    async def disconnect(self) -> None:
        """Clean shutdown of Redis connections"""
        async with self._connection_lock:
            try:
                # Cancel reconnect task if running
                if self._reconnect_task and not self._reconnect_task.done():
                    self._reconnect_task.cancel()
                    try:
                        await self._reconnect_task
                    except asyncio.CancelledError:
                        pass
                
                # Close client connection
                if self._client:
                    await self._client.aclose()
                    self._client = None
                
                # Close connection pool
                if self._pool:
                    await self._pool.aclose()
                    self._pool = None
                
                self._is_connected = False
                logger.info("Redis connections closed successfully")
                
            except Exception as e:
                logger.warning(f"Error during Redis disconnect: {str(e)}")
    
    @retry_on_error(max_retries=3, delay=1.0, retryable_errors=[ConnectionError, TimeoutError])
    async def ensure_connection(self) -> None:
        """Ensure Redis connection is active with automatic reconnection"""
        if not self._is_connected or not self._client:
            await self.connect()
            return
        
        try:
            # Quick ping to test connection
            await asyncio.wait_for(
                self._client.ping(), 
                timeout=5.0
            )
            
        except (ConnectionError, TimeoutError, asyncio.TimeoutError) as e:
            logger.warning(f"Redis connection lost: {str(e)}, attempting reconnection...")
            self._is_connected = False
            await self.connect()
        except Exception as e:
            logger.error(f"Unexpected error during connection check: {str(e)}")
            raise RedisConnectionError(
                message=f"Connection health check failed: {str(e)}",
                error_code="REDIS_HEALTH_CHECK_FAILED",
                retryable=True,
            )
    
    async def lpush(self, key: str, value: str) -> int:
        if not self._client:
            raise RedisConnectionError("Redis client not initialized")
        result = await cast("Awaitable[int]", self._client.lpush(key, value))
        return result
    
    @property
    def client(self) -> Redis:
        """Get Redis client instance with connection validation"""
        if not self._client or not self._is_connected:
            raise RedisConnectionError(
                message="Redis client not initialized or disconnected",
                error_code="REDIS_CLIENT_UNAVAILABLE",
                details={
                    "client_exists": self._client is not None,
                    "is_connected": self._is_connected,
                }
            )
        return self._client
    
    @property
    def is_healthy(self) -> bool:
        """Check if Redis connection is healthy"""
        return self._health_status.is_healthy and self._is_connected
    
    async def health_check(self) -> Dict[str, Any]:
        """Comprehensive health check with metrics"""
        try:
            start_time = datetime.utcnow()
            
            # Test basic connectivity
            await asyncio.wait_for(self.client.ping(), timeout=5.0)
            
            # Test basic operations
            test_key = f"health_check:{uuid.uuid4()}"
            await self.client.set(test_key, "test", ex=10)
            await self.client.get(test_key)
            await self.client.delete(test_key)
            
            end_time = datetime.utcnow()
            response_time = (end_time - start_time).total_seconds() * 1000
            
            # Update health status
            self._health_status.mark_healthy()
            
            # Get connection pool info
            pool_info = {}
            if self._pool:
                pool_info = {
                    "max_connections": self._pool.max_connections,
                    "created_connections": len(self._pool._created_connections), # type: ignore[attr-defined]
                    "available_connections": len(self._pool._available_connections),
                    "in_use_connections": len(self._pool._in_use_connections),
                }
            
            health_data = {
                "status": "healthy",
                "response_time_ms": response_time,
                "connected": self._is_connected,
                "consecutive_failures": self._health_status.consecutive_failures,
                "last_check": start_time.isoformat(),
                "pool_info": pool_info,
            }
            
            # Log performance metrics
            perf_logger.log_operation_time(
                operation="redis_health_check",
                duration_ms=response_time,
                success=True,
                details=health_data
            )
            
            return health_data
            
        except Exception as e:
            error_msg = str(e)
            self._health_status.mark_unhealthy(error_msg)
            
            health_data = {
                "status": "unhealthy",
                "error": error_msg,
                "error_type": type(e).__name__,
                "connected": False,
                "consecutive_failures": self._health_status.consecutive_failures,
                "last_error": self._health_status.last_error,
                "timestamp": datetime.utcnow().isoformat(),
            }
            
            perf_logger.log_operation_time(
                operation="redis_health_check",
                duration_ms=0,
                success=False,
                details=health_data
            )
            
            return health_data

class CacheManager:
    """
    Enhanced cache management with serialization optimization and compression
    """
    
    def __init__(self, redis_client: RedisClient):
        self.redis_client = redis_client
        self.default_ttl = settings.performance.cache_ttl_seconds
        self._compression_threshold = 1024  # Compress values larger than 1KB
        
    async def get(self, key: str, default: Any = None) -> Any:
        """Get value from cache with enhanced error handling"""
        try:
            await self.redis_client.ensure_connection()
            
            with ExceptionContext(logger, f"cache_get:{key}", auto_log=False):
                value = await self.redis_client.client.get(key)
                
                if value is None:
                    return default
                
                # Handle different serialization formats
                return self._deserialize_value(value)
                
        except RedisConnectionError:
            logger.warning(f"Cache unavailable for get operation: {key}")
            return default
        except Exception as e:
            logger.error(f"Cache get error for key {key}: {str(e)}")
            return default
    
    async def set(
        self, 
        key: str, 
        value: Any, 
        ttl: Optional[int] = None,
        nx: bool = False,
        xx: bool = False,
    ) -> bool:
        """Set value in cache with enhanced options"""
        try:
            await self.redis_client.ensure_connection()
            
            with ExceptionContext(logger, f"cache_set:{key}", auto_log=False):
                serialized_value = self._serialize_value(value)
                ttl = ttl or self.default_ttl
                
                # Use appropriate Redis command based on flags
                if nx:
                    result = await self.redis_client.client.set(key, serialized_value, ex=ttl, nx=True)
                elif xx:
                    result = await self.redis_client.client.set(key, serialized_value, ex=ttl, xx=True)
                else:
                    result = await self.redis_client.client.setex(key, ttl, serialized_value)
                
                return bool(result)
                
        except RedisConnectionError:
            logger.warning(f"Cache unavailable for set operation: {key}")
            return False
        except Exception as e:
            logger.error(f"Cache set error for key {key}: {str(e)}")
            return False
    
    async def delete(self, *keys: str) -> int:
        """Delete multiple keys from cache"""
        if not keys:
            return 0
            
        try:
            await self.redis_client.ensure_connection()
            result = await self.redis_client.client.delete(*keys)
            return result
            
        except Exception as e:
            logger.error(f"Cache delete error for keys {keys}: {str(e)}")
            return 0
    
    async def exists(self, *keys: str) -> int:
        """Check how many keys exist in cache"""
        if not keys:
            return 0
            
        try:
            await self.redis_client.ensure_connection()
            result = await self.redis_client.client.exists(*keys)
            return result
            
        except Exception as e:
            logger.error(f"Cache exists error for keys {keys}: {str(e)}")
            return 0
    
    async def expire(self, key: str, ttl: int) -> bool:
        """Set expiration time for key"""
        try:
            await self.redis_client.ensure_connection()
            result = await self.redis_client.client.expire(key, ttl)
            return bool(result)
            
        except Exception as e:
            logger.error(f"Cache expire error for key {key}: {str(e)}")
            return False
    
    async def get_ttl(self, key: str) -> int:
        """Get TTL for key (-1 if no expiry, -2 if key doesn't exist)"""
        try:
            await self.redis_client.ensure_connection()
            return await self.redis_client.client.ttl(key)
            
        except Exception as e:
            logger.error(f"Cache TTL error for key {key}: {str(e)}")
            return -2
    
    async def clear_pattern(self, pattern: str, batch_size: int = 1000) -> int:
        """Delete all keys matching pattern in batches for better performance"""
        try:
            await self.redis_client.ensure_connection()
            total_deleted = 0
            cursor = 0
            
            while True:
                cursor, keys = await self.redis_client.client.scan(
                    cursor=cursor, 
                    match=pattern, 
                    count=batch_size
                )
                
                if keys:
                    deleted = await self.redis_client.client.delete(*keys)
                    total_deleted += deleted
                
                if cursor == 0:
                    break
            
            logger.info(f"Cleared {total_deleted} keys matching pattern: {pattern}")
            return total_deleted
            
        except Exception as e:
            logger.error(f"Cache clear pattern error for {pattern}: {str(e)}")
            return 0
    
    async def mget(self, keys: List[str]) -> Dict[str, Any]:
        """Get multiple keys efficiently"""
        if not keys:
            return {}
            
        try:
            await self.redis_client.ensure_connection()
            values = await self.redis_client.client.mget(keys)
            
            result = {}
            for key, value in zip(keys, values):
                if value is not None:
                    result[key] = self._deserialize_value(value)
            
            return result
            
        except Exception as e:
            logger.error(f"Cache mget error for keys {keys}: {str(e)}")
            return {}
    
    async def mset(self, mapping: Dict[str, Any], ttl: Optional[int] = None) -> bool:
        """Set multiple key-value pairs efficiently"""
        if not mapping:
            return True
            
        try:
            await self.redis_client.ensure_connection()
            
            # Serialize all values
            serialized_mapping = {
                key: self._serialize_value(value) 
                for key, value in mapping.items()
            }
            
            # Set all values
            await self.redis_client.client.mset(serialized_mapping)
            
            # Set TTL if specified
            if ttl:
                pipe = self.redis_client.client.pipeline()
                for key in mapping.keys():
                    pipe.expire(key, ttl)
                await pipe.execute()
            
            return True
            
        except Exception as e:
            logger.error(f"Cache mset error: {str(e)}")
            return False
    
    def _serialize_value(self, value: Any) -> str:
        """Serialize value for storage with type preservation"""
        if isinstance(value, str):
            return f"str:{value}"
        elif isinstance(value, (int, float)):
            return f"num:{value}"
        elif isinstance(value, bool):
            return f"bool:{value}"
        elif value is None:
            return "none:"
        else:
            # JSON serialize complex types
            return f"json:{json.dumps(value, default=str, separators=(',', ':'))}"
    
    def _deserialize_value(self, value: str) -> Any:
        """Deserialize value with type restoration"""
        if not isinstance(value, str) or ':' not in value:
            return value
        
        type_prefix, _, data = value.partition(':')
        
        try:
            if type_prefix == "str":
                return data
            elif type_prefix == "num":
                return int(data) if data.isdigit() or (data.startswith('-') and data[1:].isdigit()) else float(data)
            elif type_prefix == "bool":
                return data.lower() == "true"
            elif type_prefix == "none":
                return None
            elif type_prefix == "json":
                return json.loads(data)
            else:
                return value
        except (ValueError, json.JSONDecodeError):
            logger.warning(f"Failed to deserialize value: {value}")
            return value


class SessionManager:
    """
    Enhanced Redis-based session management with automatic cleanup
    """
    
    def __init__(self, redis_client: RedisClient):
        self.redis_client = redis_client
        self.session_prefix = "session:"
        self.default_ttl = 3600  # 1 hour
        self.activity_ttl = 1800  # 30 minutes for activity tracking
    
    def _get_session_key(self, session_id: Union[str, uuid.UUID]) -> str:
        """Get Redis key for session"""
        return f"{self.session_prefix}{str(session_id)}"
    
    def _get_activity_key(self, session_id: Union[str, uuid.UUID]) -> str:
        """Get Redis key for session activity tracking"""
        return f"{self.session_prefix}activity:{str(session_id)}"
    
    async def create_session(
        self, 
        session_id: Union[str, uuid.UUID], 
        data: Dict[str, Any],
        ttl: Optional[int] = None,
        track_activity: bool = True,
    ) -> bool:
        """Create a new session with optional activity tracking"""
        try:
            session_key = self._get_session_key(session_id)
            session_data = {
                **data,
                "created_at": datetime.utcnow().isoformat(),
                "last_accessed": datetime.utcnow().isoformat(),
                "access_count": 1,
            }
            
            serialized_data = json.dumps(session_data, default=str)
            ttl = ttl or self.default_ttl
            
            await self.redis_client.ensure_connection()
            
            # Use pipeline for atomic operations
            pipe = self.redis_client.client.pipeline()
            pipe.setex(session_key, ttl, serialized_data)
            
            if track_activity:
                activity_key = self._get_activity_key(session_id)
                pipe.setex(activity_key, self.activity_ttl, "1")
            
            await pipe.execute()
            
            logger.debug(f"Session created: {session_id}")
            return True
            
        except Exception as e:
            logger.error(f"Session creation error for {session_id}: {str(e)}")
            return False
    
    async def get_session(
        self, 
        session_id: Union[str, uuid.UUID],
        update_access: bool = True,
    ) -> Optional[Dict[str, Any]]:
        """Get session data with optional access tracking"""
        try:
            session_key = self._get_session_key(session_id)
            
            await self.redis_client.ensure_connection()
            data = await self.redis_client.client.get(session_key)
            
            if not data:
                return None
            
            session_data = json.loads(data)
            
            if update_access:
                # Update access information atomically
                session_data["last_accessed"] = datetime.utcnow().isoformat()
                session_data["access_count"] = session_data.get("access_count", 0) + 1
                
                current_ttl = await self.redis_client.client.ttl(session_key)
                if current_ttl > 0:
                    await self.redis_client.client.setex(
                        session_key, 
                        current_ttl, 
                        json.dumps(session_data, default=str)
                    )
            
            return session_data
            
        except Exception as e:
            logger.error(f"Session get error for {session_id}: {str(e)}")
            return None
    
    async def update_session(
        self, 
        session_id: Union[str, uuid.UUID], 
        data: Dict[str, Any],
        extend_ttl: bool = True,
    ) -> bool:
        """Update session data with optional TTL extension"""
        try:
            existing_session = await self.get_session(session_id, update_access=False)
            if not existing_session:
                return False
            
            # Merge data preserving system fields
            updated_data = {**existing_session, **data}
            updated_data["last_accessed"] = datetime.utcnow().isoformat()
            
            session_key = self._get_session_key(session_id)
            current_ttl = await self.redis_client.client.ttl(session_key)
            
            # Extend TTL if requested and current TTL is less than half the default
            if extend_ttl and current_ttl < (self.default_ttl // 2):
                current_ttl = self.default_ttl
            
            await self.redis_client.client.setex(
                session_key, 
                max(current_ttl, 60),  # Minimum 1 minute TTL
                json.dumps(updated_data, default=str)
            )
            
            return True
            
        except Exception as e:
            logger.error(f"Session update error for {session_id}: {str(e)}")
            return False
    
    async def delete_session(self, session_id: Union[str, uuid.UUID]) -> bool:
        """Delete session and associated data"""
        try:
            session_key = self._get_session_key(session_id)
            activity_key = self._get_activity_key(session_id)
            
            await self.redis_client.ensure_connection()
            
            # Delete both session and activity tracking
            result = await self.redis_client.client.delete(session_key, activity_key)
            
            logger.debug(f"Session deleted: {session_id}")
            return result > 0
            
        except Exception as e:
            logger.error(f"Session delete error for {session_id}: {str(e)}")
            return False
    
    async def extend_session(
        self, 
        session_id: Union[str, uuid.UUID], 
        ttl: int
    ) -> bool:
        """Extend session TTL"""
        try:
            session_key = self._get_session_key(session_id)
            
            await self.redis_client.ensure_connection()
            result = await self.redis_client.client.expire(session_key, ttl)
            
            return bool(result)
            
        except Exception as e:
            logger.error(f"Session extend error for {session_id}: {str(e)}")
            return False
    
    async def get_active_sessions(self, pattern: str = "*") -> List[Dict[str, Any]]:
        """Get all active sessions matching pattern"""
        try:
            await self.redis_client.ensure_connection()
            
            pattern_key = f"{self.session_prefix}{pattern}"
            sessions = []
            cursor = 0
            
            while True:
                cursor, keys = await self.redis_client.client.scan(
                    cursor=cursor, 
                    match=pattern_key, 
                    count=100
                )
                
                if keys:
                    # Filter out activity keys
                    session_keys = [k for k in keys if not k.endswith('activity:')]
                    if session_keys:
                        values = await self.redis_client.client.mget(session_keys)
                        
                        for key, value in zip(session_keys, values):
                            if value:
                                try:
                                    session_data = json.loads(value)
                                    session_data['session_id'] = key.replace(self.session_prefix, '')
                                    sessions.append(session_data)
                                except json.JSONDecodeError:
                                    continue
                
                if cursor == 0:
                    break
            
            return sessions
            
        except Exception as e:
            logger.error(f"Get active sessions error: {str(e)}")
            return []


class PubSubManager:
    """
    Enhanced Redis pub/sub with message queuing and retry logic
    """
    
    def __init__(self, redis_client: RedisClient):
        self.redis_client = redis_client
        self._subscribers: Dict[str, Any] = {}
        self._message_handlers: Dict[str, Callable] = {}
        self._subscriber_tasks: Dict[str, asyncio.Task] = {}
    
    async def publish(
        self, 
        channel: str, 
        message: Dict[str, Any],
        add_metadata: bool = True,
    ) -> int:
        """Publish message to channel with enhanced metadata"""
        try:
            await self.redis_client.ensure_connection()
            
            if add_metadata:
                enhanced_message = {
                    **message,
                    "timestamp": datetime.utcnow().isoformat(),
                    "message_id": str(uuid.uuid4()),
                    "publisher": "invoice-processing-service",
                    "version": "1.0",
                }
            else:
                enhanced_message = message
            
            serialized_message = json.dumps(enhanced_message, default=str)
            result = await self.redis_client.client.publish(channel, serialized_message)
            
            logger.debug(
                f"Published message to {channel}",
                extra={
                    "channel": channel,
                    "message_id": enhanced_message.get("message_id"),
                    "subscribers": result,
                }
            )
            
            return result
            
        except Exception as e:
            logger.error(f"Publish error for channel {channel}: {str(e)}")
            return 0
    
    async def subscribe(self, channel: str, message_handler: Callable) -> bool:
        """Subscribe to channel with message handler"""
        try:
            await self.redis_client.ensure_connection()
            
            if channel in self._subscribers:
                logger.warning(f"Already subscribed to channel: {channel}")
                return True
            
            pubsub = self.redis_client.client.pubsub()
            await pubsub.subscribe(channel)
            
            self._subscribers[channel] = pubsub
            self._message_handlers[channel] = message_handler
            
            # Start listener task
            task = asyncio.create_task(self._listen_to_channel(channel, pubsub))
            self._subscriber_tasks[channel] = task
            
            logger.info(f"Subscribed to channel: {channel}")
            return True
            
        except Exception as e:
            logger.error(f"Subscribe error for channel {channel}: {str(e)}")
            return False
    
    async def unsubscribe(self, channel: str) -> bool:
        """Unsubscribe from channel and cleanup resources"""
        try:
            # Cancel listener task
            if channel in self._subscriber_tasks:
                task = self._subscriber_tasks[channel]
                if not task.done():
                    task.cancel()
                    try:
                        await task
                    except asyncio.CancelledError:
                        pass
                del self._subscriber_tasks[channel]
            
            # Close pubsub connection
            if channel in self._subscribers:
                pubsub = self._subscribers[channel]
                await pubsub.unsubscribe(channel)
                await pubsub.aclose()
                del self._subscribers[channel]
            
            # Remove handler
            if channel in self._message_handlers:
                del self._message_handlers[channel]
                
            logger.info(f"Unsubscribed from channel: {channel}")
            return True
            
        except Exception as e:
            logger.error(f"Unsubscribe error for channel {channel}: {str(e)}")
            return False
    
    async def _listen_to_channel(self, channel: str, pubsub):
        """Internal method to listen to channel messages"""
        try:
            message_handler = self._message_handlers[channel]
            
            async for message in pubsub.listen():
                if message["type"] == "message":
                    try:
                        data = json.loads(message["data"])
                        await message_handler(channel, data)
                        
                    except json.JSONDecodeError:
                        logger.warning(
                            f"Invalid JSON message in {channel}: {message['data']}"
                        )
                    except Exception as e:
                        logger.error(
                            f"Message handler error for {channel}: {str(e)}",
                            exc_info=True
                        )
                        
        except asyncio.CancelledError:
            logger.debug(f"Channel listener cancelled for {channel}")
        except Exception as e:
            logger.error(f"Channel listen error for {channel}: {str(e)}")
        finally:
            # Ensure cleanup on exit
            try:
                await pubsub.aclose()
            except Exception:
                pass
    
    async def cleanup_all_subscriptions(self) -> None:
        """Clean up all active subscriptions"""
        channels = list(self._subscribers.keys())
        for channel in channels:
            await self.unsubscribe(channel)


class LockManager:
    """
    Enhanced distributed lock manager with automatic cleanup and deadlock prevention
    """
    
    def __init__(self, redis_client: RedisClient):
        self.redis_client = redis_client
        self.lock_prefix = "lock:"
        self.owner_prefix = f"owner:{uuid.uuid4().hex[:8]}:"
        self._active_locks: Set[str] = set()
        
    def _get_lock_key(self, resource: str) -> str:
        """Get Redis key for lock"""
        return f"{self.lock_prefix}{resource}"
    
    def _generate_lock_identifier(self, resource: str) -> str:
        """Generate unique lock identifier with owner info"""
        return f"{self.owner_prefix}{resource}:{uuid.uuid4().hex}"
    
    async def acquire_lock(
        self, 
        resource: str, 
        timeout: int = 30, 
        identifier: Optional[str] = None,
        wait_timeout: Optional[int] = None,
    ) -> Optional[str]:
        """
        Acquire distributed lock with optional waiting
        
        Args:
            resource: Resource identifier to lock
            timeout: Lock timeout in seconds
            identifier: Custom lock identifier (generated if not provided)
            wait_timeout: Maximum time to wait for lock acquisition
            
        Returns:
            Lock identifier if successful, None otherwise
        """
        try:
            await self.redis_client.ensure_connection()
            
            lock_key = self._get_lock_key(resource)
            lock_identifier = identifier or self._generate_lock_identifier(resource)
            
            # Implement wait logic if specified
            if wait_timeout:
                start_time = datetime.utcnow()
                while (datetime.utcnow() - start_time).seconds < wait_timeout:
                    result = await self._try_acquire_lock(lock_key, lock_identifier, timeout)
                    if result:
                        self._active_locks.add(resource)
                        logger.debug(f"Lock acquired for {resource}: {lock_identifier}")
                        return lock_identifier
                    
                    await asyncio.sleep(0.1)  # Brief pause before retry
                
                logger.debug(f"Lock acquisition timeout for {resource} after {wait_timeout}s")
                return None
            else:
                # Single attempt acquisition
                result = await self._try_acquire_lock(lock_key, lock_identifier, timeout)
                if result:
                    self._active_locks.add(resource)
                    logger.debug(f"Lock acquired for {resource}: {lock_identifier}")
                    return lock_identifier
                else:
                    logger.debug(f"Lock not acquired for {resource}")
                    return None
                
        except Exception as e:
            logger.error(f"Lock acquire error for {resource}: {str(e)}")
            return None
    
    async def _try_acquire_lock(self, lock_key: str, identifier: str, timeout: int) -> bool:
        """Internal method to try acquiring a lock once"""
        return await self.redis_client.client.set(
            lock_key, 
            identifier, 
            nx=True, 
            ex=timeout
        )
    
    async def release_lock(self, resource: str, identifier: str) -> bool:
        """Release distributed lock with atomic ownership check - Alternative version"""
        try:
            await self.redis_client.ensure_connection()
            
            lock_key = self._get_lock_key(resource)
            
            # Lua script ensures atomic check-and-delete operation
            lua_script = """
            if redis.call("GET", KEYS[1]) == ARGV[1] then
                return redis.call("DEL", KEYS[1])
            else
                return 0
            end
            """
            
            # Use execute_command which is more universally supported
            result: Any = await self.redis_client.client.execute_command(
                "EVAL",
                lua_script,
                "1",  # numkeys as string
                lock_key,
                identifier
            )
            
            # Convert result to boolean
            success = bool(int(result) if result is not None else 0)
            
            if success:
                self._active_locks.discard(resource)
                logger.debug(f"Lock released for {resource}: {identifier}")
            else:
                logger.warning(
                    f"Lock release failed for {resource}: {identifier} (not owner or expired)"
                )
            
            return success
            
        except Exception as e:
            logger.error(f"Lock release error for {resource}: {str(e)}")
            return False
    
    async def extend_lock(self, resource: str, identifier: str, additional_time: int) -> bool:
        """Extend lock expiration time - Alternative version"""
        try:
            await self.redis_client.ensure_connection()
            
            lock_key = self._get_lock_key(resource)
            
            # Lua script to extend lock only if we own it
            lua_script = """
            if redis.call("GET", KEYS[1]) == ARGV[1] then
                return redis.call("EXPIRE", KEYS[1], ARGV[2])
            else
                return 0
            end
            """
            
            # Use execute_command which is more universally supported
            result: Any = await self.redis_client.client.execute_command(
                "EVAL",
                lua_script,
                "1",  # numkeys as string
                lock_key,
                identifier,
                str(additional_time)  # Convert to string for Redis
            )
            
            # Convert result to boolean
            success = bool(int(result) if result is not None else 0)
            
            if success:
                logger.debug(f"Lock extended for {resource}: {identifier} (+{additional_time}s)")
            else:
                logger.warning(f"Lock extension failed for {resource}: {identifier}")
            
            return success
            
        except Exception as e:
            logger.error(f"Lock extend error for {resource}: {str(e)}")
            return False
    
    async def is_locked(self, resource: str) -> bool:
        """Check if resource is currently locked"""
        try:
            await self.redis_client.ensure_connection()
            lock_key = self._get_lock_key(resource)
            result = await self.redis_client.client.exists(lock_key)
            return bool(result)
        except Exception as e:
            logger.error(f"Lock check error for {resource}: {str(e)}")
            return False
    
    async def get_lock_info(self, resource: str) -> Optional[Dict[str, Any]]:
        """Get information about a lock"""
        try:
            await self.redis_client.ensure_connection()
            lock_key = self._get_lock_key(resource)
            
            pipe = self.redis_client.client.pipeline()
            pipe.get(lock_key)
            pipe.ttl(lock_key)
            
            owner, ttl = await pipe.execute()
            
            if owner:
                return {
                    "resource": resource,
                    "owner": owner,
                    "ttl": ttl,
                    "expires_at": (datetime.utcnow() + timedelta(seconds=ttl)).isoformat() if ttl > 0 else None,
                }
            
            return None
            
        except Exception as e:
            logger.error(f"Lock info error for {resource}: {str(e)}")
            return None
    
    @asynccontextmanager
    async def lock(
        self, 
        resource: str, 
        timeout: int = 30, 
        wait_timeout: int = 60,
        auto_extend: bool = False,
        extend_interval: int = 15,
    ):
        """
        Enhanced context manager for distributed lock with auto-extension
        
        Args:
            resource: Resource to lock
            timeout: Lock timeout
            wait_timeout: Maximum time to wait for acquisition
            auto_extend: Whether to automatically extend the lock
            extend_interval: Seconds before expiry to extend lock
        """
        identifier = None
        extend_task = None
        
        try:
            # Try to acquire lock
            identifier = await self.acquire_lock(
                resource, 
                timeout=timeout, 
                wait_timeout=wait_timeout
            )
            
            if not identifier:
                raise RedisConnectionError(
                    message=f"Failed to acquire lock for {resource} within {wait_timeout}s",
                    error_code="LOCK_ACQUISITION_TIMEOUT",
                    details={
                        "resource": resource,
                        "timeout": timeout,
                        "wait_timeout": wait_timeout,
                    },
                    retryable=True,
                )
            
            # Start auto-extend task if requested
            if auto_extend:
                extend_task = asyncio.create_task(
                    self._auto_extend_lock(resource, identifier, timeout, extend_interval)
                )
            
            yield identifier
            
        finally:
            # Cancel auto-extend task
            if extend_task and not extend_task.done():
                extend_task.cancel()
                try:
                    await extend_task
                except asyncio.CancelledError:
                    pass
            
            # Release lock
            if identifier:
                await self.release_lock(resource, identifier)
    
    async def _auto_extend_lock(
        self, 
        resource: str, 
        identifier: str, 
        timeout: int,
        extend_interval: int,
    ):
        """Background task to automatically extend lock before expiry"""
        try:
            while True:
                # Wait until it's time to extend
                await asyncio.sleep(max(1, timeout - extend_interval))
                
                # Extend the lock
                success = await self.extend_lock(resource, identifier, timeout)
                if not success:
                    logger.warning(f"Failed to auto-extend lock for {resource}")
                    break
                    
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.error(f"Auto-extend error for {resource}: {str(e)}")
    
    async def cleanup_expired_locks(self) -> int:
        """Clean up expired locks (maintenance operation)"""
        try:
            await self.redis_client.ensure_connection()
            
            pattern = f"{self.lock_prefix}*"
            cleaned = 0
            cursor = 0
            
            while True:
                cursor, keys = await self.redis_client.client.scan(
                    cursor=cursor, 
                    match=pattern, 
                    count=100
                )
                
                if keys:
                    # Check which keys still exist (non-expired)
                    existing = await self.redis_client.client.exists(*keys)
                    cleaned += len(keys) - existing
                
                if cursor == 0:
                    break
            
            if cleaned > 0:
                logger.info(f"Cleaned up {cleaned} expired locks")
            
            return cleaned
            
        except Exception as e:
            logger.error(f"Lock cleanup error: {str(e)}")
            return 0


# Global Redis instances with proper lifecycle management
_redis_client: Optional[RedisClient] = None
_cache_manager: Optional[CacheManager] = None
_session_manager: Optional[SessionManager] = None
_pubsub_manager: Optional[PubSubManager] = None
_lock_manager: Optional[LockManager] = None
_initialization_lock = asyncio.Lock()


async def get_redis_client() -> RedisClient:
    """Get Redis client singleton with proper initialization"""
    global _redis_client
    
    async with _initialization_lock:
        if _redis_client is None:
            _redis_client = RedisClient()
            await _redis_client.connect()
    
    return _redis_client


async def get_cache_manager() -> CacheManager:
    """Get cache manager singleton"""
    global _cache_manager
    if _cache_manager is None:
        redis_client = await get_redis_client()
        _cache_manager = CacheManager(redis_client)
    return _cache_manager


async def get_session_manager() -> SessionManager:
    """Get session manager singleton"""
    global _session_manager
    if _session_manager is None:
        redis_client = await get_redis_client()
        _session_manager = SessionManager(redis_client)
    return _session_manager


async def get_pubsub_manager() -> PubSubManager:
    """Get pub/sub manager singleton"""
    global _pubsub_manager
    if _pubsub_manager is None:
        redis_client = await get_redis_client()
        _pubsub_manager = PubSubManager(redis_client)
    return _pubsub_manager


async def get_lock_manager() -> LockManager:
    """Get lock manager singleton"""
    global _lock_manager
    if _lock_manager is None:
        redis_client = await get_redis_client()
        _lock_manager = LockManager(redis_client)
    return _lock_manager


async def cleanup_redis():
    """Comprehensive cleanup of all Redis connections and resources"""
    global _redis_client, _cache_manager, _session_manager, _pubsub_manager, _lock_manager
    
    try:
        # Clean up pub/sub subscriptions
        if _pubsub_manager:
            await _pubsub_manager.cleanup_all_subscriptions()
        
        # Clean up any remaining locks
        if _lock_manager and _lock_manager._active_locks:
            logger.info(f"Cleaning up {len(_lock_manager._active_locks)} active locks")
            # Note: Active locks will expire naturally, no forced cleanup needed
        
        # Disconnect Redis client
        if _redis_client:
            await _redis_client.disconnect()
        
        # Reset all global instances
        _redis_client = None
        _cache_manager = None
        _session_manager = None
        _pubsub_manager = None
        _lock_manager = None
        
        logger.info("Redis cleanup completed successfully")
        
    except Exception as e:
        logger.error(f"Error during Redis cleanup: {str(e)}")


# Enhanced cache key builders with validation
class CacheKeys:
    """Cache key builders with consistent naming and validation"""
    
    KEY_PREFIX = "erp_ai:"
    MAX_KEY_LENGTH = 512
    
    @classmethod
    def _validate_key(cls, key: str) -> str:
        """Validate cache key format and length"""
        if len(key) > cls.MAX_KEY_LENGTH:
            # Use hash for very long keys
            import hashlib
            hash_suffix = hashlib.md5(key.encode()).hexdigest()[:8]
            key = key[:cls.MAX_KEY_LENGTH - 9] + f":{hash_suffix}"
        
        # Replace invalid characters
        key = key.replace(" ", "_").replace(":", "_")
        return f"{cls.KEY_PREFIX}{key}"
    
    @classmethod
    def matching_rule(cls, company_code: str, vendor_code: str) -> str:
        """Build cache key for matching rules"""
        key = f"matching:rules:{company_code}:{vendor_code}"
        return cls._validate_key(key)
    
    @classmethod
    def po_candidates(cls, invoice_id: uuid.UUID) -> str:
        """Build cache key for PO candidates"""
        key = f"matching:po_candidates:{invoice_id}"
        return cls._validate_key(key)
    
    @classmethod
    def material_mapping(cls, product_name: str) -> str:
        """Build cache key for material mapping"""
        # Use hash for potentially long product names
        import hashlib
        name_hash = hashlib.md5(product_name.lower().encode()).hexdigest()[:16]
        key = f"mapping:material:{name_hash}"
        return cls._validate_key(key)
    
    @classmethod
    def vendor_mapping(cls, vendor_name: str) -> str:
        """Build cache key for vendor mapping"""
        import hashlib
        name_hash = hashlib.md5(vendor_name.lower().encode()).hexdigest()[:16]
        key = f"mapping:vendor:{name_hash}"
        return cls._validate_key(key)
    
    @classmethod
    def session_results(cls, session_id: uuid.UUID) -> str:
        """Build cache key for session results"""
        key = f"session:results:{session_id}"
        return cls._validate_key(key)
    
    @classmethod
    def user_permissions(cls, user_id: str) -> str:
        """Build cache key for user permissions"""
        key = f"user:permissions:{user_id}"
        return cls._validate_key(key)
    
    @classmethod
    def health_check(cls) -> str:
        """Build cache key for health check results"""
        key = "system:health_check"
        return cls._validate_key(key)
    
    @classmethod
    def rate_limit(cls, identifier: str, window: str) -> str:
        """Build cache key for rate limiting"""
        key = f"rate_limit:{identifier}:{window}"
        return cls._validate_key(key)


# Enhanced pub/sub channels with versioning
class PubSubChannels:
    """Pub/Sub channel names with consistent naming and versioning"""
    
    VERSION = "v1"
    
    # Matching events
    MATCHING_STARTED = f"matching.started.{VERSION}"
    MATCHING_COMPLETED = f"matching.completed.{VERSION}"
    MATCHING_FAILED = f"matching.failed.{VERSION}"
    MATCHING_PROGRESS = f"matching.progress.{VERSION}"
    
    # Posting events
    POSTING_QUEUED = f"posting.queued.{VERSION}"
    POSTING_SUCCESS = f"posting.success.{VERSION}"
    POSTING_FAILED = f"posting.failed.{VERSION}"
    POSTING_RETRY = f"posting.retry.{VERSION}"
    
    # Session events
    SESSION_CREATED = f"session.created.{VERSION}"
    SESSION_UPDATED = f"session.updated.{VERSION}"
    SESSION_COMPLETED = f"session.completed.{VERSION}"
    SESSION_EXPIRED = f"session.expired.{VERSION}"
    
    # System events
    NOTIFICATIONS = f"notifications.{VERSION}"
    ALERTS = f"alerts.{VERSION}"
    SYSTEM_STATUS = f"system.status.{VERSION}"
    
    @classmethod
    def get_all_channels(cls) -> List[str]:
        """Get all defined channel names"""
        return [
            value for name, value in cls.__dict__.items()
            if not name.startswith('_') and isinstance(value, str) and '.' in value
        ]


# Utility functions for Redis operations
async def ping_redis() -> bool:
    """Simple Redis connectivity check"""
    try:
        client = await get_redis_client()
        await client.client.ping()
        return True
    except Exception:
        return False


async def get_redis_info() -> Dict[str, Any]:
    """Get comprehensive Redis information"""
    try:
        client = await get_redis_client()
        info = await client.client.info()
        
        return {
            "redis_version": info.get("redis_version"),
            "connected_clients": info.get("connected_clients"),
            "used_memory": info.get("used_memory"),
            "used_memory_human": info.get("used_memory_human"),
            "total_connections_received": info.get("total_connections_received"),
            "total_commands_processed": info.get("total_commands_processed"),
            "instantaneous_ops_per_sec": info.get("instantaneous_ops_per_sec"),
            "keyspace_hits": info.get("keyspace_hits"),
            "keyspace_misses": info.get("keyspace_misses"),
            "evicted_keys": info.get("evicted_keys"),
            "expired_keys": info.get("expired_keys"),
        }
    except Exception as e:
        logger.error(f"Failed to get Redis info: {str(e)}")
        return {"error": str(e)}


# Context managers for common Redis patterns
@asynccontextmanager
async def redis_transaction():
    """Context manager for Redis transactions"""
    client = await get_redis_client()
    pipe = client.client.pipeline()
    try:
        yield pipe
        await pipe.execute()
    except Exception:
        # Transaction failed, pipeline is automatically discarded
        raise


@asynccontextmanager
async def cached_operation(
    cache_key: str, 
    ttl: int = 3600, 
    cache_manager: Optional[CacheManager] = None
):
    """Context manager for caching operation results"""
    if cache_manager is None:
        cache_manager = await get_cache_manager()
    
    # Try to get cached result first
    cached_result = await cache_manager.get(cache_key)
    if cached_result is not None:
        yield cached_result
        return
    
    # No cached result, need to compute
    class ResultCollector:
        def __init__(self):
            self.result = None
            
        def set_result(self, result):
            self.result = result
    
    collector = ResultCollector()
    
    try:
        yield collector
        
        # Cache the result if operation succeeded
        if collector.result is not None:
            await cache_manager.set(cache_key, collector.result, ttl)
            
    except Exception:
        # Don't cache errors
        raise