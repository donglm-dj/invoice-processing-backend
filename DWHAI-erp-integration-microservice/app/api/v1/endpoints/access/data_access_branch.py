"""
Branch API Endpoints
File: app/api/endpoints/dataaccess/data_access_branch.py
"""

from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database.connection import get_db
from app.database.repositories.repository_branch import BranchRepository
from app.database.repositories.repository_company import CompanyRepository
from app.schemas.main.schema_branch import (
    BranchCreate,
    BranchListResponse,
    BranchResponse,
    BranchUpdate,
)
from app.schemas.user import UserInfo
from app.services.outbound.service_access_branch import BranchService

router = APIRouter(prefix="/data-access/branches", tags=["Data Access"])


def get_branch_service(
    session: Session = Depends(get_db),
) -> BranchService:
    """Dependency to get BranchService instance"""
    branch_repository = BranchRepository(session)
    company_repository = CompanyRepository(session)
    return BranchService(branch_repository, company_repository)


@router.post(
    "",
    response_model=BranchResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new branch",
    description="Create a new branch with unique branch code and tax code",
)
async def create_branch(
    branch_data: BranchCreate,
    current_user: UserInfo = Depends(get_current_user),
    service: BranchService = Depends(get_branch_service),
) -> BranchResponse:
    """
    Create a new branch with the following information:
    - **company_id**: ID of the parent company
    - **branch_code**: Unique branch code (max 10 chars)
    - **branch_short_name**: Short name (max 35 chars)
    - **branch_full_name**: Full legal name (max 255 chars)
    - **branch_address**: Address (max 255 chars)
    - **branch_tax_code**: Unique tax code (max 20 chars)
    - **region**: Geographic region (optional, max 50 chars)
    - **country_code**: ISO country code (optional, 2-3 chars)
    """
    return service.create_branch(branch_data=branch_data, user_id=current_user.user_id)


@router.get(
    "",
    response_model=BranchListResponse,
    summary="Get all branches",
    description="Get paginated list of branches with optional search",
)
async def get_branches(
    page: int = Query(1, ge=1, description="Page number (starts from 1)"),
    page_size: int = Query(50, ge=1, le=100, description="Items per page (max 100)"),
    search: Optional[str] = Query(
        None, description="Search by code, name, tax code, region, or country"
    ),
    service: BranchService = Depends(get_branch_service),
) -> BranchListResponse:
    """
    Get a paginated list of branches.

    Search will filter by:
    - Branch code
    - Short name
    - Full name
    - Tax code
    - Region
    - Country code
    """
    return service.get_branches(page=page, page_size=page_size, search=search)


@router.get(
    "/company/{company_id}",
    response_model=BranchListResponse,
    summary="Get branches by company",
    description="Get all branches for a specific company",
)
async def get_branches_by_company(
    company_id: UUID,
    page: int = Query(1, ge=1, description="Page number (starts from 1)"),
    page_size: int = Query(50, ge=1, le=100, description="Items per page (max 100)"),
    service: BranchService = Depends(get_branch_service),
) -> BranchListResponse:
    """Get all branches for a specific company with pagination"""
    return service.get_branches_by_company(
        company_id=company_id, page=page, page_size=page_size
    )


@router.get(
    "/{branch_id}",
    response_model=BranchResponse,
    summary="Get branch by ID",
    description="Get a specific branch by its ID",
)
async def get_branch(
    branch_id: UUID, service: BranchService = Depends(get_branch_service)
) -> BranchResponse:
    """Get a branch by its ID"""
    return service.get_branch(branch_id)


@router.get(
    "/by-code/{branch_code}",
    response_model=BranchResponse,
    summary="Get branch by code",
    description="Get a specific branch by its branch code",
)
async def get_branch_by_code(
    branch_code: str, service: BranchService = Depends(get_branch_service)
) -> BranchResponse:
    """Get a branch by its branch code"""
    return service.get_branch_by_code(branch_code)


@router.patch(
    "/{branch_id}",
    response_model=BranchResponse,
    summary="Update a branch",
    description="Update an existing branch's information",
)
async def patch_update_branch(
    branch_id: UUID,
    branch_data: BranchUpdate,
    current_user: UserInfo = Depends(get_current_user),
    service: BranchService = Depends(get_branch_service),
) -> BranchResponse:
    """
    Update a branch. Only provided fields will be updated.

    Note: Updating branch_code or branch_tax_code will be validated for uniqueness.
    """
    return service.update_branch(
        branch_id=branch_id, branch_data=branch_data, user_id=current_user.user_id
    )


@router.put(
    "/{branch_id}",
    response_model=BranchResponse,
    summary="Update a branch",
    description="Update an existing branch's information",
)
async def put_update_branch(
    branch_id: UUID,
    branch_data: BranchUpdate,
    current_user: UserInfo = Depends(get_current_user),
    service: BranchService = Depends(get_branch_service),
) -> BranchResponse:
    """
    Update a branch. Only provided fields will be updated.

    Note: Updating branch_code or branch_tax_code will be validated for uniqueness.
    """
    return service.update_branch(
        branch_id=branch_id, branch_data=branch_data, user_id=current_user.user_id
    )


@router.delete(
    "/{branch_id}",
    status_code=status.HTTP_200_OK,
    summary="Delete a branch",
    description="Soft delete a branch (sets is_active to N)",
)
async def delete_branch(
    branch_id: UUID,
    current_user: UserInfo = Depends(get_current_user),
    service: BranchService = Depends(get_branch_service),
) -> dict:
    """
    Soft delete a branch by ID.

    This operation sets the is_active flag to 'N' but doesn't permanently remove the record.
    """
    return service.delete_branch(branch_id=branch_id, user_id=current_user.user_id)
