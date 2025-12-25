from datetime import date

from sqlalchemy import Date, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.config import settings
from app.database.models.base import AuditMixin, BaseORM


class ModelMaterialStaging(BaseORM, AuditMixin):
    """Material Staging Table - Raw data from SAP"""

    __tablename__ = "staging_material"

    material_code: Mapped[str] = mapped_column(
        String(40), nullable=False, comment="Material Code (MATNR)"
    )
    material_short_name: Mapped[str] = mapped_column(
        String(40), comment="Material Short Name"
    )
    material_long_name: Mapped[str] = mapped_column(
        String(255), nullable=True, comment="Material Long Name"
    )
    material_type: Mapped[str] = mapped_column(
        String(10), nullable=True, comment="Material Type (MTART)"
    )
    material_group: Mapped[str] = mapped_column(
        String(20), nullable=True, comment="Material Group (MATKL)"
    )
    base_unit: Mapped[str] = mapped_column(
        String(10), nullable=True, comment="Base Unit of Measure (MEINS)"
    )
    created_date: Mapped[date] = mapped_column(Date, nullable=True, comment="Created Date (ERSDA)")
    updated_date: Mapped[date] = mapped_column(
        Date, nullable=True, comment="Last Changed Date (LAEDA)"
    )

    __table_args__ = (
        Index("idx_material_stg_code", "material_code"),
        Index("idx_material_stg_group", "material_group"),
        Index("idx_material_stg_created_date", "created_date"),
        Index("idx_material_stg_updated_date", "updated_date"),
        Index("idx_material_stg_batch", "batch_id"),
        Index("idx_material_stg_sync", "sync_timestamp"),
        {"schema": settings.DATABASE_SCHEMA},
    )
