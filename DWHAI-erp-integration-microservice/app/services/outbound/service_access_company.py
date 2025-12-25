"""
Company Service
File: app/services/outbound/service_access_company.py
"""

from typing import Optional
from uuid import UUID

from fastapi import HTTPException, status

from app.database.repositories.repository_company import CompanyRepository
from app.schemas.main.schema_company import (
    CompanyCreate,
    CompanyListResponse,
    CompanyResponse,
    CompanyUpdate,
)


class CompanyService:
    """Service for Company business logic"""

    def __init__(self, repository: CompanyRepository):
        self.repository = repository

    def create_company(
        self, company_data: CompanyCreate, user_id: str
    ) -> CompanyResponse:
        """
        Create a new company
        Validates that company_code and tax_code are unique
        """
        # Check if company code already exists
        existing_by_code = self.repository.get_by_code(company_data.company_code)
        if existing_by_code:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Company with code '{company_data.company_code}' already exists",
            )

        # Check if tax code already exists
        existing_by_tax = self.repository.get_by_tax_code(company_data.company_tax_code)
        if existing_by_tax:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Company with tax code '{company_data.company_tax_code}' already exists",
            )

        company = self.repository.create(company_data=company_data, user_id=user_id)
        return CompanyResponse.model_validate(company)

    def get_company(self, company_id: UUID) -> CompanyResponse:
        """Get a company by ID"""
        company = self.repository.get_by_id(company_id)
        if not company:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Company with id {company_id} not found",
            )
        return CompanyResponse.model_validate(company)

    def get_company_by_code(self, company_code: str) -> CompanyResponse:
        """Get a company by company code"""
        company = self.repository.get_by_code(company_code)
        if not company:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Company with code '{company_code}' not found",
            )
        return CompanyResponse.model_validate(company)

    def get_companies(
        self, page: int = 1, page_size: int = 50, search: Optional[str] = None
    ) -> CompanyListResponse:
        """
        Get all companies with pagination and optional search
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
        companies, total = self.repository.get_all(
            skip=skip, limit=page_size, search=search
        )

        return CompanyListResponse(
            total=total,
            page=page,
            page_size=page_size,
            items=[CompanyResponse.model_validate(c) for c in companies],
        )

    def update_company(
        self, company_id: UUID, company_data: CompanyUpdate, user_id: str
    ) -> CompanyResponse:
        """Update a company"""
        # Check if company exists
        existing_company = self.repository.get_by_id(company_id)
        if not existing_company:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Company with id {company_id} not found",
            )

        # If updating company_code, check it's not taken by another company
        if (
            company_data.company_code
            and company_data.company_code != existing_company.company_code
        ):
            existing_by_code = self.repository.get_by_code(company_data.company_code)
            if existing_by_code:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Company with code '{company_data.company_code}' already exists",
                )

        # If updating tax_code, check it's not taken by another company
        if (
            company_data.company_tax_code
            and company_data.company_tax_code != existing_company.company_tax_code
        ):
            existing_by_tax = self.repository.get_by_tax_code(
                company_data.company_tax_code
            )
            if existing_by_tax:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Company with tax code '{company_data.company_tax_code}' already exists",
                )

        updated_company = self.repository.update(
            company_id=company_id, company_data=company_data, user_id=user_id
        )
        return CompanyResponse.model_validate(updated_company)

    def delete_company(self, company_id: UUID, user_id: str) -> dict:
        """Soft delete a company"""
        success = self.repository.delete(company_id=company_id, user_id=user_id)
        if not success:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Company with id {company_id} not found",
            )
        return {"message": f"Company {company_id} deleted successfully"}
