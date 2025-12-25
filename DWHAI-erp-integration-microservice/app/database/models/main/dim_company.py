from sqlalchemy import Boolean, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.config import settings
from app.database.models.base import BaseORM


class ModelCompany(BaseORM):
    """Companies Dimension Table - Processed master data"""

    __tablename__ = "dim_company"

    company_code: Mapped[str] = mapped_column(
        String(10), nullable=False, comment="Company Code"
    )
    company_short_name: Mapped[str] = mapped_column(String(35))
    company_full_name: Mapped[str] = mapped_column(String(255))
    company_address: Mapped[str] = mapped_column(String(255))
    company_tax_code: Mapped[str] = mapped_column(String(20))

    # Business status
    is_holding_company: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        comment="Whether this is a holding company (true/false)",
    )

    __table_args__ = (
        Index("idx_company_code", "company_code"),
        Index("idx_company_tax_code", "company_tax_code"),
        {"schema": settings.DATABASE_SCHEMA},
    )
