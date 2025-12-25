# app/database/repositories/repository_match_tolerance.py
"""
Match Tolerance Repository
"""

from typing import List, Optional
from uuid import UUID

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.models.model_match_tolerance import ModelMatchTolerance
from app.database.schemas import MatchToleranceCreate, MatchToleranceUpdate
from app.utils.exceptions import DataAccessError, NotFoundError


class MatchToleranceRepository:
    """Repository for match tolerances"""

    def __init__(self, db: Session):
        self.db = db

    def create(
        self, tolerance_data: MatchToleranceCreate, created_by: str
    ) -> ModelMatchTolerance:
        """Create new tolerance"""
        try:
            db_tolerance = ModelMatchTolerance(
                **tolerance_data.model_dump(), 
                created_by=created_by, 
                updated_by=created_by
            )

            self.db.add(db_tolerance)
            self.db.commit()
            self.db.refresh(db_tolerance)
            return db_tolerance

        except IntegrityError as e:
            self.db.rollback()
            raise DataAccessError(f"Failed to create tolerance: {str(e)}")

    def get_by_id(self, tolerance_id: UUID) -> Optional[ModelMatchTolerance]:
        """Get tolerance by ID"""
        return (
            self.db.query(ModelMatchTolerance)
            .filter(
                ModelMatchTolerance.tolerance_id == tolerance_id,
                ModelMatchTolerance.is_active.is_(True),
            )
            .first()
        )

    def get_by_rule_id(self, rule_id: UUID) -> List[ModelMatchTolerance]:
        """Get all tolerances for a rule"""
        return (
            self.db.query(ModelMatchTolerance)
            .filter(
                ModelMatchTolerance.rule_id == rule_id,
                ModelMatchTolerance.is_active.is_(True),
            )
            .all()
        )

    def update(
        self, tolerance_id: UUID, tolerance_data: MatchToleranceUpdate, updated_by: str
    ) -> Optional[ModelMatchTolerance]:
        """Update tolerance"""
        try:
            db_tolerance = self.get_by_id(tolerance_id)

            if not db_tolerance:
                raise NotFoundError(f"Tolerance not found: {tolerance_id}")

            update_data = tolerance_data.model_dump(exclude_unset=True)
            for field, value in update_data.items():
                setattr(db_tolerance, field, value)

            db_tolerance.updated_by = updated_by
            db_tolerance.updated_at = func.current_timestamp()

            self.db.commit()
            self.db.refresh(db_tolerance)
            return db_tolerance

        except IntegrityError as e:
            self.db.rollback()
            raise DataAccessError(f"Failed to update tolerance: {str(e)}")

    def delete(self, tolerance_id: UUID, deleted_by: str) -> bool:
        """Soft delete tolerance"""
        try:
            db_tolerance = self.get_by_id(tolerance_id)

            if not db_tolerance:
                return False

            db_tolerance.is_active = False
            db_tolerance.updated_by = deleted_by
            db_tolerance.updated_at = func.current_timestamp()

            self.db.commit()
            return True

        except Exception as e:
            self.db.rollback()
            raise DataAccessError(f"Failed to delete tolerance: {str(e)}")