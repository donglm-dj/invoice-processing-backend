# ============================================================================
# FILE: app/api/v1/endpoints/endpoint_match_rule.py
# ============================================================================
"""
Match Rule API Endpoints
"""

from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_database
from app.database.schemas import (
    MatchRule,
    MatchRuleCreate,
    MatchRuleUpdate,
    MatchTolerance,
    MatchToleranceCreate,
)
from app.services.service_match_rule import MatchRuleService
from app.utils.exceptions import DataAccessError, NotFoundError, ValidationError

router = APIRouter(prefix="/matching/rules", tags=["Matching Rules"])


@router.post(
    "/",
    response_model=MatchRule,
    status_code=status.HTTP_201_CREATED,
    summary="Create Match Rule",
)
def create_rule(
    rule_data: MatchRuleCreate,
    db: Session = Depends(get_database),
    current_user: str = Depends(get_current_user),
):
    """
    Create a new match rule with optional tolerances.

    Parameters:
    - **rule_code**: Unique rule code
    - **rule_name**: Rule name
    - **description**: Optional description
    - **company_code**: Company filter (optional)
    - **branch_code**: Branch filter (optional)
    - **department_code**: Department filter (optional)
    - **team_code**: Team filter (optional)
    - **invoice_type**: Invoice type filter (optional)
    - **matching_type**: 2way or 3way matching
    - **priority_order**: Priority for rule application
    - **tolerances**: List of tolerance configurations
    """
    try:
        service = MatchRuleService(db)
        return service.create_rule(rule_data, current_user)
    except ValidationError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except DataAccessError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e)
        )


@router.get(
    "/{rule_id}",
    response_model=MatchRule,
    summary="Get Match Rule by ID",
)
def get_rule_by_id(
    rule_id: UUID,
    db: Session = Depends(get_database),
    current_user: str = Depends(get_current_user),
):
    """
    Get match rule by ID with all tolerances.
    """
    try:
        service = MatchRuleService(db)
        return service.get_rule_by_id(rule_id)
    except NotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e)
        )


@router.get(
    "/code/{rule_code}",
    response_model=MatchRule,
    summary="Get Match Rule by Code",
)
def get_rule_by_code(
    rule_code: str,
    db: Session = Depends(get_database),
    current_user: str = Depends(get_current_user),
):
    """
    Get match rule by unique rule code.
    """
    try:
        service = MatchRuleService(db)
        return service.get_rule_by_code(rule_code)
    except NotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e)
        )


@router.get(
    "/",
    response_model=List[MatchRule],
    summary="List Match Rules",
)
def list_rules(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=1000),
    active_only: bool = Query(True),
    db: Session = Depends(get_database),
    current_user: str = Depends(get_current_user),
):
    """
    List all match rules with pagination.

    Parameters:
    - **skip**: Number of records to skip
    - **limit**: Maximum number of records to return
    - **active_only**: Filter for active rules only
    """
    try:
        service = MatchRuleService(db)
        return service.list_rules(skip, limit, active_only)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e)
        )


@router.get(
    "/applicable/search",
    response_model=List[MatchRule],
    summary="Get Applicable Rules",
)
def get_applicable_rules(
    company_code: Optional[str] = Query(None),
    branch_code: Optional[str] = Query(None),
    department_code: Optional[str] = Query(None),
    team_code: Optional[str] = Query(None),
    invoice_type: Optional[str] = Query(None),
    db: Session = Depends(get_database),
    current_user: str = Depends(get_current_user),
):
    """
    Get applicable match rules based on organizational hierarchy.

    This endpoint returns rules that match the provided filters,
    including global rules (with NULL values) that apply to all.
    Results are ordered by priority.
    """
    try:
        service = MatchRuleService(db)
        return service.get_applicable_rules(
            company_code=company_code,
            branch_code=branch_code,
            department_code=department_code,
            team_code=team_code,
            invoice_type=invoice_type,
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e)
        )


@router.put(
    "/{rule_id}",
    response_model=MatchRule,
    summary="Update Match Rule",
)
def update_rule(
    rule_id: UUID,
    rule_data: MatchRuleUpdate,
    db: Session = Depends(get_database),
    current_user: str = Depends(get_current_user),
):
    """
    Update existing match rule.
    """
    try:
        service = MatchRuleService(db)
        return service.update_rule(rule_id, rule_data, current_user)
    except NotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except DataAccessError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e)
        )


@router.delete(
    "/{rule_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete Match Rule",
)
def delete_rule(
    rule_id: UUID,
    db: Session = Depends(get_database),
    current_user: str = Depends(get_current_user),
):
    """
    Soft delete match rule and all associated tolerances.
    """
    try:
        service = MatchRuleService(db)
        service.delete_rule(rule_id, current_user)
    except NotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e)
        )


@router.post(
    "/{rule_id}/tolerances",
    response_model=MatchTolerance,
    status_code=status.HTTP_201_CREATED,
    summary="Add Tolerance to Rule",
)
def add_tolerance(
    rule_id: UUID,
    tolerance_data: MatchToleranceCreate,
    db: Session = Depends(get_database),
    current_user: str = Depends(get_current_user),
):
    """
    Add a new tolerance configuration to an existing rule.
    """
    try:
        service = MatchRuleService(db)
        return service.add_tolerance_to_rule(rule_id, tolerance_data, current_user)
    except NotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except DataAccessError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e)
        )


@router.get(
    "/{rule_id}/tolerances",
    response_model=List[MatchTolerance],
    summary="Get Rule Tolerances",
)
def get_rule_tolerances(
    rule_id: UUID,
    db: Session = Depends(get_database),
    current_user: str = Depends(get_current_user),
):
    """
    Get all tolerance configurations for a specific rule.
    """
    try:
        service = MatchRuleService(db)
        return service.get_rule_tolerances(rule_id)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e)
        )


@router.post(
    "/{rule_id}/clone",
    response_model=MatchRule,
    status_code=status.HTTP_201_CREATED,
    summary="Clone Match Rule",
)
def clone_rule(
    rule_id: UUID,
    new_rule_code: str = Query(..., min_length=1, max_length=50),
    db: Session = Depends(get_database),
    current_user: str = Depends(get_current_user),
):
    """
    Clone an existing rule with all its tolerances.

    Parameters:
    - **rule_id**: ID of the rule to clone
    - **new_rule_code**: Unique code for the new rule
    """
    try:
        service = MatchRuleService(db)
        return service.clone_rule(rule_id, new_rule_code, current_user)
    except NotFoundError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except DataAccessError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e)
        )