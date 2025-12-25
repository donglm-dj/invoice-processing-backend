from datetime import date

from sqlalchemy import Date, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.config import settings
from app.database.models.base import AuditMixin, BaseORM


class ModelMaterial(BaseORM, AuditMixin):
    """Material Dimension Table - Processed master data (SCD Type 2)"""

    __tablename__ = "dim_material"

    material_code: Mapped[str] = mapped_column(
        String(40), nullable=False, comment="Material Code (MATNR)"
    )
    material_short_name: Mapped[str] = mapped_column(String(40), nullable=False)
    material_long_name: Mapped[str] = mapped_column(String(255), nullable=True)
    material_type: Mapped[str] = mapped_column(String(10), nullable=True)
    material_group: Mapped[str] = mapped_column(String(20), nullable=True)
    base_unit: Mapped[str] = mapped_column(String(10), nullable=True)
    created_date: Mapped[date] = mapped_column(Date, nullable=True)
    updated_date: Mapped[date] = mapped_column(Date, nullable=True)

    # SCD Type 2 fields
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)

    __table_args__ = (
        Index("idx_material_code", "material_code"),
        Index("idx_material_group", "material_group"),
        {"schema": settings.DATABASE_SCHEMA},
    )
