"""
Department Service
File: app/services/outbound/service_access_department.py
"""

from typing import Optional
from uuid import UUID

from fastapi import HTTPException, status

from app.database.repositories.repository_company import CompanyRepository
from app.database.repositories.repository_department import DepartmentRepository
from app.schemas.main.schema_department import (
    DepartmentCreate,
    DepartmentListResponse,
    DepartmentResponse,
    DepartmentUpdate,
)


class DepartmentService:
    """Service for Department business logic"""

    def __init__(
        self,
        department_repository: DepartmentRepository,
        company_repository: CompanyRepository,
    ):
        self.department_repository = department_repository
        self.company_repository = company_repository

    def create_department(
        self, department_data: DepartmentCreate, user_id: str
    ) -> DepartmentResponse:
        """
        Create a new department
        Validates that company exists and department_code is unique
        """
        # Check if company exists
        company = self.company_repository.get_by_id(department_data.company_id)
        if not company:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Company with id {department_data.company_id} not found",
            )

        # Check if department code already exists
        existing_by_code = self.department_repository.get_by_code(
            department_data.department_code
        )
        if existing_by_code:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Department with code '{department_data.department_code}' already exists",
            )

        # Check if cost center is already used (if provided)
        if department_data.cost_center:
            existing_by_cost_center = self.department_repository.get_by_cost_center(
                department_data.cost_center
            )
            if existing_by_cost_center:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Department with cost center '{department_data.cost_center}' already exists",
                )

        department = self.department_repository.create(
            department_data=department_data, user_id=user_id
        )
        return DepartmentResponse.model_validate(department)

    def get_department(self, department_id: UUID) -> DepartmentResponse:
        """Get a department by ID"""
        department = self.department_repository.get_by_id(department_id)
        if not department:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Department with id {department_id} not found",
            )
        return DepartmentResponse.model_validate(department)

    def get_department_by_code(self, department_code: str) -> DepartmentResponse:
        """Get a department by department code"""
        department = self.department_repository.get_by_code(department_code)
        if not department:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Department with code '{department_code}' not found",
            )
        return DepartmentResponse.model_validate(department)

    def get_departments_by_company(
        self, company_id: UUID, page: int = 1, page_size: int = 50
    ) -> DepartmentListResponse:
        """Get all departments for a specific company"""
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
        departments, total = self.department_repository.get_by_company(
            company_id=company_id, skip=skip, limit=page_size
        )

        return DepartmentListResponse(
            total=total,
            page=page,
            page_size=page_size,
            items=[DepartmentResponse.model_validate(d) for d in departments],
        )

    def get_departments_by_type(
        self, department_type: str, page: int = 1, page_size: int = 50
    ) -> DepartmentListResponse:
        """Get all departments by type"""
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
        departments, total = self.department_repository.get_by_type(
            department_type=department_type.upper(), skip=skip, limit=page_size
        )

        return DepartmentListResponse(
            total=total,
            page=page,
            page_size=page_size,
            items=[DepartmentResponse.model_validate(d) for d in departments],
        )

    def get_departments(
        self, page: int = 1, page_size: int = 50, search: Optional[str] = None
    ) -> DepartmentListResponse:
        """
        Get all departments with pagination and optional search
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
        departments, total = self.department_repository.get_all(
            skip=skip, limit=page_size, search=search
        )

        return DepartmentListResponse(
            total=total,
            page=page,
            page_size=page_size,
            items=[DepartmentResponse.model_validate(d) for d in departments],
        )

    def update_department(
        self, department_id: UUID, department_data: DepartmentUpdate, user_id: str
    ) -> DepartmentResponse:
        """Update a department"""
        # Check if department exists
        existing_department = self.department_repository.get_by_id(department_id)
        if not existing_department:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Department with id {department_id} not found",
            )

        # If updating company_id, check if company exists
        if (
            department_data.company_id
            and department_data.company_id != existing_department.company_id
        ):
            company = self.company_repository.get_by_id(department_data.company_id)
            if not company:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Company with id {department_data.company_id} not found",
                )

        # If updating department_code, check it's not taken by another department
        if (
            department_data.department_code
            and department_data.department_code != existing_department.department_code
        ):
            existing_by_code = self.department_repository.get_by_code(
                department_data.department_code
            )
            if existing_by_code:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Department with code '{department_data.department_code}' already exists",
                )

        # If updating cost_center, check it's not taken by another department
        if (
            department_data.cost_center
            and department_data.cost_center != existing_department.cost_center
        ):
            existing_by_cost_center = self.department_repository.get_by_cost_center(
                department_data.cost_center
            )
            if existing_by_cost_center:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Department with cost center '{department_data.cost_center}' already exists",
                )

        updated_department = self.department_repository.update(
            department_id=department_id,
            department_data=department_data,
            user_id=user_id,
        )
        return DepartmentResponse.model_validate(updated_department)

    def delete_department(self, department_id: UUID, user_id: str) -> dict:
        """Soft delete a department"""
        success = self.department_repository.delete(
            department_id=department_id, user_id=user_id
        )
        if not success:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Department with id {department_id} not found",
            )
        return {"message": f"Department {department_id} deleted successfully"}
