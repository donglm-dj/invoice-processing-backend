"""
Company Repository
File: app/database/repositories/repository_company.py
"""

from typing import Optional
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.models.main.dim_company import ModelCompany
from app.schemas.main.schema_company import CompanyCreate, CompanyUpdate


class CompanyRepository:
    """Repository for Company operations"""

    def __init__(self, session: Session):
        self.session = session

    def create(self, company_data: CompanyCreate, user_id: str) -> ModelCompany:
        """Create a new company"""
        company = ModelCompany(**company_data.model_dump(), created_by=user_id)
        self.session.add(company)
        self.session.commit()
        self.session.refresh(company)
        return company

    def get_by_id(self, company_id: UUID) -> Optional[ModelCompany]:
        """Get company by ID"""
        query = select(ModelCompany).where(
            ModelCompany.id == company_id, ModelCompany.is_active
        )
        result = self.session.execute(query)
        return result.scalar_one_or_none()

    def get_by_code(self, company_code: str) -> Optional[ModelCompany]:
        """Get company by company code"""
        query = select(ModelCompany).where(
            ModelCompany.company_code == company_code, ModelCompany.is_active
        )
        result = self.session.execute(query)
        return result.scalar_one_or_none()

    def get_by_tax_code(self, tax_code: str) -> Optional[ModelCompany]:
        """Get company by tax code"""
        query = select(ModelCompany).where(
            ModelCompany.company_tax_code == tax_code, ModelCompany.is_active
        )
        result = self.session.execute(query)
        return result.scalar_one_or_none()

    def get_all(
        self, skip: int = 0, limit: int = 100, search: Optional[str] = None
    ) -> tuple[list[ModelCompany], int]:
        """
        Get all companies with pagination and optional search
        Returns: (list of companies, total count)
        """
        # Base query
        query = select(ModelCompany).where(ModelCompany.is_active)
        count_query = select(func.count(ModelCompany.id)).where(ModelCompany.is_active)

        # Apply search filter if provided
        if search:
            search_filter = (
                ModelCompany.company_code.ilike(f"%{search}%")
                | ModelCompany.company_short_name.ilike(f"%{search}%")
                | ModelCompany.company_full_name.ilike(f"%{search}%")
                | ModelCompany.company_tax_code.ilike(f"%{search}%")
            )
            query = query.where(search_filter)
            count_query = count_query.where(search_filter)

        # Get total count
        total_result = self.session.execute(count_query)
        total = total_result.scalar_one()

        # Apply pagination and ordering
        query = query.order_by(ModelCompany.created_at.desc()).offset(skip).limit(limit)
        result = self.session.execute(query)
        companies = list(result.scalars().all())

        return companies, total

    def update(
        self, company_id: UUID, company_data: CompanyUpdate, user_id: str
    ) -> Optional[ModelCompany]:
        """
        Update a company (supports both full and partial updates)
        Used by both PUT and PATCH endpoints
        """
        company = self.get_by_id(company_id)
        if not company:
            return None

        # Update only provided fields
        update_data = company_data.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            setattr(company, field, value)

        # Track who updated
        company.updated_by = user_id

        self.session.commit()
        self.session.refresh(company)
        return company

    def delete(self, company_id: UUID, user_id: str) -> bool:
        """Soft delete a company"""
        company = self.get_by_id(company_id)
        if not company:
            return False

        # Soft delete by setting is_active
        company.is_active = False
        company.updated_by = user_id

        self.session.commit()
        return True

    def hard_delete(self, company_id: UUID) -> bool:
        """Hard delete a company (permanent)"""
        company = self.get_by_id(company_id)
        if not company:
            return False

        self.session.delete(company)
        self.session.commit()
        return True
