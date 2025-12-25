"""
Branch Repository
File: app/database/repositories/repository_branch.py
"""

from typing import Optional
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.models.main.dim_branch import ModelBranch
from app.schemas.main.schema_branch import BranchCreate, BranchUpdate


class BranchRepository:
    """Repository for Branch operations"""

    def __init__(self, session: Session):
        self.session = session

    def create(self, branch_data: BranchCreate, user_id: str) -> ModelBranch:
        """Create a new branch"""
        branch = ModelBranch(**branch_data.model_dump())
        branch.created_by = user_id
        self.session.add(branch)
        self.session.commit()
        self.session.refresh(branch)
        return branch

    def get_by_id(self, branch_id: UUID) -> Optional[ModelBranch]:
        """Get branch by ID"""
        query = select(ModelBranch).where(
            ModelBranch.id == branch_id, ModelBranch.is_active
        )
        result = self.session.execute(query)
        return result.scalar_one_or_none()

    def get_by_code(self, branch_code: str) -> Optional[ModelBranch]:
        """Get branch by branch code"""
        query = select(ModelBranch).where(
            ModelBranch.branch_code == branch_code, ModelBranch.is_active
        )
        result = self.session.execute(query)
        return result.scalar_one_or_none()

    def get_by_tax_code(self, tax_code: str) -> Optional[ModelBranch]:
        """Get branch by tax code"""
        query = select(ModelBranch).where(
            ModelBranch.branch_tax_code == tax_code, ModelBranch.is_active
        )
        result = self.session.execute(query)
        return result.scalar_one_or_none()

    def get_by_company(
        self, company_id: UUID, skip: int = 0, limit: int = 100
    ) -> tuple[list[ModelBranch], int]:
        """
        Get all branches for a specific company
        Returns: (list of branches, total count)
        """
        query = select(ModelBranch).where(
            ModelBranch.company_id == company_id, ModelBranch.is_active
        )
        count_query = select(func.count(ModelBranch.id)).where(
            ModelBranch.company_id == company_id, ModelBranch.is_active
        )

        # Get total count
        total_result = self.session.execute(count_query)
        total = total_result.scalar_one()

        # Apply pagination and ordering
        query = query.order_by(ModelBranch.created_at.desc()).offset(skip).limit(limit)
        result = self.session.execute(query)
        branches = list(result.scalars().all())

        return branches, total

    def get_all(
        self, skip: int = 0, limit: int = 100, search: Optional[str] = None
    ) -> tuple[list[ModelBranch], int]:
        """
        Get all branches with pagination and optional search
        Returns: (list of branches, total count)
        """
        # Base query
        query = select(ModelBranch).where(ModelBranch.is_active)
        count_query = select(func.count(ModelBranch.id)).where(ModelBranch.is_active)

        # Apply search filter if provided
        if search:
            search_filter = (
                ModelBranch.branch_code.ilike(f"%{search}%")
                | ModelBranch.branch_short_name.ilike(f"%{search}%")
                | ModelBranch.branch_full_name.ilike(f"%{search}%")
                | ModelBranch.branch_tax_code.ilike(f"%{search}%")
                | ModelBranch.region.ilike(f"%{search}%")
                | ModelBranch.country_code.ilike(f"%{search}%")
            )
            query = query.where(search_filter)
            count_query = count_query.where(search_filter)

        # Get total count
        total_result = self.session.execute(count_query)
        total = total_result.scalar_one()

        # Apply pagination and ordering
        query = query.order_by(ModelBranch.created_at.desc()).offset(skip).limit(limit)
        result = self.session.execute(query)
        branches = list(result.scalars().all())

        return branches, total

    def update(
        self, branch_id: UUID, branch_data: BranchUpdate, user_id: str
    ) -> Optional[ModelBranch]:
        """Update a branch"""
        branch = self.get_by_id(branch_id)
        if not branch:
            return None

        # Update only provided fields
        update_data = branch_data.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            setattr(branch, field, value)

        # Set updated_by
        branch.updated_by = user_id

        self.session.commit()
        self.session.refresh(branch)
        return branch

    def delete(self, branch_id: UUID, user_id: str) -> bool:
        """Soft delete a branch"""
        branch = self.get_by_id(branch_id)
        if not branch:
            return False

        # Soft delete by setting is_active
        branch.is_active = False
        branch.updated_by = user_id
        self.session.commit()
        return True

    def hard_delete(self, branch_id: UUID) -> bool:
        """Hard delete a branch (permanent)"""
        branch = self.get_by_id(branch_id)
        if not branch:
            return False

        self.session.delete(branch)
        self.session.commit()
        return True
