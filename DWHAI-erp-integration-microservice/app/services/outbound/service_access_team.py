"""
Team Service
File: app/services/outbound/service_access_team.py
"""

from typing import Optional
from uuid import UUID

from fastapi import HTTPException, status

from app.database.repositories.repository_company import CompanyRepository
from app.database.repositories.repository_team import TeamRepository
from app.schemas.main.schema_team import (
    TeamCreate,
    TeamListResponse,
    TeamResponse,
    TeamUpdate,
)


class TeamService:
    """Service for Team business logic"""

    def __init__(
        self, team_repository: TeamRepository, company_repository: CompanyRepository
    ):
        self.team_repository = team_repository
        self.company_repository = company_repository

    def create_team(self, team_data: TeamCreate, user_id: str) -> TeamResponse:
        """
        Create a new team
        Validates that company exists and team_code is unique
        """
        # Check if company exists
        company = self.company_repository.get_by_id(team_data.company_id)
        if not company:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Company with id {team_data.company_id} not found",
            )

        # Check if team code already exists
        existing_by_code = self.team_repository.get_by_code(team_data.team_code)
        if existing_by_code:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Team with code '{team_data.team_code}' already exists",
            )

        team = self.team_repository.create(team_data=team_data, user_id=user_id)
        return TeamResponse.model_validate(team)

    def get_team(self, team_id: UUID) -> TeamResponse:
        """Get a team by ID"""
        team = self.team_repository.get_by_id(team_id)
        if not team:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Team with id {team_id} not found",
            )
        return TeamResponse.model_validate(team)

    def get_team_by_code(self, team_code: str) -> TeamResponse:
        """Get a team by team code"""
        team = self.team_repository.get_by_code(team_code)
        if not team:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Team with code '{team_code}' not found",
            )
        return TeamResponse.model_validate(team)

    def get_teams_by_company(
        self, company_id: UUID, page: int = 1, page_size: int = 50
    ) -> TeamListResponse:
        """Get all teams for a specific company"""
        # Check if company exists
        company = self.company_repository.get_by_id(company_id)
        if not company:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Company with id {company_id} not found",
            )

        if page < 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Page must be greater than 0",
            )
        if page_size < 1 or page_size > 100:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Page size must be between 1 and 100",
            )

        skip = (page - 1) * page_size
        teams, total = self.team_repository.get_by_company(
            company_id=company_id, skip=skip, limit=page_size
        )

        return TeamListResponse(
            total=total,
            page=page,
            page_size=page_size,
            items=[TeamResponse.model_validate(t) for t in teams],
        )

    def get_teams_by_function(
        self, team_function: str, page: int = 1, page_size: int = 50
    ) -> TeamListResponse:
        """Get all teams by function"""
        if page < 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Page must be greater than 0",
            )
        if page_size < 1 or page_size > 100:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Page size must be between 1 and 100",
            )

        skip = (page - 1) * page_size
        teams, total = self.team_repository.get_by_function(
            team_function=team_function.upper(), skip=skip, limit=page_size
        )

        return TeamListResponse(
            total=total,
            page=page,
            page_size=page_size,
            items=[TeamResponse.model_validate(t) for t in teams],
        )

    def get_teams_by_manager(
        self, manager_name: str, page: int = 1, page_size: int = 50
    ) -> TeamListResponse:
        """Get all teams by manager name"""
        if page < 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Page must be greater than 0",
            )
        if page_size < 1 or page_size > 100:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Page size must be between 1 and 100",
            )

        skip = (page - 1) * page_size
        teams, total = self.team_repository.get_by_manager(
            manager_name=manager_name, skip=skip, limit=page_size
        )

        return TeamListResponse(
            total=total,
            page=page,
            page_size=page_size,
            items=[TeamResponse.model_validate(t) for t in teams],
        )

    def get_teams(
        self, page: int = 1, page_size: int = 50, search: Optional[str] = None
    ) -> TeamListResponse:
        """
        Get all teams with pagination and optional search
        """
        if page < 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Page must be greater than 0",
            )
        if page_size < 1 or page_size > 100:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Page size must be between 1 and 100",
            )

        skip = (page - 1) * page_size
        teams, total = self.team_repository.get_all(
            skip=skip, limit=page_size, search=search
        )

        return TeamListResponse(
            total=total,
            page=page,
            page_size=page_size,
            items=[TeamResponse.model_validate(t) for t in teams],
        )

    def update_team(
        self, team_id: UUID, team_data: TeamUpdate, user_id: str
    ) -> TeamResponse:
        """Update a team"""
        # Check if team exists
        existing_team = self.team_repository.get_by_id(team_id)
        if not existing_team:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Team with id {team_id} not found",
            )

        # If updating company_id, check if company exists
        if team_data.company_id and team_data.company_id != existing_team.company_id:
            company = self.company_repository.get_by_id(team_data.company_id)
            if not company:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Company with id {team_data.company_id} not found",
                )

        # If updating team_code, check it's not taken by another team
        if team_data.team_code and team_data.team_code != existing_team.team_code:
            existing_by_code = self.team_repository.get_by_code(team_data.team_code)
            if existing_by_code:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Team with code '{team_data.team_code}' already exists",
                )

        updated_team = self.team_repository.update(
            team_id=team_id, team_data=team_data, user_id=user_id
        )
        return TeamResponse.model_validate(updated_team)

    def delete_team(self, team_id: UUID, user_id: str) -> dict:
        """Soft delete a team"""
        success = self.team_repository.delete(team_id=team_id, user_id=user_id)
        if not success:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Team with id {team_id} not found",
            )
        return {"message": f"Team {team_id} deleted successfully"}
