from __future__ import annotations

import uuid

from sqlalchemy import (
    Numeric,
    String,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.config.settings import settings
from app.database.models.base import BaseAuditORM


class ModelMatchMaterialMap(BaseAuditORM):
    """Material mapping for invoice product names to SAP material codes"""

    __tablename__: str = "match_material_map"
    __table_args__ = ({"schema": settings.database_schema},)

    mapping_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    company_code: Mapped[str | None] = mapped_column(String(20))
    vendor_tax_code: Mapped[str | None] = mapped_column(String(20))
    invoice_product_name: Mapped[str] = mapped_column(String(255), nullable=False)
    material_code: Mapped[str] = mapped_column(String(40), nullable=False)
    confidence_score: Mapped[float] = mapped_column(Numeric(3, 2), default=1.0)
    mapping_source: Mapped[str] = mapped_column(String(20), default="manual")

    def __repr__(self):
        return f"<MatchMaterialMap(mapping_id={self.mapping_id}, product_name='{self.invoice_product_name}', material_code='{self.material_code}')>"
