"""
Department API Endpoints
File: app/api/endpoints/dataaccess/data_access_department.py
"""

from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database.connection import get_db
from app.database.repositories.repository_company import CompanyRepository
from app.database.repositories.repository_department import DepartmentRepository
from app.schemas.main.schema_department import (
    DepartmentCreate,
    DepartmentListResponse,
    DepartmentResponse,
    DepartmentUpdate,
)
from app.schemas.user import UserInfo
from app.services.outbound.service_access_department import DepartmentService

router = APIRouter(prefix="/data-access/departments", tags=["Data Access"])


def get_department_service(
    session: Session = Depends(get_db),
) -> DepartmentService:
    """Dependency to get DepartmentService instance"""
    department_repository = DepartmentRepository(session)
    company_repository = CompanyRepository(session)
    return DepartmentService(department_repository, company_repository)


@router.post(
    "",
    response_model=DepartmentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new department",
    description="Create a new department with unique department code",
)
async def create_department(
    department_data: DepartmentCreate,
    current_user: UserInfo = Depends(get_current_user),
    service: DepartmentService = Depends(get_department_service),
) -> DepartmentResponse:
    """
    Create a new department with the following information:
    - **company_id**: ID of the parent company
    - **department_code**: Unique department code (max 10 chars)
    - **department_short_name**: Short name (max 35 chars)
    - **department_full_name**: Full legal name (max 255 chars)
    - **department_type**: Department type (optional, max 20 chars, e.g., OPERATIONS, SUPPORT, MANAGEMENT)
    - **cost_center**: Associated cost center code (optional, max 20 chars)
    """
    return service.create_department(
        department_data=department_data, user_id=current_user.user_id
    )


@router.get(
    "",
    response_model=DepartmentListResponse,
    summary="Get all departments",
    description="Get paginated list of departments with optional search",
)
async def get_departments(
    page: int = Query(1, ge=1, description="Page number (starts from 1)"),
    page_size: int = Query(50, ge=1, le=100, description="Items per page (max 100)"),
    search: Optional[str] = Query(
        None, description="Search by code, name, type, or cost center"
    ),
    service: DepartmentService = Depends(get_department_service),
) -> DepartmentListResponse:
    """
    Get a paginated list of departments.

    Search will filter by:
    - Department code
    - Short name
    - Full name
    - Department type
    - Cost center
    """
    return service.get_departments(page=page, page_size=page_size, search=search)


@router.get(
    "/company/{company_id}",
    response_model=DepartmentListResponse,
    summary="Get departments by company",
    description="Get all departments for a specific company",
)
async def get_departments_by_company(
    company_id: UUID,
    page: int = Query(1, ge=1, description="Page number (starts from 1)"),
    page_size: int = Query(50, ge=1, le=100, description="Items per page (max 100)"),
    service: DepartmentService = Depends(get_department_service),
) -> DepartmentListResponse:
    """Get all departments for a specific company with pagination"""
    return service.get_departments_by_company(
        company_id=company_id, page=page, page_size=page_size
    )


@router.get(
    "/type/{department_type}",
    response_model=DepartmentListResponse,
    summary="Get departments by type",
    description="Get all departments of a specific type",
)
async def get_departments_by_type(
    department_type: str,
    page: int = Query(1, ge=1, description="Page number (starts from 1)"),
    page_size: int = Query(50, ge=1, le=100, description="Items per page (max 100)"),
    service: DepartmentService = Depends(get_department_service),
) -> DepartmentListResponse:
    """
    Get all departments of a specific type with pagination.

    Common types: OPERATIONS, SUPPORT, MANAGEMENT
    """
    return service.get_departments_by_type(
        department_type=department_type, page=page, page_size=page_size
    )


@router.get(
    "/{department_id}",
    response_model=DepartmentResponse,
    summary="Get department by ID",
    description="Get a specific department by its ID",
)
async def get_department(
    department_id: UUID, service: DepartmentService = Depends(get_department_service)
) -> DepartmentResponse:
    """Get a department by its ID"""
    return service.get_department(department_id)


@router.get(
    "/by-code/{department_code}",
    response_model=DepartmentResponse,
    summary="Get department by code",
    description="Get a specific department by its department code",
)
async def get_department_by_code(
    department_code: str, service: DepartmentService = Depends(get_department_service)
) -> DepartmentResponse:
    """Get a department by its department code"""
    return service.get_department_by_code(department_code)


@router.patch(
    "/{department_id}",
    response_model=DepartmentResponse,
    summary="Update a department",
    description="Update an existing department's information",
)
async def patch_update_department(
    department_id: UUID,
    department_data: DepartmentUpdate,
    current_user: UserInfo = Depends(get_current_user),
    service: DepartmentService = Depends(get_department_service),
) -> DepartmentResponse:
    """
    Update a department. Only provided fields will be updated.

    Note: Updating department_code or cost_center will be validated for uniqueness.
    """
    return service.update_department(
        department_id=department_id,
        department_data=department_data,
        user_id=current_user.user_id,
    )


@router.put(
    "/{department_id}",
    response_model=DepartmentResponse,
    summary="Update a department",
    description="Update an existing department's information",
)
async def put_update_department(
    department_id: UUID,
    department_data: DepartmentUpdate,
    current_user: UserInfo = Depends(get_current_user),
    service: DepartmentService = Depends(get_department_service),
) -> DepartmentResponse:
    """
    Update a department. Only provided fields will be updated.

    Note: Updating department_code or cost_center will be validated for uniqueness.
    """
    return service.update_department(
        department_id=department_id,
        department_data=department_data,
        user_id=current_user.user_id,
    )


@router.delete(
    "/{department_id}",
    status_code=status.HTTP_200_OK,
    summary="Delete a department",
    description="Soft delete a department (sets is_active to N)",
)
async def delete_department(
    department_id: UUID,
    current_user: UserInfo = Depends(get_current_user),
    service: DepartmentService = Depends(get_department_service),
) -> dict:
    """
    Soft delete a department by ID.

    This operation sets the is_active flag to 'N' but doesn't permanently remove the record.
    """
    return service.delete_department(
        department_id=department_id, user_id=current_user.user_id
    )
