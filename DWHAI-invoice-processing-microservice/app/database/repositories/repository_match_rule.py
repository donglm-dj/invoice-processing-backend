# app/database/repositories/repository_match_rule.py
"""
Match Rule Repository
"""

from typing import List, Optional
from uuid import UUID

from sqlalchemy import asc, desc, func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.models.model_match_rule import ModelMatchRule
from app.database.models.model_match_tolerance import ModelMatchTolerance
from app.database.schemas import MatchRuleCreate, MatchRuleUpdate
from app.utils.exceptions import DataAccessError, NotFoundError


class MatchRuleRepository:
    """Repository for match rules"""

    def __init__(self, db: Session):
        self.db = db

    def create(self, rule_data: MatchRuleCreate, created_by: str) -> ModelMatchRule:
        """Create a new match rule"""
        try:
            db_rule = ModelMatchRule(
                **rule_data.model_dump(exclude={"tolerances"}),
                created_by=created_by,
                updated_by=created_by,
            )

            self.db.add(db_rule)
            self.db.flush()  # Get the ID

            # Add tolerances if provided
            if hasattr(rule_data, "tolerances") and rule_data.tolerances:
                for tolerance_data in rule_data.tolerances:
                    db_tolerance = ModelMatchTolerance(
                        **tolerance_data.model_dump(),
                        rule_id=db_rule.rule_id,
                        created_by=created_by,
                        updated_by=created_by,
                    )
                    self.db.add(db_tolerance)

            self.db.commit()
            self.db.refresh(db_rule)
            return db_rule

        except IntegrityError as e:
            self.db.rollback()
            raise DataAccessError(f"Failed to create match rule: {str(e)}")

    def get_by_id(self, rule_id: UUID) -> Optional[ModelMatchRule]:
        """Get rule by ID"""
        return (
            self.db.query(ModelMatchRule)
            .filter(ModelMatchRule.rule_id == rule_id, ModelMatchRule.is_active.is_(True))
            .first()
        )

    def get_by_code(self, rule_code: str) -> Optional[ModelMatchRule]:
        """Get rule by code"""
        return (
            self.db.query(ModelMatchRule)
            .filter(
                ModelMatchRule.rule_code == rule_code, ModelMatchRule.is_active.is_(True)
            )
            .first()
        )

    def get_applicable_rules(
        self,
        company_code: Optional[str] = None,
        branch_code: Optional[str] = None,
        department_code: Optional[str] = None,
        team_code: Optional[str] = None,
        invoice_type: Optional[str] = None,
    ) -> List[ModelMatchRule]:
        """Get applicable rules based on organizational hierarchy"""
        query = self.db.query(ModelMatchRule).filter(ModelMatchRule.is_active.is_(True))

        # Apply filters - use OR logic for global rules (NULL values)
        if company_code:
            query = query.filter(
                or_(
                    ModelMatchRule.company_code == company_code,
                    ModelMatchRule.company_code.is_(None),
                )
            )

        if branch_code:
            query = query.filter(
                or_(
                    ModelMatchRule.branch_code == branch_code,
                    ModelMatchRule.branch_code.is_(None),
                )
            )

        if department_code:
            query = query.filter(
                or_(
                    ModelMatchRule.department_code == department_code,
                    ModelMatchRule.department_code.is_(None),
                )
            )

        if team_code:
            query = query.filter(
                or_(
                    ModelMatchRule.team_code == team_code,
                    ModelMatchRule.team_code.is_(None),
                )
            )

        if invoice_type:
            query = query.filter(
                or_(
                    ModelMatchRule.invoice_type == invoice_type,
                    ModelMatchRule.invoice_type.is_(None),
                )
            )

        # Order by priority and specificity
        return query.order_by(
            asc(ModelMatchRule.priority_order), desc(ModelMatchRule.created_at)
        ).all()

    def update(
        self, rule_id: UUID, rule_data: MatchRuleUpdate, updated_by: str
    ) -> Optional[ModelMatchRule]:
        """Update match rule"""
        try:
            db_rule = self.get_by_id(rule_id)
            if not db_rule:
                raise NotFoundError(f"Match rule not found: {rule_id}")

            update_data = rule_data.model_dump(exclude_unset=True)
            for field, value in update_data.items():
                setattr(db_rule, field, value)

            db_rule.updated_by = updated_by
            db_rule.updated_at = func.current_timestamp()

            self.db.commit()
            self.db.refresh(db_rule)
            return db_rule

        except IntegrityError as e:
            self.db.rollback()
            raise DataAccessError(f"Failed to update match rule: {str(e)}")

    def delete(self, rule_id: UUID, deleted_by: str) -> bool:
        """Soft delete match rule"""
        try:
            db_rule = self.get_by_id(rule_id)
            if not db_rule:
                return False

            db_rule.is_active = False
            db_rule.updated_by = deleted_by
            db_rule.updated_at = func.current_timestamp()

            self.db.commit()
            return True

        except Exception as e:
            self.db.rollback()
            raise DataAccessError(f"Failed to delete match rule: {str(e)}")

    def list_all(
        self, skip: int = 0, limit: int = 100, active_only: bool = True
    ) -> List[ModelMatchRule]:
        """List all rules with pagination"""
        query = self.db.query(ModelMatchRule)

        if active_only:
            query = query.filter(ModelMatchRule.is_active.is_(True))

        return (
            query.order_by(
                asc(ModelMatchRule.priority_order), desc(ModelMatchRule.created_at)
            )
            .offset(skip)
            .limit(limit)
            .all()
        )