"""
Branch Service
File: app/services/outbound/service_access_branch.py
"""

from typing import Optional
from uuid import UUID

from fastapi import HTTPException, status

from app.database.repositories.repository_branch import BranchRepository
from app.database.repositories.repository_company import CompanyRepository
from app.schemas.main.schema_branch import (
    BranchCreate,
    BranchListResponse,
    BranchResponse,
    BranchUpdate,
)


class BranchService:
    """Service for Branch business logic"""

    def __init__(
        self, branch_repository: BranchRepository, company_repository: CompanyRepository
    ):
        self.branch_repository = branch_repository
        self.company_repository = company_repository

    def create_branch(self, branch_data: BranchCreate, user_id: str) -> BranchResponse:
        """
        Create a new branch
        Validates that company exists and branch_code and tax_code are unique
        """
        # Check if company exists
        company = self.company_repository.get_by_id(branch_data.company_id)
        if not company:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Company with id {branch_data.company_id} not found",
            )

        # Check if branch code already exists
        existing_by_code = self.branch_repository.get_by_code(branch_data.branch_code)
        if existing_by_code:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Branch with code '{branch_data.branch_code}' already exists",
            )

        # Check if tax code already exists
        existing_by_tax = self.branch_repository.get_by_tax_code(
            branch_data.branch_tax_code
        )
        if existing_by_tax:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Branch with tax code '{branch_data.branch_tax_code}' already exists",
            )

        branch = self.branch_repository.create(branch_data, user_id=user_id)
        return BranchResponse.model_validate(branch)

    def get_branch(self, branch_id: UUID) -> BranchResponse:
        """Get a branch by ID"""
        branch = self.branch_repository.get_by_id(branch_id)
        if not branch:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Branch with id {branch_id} not found",
            )
        return BranchResponse.model_validate(branch)

    def get_branch_by_code(self, branch_code: str) -> BranchResponse:
        """Get a branch by branch code"""
        branch = self.branch_repository.get_by_code(branch_code)
        if not branch:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Branch with code '{branch_code}' not found",
            )
        return BranchResponse.model_validate(branch)

    def get_branches_by_company(
        self, company_id: UUID, page: int = 1, page_size: int = 50
    ) -> BranchListResponse:
        """Get all branches for a specific company"""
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
        branches, total = self.branch_repository.get_by_company(
            company_id=company_id, skip=skip, limit=page_size
        )

        return BranchListResponse(
            total=total,
            page=page,
            page_size=page_size,
            items=[BranchResponse.model_validate(b) for b in branches],
        )

    def get_branches(
        self, page: int = 1, page_size: int = 50, search: Optional[str] = None
    ) -> BranchListResponse:
        """
        Get all branches with pagination and optional search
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
        branches, total = self.branch_repository.get_all(
            skip=skip, limit=page_size, search=search
        )

        return BranchListResponse(
            total=total,
            page=page,
            page_size=page_size,
            items=[BranchResponse.model_validate(b) for b in branches],
        )

    def update_branch(
        self, branch_id: UUID, branch_data: BranchUpdate, user_id: str
    ) -> BranchResponse:
        """Update a branch"""
        # Check if branch exists
        existing_branch = self.branch_repository.get_by_id(branch_id)
        if not existing_branch:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Branch with id {branch_id} not found",
            )

        # If updating company_id, check if company exists
        if (
            branch_data.company_id
            and branch_data.company_id != existing_branch.company_id
        ):
            company = self.company_repository.get_by_id(branch_data.company_id)
            if not company:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Company with id {branch_data.company_id} not found",
                )

        # If updating branch_code, check it's not taken by another branch
        if (
            branch_data.branch_code
            and branch_data.branch_code != existing_branch.branch_code
        ):
            existing_by_code = self.branch_repository.get_by_code(
                branch_data.branch_code
            )
            if existing_by_code:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Branch with code '{branch_data.branch_code}' already exists",
                )

        # If updating tax_code, check it's not taken by another branch
        if (
            branch_data.branch_tax_code
            and branch_data.branch_tax_code != existing_branch.branch_tax_code
        ):
            existing_by_tax = self.branch_repository.get_by_tax_code(
                branch_data.branch_tax_code
            )
            if existing_by_tax:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Branch with tax code '{branch_data.branch_tax_code}' already exists",
                )

        updated_branch = self.branch_repository.update(
            branch_id=branch_id, branch_data=branch_data, user_id=user_id
        )
        return BranchResponse.model_validate(updated_branch)

    def delete_branch(self, branch_id: UUID, user_id: str) -> dict:
        """Soft delete a branch"""
        success = self.branch_repository.delete(branch_id=branch_id, user_id=user_id)
        if not success:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Branch with id {branch_id} not found",
            )
        return {"message": f"Branch {branch_id} deleted successfully"}
