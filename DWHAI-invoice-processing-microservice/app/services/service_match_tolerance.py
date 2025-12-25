# ============================================================================
# FILE: app/services/service_match_tolerance.py
# ============================================================================
"""
Match Tolerance Service
"""

from typing import List
from uuid import UUID

from sqlalchemy.orm import Session

from app.database.repositories.repository_match_tolerance import (
    MatchToleranceRepository,
)
from app.database.schemas import (
    MatchTolerance,
    MatchToleranceCreate,
    MatchToleranceUpdate,
)
from app.utils.exceptions import NotFoundError


class MatchToleranceService:
    """Business logic for match tolerances"""

    def __init__(self, db: Session):
        self.repository = MatchToleranceRepository(db)

    def create_tolerance(
        self, tolerance_data: MatchToleranceCreate, created_by: str
    ) -> MatchTolerance:
        """Create new tolerance"""
        db_tolerance = self.repository.create(tolerance_data, created_by)
        return MatchTolerance.model_validate(db_tolerance)

    def get_tolerance_by_id(self, tolerance_id: UUID) -> MatchTolerance:
        """Get tolerance by ID"""
        db_tolerance = self.repository.get_by_id(tolerance_id)
        if not db_tolerance:
            raise NotFoundError(f"Tolerance not found: {tolerance_id}")
        return MatchTolerance.model_validate(db_tolerance)

    def get_tolerances_by_rule(self, rule_id: UUID) -> List[MatchTolerance]:
        """Get all tolerances for a rule"""
        db_tolerances = self.repository.get_by_rule_id(rule_id)
        return [MatchTolerance.model_validate(t) for t in db_tolerances]

    def update_tolerance(
        self, tolerance_id: UUID, tolerance_data: MatchToleranceUpdate, updated_by: str
    ) -> MatchTolerance:
        """Update tolerance"""
        db_tolerance = self.repository.update(tolerance_id, tolerance_data, updated_by)
        if not db_tolerance:
            raise NotFoundError(f"Tolerance not found: {tolerance_id}")
        return MatchTolerance.model_validate(db_tolerance)

    def delete_tolerance(self, tolerance_id: UUID, deleted_by: str) -> bool:
        """Delete tolerance"""
        result = self.repository.delete(tolerance_id, deleted_by)
        if not result:
            raise NotFoundError(f"Tolerance not found: {tolerance_id}")
        return result

    def bulk_update_tolerances(
        self, rule_id: UUID, tolerances: List[MatchToleranceUpdate], updated_by: str
    ) -> List[MatchTolerance]:
        """Bulk update tolerances for a rule"""
        results = []
        existing_tolerances = self.get_tolerances_by_rule(rule_id)

        for idx, tolerance_data in enumerate(tolerances):
            if idx < len(existing_tolerances):
                tolerance_id = existing_tolerances[idx].tolerance_id
                updated = self.repository.update(
                    tolerance_id, tolerance_data, updated_by
                )
                if updated:
                    results.append(MatchTolerance.model_validate(updated))

        return results