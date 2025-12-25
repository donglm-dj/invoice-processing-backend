from typing import Optional

from sqlalchemy import ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.config import settings
from app.database.models.base import BaseORM


class ModelTeam(BaseORM):
    """Teams Dimension Table - Processed master data"""

    __tablename__ = "dim_team"

    company_id: Mapped[int] = mapped_column(
        ForeignKey(f"{settings.DATABASE_SCHEMA}.dim_company.id"), nullable=False
    )

    team_code: Mapped[str] = mapped_column(
        String(10), nullable=False, comment="Team Code"
    )
    team_short_name: Mapped[str] = mapped_column(String(35))
    team_full_name: Mapped[str] = mapped_column(String(255))

    # Team classification
    team_function: Mapped[Optional[str]] = mapped_column(
        String(50), nullable=True, comment="Primary function of the team"
    )
    manager_name: Mapped[Optional[str]] = mapped_column(
        String(100), nullable=True, comment="Team manager name"
    )

    __table_args__ = (
        Index("idx_team_code", "team_code"),
        {"schema": settings.DATABASE_SCHEMA},
    )
