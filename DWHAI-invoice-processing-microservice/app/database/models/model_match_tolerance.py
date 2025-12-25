# app/database/models/model_match_tolerance.py
import uuid

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Numeric,
    String,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.config.settings import settings
from app.database.models.base import BaseAuditORM


class ModelMatchTolerance(BaseAuditORM):
    """Match tolerance configuration for each rule"""

    __tablename__: str = "match_tolerances"

    tolerance_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    rule_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(f"{settings.database_schema}.match_rules.rule_id"),
        nullable=False,
    )
    field_name: Mapped[str] = mapped_column(String(50), nullable=False)
    tolerance_type: Mapped[str] = mapped_column(String(20), nullable=False)
    tolerance_value: Mapped[float | None] = mapped_column(Numeric(15, 4))
    is_mandatory: Mapped[bool] = mapped_column(Boolean, default=True)
    weight: Mapped[float] = mapped_column(Numeric(3, 2), default=1.0)

    __table_args__ = (
        CheckConstraint(
            "tolerance_type IN ('percentage', 'absolute', 'exact')",
            name="ck_match_tolerances_type",
        ),
        {"schema": settings.database_schema},
    )

    # Relationships
    rule = relationship("ModelMatchRule", back_populates="tolerances")

    def __repr__(self):
        return f"<MatchTolerance(tolerance_id={self.tolerance_id}, field_name='{self.field_name}', tolerance_type='{self.tolerance_type}')>"
