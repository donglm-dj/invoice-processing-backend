from typing import Optional

from sqlalchemy import ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.config import settings
from app.database.models.base import BaseORM


class ModelBranch(BaseORM):
    """Branches Dimension Table - Processed master data"""

    __tablename__ = "dim_branch"

    company_id: Mapped[int] = mapped_column(
        ForeignKey(f"{settings.DATABASE_SCHEMA}.dim_company.id"), nullable=False
    )

    branch_code: Mapped[str] = mapped_column(
        String(10), nullable=False, comment="Branch Code"
    )
    branch_short_name: Mapped[str] = mapped_column(String(35))
    branch_full_name: Mapped[str] = mapped_column(String(255))
    branch_address: Mapped[str] = mapped_column(String(255))
    branch_tax_code: Mapped[str] = mapped_column(String(20))

    # Regional information
    region: Mapped[Optional[str]] = mapped_column(
        String(50), nullable=True, index=True, comment="Geographic region"
    )
    country_code: Mapped[Optional[str]] = mapped_column(
        String(3), nullable=True, comment="ISO country code"
    )
    __table_args__ = (
        Index("idx_branch_code", "branch_code"),
        Index("idx_branch_tax_code", "branch_tax_code"),
        {"schema": settings.DATABASE_SCHEMA},
    )
