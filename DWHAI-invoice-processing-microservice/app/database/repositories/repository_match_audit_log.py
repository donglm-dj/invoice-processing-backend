"""
Match Audit Log Repository
"""

from typing import List
from uuid import UUID

from sqlalchemy import desc
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.models.model_match_audit_log import ModelMatchAuditLog
from app.database.schemas import MatchAuditLogCreate
from app.utils.exceptions import DataAccessError


class MatchAuditLogRepository:
    """Repository for audit logs"""

    def __init__(self, db: Session):
        self.db = db

    def create(self, audit_data: MatchAuditLogCreate) -> ModelMatchAuditLog:
        """Create audit log entry"""
        try:
            db_audit = ModelMatchAuditLog(
                **audit_data.model_dump(),
                created_by=audit_data.performed_by,
                updated_by=audit_data.performed_by,
            )

            self.db.add(db_audit)
            self.db.commit()
            self.db.refresh(db_audit)
            return db_audit

        except IntegrityError as e:
            self.db.rollback()
            raise DataAccessError(f"Failed to create audit log: {str(e)}")

    def get_by_session_id(
        self, session_id: UUID, limit: int = 100
    ) -> List[ModelMatchAuditLog]:
        """Get audit logs for a session"""
        return (
            self.db.query(ModelMatchAuditLog)
            .filter(
                ModelMatchAuditLog.session_id == session_id,
                ModelMatchAuditLog.is_active.is_(True),
            )
            .order_by(desc(ModelMatchAuditLog.performed_at))
            .limit(limit)
            .all()
        )

    def get_by_invoice_id(
        self, invoice_id: UUID, limit: int = 100
    ) -> List[ModelMatchAuditLog]:
        """Get audit logs for an invoice"""
        return (
            self.db.query(ModelMatchAuditLog)
            .filter(
                ModelMatchAuditLog.invoice_id == invoice_id,
                ModelMatchAuditLog.is_active.is_(True),
            )
            .order_by(desc(ModelMatchAuditLog.performed_at))
            .limit(limit)
            .all()
        )