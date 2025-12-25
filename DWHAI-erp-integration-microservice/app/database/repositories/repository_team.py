"""
Team Repository
File: app/database/repositories/repository_team.py
"""

from typing import Optional
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.models.main.dim_team import ModelTeam
from app.schemas.main.schema_team import TeamCreate, TeamUpdate


class TeamRepository:
    """Repository for Team operations"""

    def __init__(self, session: Session):
        self.session = session

    def create(self, team_data: TeamCreate, user_id: str) -> ModelTeam:
        """Create a new team"""
        team = ModelTeam(**team_data.model_dump())
        team.created_by = user_id
        self.session.add(team)
        self.session.commit()
        self.session.refresh(team)
        return team

    def get_by_id(self, team_id: UUID) -> Optional[ModelTeam]:
        """Get team by ID"""
        query = select(ModelTeam).where(
            ModelTeam.id == team_id, ModelTeam.is_active.is_(True)
        )
        result = self.session.execute(query)
        return result.scalar_one_or_none()

    def get_by_code(self, team_code: str) -> Optional[ModelTeam]:
        """Get team by team code"""
        query = select(ModelTeam).where(
            ModelTeam.team_code == team_code, ModelTeam.is_active.is_(True)
        )
        result = self.session.execute(query)
        return result.scalar_one_or_none()

    def get_by_company(
        self, company_id: UUID, skip: int = 0, limit: int = 100
    ) -> tuple[list[ModelTeam], int]:
        """
        Get all teams for a specific company
        Returns: (list of teams, total count)
        """
        query = select(ModelTeam).where(
            ModelTeam.company_id == company_id, ModelTeam.is_active.is_(True)
        )
        count_query = select(func.count(ModelTeam.id)).where(
            ModelTeam.company_id == company_id, ModelTeam.is_active.is_(True)
        )

        # Get total count
        total_result = self.session.execute(count_query)
        total = total_result.scalar_one()

        # Apply pagination and ordering
        query = query.order_by(ModelTeam.created_at.desc()).offset(skip).limit(limit)
        result = self.session.execute(query)
        teams = list(result.scalars().all())

        return teams, total

    def get_by_function(
        self, team_function: str, skip: int = 0, limit: int = 100
    ) -> tuple[list[ModelTeam], int]:
        """
        Get all teams by function
        Returns: (list of teams, total count)
        """
        query = select(ModelTeam).where(
            ModelTeam.team_function == team_function, ModelTeam.is_active.is_(True)
        )
        count_query = select(func.count(ModelTeam.id)).where(
            ModelTeam.team_function == team_function, ModelTeam.is_active.is_(True)
        )

        # Get total count
        total_result = self.session.execute(count_query)
        total = total_result.scalar_one()

        # Apply pagination and ordering
        query = query.order_by(ModelTeam.created_at.desc()).offset(skip).limit(limit)
        result = self.session.execute(query)
        teams = list(result.scalars().all())

        return teams, total

    def get_by_manager(
        self, manager_name: str, skip: int = 0, limit: int = 100
    ) -> tuple[list[ModelTeam], int]:
        """
        Get all teams by manager name
        Returns: (list of teams, total count)
        """
        query = select(ModelTeam).where(
            ModelTeam.manager_name.ilike(f"%{manager_name}%"),
            ModelTeam.is_active.is_(True),
        )
        count_query = select(func.count(ModelTeam.id)).where(
            ModelTeam.manager_name.ilike(f"%{manager_name}%"),
            ModelTeam.is_active.is_(True),
        )

        # Get total count
        total_result = self.session.execute(count_query)
        total = total_result.scalar_one()

        # Apply pagination and ordering
        query = query.order_by(ModelTeam.created_at.desc()).offset(skip).limit(limit)
        result = self.session.execute(query)
        teams = list(result.scalars().all())

        return teams, total

    def get_all(
        self, skip: int = 0, limit: int = 100, search: Optional[str] = None
    ) -> tuple[list[ModelTeam], int]:
        """
        Get all teams with pagination and optional search
        Returns: (list of teams, total count)
        """
        # Base query
        query = select(ModelTeam).where(ModelTeam.is_active.is_(True))
        count_query = select(func.count(ModelTeam.id)).where(
            ModelTeam.is_active.is_(True)
        )

        # Apply search filter if provided
        if search:
            search_filter = (
                ModelTeam.team_code.ilike(f"%{search}%")
                | ModelTeam.team_short_name.ilike(f"%{search}%")
                | ModelTeam.team_full_name.ilike(f"%{search}%")
                | ModelTeam.team_function.ilike(f"%{search}%")
                | ModelTeam.manager_name.ilike(f"%{search}%")
            )
            query = query.where(search_filter)
            count_query = count_query.where(search_filter)

        # Get total count
        total_result = self.session.execute(count_query)
        total = total_result.scalar_one()

        # Apply pagination and ordering
        query = query.order_by(ModelTeam.created_at.desc()).offset(skip).limit(limit)
        result = self.session.execute(query)
        teams = list(result.scalars().all())

        return teams, total

    def update(
        self, team_id: UUID, team_data: TeamUpdate, user_id: str
    ) -> Optional[ModelTeam]:
        """Update a team"""
        team = self.get_by_id(team_id)
        if not team:
            return None

        # Update only provided fields
        update_data = team_data.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            setattr(team, field, value)

        # Set updated_by
        team.updated_by = user_id

        self.session.commit()
        self.session.refresh(team)
        return team

    def delete(self, team_id: UUID, user_id: str) -> bool:
        """Soft delete a team"""
        team = self.get_by_id(team_id)
        if not team:
            return False

        # Soft delete by setting is_active
        team.is_active = False
        team.updated_by = user_id
        self.session.commit()
        return True

    def hard_delete(self, team_id: UUID) -> bool:
        """Hard delete a team (permanent)"""
        team = self.get_by_id(team_id)
        if not team:
            return False

        self.session.delete(team)
        self.session.commit()
        return True
