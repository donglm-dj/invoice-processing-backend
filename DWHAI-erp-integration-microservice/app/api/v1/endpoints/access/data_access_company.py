"""
Company API Endpoints
File: app/api/endpoints/dataaccess/data_access_company.py
"""

from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database.connection import get_db
from app.database.repositories.repository_company import CompanyRepository
from app.schemas.main.schema_company import (
    CompanyCreate,
    CompanyListResponse,
    CompanyResponse,
    CompanyUpdate,
)
from app.schemas.user import UserInfo
from app.services.outbound.service_access_company import CompanyService

router = APIRouter(prefix="/data-access/companies", tags=["Data Access"])


def get_company_service(
    session: Session = Depends(get_db),
) -> CompanyService:
    """Dependency to get CompanyService instance"""
    repository = CompanyRepository(session)
    return CompanyService(repository)


@router.post(
    "",
    response_model=CompanyResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new company",
    description="Create a new company with unique company code and tax code",
)
async def create_company(
    company_data: CompanyCreate,
    current_user: UserInfo = Depends(get_current_user),
    service: CompanyService = Depends(get_company_service),
) -> CompanyResponse:
    """
    Create a new company with the following information:
    - **company_code**: Unique company code (max 10 chars)
    - **company_short_name**: Short name (max 35 chars)
    - **company_full_name**: Full legal name (max 255 chars)
    - **company_address**: Address (max 255 chars)
    - **company_tax_code**: Unique tax code (max 20 chars)
    - **is_holding_company**: 'True' or 'False' to indicate holding company status
    """
    return service.create_company(
        company_data=company_data, user_id=current_user.user_id
    )


@router.get(
    "",
    response_model=CompanyListResponse,
    summary="Get all companies",
    description="Get paginated list of companies with optional search",
)
async def get_companies(
    page: int = Query(1, ge=1, description="Page number (starts from 1)"),
    page_size: int = Query(50, ge=1, le=100, description="Items per page (max 100)"),
    search: Optional[str] = Query(
        None, description="Search by code, name, or tax code"
    ),
    service: CompanyService = Depends(get_company_service),
) -> CompanyListResponse:
    """
    Get a paginated list of companies.

    Search will filter by:
    - Company code
    - Short name
    - Full name
    - Tax code
    """
    return service.get_companies(page=page, page_size=page_size, search=search)


@router.get(
    "/{company_id}",
    response_model=CompanyResponse,
    summary="Get company by ID",
    description="Get a specific company by its ID",
)
async def get_company(
    company_id: UUID, service: CompanyService = Depends(get_company_service)
) -> CompanyResponse:
    """Get a company by its ID"""
    return service.get_company(company_id)


@router.get(
    "/by-code/{company_code}",
    response_model=CompanyResponse,
    summary="Get company by code",
    description="Get a specific company by its company code",
)
async def get_company_by_code(
    company_code: str, service: CompanyService = Depends(get_company_service)
) -> CompanyResponse:
    """Get a company by its company code"""
    return service.get_company_by_code(company_code)


@router.patch(
    "/{company_id}",
    response_model=CompanyResponse,
    summary="Update a company",
    description="Update an existing company's information",
)
async def patch_update_company(
    company_id: UUID,
    company_data: CompanyUpdate,
    current_user: UserInfo = Depends(get_current_user),
    service: CompanyService = Depends(get_company_service),
) -> CompanyResponse:
    """
    Update a company. Only provided fields will be updated.

    Note: Updating company_code or company_tax_code will be validated for uniqueness.
    """
    return service.update_company(
        company_id=company_id, company_data=company_data, user_id=current_user.user_id
    )


@router.put(
    "/{company_id}",
    response_model=CompanyResponse,
    summary="Update a company",
    description="Update an existing company's information",
)
async def put_update_company(
    company_id: UUID,
    company_data: CompanyUpdate,
    current_user: UserInfo = Depends(get_current_user),
    service: CompanyService = Depends(get_company_service),
) -> CompanyResponse:
    """
    Update a company. Only provided fields will be updated.

    Note: Updating company_code or company_tax_code will be validated for uniqueness.
    """
    return service.update_company(
        company_id=company_id, company_data=company_data, user_id=current_user.user_id
    )


@router.delete(
    "/{company_id}",
    status_code=status.HTTP_200_OK,
    summary="Delete a company",
    description="Soft delete a company (sets deleted_at timestamp)",
)
async def delete_company(
    company_id: UUID,
    current_user: UserInfo = Depends(get_current_user),
    service: CompanyService = Depends(get_company_service),
) -> dict:
    """
    Soft delete a company by ID.

    This operation sets the deleted_at timestamp but doesn't permanently remove the record.
    """
    return service.delete_company(company_id=company_id, user_id=current_user.user_id)
