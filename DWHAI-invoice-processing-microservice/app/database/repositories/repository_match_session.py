"""
Match Session Repository
"""

from datetime import datetime
from typing import Any, Dict, List, Optional
from uuid import UUID

from sqlalchemy import asc, desc, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.models.model_match_session import ModelMatchSession
from app.database.schemas import MatchSessionCreate, MatchSessionUpdate
from app.utils.exceptions import DataAccessError, NotFoundError


class MatchSessionRepository:
    """Repository for match sessions"""

    def __init__(self, db: Session):
        self.db = db

    def create(
        self, session_data: MatchSessionCreate, created_by: str = "system"
    ) -> ModelMatchSession:
        """Create new matching session"""
        try:
            db_session = ModelMatchSession(
                **session_data.model_dump(), 
                created_by=created_by, 
                updated_by=created_by
            )

            self.db.add(db_session)
            self.db.commit()
            self.db.refresh(db_session)
            return db_session

        except IntegrityError as e:
            self.db.rollback()
            raise DataAccessError(f"Failed to create match session: {str(e)}")

    def get_by_id(self, session_id: UUID) -> Optional[ModelMatchSession]:
        """Get session by ID"""
        return (
            self.db.query(ModelMatchSession)
            .filter(
                ModelMatchSession.session_id == session_id,
                ModelMatchSession.is_active.is_(True),
            )
            .first()
        )

    def get_by_invoice_id(
        self, invoice_id: UUID, active_only: bool = True
    ) -> List[ModelMatchSession]:
        """Get sessions for an invoice"""
        query = self.db.query(ModelMatchSession).filter(
            ModelMatchSession.invoice_id == invoice_id
        )

        if active_only:
            query = query.filter(ModelMatchSession.is_active.is_(True))

        return query.order_by(desc(ModelMatchSession.started_at)).all()

    def update(
        self,
        session_id: UUID,
        session_data: MatchSessionUpdate,
        updated_by: str = "system",
    ) -> Optional[ModelMatchSession]:
        """Update session"""
        try:
            db_session = self.get_by_id(session_id)
            if not db_session:
                raise NotFoundError(f"Match session not found: {session_id}")

            update_data = session_data.model_dump(exclude_unset=True)
            for field, value in update_data.items():
                setattr(db_session, field, value)

            db_session.updated_by = updated_by
            db_session.updated_at = func.current_timestamp()

            self.db.commit()
            self.db.refresh(db_session)
            return db_session

        except IntegrityError as e:
            self.db.rollback()
            raise DataAccessError(f"Failed to update match session: {str(e)}")

    def get_pending_sessions(self, limit: int = 100) -> List[ModelMatchSession]:
        """Get pending sessions for processing"""
        return (
            self.db.query(ModelMatchSession)
            .filter(
                ModelMatchSession.session_status == "in_progress",
                ModelMatchSession.is_active.is_(True),
            )
            .order_by(asc(ModelMatchSession.started_at))
            .limit(limit)
            .all()
        )

    def get_session_stats(
        self, date_from: datetime, date_to: datetime
    ) -> Dict[str, Any]:
        """Get session statistics"""
        query = self.db.query(ModelMatchSession).filter(
            ModelMatchSession.started_at >= date_from,
            ModelMatchSession.started_at <= date_to,
            ModelMatchSession.is_active.is_(True),
        )

        total_sessions = query.count()
        completed_sessions = query.filter(
            ModelMatchSession.session_status == "completed"
        ).count()
        failed_sessions = query.filter(
            ModelMatchSession.session_status == "failed"
        ).count()
        pending_sessions = query.filter(
            ModelMatchSession.session_status == "in_progress"
        ).count()

        # Average matching score for completed sessions
        avg_score = (
            self.db.query(func.avg(ModelMatchSession.overall_matching_score))
            .filter(
                ModelMatchSession.started_at >= date_from,
                ModelMatchSession.started_at <= date_to,
                ModelMatchSession.session_status == "completed",
                ModelMatchSession.overall_matching_score.isnot(None),
                ModelMatchSession.is_active.is_(True),
            )
            .scalar()
        )

        return {
            "total_sessions": total_sessions,
            "completed_sessions": completed_sessions,
            "failed_sessions": failed_sessions,
            "pending_sessions": pending_sessions,
            "success_rate": (
                (completed_sessions / total_sessions * 100) if total_sessions > 0 else 0
            ),
            "average_matching_score": float(avg_score) if avg_score else 0,
        }