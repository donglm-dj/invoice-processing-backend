# ============================================================================
# FILE: app/services/service_match_rule.py
# ============================================================================
"""
Match Rule Service
"""

from typing import List, Optional
from uuid import UUID

from sqlalchemy.orm import Session

from app.database.repositories.repository_match_rule import MatchRuleRepository
from app.database.repositories.repository_match_tolerance import (
    MatchToleranceRepository,
)
from app.database.schemas import (
    MatchRule,
    MatchRuleCreate,
    MatchRuleUpdate,
    MatchTolerance,
    MatchToleranceCreate,
    MatchToleranceForRuleCreate,
)
from app.utils.exceptions import NotFoundError, ValidationError


class MatchRuleService:
    """Business logic for match rules"""

    def __init__(self, db: Session):
        self.repository = MatchRuleRepository(db)
        self.tolerance_repository = MatchToleranceRepository(db)
        self.db = db

    def create_rule(self, rule_data: MatchRuleCreate, created_by: str) -> MatchRule:
        """Create new match rule with tolerances"""
        # Validate tolerances if provided
        if hasattr(rule_data, "tolerances") and rule_data.tolerances:
            self._validate_tolerances(rule_data.tolerances)

        db_rule = self.repository.create(rule_data, created_by)
        return MatchRule.model_validate(db_rule)

    def get_rule_by_id(self, rule_id: UUID) -> MatchRule:
        """Get rule by ID"""
        db_rule = self.repository.get_by_id(rule_id)
        if not db_rule:
            raise NotFoundError(f"Match rule not found: {rule_id}")
        return MatchRule.model_validate(db_rule)

    def get_rule_by_code(self, rule_code: str) -> MatchRule:
        """Get rule by code"""
        db_rule = self.repository.get_by_code(rule_code)
        if not db_rule:
            raise NotFoundError(f"Match rule not found: {rule_code}")
        return MatchRule.model_validate(db_rule)

    def get_applicable_rules(
        self,
        company_code: Optional[str] = None,
        branch_code: Optional[str] = None,
        department_code: Optional[str] = None,
        team_code: Optional[str] = None,
        invoice_type: Optional[str] = None,
    ) -> List[MatchRule]:
        """Get applicable rules based on organizational hierarchy"""
        db_rules = self.repository.get_applicable_rules(
            company_code=company_code,
            branch_code=branch_code,
            department_code=department_code,
            team_code=team_code,
            invoice_type=invoice_type,
        )
        return [MatchRule.model_validate(rule) for rule in db_rules]

    def update_rule(
        self, rule_id: UUID, rule_data: MatchRuleUpdate, updated_by: str
    ) -> MatchRule:
        """Update match rule"""
        db_rule = self.repository.update(rule_id, rule_data, updated_by)
        if not db_rule:
            raise NotFoundError(f"Match rule not found: {rule_id}")
        return MatchRule.model_validate(db_rule)

    def delete_rule(self, rule_id: UUID, deleted_by: str) -> bool:
        """Delete match rule"""
        result = self.repository.delete(rule_id, deleted_by)
        if not result:
            raise NotFoundError(f"Match rule not found: {rule_id}")
        return result

    def list_rules(
        self, skip: int = 0, limit: int = 100, active_only: bool = True
    ) -> List[MatchRule]:
        """List all rules with pagination"""
        db_rules = self.repository.list_all(skip, limit, active_only)
        return [MatchRule.model_validate(rule) for rule in db_rules]

    def add_tolerance_to_rule(
        self, rule_id: UUID, tolerance_data: MatchToleranceCreate, created_by: str
    ) -> MatchTolerance:
        """Add tolerance to existing rule"""
        # Verify rule exists
        db_rule = self.repository.get_by_id(rule_id)
        if not db_rule:
            raise NotFoundError(f"Match rule not found: {rule_id}")

        # Create tolerance (rule_id already in tolerance_data)
        db_tolerance = self.tolerance_repository.create(tolerance_data, created_by)
        return MatchTolerance.model_validate(db_tolerance)

    def get_rule_tolerances(self, rule_id: UUID) -> List[MatchTolerance]:
        """Get all tolerances for a rule"""
        db_tolerances = self.tolerance_repository.get_by_rule_id(rule_id)
        return [MatchTolerance.model_validate(t) for t in db_tolerances]

    def _validate_tolerances(
        self, tolerances: List[MatchToleranceForRuleCreate]
    ) -> None:
        """Validate tolerance configurations"""
        field_names = [t.field_name for t in tolerances]
        if len(field_names) != len(set(field_names)):
            raise ValidationError("Duplicate field names in tolerances")

        total_weight = sum(t.weight for t in tolerances if t.is_mandatory)
        if total_weight > 10:
            raise ValidationError(
                f"Total weight of mandatory tolerances exceeds 10: {total_weight}"
            )

    def clone_rule(
        self, rule_id: UUID, new_rule_code: str, created_by: str
    ) -> MatchRule:
        """Clone an existing rule with new code"""
        # Get source rule
        source_rule = self.get_rule_by_id(rule_id)

        # Create new rule data
        rule_data = MatchRuleCreate(
            rule_code=new_rule_code,
            rule_name=f"{source_rule.rule_name} (Copy)",
            description=source_rule.description,
            company_code=source_rule.company_code,
            branch_code=source_rule.branch_code,
            department_code=source_rule.department_code,
            team_code=source_rule.team_code,
            invoice_type=source_rule.invoice_type,
            matching_type=source_rule.matching_type,
            priority_order=source_rule.priority_order,
            tolerances=[
                MatchToleranceForRuleCreate(
                    field_name=t.field_name,
                    tolerance_type=t.tolerance_type,
                    tolerance_value=t.tolerance_value,
                    is_mandatory=t.is_mandatory,
                    weight=t.weight,
                )
                for t in source_rule.tolerances
            ],
        )

        return self.create_rule(rule_data, created_by)
