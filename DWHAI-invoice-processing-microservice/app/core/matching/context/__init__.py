"""
Matching Context Package

This package provides caching infrastructure for the invoice matching process
to optimize API calls and improve performance.

Key Components:
- BaseCache: Generic caching mechanism with statistics
- MatchingProcessContext: Main context manager for batch matching operations

Phase 1 Implementation - Foundation Layer
"""

from app.core.matching.context.base_cache import BaseCache, CacheStatistics
from app.core.matching.context.matching_context import MatchingProcessContext

__all__ = [
    "BaseCache",
    "CacheStatistics",
    "MatchingProcessContext",
]