"""
Base Cache Module

Provides generic caching infrastructure with statistics tracking
for the matching process optimization.

Features:
- Type-safe generic caching (BaseCache[T])
- Automatic statistics tracking (hit rate, total requests)
- Memory-efficient storage
- Thread-safe operations (future enhancement)

Phase 1 Implementation - Foundation Layer
"""

from dataclasses import dataclass
from typing import Any, Dict, Generic, Optional, TypeVar

from app.utils.logging import get_logger

logger = get_logger(__name__)

# Generic type for cached values
T = TypeVar("T")


@dataclass
class CacheStatistics:
    """
    Statistics for cache performance tracking
    
    Attributes:
        hits: Number of successful cache retrievals
        misses: Number of cache misses (key not found)
        puts: Number of items added to cache
        total_requests: Total number of get() calls
    """

    hits: int = 0
    misses: int = 0
    puts: int = 0

    @property
    def total_requests(self) -> int:
        """Total number of cache access requests"""
        return self.hits + self.misses

    @property
    def hit_rate(self) -> float:
        """
        Calculate cache hit rate percentage
        
        Returns:
            Hit rate as percentage (0-100), or 0 if no requests
        """
        if self.total_requests == 0:
            return 0.0
        return (self.hits / self.total_requests) * 100


class BaseCache(Generic[T]):
    """
    Generic base cache implementation with statistics tracking
    
    Features:
    - Type-safe storage with generics
    - Automatic hit/miss tracking
    - Memory usage estimation
    - Simple dict-based storage (in-memory)
    
    Usage:
        >>> cache = BaseCache[Dict[str, Any]]("invoices")
        >>> cache.put("inv_123", {"amount": 1000})
        >>> invoice = cache.get("inv_123")
        >>> print(cache.get_stats())
    
    Type Parameters:
        T: Type of values stored in the cache
    """

    def __init__(self, name: str):
        """
        Initialize cache with a name for logging/debugging
        
        Args:
            name: Descriptive name for this cache instance
        """
        self.name = name
        self._store: Dict[str, T] = {}
        self._stats = CacheStatistics()
        self.logger = get_logger(f"{__name__}.{name}")

    def put(self, key: str, value: T) -> None:
        """
        Store a value in the cache
        
        Args:
            key: Cache key (must be unique)
            value: Value to store
        """
        self._store[key] = value
        self._stats.puts += 1
        
        self.logger.debug(
            f"Cache PUT: {self.name}[{key}] | Total items: {len(self._store)}"
        )

    def get(self, key: str) -> Optional[T]:
        """
        Retrieve a value from the cache
        
        Args:
            key: Cache key to lookup
            
        Returns:
            Cached value if found, None otherwise
        """
        if key in self._store:
            self._stats.hits += 1
            self.logger.debug(f"Cache HIT: {self.name}[{key}]")
            return self._store[key]
        
        self._stats.misses += 1
        self.logger.debug(f"Cache MISS: {self.name}[{key}]")
        return None

    def has(self, key: str) -> bool:
        """
        Check if a key exists in the cache (without counting as hit/miss)
        
        Args:
            key: Cache key to check
            
        Returns:
            True if key exists, False otherwise
        """
        return key in self._store

    def get_all(self) -> Dict[str, T]:
        """
        Get all cached items (useful for bulk operations)
        
        Returns:
            Dictionary of all cached key-value pairs
        """
        return self._store.copy()

    def clear(self) -> None:
        """Clear all cached items and reset statistics"""
        item_count = len(self._store)
        self._store.clear()
        
        self.logger.info(
            f"Cache CLEARED: {self.name} | Removed {item_count} items"
        )

    def size(self) -> int:
        """
        Get the number of items in the cache
        
        Returns:
            Number of cached items
        """
        return len(self._store)

    def get_stats(self) -> Dict[str, Any]:
        """
        Get comprehensive cache statistics
        
        Returns:
            Dictionary containing:
            - name: Cache name
            - size: Number of items
            - hits/misses/puts: Operation counts
            - hit_rate: Percentage of successful retrievals
            - total_requests: Total get() calls
        """
        return {
            "name": self.name,
            "size": len(self._store),
            "hits": self._stats.hits,
            "misses": self._stats.misses,
            "puts": self._stats.puts,
            "hit_rate": f"{self._stats.hit_rate:.1f}%",
            "total_requests": self._stats.total_requests,
        }

    def reset_stats(self) -> None:
        """Reset statistics counters (keeps cached data)"""
        self._stats = CacheStatistics()
        self.logger.debug(f"Statistics reset for cache: {self.name}")

    def __repr__(self) -> str:
        """String representation for debugging"""
        return (
            f"<BaseCache(name='{self.name}', size={len(self._store)}, "
            f"hit_rate={self._stats.hit_rate:.1f}%)>"
        )

    def __len__(self) -> int:
        """Support len() operation"""
        return len(self._store)

    def __contains__(self, key: str) -> bool:
        """Support 'in' operator"""
        return key in self._store