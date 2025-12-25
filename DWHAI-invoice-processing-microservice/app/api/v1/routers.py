# app/api/v1/routers.py

"""
API v1 Router Configuration

Centralized router configuration for all v1 API endpoints.
This file combines all endpoint modules into a single API router.
"""

from fastapi import APIRouter

from app.api.v1.endpoints.inbound import endpoint_matching_execution
from app.api.v1.endpoints.outbound import matching_results_reader
from app.api.v1.endpoints import endpoint_match_config
from app.api.v1.endpoints import endpoint_match_rule
from app.api.v1.endpoints import endpoint_match_tolerance  

# Create main API router
api_router = APIRouter()


api_router.include_router(endpoint_matching_execution.router)
api_router.include_router(matching_results_reader.router)
api_router.include_router(endpoint_match_config.router)
api_router.include_router(endpoint_match_rule.router)
api_router.include_router(endpoint_match_tolerance.router)
