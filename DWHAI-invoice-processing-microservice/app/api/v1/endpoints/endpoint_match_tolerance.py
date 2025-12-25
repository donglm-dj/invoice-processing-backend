# ============================================================================
# FILE: app/api/v1/endpoints/endpoint_match_tolerance.py
# ============================================================================
"""
Match Tolerance API Endpoints
"""

from typing import List
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_database
from app.database.schemas import (
    MatchTolerance,
    MatchToleranceCreate,
    MatchToleranceUpdate,
)
from app.services.service_match_tolerance import MatchToleranceService
from app.utils.exceptions import DataAccessError, NotFoundError

router = APIRouter(prefix="/matching/tolerance", tags=["Matching Tolerance"])


@router.post(
    "/",
    response_model=MatchTolerance,
    status_code=status.HTTP_201_CREATED,
    summary="Create Match Tolerance",
)
def create_tolerance(
    tolerance_data: MatchToleranceCreate,
    db: Session = Depends(get_database),
    current_user: str = Depends(get_current_user),
):
    """
    Create a new match tolerance.

    Parameters:
    - **rule_id**: ID of the match rule
    - **field_name**: Name of the field (e.g., 'amount', 'date', 'quantity')
    - **tolerance_type**: Type of tolerance (percentage, absolute, exact)
    - **tolerance_value**: Tolerance value (optional for exact matching)
    - **is_mandatory**: Whether this tolerance is mandatory for matching
    - **weight**: Weight of this tolerance in scoring (0-10)
    """
    try:
        service = MatchToleranceService(db)
        return service.create_tolerance(tolerance_data, current_user)
    except DataAccessError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e)
        )


@router.get(
    "/{tolerance_id}",
    response_model=MatchTolerance,
    summary="Get Match Tolerance by ID",
)
def get_tolerance(
    tolerance_id: UUID,
    db: Session = Depends(get_database),
    current_user: str = Depends(get_current_user),
):
    """
    Get tolerance configuration by ID.
    """
    try:
        service = MatchToleranceService(db)
        return service.get_tolerance_by_id(tolerance_id)
    except NotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e)
        )


@router.get(
    "/rule/{rule_id}",
    response_model=List[MatchTolerance],
    summary="Get Tolerances by Rule ID",
)
def get_tolerances_by_rule(
    rule_id: UUID,
    db: Session = Depends(get_database),
    current_user: str = Depends(get_current_user),
):
    """
    Get all tolerance configurations for a specific rule.
    """
    try:
        service = MatchToleranceService(db)
        return service.get_tolerances_by_rule(rule_id)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e)
        )


@router.put(
    "/{tolerance_id}",
    response_model=MatchTolerance,
    summary="Update Match Tolerance",
)
def update_tolerance(
    tolerance_id: UUID,
    tolerance_data: MatchToleranceUpdate,
    db: Session = Depends(get_database),
    current_user: str = Depends(get_current_user),
):
    """
    Update existing match tolerance.

    Can update:
    - field_name
    - tolerance_type
    - tolerance_value
    - is_mandatory
    - weight
    """
    try:
        service = MatchToleranceService(db)
        return service.update_tolerance(tolerance_id, tolerance_data, current_user)
    except NotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except DataAccessError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e)
        )


@router.delete(
    "/{tolerance_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete Match Tolerance",
)
def delete_tolerance(
    tolerance_id: UUID,
    db: Session = Depends(get_database),
    current_user: str = Depends(get_current_user),
):
    """
    Soft delete match tolerance.
    """
    try:
        service = MatchToleranceService(db)
        service.delete_tolerance(tolerance_id, current_user)
    except NotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e)
        )


@router.post(
    "/rule/{rule_id}/bulk-update",
    response_model=List[MatchTolerance],
    summary="Bulk Update Tolerances",
)
def bulk_update_tolerances(
    rule_id: UUID,
    tolerances: List[MatchToleranceUpdate],
    db: Session = Depends(get_database),
    current_user: str = Depends(get_current_user),
):
    """
    Bulk update tolerances for a specific rule.

    This will update existing tolerances in order.
    The number of updates should match the number of existing tolerances.

    Example:
    ```json
    [
        {
            "tolerance_value": 5.0,
            "weight": 2.0
        },
        {
            "tolerance_value": 10.0,
            "is_mandatory": false
        }
    ]
    ```
    """
    try:
        service = MatchToleranceService(db)
        return service.bulk_update_tolerances(rule_id, tolerances, current_user)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e)
        )