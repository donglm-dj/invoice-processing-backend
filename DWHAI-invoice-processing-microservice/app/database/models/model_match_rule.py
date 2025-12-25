# app/database/models/model_match_rule.py
from __future__ import annotations

import uuid

from sqlalchemy import (
    CheckConstraint,
    Integer,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.config.settings import settings
from app.database.models.base import BaseAuditORM


class ModelMatchRule(BaseAuditORM):
    """Matching rules configuration"""

    __tablename__: str = "match_rules"

    rule_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    rule_code: Mapped[str] = mapped_column(String(50), nullable=False, unique=True)
    rule_name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    company_code: Mapped[str | None] = mapped_column(String(20))
    branch_code: Mapped[str | None] = mapped_column(String(20))
    department_code: Mapped[str | None] = mapped_column(String(20))
    team_code: Mapped[str | None] = mapped_column(String(20))
    invoice_type: Mapped[str | None] = mapped_column(String(20))
    matching_type: Mapped[str] = mapped_column(String(10), nullable=False)
    priority_order: Mapped[int] = mapped_column(Integer, default=0)

    # NEW FIELDS
    candidate_config: Mapped[JSONB] = mapped_column(JSONB, nullable=True)
    """
    {
        "vendor_filter": {
            "enabled": true,
            "mandatory": true,
            "use_vendor_mapper": true,
            "min_confidence": 70.0
        },
        "company_filter": {"enabled": true, "mandatory": false},
        "currency_filter": {"enabled": true, "exclude_vnd": true},
        "date_range_filter": {
            "enabled": true,
            "max_days_back": 180,
            "smart_adjustment": true
        },
        "amount_filter": {
            "enabled": true,
            "smart_tolerance": true,
            "tolerance_tiers": [...]
        },
        "status_filter": {
            "enabled": true,
            "allowed_statuses": ["01", "02", "03"]
        },
        "scoring_weights": {
            "date_weight": 0.40,
            "amount_weight": 0.40            
        },
        "max_candidates": 50
    }
    """

    matching_strategy: Mapped[str] = mapped_column(String(50), default="rule_based")
    line_matching_config: Mapped[JSONB] = mapped_column(JSONB, nullable=True)
    """
    {
        "strategy": "rule_based",
        "rule_based_config": {
            "use_material_mapper": true,
            "scoring_weights": {
                "material_weight": 0.30,
                "quantity_weight": 0.15,
                "price_weight": 0.30
            }
        },
        "llm_config": {"enabled": false, "model": "gpt-4"},
        "hybrid_config": {"enabled": false}
    }
    """

    __table_args__ = (
        CheckConstraint(
            "matching_type IN ('2way', '3way')", name="ck_match_rules_type"
        ),
        {"schema": settings.database_schema},
    )

    # Relationships
    tolerances = relationship(
        "ModelMatchTolerance", back_populates="rule", cascade="all, delete-orphan"
    )
    sessions = relationship("ModelMatchSession", back_populates="rule")

    def __repr__(self) -> str:
        return (
            f"<MatchRule(rule_id={self.rule_id}, "
            f"rule_code='{self.rule_code}', matching_type='{self.matching_type}')>"
        )
