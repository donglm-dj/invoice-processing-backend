"""
Team API Endpoints
File: app/api/endpoints/dataaccess/data_access_team.py
"""

from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database.connection import get_db
from app.database.repositories.repository_company import CompanyRepository
from app.database.repositories.repository_team import TeamRepository
from app.schemas.main.schema_team import (
    TeamCreate,
    TeamListResponse,
    TeamResponse,
    TeamUpdate,
)
from app.schemas.user import UserInfo
from app.services.outbound.service_access_team import TeamService

router = APIRouter(prefix="/data-access/teams", tags=["Data Access"])


def get_team_service(
    session: Session = Depends(get_db),
) -> TeamService:
    """Dependency to get TeamService instance"""
    team_repository = TeamRepository(session)
    company_repository = CompanyRepository(session)
    return TeamService(team_repository, company_repository)


@router.post(
    "",
    response_model=TeamResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new team",
    description="Create a new team with unique team code",
)
async def create_team(
    team_data: TeamCreate,
    current_user: UserInfo = Depends(get_current_user),
    service: TeamService = Depends(get_team_service),
) -> TeamResponse:
    """
    Create a new team with the following information:
    - **company_id**: ID of the parent company
    - **team_code**: Unique team code (max 10 chars)
    - **team_short_name**: Short name (max 35 chars)
    - **team_full_name**: Full legal name (max 255 chars)
    - **team_function**: Primary function of the team (optional, max 50 chars)
    - **manager_name**: Team manager name (optional, max 100 chars)
    """
    return service.create_team(team_data=team_data, user_id=current_user.user_id)


@router.get(
    "",
    response_model=TeamListResponse,
    summary="Get all teams",
    description="Get paginated list of teams with optional search",
)
async def get_teams(
    page: int = Query(1, ge=1, description="Page number (starts from 1)"),
    page_size: int = Query(50, ge=1, le=100, description="Items per page (max 100)"),
    search: Optional[str] = Query(
        None, description="Search by code, name, function, or manager"
    ),
    service: TeamService = Depends(get_team_service),
) -> TeamListResponse:
    """
    Get a paginated list of teams.

    Search will filter by:
    - Team code
    - Short name
    - Full name
    - Team function
    - Manager name
    """
    return service.get_teams(page=page, page_size=page_size, search=search)


@router.get(
    "/company/{company_id}",
    response_model=TeamListResponse,
    summary="Get teams by company",
    description="Get all teams for a specific company",
)
async def get_teams_by_company(
    company_id: UUID,
    page: int = Query(1, ge=1, description="Page number (starts from 1)"),
    page_size: int = Query(50, ge=1, le=100, description="Items per page (max 100)"),
    service: TeamService = Depends(get_team_service),
) -> TeamListResponse:
    """Get all teams for a specific company with pagination"""
    return service.get_teams_by_company(
        company_id=company_id, page=page, page_size=page_size
    )


@router.get(
    "/function/{team_function}",
    response_model=TeamListResponse,
    summary="Get teams by function",
    description="Get all teams with a specific function",
)
async def get_teams_by_function(
    team_function: str,
    page: int = Query(1, ge=1, description="Page number (starts from 1)"),
    page_size: int = Query(50, ge=1, le=100, description="Items per page (max 100)"),
    service: TeamService = Depends(get_team_service),
) -> TeamListResponse:
    """
    Get all teams with a specific function with pagination.

    Examples: DEVELOPMENT, SALES, MARKETING, SUPPORT
    """
    return service.get_teams_by_function(
        team_function=team_function, page=page, page_size=page_size
    )


@router.get(
    "/manager/{manager_name}",
    response_model=TeamListResponse,
    summary="Get teams by manager",
    description="Get all teams managed by a specific person",
)
async def get_teams_by_manager(
    manager_name: str,
    page: int = Query(1, ge=1, description="Page number (starts from 1)"),
    page_size: int = Query(50, ge=1, le=100, description="Items per page (max 100)"),
    service: TeamService = Depends(get_team_service),
) -> TeamListResponse:
    """Get all teams managed by a specific person with pagination"""
    return service.get_teams_by_manager(
        manager_name=manager_name, page=page, page_size=page_size
    )


@router.get(
    "/{team_id}",
    response_model=TeamResponse,
    summary="Get team by ID",
    description="Get a specific team by its ID",
)
async def get_team(
    team_id: UUID, service: TeamService = Depends(get_team_service)
) -> TeamResponse:
    """Get a team by its ID"""
    return service.get_team(team_id)


@router.get(
    "/by-code/{team_code}",
    response_model=TeamResponse,
    summary="Get team by code",
    description="Get a specific team by its team code",
)
async def get_team_by_code(
    team_code: str, service: TeamService = Depends(get_team_service)
) -> TeamResponse:
    """Get a team by its team code"""
    return service.get_team_by_code(team_code)


@router.patch(
    "/{team_id}",
    response_model=TeamResponse,
    summary="Update a team",
    description="Update an existing team's information",
)
async def patch_update_team(
    team_id: UUID,
    team_data: TeamUpdate,
    current_user: UserInfo = Depends(get_current_user),
    service: TeamService = Depends(get_team_service),
) -> TeamResponse:
    """
    Update a team. Only provided fields will be updated.

    Note: Updating team_code will be validated for uniqueness.
    """
    return service.update_team(
        team_id=team_id, team_data=team_data, user_id=current_user.user_id
    )


@router.put(
    "/{team_id}",
    response_model=TeamResponse,
    summary="Update a team",
    description="Update an existing team's information",
)
async def update_team(
    team_id: UUID,
    team_data: TeamUpdate,
    current_user: UserInfo = Depends(get_current_user),
    service: TeamService = Depends(get_team_service),
) -> TeamResponse:
    """
    Update a team. Only provided fields will be updated.

    Note: Updating team_code will be validated for uniqueness.
    """
    return service.update_team(
        team_id=team_id, team_data=team_data, user_id=current_user.user_id
    )


@router.delete(
    "/{team_id}",
    status_code=status.HTTP_200_OK,
    summary="Delete a team",
    description="Soft delete a team (sets is_active to N)",
)
async def delete_team(
    team_id: UUID,
    current_user: UserInfo = Depends(get_current_user),
    service: TeamService = Depends(get_team_service),
) -> dict:
    """
    Soft delete a team by ID.

    This operation sets the is_active flag to 'N' but doesn't permanently remove the record.
    """
    return service.delete_team(team_id=team_id, user_id=current_user.user_id)
