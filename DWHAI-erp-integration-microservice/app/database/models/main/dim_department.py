from typing import Optional

from sqlalchemy import ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.config import settings
from app.database.models.base import BaseORM


class ModelDepartment(BaseORM):
    """Departments Dimension Table - Processed master data"""

    __tablename__ = "dim_department"

    company_id: Mapped[int] = mapped_column(
        ForeignKey(f"{settings.DATABASE_SCHEMA}.dim_company.id"), nullable=False
    )

    department_code: Mapped[str] = mapped_column(
        String(10), nullable=False, comment="Department Code"
    )
    department_short_name: Mapped[str] = mapped_column(String(35))
    department_full_name: Mapped[str] = mapped_column(String(255))

    # Department classification
    department_type: Mapped[Optional[str]] = mapped_column(
        String(20),
        nullable=True,
        index=True,
        comment="Department type (e.g., OPERATIONS, SUPPORT, MANAGEMENT)",
    )
    cost_center: Mapped[Optional[str]] = mapped_column(
        String(20), nullable=True, index=True, comment="Associated cost center code"
    )

    __table_args__ = (
        Index("idx_department_code", "department_code"),
        {"schema": settings.DATABASE_SCHEMA},
    )
