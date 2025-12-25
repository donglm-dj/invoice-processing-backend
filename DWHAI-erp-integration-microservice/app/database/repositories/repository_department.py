"""
Department Repository
File: app/database/repositories/repository_department.py
"""

from typing import Optional
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.models.main.dim_department import ModelDepartment
from app.schemas.main.schema_department import DepartmentCreate, DepartmentUpdate


class DepartmentRepository:
    """Repository for Department operations"""

    def __init__(self, session: Session):
        self.session = session

    def create(
        self, department_data: DepartmentCreate, user_id: str
    ) -> ModelDepartment:
        """Create a new department"""
        department = ModelDepartment(**department_data.model_dump())
        department.created_by = user_id
        self.session.add(department)
        self.session.commit()
        self.session.refresh(department)
        return department

    def get_by_id(self, department_id: UUID) -> Optional[ModelDepartment]:
        """Get department by ID"""
        query = select(ModelDepartment).where(
            ModelDepartment.id == department_id, ModelDepartment.is_active
        )
        result = self.session.execute(query)
        return result.scalar_one_or_none()

    def get_by_code(self, department_code: str) -> Optional[ModelDepartment]:
        """Get department by department code"""
        query = select(ModelDepartment).where(
            ModelDepartment.department_code == department_code,
            ModelDepartment.is_active,
        )
        result = self.session.execute(query)
        return result.scalar_one_or_none()

    def get_by_cost_center(self, cost_center: str) -> Optional[ModelDepartment]:
        """Get department by cost center"""
        query = select(ModelDepartment).where(
            ModelDepartment.cost_center == cost_center, ModelDepartment.is_active
        )
        result = self.session.execute(query)
        return result.scalar_one_or_none()

    def get_by_company(
        self, company_id: UUID, skip: int = 0, limit: int = 100
    ) -> tuple[list[ModelDepartment], int]:
        """
        Get all departments for a specific company
        Returns: (list of departments, total count)
        """
        query = select(ModelDepartment).where(
            ModelDepartment.company_id == company_id, ModelDepartment.is_active
        )
        count_query = select(func.count(ModelDepartment.id)).where(
            ModelDepartment.company_id == company_id, ModelDepartment.is_active
        )

        # Get total count
        total_result = self.session.execute(count_query)
        total = total_result.scalar_one()

        # Apply pagination and ordering
        query = (
            query.order_by(ModelDepartment.created_at.desc()).offset(skip).limit(limit)
        )
        result = self.session.execute(query)
        departments = list(result.scalars().all())

        return departments, total

    def get_by_type(
        self, department_type: str, skip: int = 0, limit: int = 100
    ) -> tuple[list[ModelDepartment], int]:
        """
        Get all departments by type
        Returns: (list of departments, total count)
        """
        query = select(ModelDepartment).where(
            ModelDepartment.department_type == department_type,
            ModelDepartment.is_active,
        )
        count_query = select(func.count(ModelDepartment.id)).where(
            ModelDepartment.department_type == department_type,
            ModelDepartment.is_active,
        )

        # Get total count
        total_result = self.session.execute(count_query)
        total = total_result.scalar_one()

        # Apply pagination and ordering
        query = (
            query.order_by(ModelDepartment.created_at.desc()).offset(skip).limit(limit)
        )
        result = self.session.execute(query)
        departments = list(result.scalars().all())

        return departments, total

    def get_all(
        self, skip: int = 0, limit: int = 100, search: Optional[str] = None
    ) -> tuple[list[ModelDepartment], int]:
        """
        Get all departments with pagination and optional search
        Returns: (list of departments, total count)
        """
        # Base query
        query = select(ModelDepartment).where(ModelDepartment.is_active)
        count_query = select(func.count(ModelDepartment.id)).where(
            ModelDepartment.is_active
        )

        # Apply search filter if provided
        if search:
            search_filter = (
                ModelDepartment.department_code.ilike(f"%{search}%")
                | ModelDepartment.department_short_name.ilike(f"%{search}%")
                | ModelDepartment.department_full_name.ilike(f"%{search}%")
                | ModelDepartment.department_type.ilike(f"%{search}%")
                | ModelDepartment.cost_center.ilike(f"%{search}%")
            )
            query = query.where(search_filter)
            count_query = count_query.where(search_filter)

        # Get total count
        total_result = self.session.execute(count_query)
        total = total_result.scalar_one()

        # Apply pagination and ordering
        query = (
            query.order_by(ModelDepartment.created_at.desc()).offset(skip).limit(limit)
        )
        result = self.session.execute(query)
        departments = list(result.scalars().all())

        return departments, total

    def update(
        self, department_id: UUID, department_data: DepartmentUpdate, user_id: str
    ) -> Optional[ModelDepartment]:
        """Update a department"""
        department = self.get_by_id(department_id)
        if not department:
            return None

        # Update only provided fields
        update_data = department_data.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            setattr(department, field, value)

        # Set updated_by
        department.updated_by = user_id

        self.session.commit()
        self.session.refresh(department)
        return department

    def delete(self, department_id: UUID, user_id: str) -> bool:
        """Soft delete a department"""
        department = self.get_by_id(department_id)
        if not department:
            return False

        # Soft delete by setting is_active
        department.is_active = False
        department.updated_by = user_id
        self.session.commit()
        return True

    def hard_delete(self, department_id: UUID) -> bool:
        """Hard delete a department (permanent)"""
        department = self.get_by_id(department_id)
        if not department:
            return False

        self.session.delete(department)
        self.session.commit()
        return True
